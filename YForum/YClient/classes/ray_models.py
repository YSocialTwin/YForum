# Provenance: adapted from YDating YDating/YClient/classes/ray_models.py (commit 7279981).
# Changes: only the clock instruction and the generic action are kept; ids are strings (D-1); typed forum actions arrive with F3; docstring
"""Data transfer objects exchanged between the YForum clients and the server through Ray.

The server and the clients share only these plain dataclasses. F1 defines the clock instruction and a generic
action; the typed actions of the forum (posts, comments, votes, ...) arrive with F3. Every identifier is a
string (D-1).
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Literal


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
