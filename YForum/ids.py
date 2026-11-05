# Provenance: adapted from YDating YDating/ids.py (commit 7279981).
# Changes: namespace string yforum; agent_id_for removed (arrives with the population, F5); F3: table-aware factory hook (set_table_factory, new_id_for) for the golden replay; docstring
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


_table_factory = None


def set_table_factory(factory) -> None:
    """Replace the identifier of the rows that services create (tests only; ``None`` restores ``new_id``).

    ``factory(table)`` returns the id of the next row of ``table``. The golden replay uses it to give the n-th row of a
    table the UUID that ``legacy_ids`` assigns to integer n, so that traces recorded with integer ids compare exactly.
    """
    global _table_factory
    _table_factory = factory


def new_id_for(table: str) -> str:
    """Identifier of a new row of ``table``: ``new_id()`` unless a table factory is installed."""
    factory = _table_factory
    return factory(table) if factory is not None else new_id()


def new_ids_for(table: str, count: int) -> list:
    """Identifiers of ``count`` rows of ``table`` that are written together (before the first one is committed).

    The same as ``count`` calls of ``new_id_for``, except that a table factory that has a ``many(table, count)`` method
    is asked once: ids it derives from the stored rows would otherwise be the same for every row of the batch.
    """
    factory = _table_factory
    if factory is not None and hasattr(factory, "many"):
        return list(factory.many(table, count))
    return [new_id_for(table) for _ in range(count)]
