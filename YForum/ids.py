# Provenance: adapted from YDating YDating/ids.py (commit 7279981).
# Changes: namespace string yforum; agent_id_for removed (arrives with the population, F5); docstring
"""Identifiers that are the same in two runs with the same seed (D-1: UUID strings).

Random ``uuid4`` identifiers make two runs of the same experiment differ. ``new_id`` returns a UUID derived
from the experiment seed, an epoch and a counter, so a run replays identically while the ids stay unique. The
epoch is the number of rounds already in the database when the server starts: a resumed run uses another
epoch than the part before it, so its ids cannot collide with the ones already stored.

Ids are always strings, wherever they cross a boundary (database, Ray messages, JSON).
"""

import threading
import uuid

_lock = threading.Lock()
_state = {"seed": 0, "epoch": 0, "counter": 0}


def configure(seed: int = 0, epoch: int = 0) -> None:
    """Restart the identifier stream (called once by the server at start-up)."""
    with _lock:
        _state.update(seed=int(seed), epoch=int(epoch), counter=0)


def new_id() -> str:
    with _lock:
        _state["counter"] += 1
        name = f"yforum|{_state['seed']}|{_state['epoch']}|{_state['counter']}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, name))
