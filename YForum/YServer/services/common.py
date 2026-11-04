"""Helpers shared by the services: identifier checks and round arithmetic (Q-20)."""

import uuid
from typing import Any, Optional

from sqlalchemy import select

from YForum.legacy_ids import decode_legacy_id
from YForum.YServer.classes.models import NO_VALUE, Round
from YForum.YServer.services.errors import InvalidRequest


def is_id(value: Any) -> bool:
    """True for a UUID string (the only form an identifier has inside YForum, D-1)."""
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


def require_id(value: Any, field: str, status: int = 500, allow_sentinel: bool = False) -> str:
    """``value`` as an identifier, or ``InvalidRequest`` (the reference raises when it cannot ``int()`` an id).

    ``allow_sentinel`` also accepts ``'-1'``, the "no value" marker of Q-15 (a user that joined before the first round).
    """
    if allow_sentinel and value == NO_VALUE:
        return value
    if value is None or not is_id(value):
        raise InvalidRequest(f"{field} must be an identifier", status)
    return value


def require_key(data: Any, key: str, status: int = 500) -> Any:
    """``data[key]``; a missing key (or a body that is not an object) is an invalid request, like the reference KeyError."""
    if not isinstance(data, dict) or key not in data:
        raise InvalidRequest(f"missing field {key}", status)
    return data[key]


def round_seq(session, round_id: Optional[str]) -> Optional[int]:
    """Number of a round for arithmetic: ``rounds.seq`` when the row exists, else the integer the id was built from.

    The second form serves ids made by ``legacy_ids`` (converted databases and the golden replay), where the round row
    may not exist. ``None`` when the round cannot be placed. Never derived from the UUID order (Q-20).
    """
    if round_id is None or round_id == NO_VALUE:
        return None
    row = session.scalar(select(Round.seq).where(Round.id == str(round_id)))
    if row is not None:
        return int(row)
    decoded = decode_legacy_id(str(round_id), ("rounds",))
    return decoded[1] if decoded else None
