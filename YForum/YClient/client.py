# Provenance: adapted from YDating YDating/YClient/client.py (commit 7279981).
# Changes: F5: with mode rule_based the slot is run by the Simulator (population, scheduler, generators, daily tasks); otherwise only the empty cycle is kept (registration, slot loop with no actions, heartbeats, progress records, completion); no agents, policies, LLM, annotations, memory or federation; names YDating -> YForum
"""Simulation client of YForum: runs the agents of one process against the orchestrator.

The client registers with the server, then loops over slots: it asks for an instruction, waits when told to,
otherwise decides the actions of its agents for the slot and submits them. It tracks its own progress and stops
after ``num_days`` simulated days from the day it joined (0 means until stopped).

In mode ``empty`` (F1) the client has no agents and submits an empty list of actions every slot. In mode
``rule_based`` (F5) a ``Simulator`` builds the population and runs the agents of the slot.
"""

import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import ray  # noqa: F401  (the tests patch ray.get, which the link calls)

from YForum.YClient.link import ServerLink
from YForum.YClient.simulator import Simulator


class SimulationClient:
    """One client process: registration, slot loop, heartbeats and completion."""

    def __init__(
        self,
        config: Dict[str, Any],
        server,
        client_id: str,
        logger: logging.Logger,
        base_path: Path = Path("."),
        local: bool = False,
    ):
        self.config = config
        self.link = ServerLink(server, local=local)
        self.base_path = Path(base_path)
        self.mode = str(config.get("mode", "empty"))
        self.simulator: Optional[Simulator] = None
        self.server = server
        self.client_id = client_id
        self.logger = logger
        self.num_days = int(config.get("num_days", 1))
        self.num_slots_per_day = int(config.get("num_slots_per_day", 24))
        self.heartbeat_interval = float(config.get("heartbeat_interval", 5))
        self.poll_interval = float(config.get("poll_interval", 0.05))
        self.seed = int(config.get("seed", 0))
        self._last_heartbeat = 0.0

    # ------------------------------------------------------------ main loop

    def run(self) -> Dict[str, Any]:
        """Run until the planned days are done; returns a small summary."""
        registration = self.link.call("register_client", self.client_id, self.num_days)
        for key in ("registered", "start_day", "start_slot"):
            if not isinstance(registration, dict) or key not in registration:
                raise RuntimeError(f"Client registration failed: {registration!r}")
        if not registration["registered"]:
            raise RuntimeError(f"Client registration refused: {registration!r}")
        self._heartbeat(force=True)
        if self.mode in ("rule_based", "llm"):
            self.simulator = Simulator(
                self.config,
                self.link,
                self.client_id,
                self.logger,
                base_path=self.base_path,
                heartbeat=self._heartbeat,
            )
            self.simulator.setup()
            self._heartbeat(force=True)

        start_day = int(registration["start_day"])
        max_day = start_day + self.num_days if self.num_days > 0 else float("inf")
        self.logger.info(
            f"[{self.client_id}] registered at day {start_day}, slot {registration['start_slot']}; "
            f"runs {self.num_days if self.num_days > 0 else 'unlimited'} days"
        )

        slots_run = 0
        completed = False
        last_day, last_slot = None, None
        try:
            while True:
                self._heartbeat()
                instruction = self.link.call("get_instruction", self.client_id)
                if instruction.status == "WAIT":
                    time.sleep(self.poll_interval)
                    continue
                if instruction.day >= max_day:
                    break
                if self.simulator is not None:
                    self.simulator.run_slot(instruction.day, instruction.slot)
                else:
                    actions = self._decide_actions(instruction.day, instruction.slot)
                    self.link.call("submit_actions", self.client_id, actions)
                slots_run += 1
                last_day, last_slot = instruction.day, instruction.slot
                # progress record read by the host monitor (same keys as the other platforms)
                self.logger.info(
                    f"[{self.client_id}] hourly summary",
                    extra={
                        "extra_data": {
                            "summary_type": "hourly",
                            "day": instruction.day,
                            "slot": instruction.slot,
                            "slots_per_day": self.num_slots_per_day,
                        }
                    },
                )
                if instruction.slot == self.num_slots_per_day:
                    self.logger.info(f"[{self.client_id}] day {instruction.day} complete")
            completed = True
        finally:
            if completed:
                self.link.call("complete_client", self.client_id)
                self.logger.info(f"[{self.client_id}] completed after {slots_run} slots")
                self.logger.info("Client natural completion reached")
        stats = {}
        if self.simulator is not None:
            stats = {
                "agents": len(self.simulator.roster),
                "actions_sent": self.simulator.batch.sent,
                "actions_rejected": self.simulator.batch.rejected,
                "actions_by_type": self.simulator.batch.by_type,
                "generators_skipped": self.simulator.executor.skipped,
            }
            calls = getattr(getattr(self.simulator, "backend", None), "calls", None)
            if calls is not None:
                # the deterministic stub keeps its calls: how many of each kind (as the reference's baseline counts them)
                by_kind = {}
                for call in calls:
                    by_kind[call["kind"]] = by_kind.get(call["kind"], 0) + 1
                stats["llm_calls"] = len(calls)
                stats["llm_calls_by_kind"] = dict(sorted(by_kind.items()))
        return {
            **stats,
            "client_id": self.client_id,
            "slots_run": slots_run,
            "start_day": start_day,
            "last_day": last_day,
            "last_slot": last_slot,
        }

    # -------------------------------------------------------------- helpers

    def _decide_actions(self, day: int, slot: int) -> List[Any]:
        """The actions of the agents for this slot: none in the empty cycle."""
        return []

    def _heartbeat(self, force: bool = False) -> None:
        now = time.time()
        if force or now - self._last_heartbeat >= self.heartbeat_interval:
            self.link.call("heartbeat", self.client_id)
            self._last_heartbeat = now
