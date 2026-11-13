"""Server-assigned insertion order (``seq``) for the tables where order matters (Q-2).

The reference orders by the autoincrement integer id (newest post first, latest round, the last opinion of an
agent, ...). With UUID ids (D-1) that order is gone, so the tables listed in ``models.SEQ_TABLES`` carry ``seq``: a
unique, monotonic integer that the *server* assigns, never the client and never the UUID.

``SequenceAllocator`` keeps one counter per table, never below ``MAX(seq)`` of the database (read at every allocation,
because a front end may write the same file), and is shared by every engine that points at the same database URL (the server and its tests may
open the file twice). Assignment is thread safe. A rolled back insert leaves a gap: ``seq`` is monotonic, not
dense, and it is never reused.

Every ORM insert of a model with ``seq`` gets one through the ``before_insert`` listener below; code that inserts
with Core (``insert()``) takes numbers from ``allocator_for(engine).next_block(table, n)``.
"""

import threading
from typing import Dict, List

from sqlalchemy import event, inspect, text

from YForum.YServer.classes.models import SEQ_TABLES, Base

_registry_lock = threading.Lock()
_allocators: Dict[str, "SequenceAllocator"] = {}


class SequenceAllocator:
    """Monotonic integers per table for one database."""

    def __init__(self, engine):
        self._engine = engine
        self._lock = threading.Lock()
        self._last: Dict[str, int] = {}

    def _load(self, table: str, connection=None) -> int:
        # called with the lock held; a table that does not exist yet starts at 0
        if connection is not None:
            if not inspect(connection).has_table(table):
                return 0
            return int(connection.execute(text(f'SELECT MAX(seq) FROM "{table}"')).scalar() or 0)
        with self._engine.connect() as conn:
            return self._load(table, conn)

    def next(self, table: str, connection=None) -> int:
        """The next number of ``table``."""
        return self.next_block(table, 1, connection)[0]

    def next_block(self, table: str, count: int, connection=None) -> List[int]:
        """``count`` consecutive numbers of ``table`` (for a batch insert).

        ``connection`` is the connection of the transaction that is inserting, used to read ``MAX(seq)`` the first time.
        """
        if table not in SEQ_TABLES:
            raise KeyError(f"table {table!r} has no seq column")
        if count < 1:
            return []
        with self._lock:
            # the counter never goes below what the database holds: a front end that writes the same file (the human
            # participants of YWeb) takes numbers of its own, and the next number of the server must follow them
            stored = self._load(table, connection)
            self._last[table] = max(self._last.get(table, 0), stored)
            first = self._last[table] + 1
            self._last[table] += count
        return list(range(first, first + count))

    def current(self, table: str) -> int:
        """Last number handed out for ``table`` (0 when none)."""
        with self._lock:
            if table not in self._last:
                self._last[table] = self._load(table)
            return self._last[table]

    def reset(self, table: str = None) -> None:
        """Forget the counters (after the tables were emptied, or the file was replaced): they restart from the data."""
        with self._lock:
            if table is None:
                self._last.clear()
            else:
                self._last.pop(table, None)


def _key(engine) -> str:
    return engine.url.render_as_string(hide_password=True)


def allocator_for(engine) -> SequenceAllocator:
    """The allocator of the database behind ``engine`` (shared by every engine with the same URL)."""
    key = _key(engine)
    with _registry_lock:
        if key not in _allocators:
            _allocators[key] = SequenceAllocator(engine)
        return _allocators[key]


def forget(engine) -> None:
    """Drop the allocator of this database (the next insert re-reads MAX(seq))."""
    with _registry_lock:
        _allocators.pop(_key(engine), None)


@event.listens_for(Base, "before_insert", propagate=True)
def _assign_seq(mapper, connection, target) -> None:
    table = mapper.local_table.name
    if table in SEQ_TABLES and getattr(target, "seq", None) is None:
        target.seq = allocator_for(connection.engine).next(table, connection)
