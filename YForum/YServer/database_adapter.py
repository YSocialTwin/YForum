# Provenance: adapted from YDating YDating/YServer/database_adapter.py (commit 7279981).
# Changes: rounds are written 0-based (day 0, hour 0 first, like the reference) while the clock stays 1-based (Q-12 = B); imports YDating -> YForum; users hooks return nothing (the forum has no archetypes: the reference user table has no archetype column); optional Redis client and key helpers as in YSimulator (no write-behind: the data of the forum lives in SQL); rebind() for a database change; docstring
"""Database access used by the coordination layer (rounds).

The coordination classes copied from YSimulator talk to a small adapter; this one serves them from the YForum
database. A Redis client can be attached (``redis`` section of the server configuration, off by default, as in
YSimulator) but the forum keeps everything in SQL like the Flask reference, so it holds no data: the end-of-day
consolidation and cleanup calls of the original contract do nothing. The forum has no archetypes (the reference user
table has no such column), so the archetype hooks have no agents to read or update.

Time origin (Q-12 = B): the clock of the coordination layer counts days and slots from 1, the ``rounds`` table is
written from 0 like the reference (the first round is day 0, hour 0), so YWeb and the analyses read the same rows. The
methods of this adapter take and return the clock's numbers; ``DAY_ORIGIN_OFFSET`` is the only place that converts.
``rounds.seq`` is not affected: it is the round number counted from 1.

``rebind`` points the adapter at another engine (database change, ``database_service``): the objects that hold the
adapter keep working.
"""

import logging
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from YForum.ids import new_id
from YForum.YServer.classes.models import Round

# The clock counts from 1, the stored rounds from 0 (Q-12 = B).
DAY_ORIGIN_OFFSET = 1


class DatabaseAdapter:
    """Rounds and the no-op hooks that RoundManager and ArchetypeManager expect."""

    def __init__(self, engine, logger: Optional[logging.Logger] = None, redis_client=None):
        self.engine = engine
        self.logger = logger or logging.getLogger(__name__)
        self.redis_client = redis_client
        self.use_redis = redis_client is not None

    def rebind(self, engine) -> None:
        """Serve from another database (the caller disposes of the old engine)."""
        self.engine = engine

    def get_redis_key_pattern(self, table: str, pattern: str = "*") -> str:
        """Redis key pattern for scanning a table (``yforum:<table>:<pattern>``)."""
        return f"yforum:{table}:{pattern}"

    def _redis_key(self, table: str, id: Any = None) -> str:
        """Redis key of a table, or of one row of it."""
        return f"yforum:{table}" if id is None else f"yforum:{table}:{id}"

    def get_or_create_round(self, day: int, hour: int) -> str:
        """Return the id of round (day, hour), creating it when it does not exist."""
        with Session(self.engine) as session:
            day, hour = day - DAY_ORIGIN_OFFSET, hour - DAY_ORIGIN_OFFSET  # clock -> stored
            existing = session.scalar(select(Round).filter_by(day=day, hour=hour))
            if existing is not None:
                return existing.id
            round_id = new_id()
            session.add(Round(id=round_id, day=day, hour=hour))
            try:
                session.commit()
                return round_id
            except IntegrityError:
                session.rollback()
                existing = session.scalar(select(Round).filter_by(day=day, hour=hour))
                if existing is None:
                    raise
                return existing.id

    def get_latest_round(self) -> Optional[Dict[str, Any]]:
        """The most advanced persisted round, or None for a new database."""
        with Session(self.engine) as session:
            latest = session.scalar(select(Round).order_by(Round.day.desc(), Round.hour.desc()))
            if latest is None:
                return None
            return {
                "id": latest.id,
                "day": latest.day + DAY_ORIGIN_OFFSET,
                "hour": latest.hour + DAY_ORIGIN_OFFSET,
            }

    def get_round_info(self, round_id: str) -> Optional[Dict[str, int]]:
        with Session(self.engine) as session:
            found = session.get(Round, str(round_id))
            if found is None:
                return None
            return {"day": found.day + DAY_ORIGIN_OFFSET, "hour": found.hour + DAY_ORIGIN_OFFSET}

    def get_all_users(self) -> List[Dict[str, Any]]:
        """Id and archetype of every agent (contract of the archetype manager); none before F2."""
        return []

    def update_user_archetype(self, user_id: str, archetype: str) -> bool:
        return False

    def consolidate_redis_to_sqlite(self, day: int) -> Dict[str, int]:
        return {}

    def cleanup_old_posts_from_redis(self, day: int, slot: int) -> Dict[str, int]:
        return {}
