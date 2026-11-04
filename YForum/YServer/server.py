# Provenance: adapted from YDating YDating/YServer/server.py (commit 7279981); coordination protocol of YSimulator YSimulator/YServer/server.py (commit 2fc1721).
# Changes: only the empty cycle is kept (clients, clock, barrier, heartbeats, request log); no domain services, action router, humans, memory or federation; the database is opened by DatabaseManager (migrations, optional Redis) and the server exposes reset_experiment and change_database (Q-13); clients that finished count for min_to_start (Q-11); stale clients are dropped before every barrier check (Q-10); names YDating -> YForum
"""Orchestrator server of YForum: the Ray actor that owns the database and the clock.

The server registers clients, hands out instructions (WAIT or PROCEED with the current day and slot), collects
the actions each client submits for the slot and advances the simulation when every active client has
submitted (dynamic barrier). Clients decide and generate actions; the server validates them and writes the
results (F3 onwards).

F1 runs the empty cycle: clock, barrier, heartbeats and logging, with no domain actions. An action that a
client submits is counted as rejected, since no processor exists yet.
"""

import logging
import time
from pathlib import Path
from typing import Any, Dict, Optional

import ray

from YForum.YClient.classes.ray_models import SimulationInstruction
from YForum.YServer.coordination import (
    ArchetypeManager,
    BarrierHandler,
    ClientManager,
    RoundManager,
)
from YForum.YServer.database_service import DatabaseManager
from YForum.YServer.logging_utils import (
    JsonFormatter,
    RawFormatter,
    log_server_request,
    rotating_handler,
)


class _NoInterests:
    """Stands in for the interest manager RoundManager expects until the interest tables arrive (F8)."""

    def set_current_round(self, round_id: str) -> None:
        return None


