"""Service factory: builds the repositories and services of the forum server over one database.

Same role as YSimulator ``YServer/service_factory.py``. ``build_services`` wires the SQL repositories (SQLite or
PostgreSQL, through the engine of ``DatabaseManager``) into the services and returns the container that the action
processors and the Ray server use; tests build the same container over a temporary database.
"""

import logging
import random
from dataclasses import dataclass, field
from importlib import import_module
from typing import Any, Callable, Dict, Optional

# attribute of the container, module, class: repositories first (they take the engine provider)
REPOSITORY_SPECS = [
    ("user_repo", "YForum.YServer.repositories.sql_user", "SQLUserRepository"),
    ("post_repo", "YForum.YServer.repositories.sql_post", "SQLPostRepository"),
    ("follow_repo", "YForum.YServer.repositories.sql_follow", "SQLFollowRepository"),
    ("recsys_repo", "YForum.YServer.repositories.sql_recsys", "SQLRecsysRepository"),
    ("report_repo", "YForum.YServer.repositories.sql_moderation", "SQLReportRepository"),
    (
        "system_message_repo",
        "YForum.YServer.repositories.sql_moderation",
        "SQLSystemMessageRepository",
    ),
]

# attribute of the container, module, class, names of the repositories (and optional services) it takes
SERVICE_SPECS = [
    ("user_service", "YForum.YServer.services.user_service", "UserService"),
    ("post_service", "YForum.YServer.services.post_service", "PostService"),
    ("thread_service", "YForum.YServer.services.thread_service", "ThreadService"),
    ("reaction_service", "YForum.YServer.services.reaction_service", "ReactionService"),
    ("follow_service", "YForum.YServer.services.follow_service", "FollowService"),
    (
        "recommendation_service",
        "YForum.YServer.services.recommendation_service",
        "RecommendationService",
    ),
    ("report_service", "YForum.YServer.services.report_service", "ReportService"),
    (
        "system_message_service",
        "YForum.YServer.services.system_message_service",
        "SystemMessageService",
    ),
]


@dataclass
class ServiceConfig:
    """Switches of the services (the annotation flags of the reference configuration, off by default)."""

    sentiment_annotation: bool = False
    emotion_annotation: bool = False
    toxicity_annotation: bool = False
    seed: int = 0
    sentiment_fn: Optional[Callable[[str], Dict[str, float]]] = None
    extra: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_simulation(cls, simulation_config: Optional[dict]) -> "ServiceConfig":
        """The flags of the ``simulation``/root sections of a server configuration."""
        cfg = simulation_config or {}
        merged = {**cfg, **(cfg.get("simulation") or {})}
        return cls(
            sentiment_annotation=bool(merged.get("sentiment_annotation", False)),
            emotion_annotation=bool(merged.get("emotion_annotation", False)),
            toxicity_annotation=bool(merged.get("toxicity_annotation", False)),
            seed=int(merged.get("seed", 0) or 0),
        )


class Services:
    """Container of the repositories and services; an attribute per entry of the specs."""

    def __init__(self, config: ServiceConfig, logger: logging.Logger):
        self.config = config
        self.logger = logger
        # the recommenders draw from this generator instead of SQLite's unseedable random() (F4)
        self.rng = random.Random(config.seed)

    def health_check(self) -> bool:
        return all(
            repo.health_check() for repo in vars(self).values() if hasattr(repo, "health_check")
        )


def _load(module: str, name: str):
    return getattr(import_module(module), name)


def _enable_recsys_cache(services: Services, config: ServiceConfig) -> None:
    """The optional Redis variant of the recommender queries (off unless the configuration gives a client or a URL)."""
    from YForum.YServer.repositories.redis_recsys import CachedRecsysRepository, make_redis_client

    client = config.extra.get("recsys_cache")
    if client is None and config.extra.get("recsys_redis_url"):
        client = make_redis_client(config.extra["recsys_redis_url"])
        if client is None:
            services.logger.warning("recsys_redis_url set but Redis is not reachable: using SQL")
    if client is not None:
        services.recsys_repo = CachedRecsysRepository(services.recsys_repo, client)


def build_services(
    engine_provider,
    config: Optional[ServiceConfig] = None,
    logger: Optional[logging.Logger] = None,
) -> Services:
    """Repositories over ``engine_provider`` (an engine or a callable returning the current one), then the services."""
    logger = logger or logging.getLogger("YForum.services")
    services = Services(config or ServiceConfig(), logger)
    for attribute, module, name in REPOSITORY_SPECS:
        setattr(services, attribute, _load(module, name)(engine_provider))
    _enable_recsys_cache(services, config or ServiceConfig())
    if (config or ServiceConfig()).extra.get("recsys_indexes"):
        from YForum.YServer.repositories.sql_recsys import ensure_performance_indexes

        ensure_performance_indexes(
            engine_provider() if callable(engine_provider) else engine_provider
        )
    for attribute, module, name in SERVICE_SPECS:
        setattr(services, attribute, _load(module, name)(services))
    return services
