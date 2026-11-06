"""Life cycle of the experiment database: open, reset, change (no HTTP).

Equivalents of ``/reset`` and ``/change_db`` of YServerReddit (``routes/experiment_management.py``) as plain
functions, with the two reference quirks of ``docs/parity/reference-anomalies.md`` settled conservatively
(``docs/decisions.md``, Q-13):

* ``reset_experiment`` clears **every** table of the experiment, not the subset the reference deletes (which leaves
  ``post_sentiment``, ``post_toxicity``, ``reported``, ``sys_messages``, ``agent_custom_features`` and the memory
  tables behind). Only the reference data (the emotions) stays, and is re-seeded if missing;
* ``change_database`` really switches: the new database is opened and migrated first, and only then do the engine and
  the adapter point at it; on any error nothing changes (the reference answers 200 but keeps reading the old file).

Migrations (``schema_migrations.apply_migrations``) run when a database is opened, after a reset and after a change.
"""

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, func, inspect, select, text
from sqlalchemy.engine import Engine

from YForum import ids
from YForum.utils.init_db import create_database_engine
from YForum.YServer.classes import models as m
from YForum.YServer.classes.schema_migrations import apply_migrations
from YForum.YServer.classes.seed_data import seed_reference_data
from YForum.YServer.classes.sequences import allocator_for
from YForum.YServer.database_adapter import DatabaseAdapter
from YForum.YServer.federation.tables import FederationBase
from YForum.YServer.redis_support import create_redis_client

# Tables that are not experiment state: the registry of migrations and the data every database ships with.
KEPT_TABLES = ("schema_migrations", "emotions")


class DatabaseChangeError(RuntimeError):
    """The new database could not be opened or migrated; the experiment still uses the old one."""


def experiment_tables(engine: Engine) -> List[str]:
    """Tables of the experiment that exist in the database, children before parents (safe to delete in order)."""
    present = set(inspect(engine).get_table_names())
    ordered = [t.name for t in reversed(m.Base.metadata.sorted_tables)]
    federation = [t.name for t in reversed(FederationBase.metadata.sorted_tables)]
    return [name for name in federation + ordered if name in present and name not in KEPT_TABLES]


def reset_experiment(engine: Engine, seed: Optional[int] = None) -> Dict[str, int]:
    """Delete every row of the experiment (all tables, federation included) and return the rows deleted per table.

    The schema is first brought up to date (as the reference creates ``simulation_client`` before it deletes). The
    emotions stay and are re-seeded when missing; the sequence counters restart; with ``seed`` the identifier stream
    restarts too (a new experiment, epoch 0).
    """
    apply_migrations(engine)
    deleted: Dict[str, int] = {}
    metadata = {t.name: t for t in m.Base.metadata.sorted_tables}
    metadata.update({t.name: t for t in FederationBase.metadata.sorted_tables})
    with engine.begin() as conn:
        for name in experiment_tables(engine):
            deleted[name] = conn.execute(delete(metadata[name])).rowcount
    allocator_for(engine).reset()
    seed_reference_data(engine)
    if seed is not None:
        ids.configure(int(seed), 0)
    return deleted


def _round_count(engine: Engine) -> int:
    with engine.connect() as conn:
        return int(conn.execute(select(func.count()).select_from(m.Round)).scalar() or 0)


def stored_epoch(engine: Engine) -> int:
    """The epoch of the identifier stream of a server that starts on this database.

    The number of rounds stored plus the rows of the tables a client fills before it has closed a round (interests,
    users, posts). The rounds alone are not enough: a client that stops after registering its agents leaves rows but
    no new round, and the next server start would then derive the same ids and fail with a unique-constraint error.
    Any write raises the number, so two server runs never share an epoch; a database with rounds only gives the round
    count, as before, and an empty one gives 0.
    """
    total = 0
    with engine.connect() as conn:
        present = set(inspect(conn).get_table_names())
        for model in (m.Round, m.Interests, m.User_mgmt, m.Post):
            if model.__tablename__ in present:
                total += int(conn.execute(select(func.count()).select_from(model)).scalar() or 0)
    return total


class DatabaseManager:
    """The engine and the adapter of an experiment, and the operations that replace them."""

    def __init__(
        self,
        db_config: dict,
        config_path: Any = ".",
        logger: Optional[logging.Logger] = None,
        redis_config: Optional[dict] = None,
        seed: int = 0,
    ):
        self.config_path = Path(config_path)
        self.logger = logger or logging.getLogger(__name__)
        self.seed = int(seed)
        self.db_config = db_config
        self.redis_client = create_redis_client(redis_config, self.logger)
        self.engine = self._open(db_config)
        self.adapter = DatabaseAdapter(self.engine, self.logger, self.redis_client)

    def _open(self, db_config: dict) -> Engine:
        engine = create_database_engine(db_config, self.config_path)
        try:
            apply_migrations(engine)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            engine.dispose()
            raise
        return engine

    @property
    def url(self) -> str:
        """URL of the current database with the password hidden."""
        return self.engine.url.render_as_string(hide_password=True)

    def configure_ids(self) -> None:
        """Start the identifier stream: the epoch counts what is already stored (a resumed or restarted run)."""
        ids.configure(self.seed, stored_epoch(self.engine))

    def reset(self) -> Dict[str, int]:
        """``/reset``: clear the experiment (all tables) and start the identifiers again."""
        deleted = reset_experiment(self.engine, self.seed)
        self.logger.info(
            "Experiment reset", extra={"extra_data": {"rows_deleted": sum(deleted.values())}}
        )
        return deleted

    def change(self, db_config: dict) -> Dict[str, Any]:
        """``/change_db``: switch to another database; on an error the current one stays in use."""
        try:
            new_engine = self._open(db_config)
        except Exception as exc:
            self.logger.error(f"Database change failed, keeping {self.url}: {exc}")
            raise DatabaseChangeError(f"cannot switch to the new database: {exc}") from exc
        old_engine = self.engine
        self.engine = new_engine
        self.db_config = db_config
        self.adapter.rebind(new_engine)
        old_engine.dispose()
        self.configure_ids()
        info = {
            "type": db_config.get("type", "sqlite"),
            "url": self.url,
            "rounds": _round_count(new_engine),
        }
        self.logger.info("Database changed", extra={"extra_data": {"to": self.url}})
        return info

    def close(self) -> None:
        self.engine.dispose()
