# Provenance: adapted from YDating YDating/YGateway/__init__.py (commit 7279981).
# Changes: names of the forum gateway; the transport and the logic come from the F11 files of this package
"""Gateway between the web front end and the server for the people who play (F11)."""

from .core import ForumHumanGateway, RateLimiter
from .http import TOKEN_HEADER, serve
from .offline import core_call, handle_offline

__all__ = [
    "ForumHumanGateway",
    "RateLimiter",
    "TOKEN_HEADER",
    "serve",
    "handle_offline",
    "core_call",
]
