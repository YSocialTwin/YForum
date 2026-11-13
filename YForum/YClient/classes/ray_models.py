# Provenance: adapted from YDating YDating/YClient/classes/ray_models.py (commit 7279981).
# Changes: F5: AgentProfile (the fields of a user of the reference client); only the clock instruction and the generic action are kept; ids are strings (D-1); typed forum actions arrive with F3; docstring
"""Data transfer objects exchanged between the YForum clients and the server through Ray.

The server and the clients share only these plain dataclasses. F1 defines the clock instruction and a generic
action; the typed actions of the forum (posts, comments, votes, ...) arrive with F3. Every identifier is a
string (D-1).
"""

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Literal, Optional


@dataclass
class SimulationInstruction:
    """Instruction from the server to a client: wait, or proceed with the given day and slot."""

    status: Literal["WAIT", "PROCEED"]
    day: int = 0
    slot: int = 0


@dataclass
class ActionDTO:
    """One action of one agent in the current slot.

    ``action_type`` is a protocol token (see ``protocol_tokens.py``); ``payload`` carries the fields of that
    action. Annotations are computed by the server, never by the client.
    """

    agent_id: str
    action_type: str
    payload: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentProfile:
    """What the server stores about a user and the client needs to run it (the ``/register`` fields of the reference).

    ``interests`` is the list of topic names the user starts with; ``rec_sys`` and ``frec_sys`` name its content and
    follow recommenders; ``user_id`` is the UUID the server gave (empty until the agent is registered).
    """

    name: str
    email: str
    password: str = ""
    user_type: str = ""
    leaning: str = ""
    age: int = 0
    oe: str = ""
    co: str = ""
    ex: str = ""
    ag: str = ""
    ne: str = ""
    language: str = "en"
    owner: str = "admin"
    education_level: str = ""
    round_actions: int = 3
    gender: str = ""
    nationality: str = ""
    toxicity: str = "no"
    joined_on: str = "-1"
    is_page: int = 0
    daily_activity_level: int = 1
    profession: str = ""
    activity_profile: str = "Always On"
    interests: List[str] = field(default_factory=list)
    opinions: Optional[Dict[str, float]] = (
        None  # initial opinion per topic name (opinion dynamics, F8)
    )
    stubborn_topics: List[str] = field(
        default_factory=list
    )  # topics whose opinion never changes (F8)
    rec_sys: Optional[str] = None
    frec_sys: Optional[str] = None
    user_id: str = ""

    def register_payload(self) -> Dict[str, Any]:
        """Body of ``/register`` (the keys the reference agent sends)."""
        return {
            "name": self.name,
            "email": self.email,
            "password": self.password,
            "leaning": self.leaning,
            "age": self.age,
            "user_type": self.user_type,
            "oe": self.oe,
            "co": self.co,
            "ex": self.ex,
            "ag": self.ag,
            "ne": self.ne,
            "language": self.language,
            "owner": self.owner,
            "education_level": self.education_level,
            "round_actions": self.round_actions,
            "gender": self.gender,
            "nationality": self.nationality,
            "toxicity": self.toxicity,
            "joined_on": self.joined_on,
            "is_page": self.is_page,
            "daily_activity_level": self.daily_activity_level,
            "profession": self.profession,
        }

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)
