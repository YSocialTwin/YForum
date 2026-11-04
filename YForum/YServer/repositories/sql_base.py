"""Shared plumbing of the SQL repositories: sessions on the engine of the experiment database."""

from contextlib import contextmanager
from typing import Callable, Iterator

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from YForum.YServer.repositories.base_repository import BaseRepository


class SQLRepository(BaseRepository):
    """Base of the SQL repositories.

    ``engine_provider`` is called for every operation, so a repository keeps working after the experiment database is
    changed (``DatabaseManager.change`` replaces the engine); a plain engine is accepted too.
    """

    def __init__(self, engine_provider):
        self._provider: Callable[[], Engine] = (
            engine_provider if callable(engine_provider) else (lambda: engine_provider)
        )

    @property
    def engine(self) -> Engine:
        return self._provider()

    @contextmanager
    def session(self) -> Iterator[Session]:
        """A session that commits when the block ends and rolls back on an error."""
        with Session(self.engine, expire_on_commit=False) as session:
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise

    def health_check(self) -> bool:
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False


def row_dict(obj) -> dict:
    """A mapped object as a plain dict of its columns."""
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns}
