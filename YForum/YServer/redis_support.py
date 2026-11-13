"""Optional Redis client (``redis`` section of the server configuration; off by default).

Same keys as YSimulator: ``enabled``, ``host``, ``port``, ``db``, ``password``. Redis never holds the data of the
forum (it is in SQL, as in the Flask reference); the client exists so that the adapter exposes the same
``use_redis`` / key helpers as the sibling platforms and a cache can be added without changing the configuration.
A missing ``redis`` package, a missing host or an unreachable server is not an error: the result is ``None`` and the
reason is logged.
"""

import logging
from typing import Any, Dict, Optional


def create_redis_client(
    redis_config: Optional[Dict[str, Any]], logger: Optional[logging.Logger] = None
):
    """A connected ``redis.Redis`` for an enabled configuration, otherwise None."""
    log = logger or logging.getLogger(__name__)
    if not isinstance(redis_config, dict) or not redis_config.get("enabled", False):
        return None
    try:
        import redis
    except ImportError:
        log.warning("Redis is enabled but the redis package is not installed (pip install redis)")
        return None
    if not redis_config.get("host"):
        log.warning("Redis is enabled but no host is configured: Redis is not used")
        return None
    try:
        client = redis.Redis(
            host=redis_config["host"],
            port=int(redis_config.get("port", 6379)),
            db=int(redis_config.get("db", 0)),
            password=redis_config.get("password") or None,
            decode_responses=True,
            socket_connect_timeout=float(redis_config.get("connect_timeout", 5)),
        )
        client.ping()
    except Exception as exc:
        log.warning(f"Redis connection failed ({exc}): Redis is not used")
        return None
    log.info("Redis connection established")
    return client
