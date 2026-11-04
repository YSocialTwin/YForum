# Provenance: adapted from YDating YDating/YServer/database_adapter.py (commit 7279981).
# Changes: imports YDating -> YForum; users hooks return nothing until F2 (no users table); docstring
"""Database access used by the coordination layer (rounds).

The coordination classes copied from YSimulator talk to a small adapter; this one serves them from the YForum
database. Redis is not used (the Flask reference keeps everything in SQL), so the end-of-day consolidation and
cleanup calls of the original contract do nothing. The users table arrives with the data model (F2): until
then the archetype hooks have no agents to read or update.
"""

import logging
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from YForum.ids import new_id
from YForum.YServer.classes.models import Round


class DatabaseAdapter:
    """Rounds and the no-op hooks that RoundManager and ArchetypeManager expect."""

    def __init__(self, engine, logger: Optional[logging.Logger] = None):
        self.engine = engine
        self.logger = logger or logging.getLogger(__name__)

    def get_or_create_round(self, day: int, hour: int) -> str:
        """Return the id of round (day, hour), creating it when it does not exist."""
        with Session(self.engine) as session:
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
            return {"id": latest.id, "day": latest.day, "hour": latest.hour}

    def get_round_info(self, round_id: str) -> Optional[Dict[str, int]]:
        with Session(self.engine) as session:
            found = session.get(Round, str(round_id))
            if found is None:
                return None
            return {"day": found.day, "hour": found.hour}

    def get_all_users(self) -> List[Dict[str, Any]]:
        """Id and archetype of every agent (contract of the archetype manager); none before F2."""
        return []

    def update_user_archetype(self, user_id: str, archetype: str) -> bool:
        return False

    def consolidate_redis_to_sqlite(self, day: int) -> Dict[str, int]:
        return {}

    def cleanup_old_posts_from_redis(self, day: int, slot: int) -> Dict[str, int]:
        return {}
