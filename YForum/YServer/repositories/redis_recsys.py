"""Optional Redis variant of the recommender queries (off by default).

YSimulator keeps a Redis copy of its recent posts and answers its recommenders from it. YForum keeps one database as the
source of truth, so the Redis variant is a read-through cache around the SQL repository: the pure read queries of the
recommenders are stored in Redis under a key made of the query and a fingerprint of the tables they read (largest ``seq``
of the append-only tables, row counts of the others). Any write that changes what a query reads changes the fingerprint,
so a cached answer is never served for different data and the variant gives the same lists as the SQL one (the differential
tests run both). Queries that draw at random, and every write, always go to SQL.

Switch it on with ``ServiceConfig(extra={"recsys_cache": client})`` where ``client`` offers ``get(key)`` and
``set(key, value, ex=seconds)`` (a ``redis.Redis``; ``make_redis_client`` builds one from a URL), or with a Redis URL under
``extra["recsys_redis_url"]``.
"""

import hashlib
import json
from typing import Any, Optional

CACHED = frozenset(
    {
        "get_user",
        "page_ids",
        "followed_ids",
        "posts_ordered",
        "vote_counts",
        "comment_counts",
        "common_interest_posts",
        "posts_by_reactions",
        "fallback_posts",
        "similar_user_ids",
        "posts_by_authors",
        "top_followed",
        "follow_edges",
        "follow_row_counts",
        "user_leanings",
        "recent_hashtag_ids",
        "hashtag_post_rows",
    }
)
DEFAULT_TTL = 3600
PREFIX = "yforum:recsys:"


def make_redis_client(url: str):
    """A ``redis.Redis`` for ``url``, or ``None`` when the package is missing or the server does not answer."""
    try:
        import redis

        client = redis.Redis.from_url(url)
        client.ping()
        return client
    except Exception:
        return None


class CachedRecsysRepository:
    """Wraps a ``RecsysRepository``; the queries of ``CACHED`` are served from Redis when the data is unchanged."""

    def __init__(self, inner, client, ttl: int = DEFAULT_TTL):
        object.__setattr__(self, "_inner", inner)
        object.__setattr__(self, "_client", client)
        object.__setattr__(self, "_ttl", ttl)
        object.__setattr__(self, "hits", 0)
        object.__setattr__(self, "misses", 0)

    def __getattr__(self, name: str):
        attribute = getattr(self._inner, name)
        if name not in CACHED or not callable(attribute):
            return attribute

        def cached(*args, **kwargs):
            key = self._key(name, args, kwargs)
            found = self._read(key)
            if found is not None:
                object.__setattr__(self, "hits", self.hits + 1)
                return found["value"]
            value = attribute(*args, **kwargs)
            object.__setattr__(self, "misses", self.misses + 1)
            self._write(key, value)
            return value

        return cached

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(
            self._inner, name, value
        )  # switches such as ``legacy_round_ids`` belong to the SQL repository

    def _key(self, name: str, args, kwargs) -> str:
        query = repr((name, args, sorted(kwargs.items())))
        digest = hashlib.sha256(query.encode("utf-8")).hexdigest()
        return f"{PREFIX}{self._inner.fingerprint()}:{digest}"

    def _read(self, key: str) -> Optional[dict]:
        try:
            raw = self._client.get(key)
            if raw is None:
                return None
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8")
            return json.loads(raw)
        except Exception:  # a cache that fails is a cache that misses
            return None

    def _write(self, key: str, value: Any) -> None:
        try:
            self._client.set(key, json.dumps({"value": value}), ex=self._ttl)
        except Exception:
            pass
