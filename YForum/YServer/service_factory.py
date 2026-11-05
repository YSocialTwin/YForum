"""Service factory: builds the repositories and services of the forum server over one database.

Same role as YSimulator ``YServer/service_factory.py``. ``build_services`` wires the SQL repositories (SQLite or
PostgreSQL, through the engine of ``DatabaseManager``) into the services and returns the container that the action
processors and the Ray server use; tests build the same container over a temporary database.
"""

import logging
import os
import random
from dataclasses import dataclass, field
from importlib import import_module
from typing import Any, Callable, Dict, List, Optional

# attribute of the container, module, class: repositories first (they take the engine provider)
REPOSITORY_SPECS = [
    ("user_repo", "YForum.YServer.repositories.sql_user", "SQLUserRepository"),
    ("post_repo", "YForum.YServer.repositories.sql_post", "SQLPostRepository"),
    ("follow_repo", "YForum.YServer.repositories.sql_follow", "SQLFollowRepository"),
    ("recsys_repo", "YForum.YServer.repositories.sql_recsys", "SQLRecsysRepository"),
    ("interest_repo", "YForum.YServer.repositories.sql_interest", "SQLInterestRepository"),
    ("opinion_repo", "YForum.YServer.repositories.sql_opinion", "SQLOpinionRepository"),
    ("stress_repo", "YForum.YServer.repositories.sql_opinion", "SQLStressRewardRepository"),
    ("memory_repo", "YForum.YServer.repositories.sql_memory", "SQLMemoryRepository"),
    ("news_repo", "YForum.YServer.repositories.sql_news", "SQLNewsRepository"),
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
    ("interest_service", "YForum.YServer.services.interest_service", "InterestService"),
    ("opinion_service", "YForum.YServer.services.opinion_service", "OpinionService"),
    (
        "stress_reward_service",
        "YForum.YServer.services.stress_reward_service",
        "StressRewardService",
    ),
    ("memory_service", "YForum.YServer.services.memory_service", "MemoryService"),
    (
        "decision_log_service",
        "YForum.YServer.services.decision_log_service",
        "DecisionLogService",
    ),
    ("news_service", "YForum.YServer.services.news_service", "NewsService"),
    ("image_service", "YForum.YServer.services.image_service", "ImageService"),
    (
        "system_message_service",
        "YForum.YServer.services.system_message_service",
        "SystemMessageService",
    ),
]


def stress_reward_enabled(cfg: dict, merged: dict) -> bool:
    """The switch as the reference reads it: ``stress_reward.enabled``, else ``stress_reward_enabled``/``stress_reward_annotation``."""
    raw = cfg.get("stress_reward")
    if isinstance(raw, dict) and "enabled" in raw:
        return bool(raw.get("enabled", False))
    return bool(merged.get("stress_reward_enabled", merged.get("stress_reward_annotation", False)))


def share_enabled(cfg: dict, merged: dict) -> bool:
    """Sharing of existing posts: ``share.enabled`` or ``share_enabled`` (off by default in the forum)."""
    raw = cfg.get("share")
    if isinstance(raw, dict) and "enabled" in raw:
        return bool(raw.get("enabled", False))
    return bool(merged.get("share_enabled", False))


@dataclass
class ServiceConfig:
    """Switches of the services (the annotation flags of the reference configuration, off by default)."""

    sentiment_annotation: bool = False
    emotion_annotation: bool = False
    toxicity_annotation: bool = False
    perspective_api: Optional[str] = None
    annotation_workers: int = 2
    annotation_queue: int = 64
    stress_reward_enabled: bool = False
    memory_embeddings: Dict[str, Any] = field(default_factory=dict)
    memory_indexer: bool = True
    seed: int = 0
    modules: Optional[List[str]] = (
        None  # optional modules loaded (news, image, image_post); None: all, as the default experiment
    )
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
            perspective_api=merged.get("perspective_api") or None,
            annotation_workers=int(merged.get("annotation_workers", 2)),
            annotation_queue=int(merged.get("annotation_queue", 64)),
            stress_reward_enabled=stress_reward_enabled(cfg, merged),
            memory_embeddings=dict(cfg.get("memory_embeddings") or {}),
            memory_indexer=bool(merged.get("memory_indexer", True)),
            seed=int(merged.get("seed", 0) or 0),
            modules=(list(merged["modules"]) if merged.get("modules") is not None else None),
            extra={
                **(
                    {"recsys_indexes": bool(merged["recsys_indexes"])}
                    if "recsys_indexes" in merged
                    else {}
                ),
                **(
                    {"share_enabled": share_enabled(cfg, merged)}
                    if share_enabled(cfg, merged)
                    else {}
                ),
            },
        )


class Services:
    """Container of the repositories and services; an attribute per entry of the specs."""

    def __init__(self, config: ServiceConfig, logger: logging.Logger):
        self.config = config
        self.logger = logger
        # the recommenders draw from this generator instead of SQLite's unseedable random() (F4)
        self.rng = random.Random(config.seed)

    def recsys_indexes_enabled(self) -> bool:
        """The performance indexes of Q-28 are on unless the configuration or ``YFORUM_RECSYS_INDEXES=0`` says no."""
        if "recsys_indexes" in self.config.extra:
            return bool(self.config.extra["recsys_indexes"])
        return os.environ.get("YFORUM_RECSYS_INDEXES", "1").strip().lower() not in (
            "0",
            "false",
            "no",
            "off",
        )

    def ensure_recsys_indexes(self) -> List[str]:
        """Create the indexes of Q-28 (idempotent) on the current engine; called at start and after a database change.

        A failure (read-only database, missing rights) is logged, never raised: the lists do not depend on the indexes.
        """
        provider = getattr(self, "_engine_provider", None)
        if provider is None or not self.recsys_indexes_enabled():
            return []
        from YForum.YServer.repositories.sql_recsys import ensure_performance_indexes

        try:
            return ensure_performance_indexes(provider() if callable(provider) else provider)
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("recsys indexes not created: %s", exc)
            return []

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
    services._engine_provider = engine_provider
    services.ensure_recsys_indexes()
    for attribute, module, name in SERVICE_SPECS:
        setattr(services, attribute, _load(module, name)(services))
    from YForum.YServer.annotation.pool import AnnotationService

    cfg = config or ServiceConfig()
    services.annotator = AnnotationService(
        cfg.toxicity_annotation,
        services.post_repo.add_post_toxicity,
        workers=cfg.annotation_workers,
        queue_size=cfg.annotation_queue,
        api_key=cfg.perspective_api,
    )
    return services
