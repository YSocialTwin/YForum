"""A stand-in for the server link of the client tests: canned answers by route, every call recorded."""

import random
from typing import Any, Callable, Dict, List

from YForum.YClient.agent import ClientAgent
from YForum.YClient.classes.ray_models import AgentProfile
from YForum.YClient.generators import ActionContext
from YForum.YClient.recsys import AgentRecsys
from YForum.YClient.recsys.content import ReverseChrono
from YForum.YClient.recsys.follow import FollowRecSys


class StubLink:
    """``call(method, *args)`` answers from ``answers[method]`` (a value or a function of the arguments)."""

    def __init__(self, **answers: Any):
        self.answers: Dict[str, Any] = answers
        self.calls: List[tuple] = []
        self.server = None
        self.local = True

    def call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        self.calls.append((method, args))
        answer = self.answers.get(method)
        return answer(*args, **kwargs) if callable(answer) else answer

    def methods(self) -> List[str]:
        return [m for m, _ in self.calls]


def make_agent(user_id: str = "u1", name: str = "agent_one", **profile: Any) -> ClientAgent:
    data = dict(
        name=name, email=f"{name}@x.org", user_id=user_id, interests=["a", "b"], round_actions=2
    )
    data.update(profile)
    agent = ClientAgent(AgentProfile(**data), AgentRecsys(user_id, ReverseChrono(), FollowRecSys()))
    return agent


def make_context(link: Any, seed: int = 1, round_id: str = "r1", **extra: Any) -> ActionContext:
    return ActionContext(link=link, rng=random.Random(seed), round_id=round_id, **extra)


def fixed_choice(*values: Any) -> Callable:
    """A ``choice`` that returns the given values in order (then the first element)."""
    pending = list(values)

    def choice(seq):
        return pending.pop(0) if pending else seq[0]

    return choice


# ---- a whole client against an in-process server (no Ray) -----------------------------------------------------------

import logging  # noqa: E402
import sqlite3  # noqa: E402
from pathlib import Path  # noqa: E402

from YForum.config_validation import validate  # noqa: E402
from YForum.YClient.link import ServerLink  # noqa: E402
from YForum.YClient.simulator import Simulator  # noqa: E402
from YForum.YServer.server import ForumServerCore  # noqa: E402

DB = {"type": "sqlite", "sqlite": {"filename": "server.db"}}


# the experiment's topics (YSocial writes them into the configuration; the client has no built-in list)
TOPICS = (
    "improbable sports",
    "bad tv shows",
    "niche music",
    "surreal science fiction",
    "smurfs habits",
    "books without readers",
    "silly political facts",
    "extreme gardening",
    "travel nightmares",
    "eccentric hobbies",
)


def client_config(**overrides: Any) -> Dict[str, Any]:
    """A validated rule-based client configuration; ``overrides`` are merged one level deep."""
    raw: Dict[str, Any] = {
        "client_name": "c1",
        "mode": "rule_based",
        "seed": 1,
        "agents": {"llm_agents": [None], "interests": list(TOPICS)},
        "simulation": {"starting_agents": 40},
    }
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(raw.get(key), dict):
            raw[key] = {**raw[key], **value}
        else:
            raw[key] = value
    return validate(raw, "config/client_config")


class LocalRun:
    """One client and one server in this process: ``days`` runs whole days, slot by slot, as the Ray loop would."""

    def __init__(
        self, folder: Path, config: Dict[str, Any], server_seed: int = 5, client_id: str = "c1"
    ):
        self.folder = Path(folder)
        self.config = config
        self.client_id = client_id
        self.server_seed = server_seed
        self.server = ForumServerCore(
            DB,
            str(self.folder),
            1,
            "srv",
            600,
            {"seed": server_seed, "simulation": {"num_slots_per_day": config["num_slots_per_day"]}},
        )
        self.link = ServerLink(self.server, local=True)
        self.simulator = Simulator(
            config, self.link, client_id, logging.getLogger("test"), base_path=self.folder
        )
        self.slots_run = 0

    def start(self, days: int = 1) -> "LocalRun":
        self.server.register_client(self.client_id, days)
        self.simulator.setup()
        return self

    def run_days(self, days: int) -> "LocalRun":
        for _ in range(days * self.config["num_slots_per_day"]):
            instruction = self.server.get_instruction(self.client_id)
            assert instruction.status == "PROCEED", instruction
            self.simulator.run_slot(instruction.day, instruction.slot)
            self.slots_run += 1
        return self

    @property
    def db_path(self) -> Path:
        return self.folder / "server.db"

    def sql(self, query: str, *params: Any) -> list:
        with sqlite3.connect(self.db_path) as con:
            return con.execute(query, params).fetchall()
