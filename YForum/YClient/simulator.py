"""The simulator of one client: the population, the slot loop body and the daily tasks.

It follows ``YClientBase.run_simulation`` of the reference client. ``setup`` builds the population (a file, generated
agents or a saved roster to resume from) and the initial network; ``run_slot`` does what the reference does between two
increments of the clock; at the last slot of a day it also runs the daily tasks (follow round, churn, new agents, roster
file) before the slot is closed, so they are written in the round the reference writes them in.

Every random choice comes from ``random.Random`` seeded with the client seed, the client name, the day and the slot,
so a run (and a run resumed from a day boundary) draws the same numbers.
"""

import logging
import random
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from YForum.YClient import communities, federation
from YForum.YClient.agent import ClientAgent
from YForum.YClient.classes.ray_models import AgentProfile
from YForum.YClient.executor import BatchProcessor, RoundExecutor
from YForum.YClient.lifecycle import LifecycleManager
from YForum.YClient.link import ServerLink
from YForum.YClient.llm_agent.agent import LLMClientAgent
from YForum.YClient.population import (
    assign_models,
    generate_from_config,
    generate_profile,
    is_rule_based,
    load_network,
    load_population,
    sample_extra_interests,
)
from YForum.YClient.scheduler import AgentScheduler

# a turn at least this long is logged (a model that answers in seconds produces no extra lines)
SLOW_TURN_SECONDS = 5.0