class ForumServerCore:
    """Orchestrator: clients, clock and barrier.

    A plain class so that tests can use it without Ray; ``ForumServer`` (end of the file) is the Ray actor
    the run uses.
    """

    def __init__(
        self,
        db_config: dict,
        config_path: str = ".",
        min_to_start: int = 1,
        server_name: str = "orchestrator_server",
        timeout_seconds: int = 60,
        simulation_config: Optional[dict] = None,
    ):
        self.min_to_start = min_to_start
        self.server_name = server_name
        self.config_path = Path(config_path)
        self.timeout_seconds = timeout_seconds
        self.simulation_config = simulation_config or {}
        self.seed = int(self.simulation_config.get("seed", 0))
        self.num_slots_per_day = int(
            self.simulation_config.get("simulation", {}).get("num_slots_per_day", 24)
        )

        self._setup_logging()

        try:
            self.database = DatabaseManager(
                db_config,
                self.config_path,
                self.logger,
                self.simulation_config.get("redis"),
                self.seed,
            )
        except Exception as exc:
            self.logger.error(f"Failed to open the database: {exc}")
            raise RuntimeError(f"Database initialization failed: {exc}") from exc
        self.engine = self.database.engine
        self.db = self.database.adapter
        if self.simulation_config.get("reset_db"):
            # reset_db of the configuration: start the experiment from empty tables (Q-13: all of them)
            self.database.reset()
        self.database.configure_ids()
        self.client_manager = ClientManager(
            timeout_seconds=self.timeout_seconds, logger=self.logger
        )
        self.barrier_handler = BarrierHandler(logger=self.logger)
        self.round_manager = RoundManager(
            db_adapter=self.db,
            interest_manager=_NoInterests(),
            visibility_rounds=0,
            num_slots_per_day=self.num_slots_per_day,
            logger=self.logger,
        )
        self.archetype_manager = ArchetypeManager(
            db_adapter=self.db,
            archetypes_enabled=False,
            archetype_transitions={},
            logger=self.logger,
        )
        self.round_manager.initialize_from_persisted_state()
        # clients that finished their planned days (not the stale ones): they still count for min_to_start (Q-11)
        self._finished_clients: set = set()

        self.registered_clients = self.client_manager.registered_clients
        self.completed_clients = self.client_manager.completed_clients
        self.submitted_clients = self.client_manager.submitted_clients
        self.last_heartbeat = self.client_manager.last_heartbeat

        self.logger.info(
            "Orchestrator server initialized",
            extra={
                "extra_data": {
                    "db_type": db_config.get("type", "sqlite"),
                    "min_to_start": min_to_start,
                    "timeout_seconds": timeout_seconds,
                    "num_slots_per_day": self.num_slots_per_day,
                    "seed": self.seed,
                }
            },
        )

    # ------------------------------------------------------------------ state

    @property
    def day(self) -> int:
        return self.round_manager.day

    @property
    def slot(self) -> int:
        return self.round_manager.slot

    @property
    def current_round_id(self) -> Optional[str]:
        return self.round_manager.current_round_id

    def _setup_logging(self) -> None:
        logging_config = self.simulation_config.get("logging", {})
        log_dir = self.config_path / "logs"
        log_dir.mkdir(exist_ok=True)

        self.logger = logging.getLogger(f"YForum.Server.{self.server_name}")
        self.logger.setLevel(logging.INFO)
        self.logger.handlers = []
        if logging_config.get("enable_actor_log", True):
            self.logger.addHandler(
                rotating_handler(log_dir / f"{self.server_name}_actor.log", JsonFormatter())
            )

        self.server_request_logger = logging.getLogger(f"YForum.Server.{self.server_name}.Requests")
        self.server_request_logger.setLevel(logging.INFO)
        self.server_request_logger.handlers = []
        if logging_config.get("enable_request_log", True):
            self.server_request_logger.addHandler(
                rotating_handler(log_dir / "_server.log", RawFormatter())
            )
        self.server_request_logger.propagate = False

    # ------------------------------------------------------------- readiness

    def is_ready(self) -> bool:
        return True

    def get_state(self) -> Dict[str, Any]:
        """Clock and client bookkeeping, for tests and monitoring."""
        return {
            "day": self.day,
            "slot": self.slot,
            "round_id": self.current_round_id,
            "registered_clients": sorted(self.registered_clients),
            "completed_clients": sorted(self.completed_clients),
            "submitted_clients": sorted(self.submitted_clients),
        }

    # ---------------------------------------------------------- experiment

    def reset_experiment(self, force: bool = False) -> Dict[str, int]:
        """``/reset``: clear every table of the experiment and start the clock again at the first slot.

        A reset under running clients would leave them in a world that no longer exists, so it is refused while any
        client is registered unless ``force`` is true (the reference accepts it any time).
        """
        if self.registered_clients and not force:
            raise RuntimeError("clients are registered: stop them first or reset with force=True")
        deleted = self.database.reset()
        self.round_manager.day = 1
        self.round_manager.slot = 1
        self.round_manager.initialize_first_round()
        self.client_manager.clear_submitted_clients()
        self._finished_clients.clear()
        return deleted

    def change_database(self, db_config: dict) -> Dict[str, Any]:
        """``/change_db``: switch to another database and resume the clock from its last round."""
        info = self.database.change(db_config)
        self.engine = self.database.engine
        self.round_manager.day = 1
        self.round_manager.slot = 1
        self.round_manager.initialize_from_persisted_state()
        return info

    def get_current_day(self) -> int:
        return self.day

    def get_current_round_id(self) -> Optional[str]:
        return self.current_round_id

    def get_round_info(self, round_id: str) -> Optional[Dict[str, int]]:
        return self.db.get_round_info(round_id)

    # --------------------------------------------------------------- clients

    @log_server_request
    def register_client(self, client_id: str, num_days: int = 0) -> dict:
        """Register a client; the answer tells it where the simulation is."""
        self._finished_clients.discard(client_id)
        return self.client_manager.register_client(client_id, num_days, self.day, self.slot)

    @log_server_request
    def complete_client(self, client_id: str) -> bool:
        """A client finished its planned days: it no longer blocks the barrier."""
        result = self.client_manager.complete_client(client_id)
        if result:
            self._finished_clients.add(client_id)
        self._check_barrier_and_advance()
        return result

    @log_server_request
    def heartbeat(self, client_id: str) -> bool:
        return self.client_manager.heartbeat(client_id)

    @log_server_request
    def deregister_client(self, client_id: str) -> bool:
        result = self.client_manager.deregister_client(client_id)
        self._finished_clients.discard(client_id)
        self._check_barrier_and_advance()
        return result

    # --------------------------------------------------------- round protocol

    @log_server_request
    def get_instruction(self, client_id: str) -> SimulationInstruction:
        """WAIT while too few clients are present or this client already submitted, else PROCEED.

        "Present" means active, plus the clients that finished their planned days: without them the first client
        to finish would leave the others waiting for ever when ``min_to_start`` equals the number of clients (Q-11).
        Clients removed as stale do not count, as in the reference.
        """
        self._check_barrier_and_advance()  # drops stale clients and releases a barrier they were blocking (Q-10)
        present = self.client_manager.get_active_clients() | self._finished_clients
        if len(present) < self.min_to_start:
            return SimulationInstruction(status="WAIT")
        if client_id in self.submitted_clients:
            return SimulationInstruction(status="WAIT")
        return SimulationInstruction(status="PROCEED", day=self.day, slot=self.slot)

    @log_server_request
    def submit_actions(self, client_id: str, actions: list) -> None:
        """Mark the client as done for the slot and test the barrier.

        F1 has no action processors: every submitted action is counted as rejected and logged.
        """
        start = time.time()
        self.logger.info(
            "Actions submitted",
            extra={
                "extra_data": {
                    "client_id": client_id,
                    "day": self.day,
                    "slot": self.slot,
                    "num_actions": len(actions),
                    "accepted": 0,
                    "rejected": len(actions),
                    "execution_time_ms": (time.time() - start) * 1000,
                }
            },
        )
        try:
            self.client_manager.mark_client_submitted(client_id)
            self._check_barrier_and_advance()
        except Exception as exc:
            self.logger.error(
                f"Error finalizing action submission for client {client_id}: {exc}",
                extra={"extra_data": {"client_id": client_id, "error": str(exc)}},
            )

    def _check_barrier_and_advance(self) -> None:
        """Drop the stale clients, then advance the clock when every active client has submitted.

        Stale clients are dropped first, as in the reference (``_try_advance_round_locked``): a client that was
        killed never submits, and the ones that already did must be released when it goes stale (Q-10).
        """
        self.client_manager.check_for_stale_clients()
        should_advance = self.barrier_handler.check_barrier_and_should_advance(
            self.client_manager.get_active_clients(), self.submitted_clients
        )
        if not should_advance:
            return
        self.round_manager.advance_simulation()
        self.client_manager.clear_submitted_clients()


ForumServer = ray.remote(ForumServerCore)
