"""SQLAlchemy models of the YForum database.

F1 only needs the clock. The full data model (the tables of YServerReddit, with UUID string ids per D-1) is
the work of F2 and is reviewed at gate G2; nothing here prejudges it except two points recorded in
``docs/decisions.md`` (Q-8): ``rounds.id`` is a string and ``(day, hour)`` is unique.
"""

from sqlalchemy import Column, Integer, String, UniqueConstraint
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Round(Base):
    """Simulation time tracking: day and hour (the slot of the day), as ``Rounds`` in YServerReddit."""

    __tablename__ = "rounds"

    id = Column(String(36), primary_key=True)
    day = Column(Integer, nullable=False)
    hour = Column(Integer, nullable=False)

    __table_args__ = (UniqueConstraint("day", "hour", name="uq_round_day_hour"),)