class Simulator:
    """Population and slot logic of a client (no Ray: it talks to the server through a ``ServerLink``)."""

    def __init__(
        self,
        config: Dict[str, Any],
        link: ServerLink,
        client_id: str,
        logger: Optional[logging.Logger] = None,
        base_path: Path = Path("."),
        heartbeat: Optional[Callable[[], None]] = None,
    ):
        self.config = config
        self.link = link
        self.client_id = client_id
        self.logger = logger or logging.getLogger(__name__)
        self.base_path = Path(base_path)
        self.heartbeat = heartbeat or (lambda: None)
        sim = config.get("simulation", {})
        agents_cfg = config.get("agents", {})
        self.client_name = config.get("client_name", "client_1")
        self.seed = int(config.get("seed", 0))
        self.num_slots = int(config.get("num_slots_per_day", 24))
        self.probability_of_daily_follow = float(
            agents_cfg.get("probability_of_daily_follow", 0) or 0
        )
        # federation (F11, opt-in): off, nothing below draws a number or calls the server (INV-01)
        federation.install(config, link)
        communities.install(config)  # opt-in community actions (creation, cross-post)
        self.share_enabled = bool(sim.get("share_enabled", False)) or federation.share_allowed()
        actions_likelihood = {
            str(a).upper(): v for a, v in sim.get("actions_likelihood", {}).items()
        }
        if federation.enabled() and "SHARE" in actions_likelihood:
            actions_likelihood["SHARE"] = federation.share_likelihood(actions_likelihood["SHARE"])
        if (sim.get("agent_archetypes") or {}).get("enabled", False):
            raise ValueError(
                "simulation.agent_archetypes.enabled: the forum reference has no archetypes and the sampling is not ported"
            )
        self.llm = not is_rule_based(config)
        mode = config.get("mode", "rule_based")
        if mode == "llm" and not self.llm:
            raise ValueError(
                "mode llm: agents.llm_agents lists no model (it is [null], the rule-based test)"
            )
        if mode == "rule_based" and self.llm:
            raise ValueError(
                "mode rule_based: agents.llm_agents lists models; set mode to llm or the list to [null]"
            )
        self.prompts: Dict[str, str] = {}
        if self.llm:
            self.recorder = self._init_llm()
        self.scheduler = AgentScheduler(
            sim.get("hourly_activity", {}), actions_likelihood, self.share_enabled
        )
        self.lifecycle = LifecycleManager(
            link, config, self.logger, owner=config.get("owner", "admin")
        )
        self.batch = BatchProcessor(link, client_id, self.logger)
        self.executor = RoundExecutor(
            link,
            self.scheduler,
            self.batch,
            self.reciprocal,
            max_length_thread_reading=int(agents_cfg.get("max_length_thread_reading", 10)),
            share_enabled=self.share_enabled,
            client_id=client_id,
            llm=self.llm,
            num_slots=self.num_slots,
        )
        if self.llm:
            self.lifecycle.agent_factory = self._make_llm_agent
        self.roster: List[ClientAgent] = []
        self.used_names: set = set()
        self.daily_active: Dict[str, None] = {}
        self._day_of_active: Optional[int] = None
        self._round_id = ""
        self._rng: random.Random = random.Random(0)
        population = config.get("population", {})
        self.agents_file = self.base_path / (
            population.get("agents_file") or f"agents_{self.client_name}.json"
        )

    # ---- the language model ---------------------------------------------------------------------------------------

    def _init_llm(self):
        """The model backend (OpenAI-compatible/Ollama or the deterministic stub) and the prompts of the agents.

        ``llm.backend`` is ``compat`` (the servers of the ``servers`` section) or ``stub`` (``llm.stub_replies``: a file of
        ``{"contains", "reply"}`` entries tried before the built-in answers). ``llm.prompts_file`` replaces the packaged
        ``prompts.json``; ``llm.language`` selects the prompt pack (``en`` by default). Returns the recorder of the calls.
        """
        import json as _json

        from YForum import prompt_store
        from YForum.YClient.llm import direct
        from YForum.YClient.llm.backends import CompatBackend
        from YForum.YClient.llm.stub import StubBackend

        section = self.config.get("llm", {}) or {}
        kind = section.get("backend", "compat")
        if kind == "stub":
            replies = section.get("stub_replies")
            backend = StubBackend(replies=(self.base_path / replies) if replies else None)
        elif kind == "compat":
            backend = CompatBackend()
        else:
            raise ValueError(f"llm.backend: {kind!r} is not one of compat, stub")
        self.backend = backend
        recorder = direct.Recorder() if section.get("record_calls", False) else None
        direct.set_backend(backend, recorder)
        prompt_store.set_language(section.get("language", "en"))
        file = section.get("prompts_file")
        path = (
            (Path(file) if Path(file).is_absolute() else self.base_path / file)
            if file
            else Path(__file__).parent / "data" / "prompts.json"
        )
        self.prompts = _json.loads(path.read_text(encoding="utf-8"))
        return recorder

    # ---- randomness ---------------------------------------------------------------------------------------------

    def rng_for(self, day: int, slot: int, stage: str = "slot") -> random.Random:
        return random.Random(f"{self.seed}|{self.client_name}|{day}|{slot}|{stage}")

    # ---- set-up -------------------------------------------------------------------------------------------------

    def current_round_id(self) -> str:
        return self.link.call("get_current_round_id") or ""

    def setup(self, resume: Optional[bool] = None) -> None:
        """Register the topics and build the population: from the roster file when resuming, else from the config."""
        round_id = self.current_round_id()
        self.setup_content()
        topics = self.config.get("agents", {}).get("interests") or []
        if topics:
            self.link.call("set_interests", list(topics))
        resume = self.agents_file.exists() if resume is None else resume
        if resume and self.agents_file.exists():
            self.roster = self.lifecycle.load_existing_agents(self.agents_file, round_id)
            self.logger.info(
                f"[{self.client_id}] resumed {len(self.roster)} agents from {self.agents_file.name}"
            )
            # a restart: the accounts the server created for the federation are not in the file
            self.used_names = {a.name for a in self.roster}
            federation.adopt_provisioned(self, include_adopted=True)
        else:
            self.roster = self._initial_population(round_id)
            self.logger.info(f"[{self.client_id}] registered {len(self.roster)} agents")
        self.used_names = {a.name for a in self.roster}

    def adopt_federated_account(self, account: Dict[str, Any]) -> Optional[ClientAgent]:
        """Give an agent to an account the server created for the federation (INV-19).

        The account is read from the server by its name (the email the server gave it), so nothing is registered twice
        and its interests, stored by the server, stay as they are. ``None`` when it cannot be built: the account stays
        unadopted and is offered again at the next slot.
        """
        user_id = str(account["user_id"])
        for agent in self.roster:
            if agent.user_id == user_id:
                return agent
        username = str(account["username"])
        email = f"{username}@federation.local"
        try:
            stored = self.link.call("get_user", {"username": username, "email": email})
            known = {
                k: stored[k]
                for k in (
                    "leaning",
                    "age",
                    "language",
                    "gender",
                    "nationality",
                    "toxicity",
                    "profession",
                    "education_level",
                    "oe",
                    "co",
                    "ex",
                    "ag",
                    "ne",
                )
                if k in stored
            }
            profile = AgentProfile(
                name=username,
                email=email,
                user_type=stored.get("user_type", ""),
                owner=stored.get("owner", "federation"),
                round_actions=int(stored.get("round_actions") or 3),
                interests=list(account.get("interests") or []),
                **known,
            )
            agents, refused = self.lifecycle.register(
                [profile], self._round_id or self.current_round_id()
            )
        except Exception as exc:  # noqa: BLE001 - the account stays unadopted
            self.logger.warning(f"federation: could not adopt {username}: {exc}")
            return None
        if refused or not agents:
            return None
        agent = agents[0]
        agent.simulation_client = self
        self.roster.append(agent)
        self.used_names.add(agent.name)
        return agent

    def _make_llm_agent(self, profile, recsys):
        """A news page for an account with ``is_page`` (when the experiment runs pages), else a regular agent."""
        if getattr(profile, "is_page", 0):
            from YForum.YClient.llm_agent.page_agent import PageClientAgent

            return PageClientAgent(profile, recsys, self.config, self.prompts)
        return LLMClientAgent(profile, recsys, self.config, self.prompts)

    def setup_content(self) -> bool:
        """The content store and its feeds (F10), when the action mix has news or images."""
        from YForum.YClient.news_feeds.feed_service import setup_content

        return setup_content(self.config, self.base_path, self.logger)

    def _initial_population(self, round_id: str) -> List[ClientAgent]:
        population = self.config.get("population", {})
        rng = self.rng_for(0, 0, "population")
        owner = self.config.get("owner", "admin")
        used: set = set()
        profiles = []
        extra: Dict[str, List[str]] = {}
        file = population.get("file")
        if file:
            path = Path(file) if Path(file).is_absolute() else self.base_path / file
            profiles, generation = load_population(
                path,
                population.get("format", "auto"),
                owner,
                include_pages=bool((self.config.get("news", {}) or {}).get("pages", False)),
            )
            used = {p.name for p in profiles}
            profiles += generate_from_config(generation, self.config, rng, used, owner)
            assign_models(profiles, self.config)
        else:
            count = int(self.config.get("simulation", {}).get("starting_agents", 0))
            profiles = [generate_profile(self.config, rng, owner, used) for _ in range(count)]
            extra = {p.name: sample_extra_interests(self.config, rng) for p in profiles}
        roster: List[ClientAgent] = []
        refused: list = []
        for start in range(0, len(profiles), 500):
            self.heartbeat()
            agents, bad = self.lifecycle.register(profiles[start : start + 500], round_id, extra)
            roster += agents
            refused += bad
        if refused and not file:
            # a name another client already holds: new agents take their place
            roster += self.lifecycle.add_agents(
                len(refused), round_id, rng, used | {a.name for a in roster}
            )
        elif refused:
            self.logger.warning(
                f"{len(refused)} agents of the population file were refused by the server"
            )
        network = population.get("network_file")
        if network:
            path = Path(network) if Path(network).is_absolute() else self.base_path / network
            self._load_network(path, roster, round_id)
        return roster

    def _load_network(self, path: Path, roster: List[ClientAgent], round_id: str) -> int:
        by_name = {a.name: a for a in roster}
        edges = load_network(path, by_name)
        items = [
            {
                "user_id": by_name[a].user_id,
                "target": by_name[b].user_id,
                "action": "follow",
                "tid": round_id,
            }
            for a, b in edges
        ]
        done = 0
        for start in range(0, len(items), 5000):
            self.heartbeat()
            done += int(self.link.call("add_follows", items[start : start + 5000]))
        self.logger.info(f"[{self.client_id}] network: {done} of {len(edges)} edges applied")
        return done

    # ---- follow back --------------------------------------------------------------------------------------------

    def reciprocal(self, actor: ClientAgent, target_id: str, action: str) -> List[Dict[str, Any]]:
        """The answer of the followed agent (when it is one of ours), as ``process_reciprocal_follow_event``."""
        for candidate in self.roster:
            if candidate.user_id == target_id:
                return candidate.handle_reciprocal_follow_event(
                    actor, action, self._round_id, self.link, self._rng
                )
        return []

    # ---- the slot -----------------------------------------------------------------------------------------------

    def run_slot(self, day: int, slot: int) -> Dict[str, int]:
        """Everything the client does in one slot; the last call closes the slot for the barrier."""
        if self._day_of_active != day:
            self.daily_active = {}
            self._day_of_active = day
        self._round_id = self.current_round_id()
        self._rng = self.rng_for(day, slot)
        hour = slot - 1
        ctx = self.executor.context(self._rng, self._round_id, day, slot)
        federation.adopt_provisioned(
            self
        )  # agents for the accounts the federation created here (INV-19)
        pool = federation.filter_pool(
            self.roster
        )  # the same list unless the federation hides accounts
        active = self.scheduler.sample_active(pool, hour, self._rng)
        # liveness for the host: a slot with a real model takes minutes, and the progress record comes only at its end
        self.logger.info(
            f"[{self.client_id}] day {day} slot {slot}: {len(active)} active agents",
            extra={
                "extra_data": {
                    "summary_type": "slot_start",
                    "day": day,
                    "slot": slot,
                    "active": len(active),
                }
            },
        )
        for done, agent in enumerate(active, start=1):
            if agent.left_on is not None:
                continue
            self.heartbeat()
            self.daily_active[agent.name] = None
            started = time.monotonic()
            self.executor.agent_turn(agent, ctx, self.heartbeat)
            elapsed = time.monotonic() - started
            if elapsed >= SLOW_TURN_SECONDS:
                self.logger.info(
                    f"[{self.client_id}] day {day} slot {slot}: agent {done}/{len(active)} took {elapsed:.0f} s",
                    extra={
                        "extra_data": {
                            "summary_type": "slow_turn",
                            "day": day,
                            "slot": slot,
                            "seconds": round(elapsed, 1),
                        }
                    },
                )
        # agents that left on their own (stress/reward churn) are out of the roster
        self.roster = [a for a in self.roster if a.left_on is None]
        if slot == self.num_slots:
            self.end_of_day(day, slot)
        self.batch.finish_slot()
        return {"active": len(active), "agents": len(self.roster)}

    def end_of_day(self, day: int, slot: int) -> None:
        """Daily follow round, churn, new agents and the roster file (after the last slot of the day)."""
        rng = self.rng_for(day, slot, "end_of_day")
        self._rng = rng
        ctx = self.executor.context(rng, self._round_id, day, slot)
        p = self.probability_of_daily_follow
        selected = [a for a in self.roster if a.name in self.daily_active and rng.random() < p]
        for agent in selected:
            self.heartbeat()
            if self.executor.affect_gate(agent, ctx, daily=True) <= 0.0:
                continue
            self.executor.step(agent, ["FOLLOW", "NONE"], ctx)
        self.roster = [a for a in self.roster if a.left_on is None]
        self.roster = self.lifecycle.churn(self.roster, self._round_id)
        pct = self.lifecycle.percentage_new
        if pct > 0:
            count = max(1, int(len(self.daily_active) * pct))
            added = self.lifecycle.add_agents(count, self._round_id, rng, self.used_names)
            self.roster += added
            self.used_names.update(a.name for a in added)
        self.lifecycle.save_agents(self.agents_file, self.roster)
        self.logger.info(
            f"[{self.client_id}] day {day} done: {len(self.daily_active)} active, {len(self.roster)} agents at the end"
        )
