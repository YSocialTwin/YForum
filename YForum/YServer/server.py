# Provenance: adapted from YDating YDating/YServer/server.py (commit 7279981); coordination protocol of YSimulator YSimulator/YServer/server.py (commit 2fc1721).
# Changes: clients, clock, barrier, heartbeats and request log; F3 adds the domain services (users, posts and threads, reactions, follows, reports, system messages), the action router and the route-named service methods; no humans, memory or federation yet; the database is opened by DatabaseManager (migrations, optional Redis) and the server exposes reset_experiment and change_database (Q-13); clients that finished count for min_to_start (Q-11); stale clients are dropped before every barrier check (Q-10); F5: interest, vote and churn routes and the batch methods register_users and add_follows (Q-29), and apply_actions (writes inside a slot); names YDating -> YForum
"""Orchestrator server of YForum: the Ray actor that owns the database and the clock.

The server registers clients, hands out instructions (WAIT or PROCEED with the current day and slot), collects
the actions each client submits for the slot and advances the simulation when every active client has
submitted (dynamic barrier). Clients decide and generate actions; the server validates them and writes the
results (F3 onwards).

F3 adds the services of the forum and the action router: the actions a client submits are carried out by one
processor per action type and the server answers with an ``ActionResult`` for each (the ids that were created). The
services are also reachable as methods named after the routes of the reference (``register_user``, ``add_post``, ...):
the reference HTTP API is an adapter over these calls (``tests/support/route_client.py``).
"""

import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import ray

from YForum.YClient.classes.ray_models import SimulationInstruction
from YForum.YServer.action_processors import ActionContext, ActionResult, ActionRouter
from YForum.YServer.coordination import (
    ArchetypeManager,
    BarrierHandler,
    ClientManager,
    RoundManager,
)
from YForum.YServer.database_adapter import DAY_ORIGIN_OFFSET
from YForum.YServer.database_service import DatabaseManager
from YForum.YServer.federation.visibility import HIDING_ROUTES, NoFederationService, hiding
from YForum.YServer.human import HumanAccess
from YForum.YServer.logging_utils import (
    JsonFormatter,
    RawFormatter,
    log_server_request,
    rotating_handler,
)
from YForum.YServer.service_factory import ServiceConfig, build_services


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
        # the engine is read through the database manager, so a database change (Q-13) reaches the services
        self.services = build_services(
            lambda: self.database.engine,
            ServiceConfig.from_simulation(self.simulation_config),
            self.logger,
        )
        self.action_router = ActionRouter(self.services, self.logger)
        # federation (F11, opt-in): off, nothing of it is imported and the server is a single forum (INV-01)
        self._federation_gate = None
        self._federation_adapter = None
        self.federation_service = NoFederationService()
        if (self.simulation_config.get("federation") or {}).get("enabled"):
            from YForum.YServer.federation import build_gate

            self._federation_gate = build_gate(self, self.simulation_config)
        self.human = HumanAccess(self)
        self._shutdown_hook = self._actor_exit_hook()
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
        self.services.ensure_recsys_indexes()  # Q-28: the new database gets the recommender indexes too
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
        if self._federation_gate is not None and not self.client_manager.get_active_clients():
            self._federation_gate.on_finished()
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
    def submit_actions(self, client_id: str, actions: list) -> List[ActionResult]:
        """Carry out the actions of the client for the slot, then mark it done and test the barrier.

        Each action goes to the processor of its type; the answer lists one ``ActionResult`` per action, in order, with
        the ids that were created (a client cannot guess a UUID). An action that fails is rejected and logged, and
        does not stop the others.
        """
        start = time.time()
        context = ActionContext(
            current_round_id=self.current_round_id, day=self.day, slot=self.slot
        )
        results = [self.action_router.route(action, context) for action in actions]
        self.services.annotator.drain()  # the barrier waits for the annotations of the round (F7)
        accepted = sum(1 for result in results if result.success)
        self.logger.info(
            "Actions submitted",
            extra={
                "extra_data": {
                    "client_id": client_id,
                    "day": self.day,
                    "slot": self.slot,
                    "num_actions": len(actions),
                    "accepted": accepted,
                    "rejected": len(results) - accepted,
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
        return results

    def apply_actions(self, client_id: str, actions: list) -> List[ActionResult]:
        """Carry out actions now, without ending the slot for the client (F5).

        The reference client writes through HTTP as each agent acts, so the next agent already sees the write. A
        client that wants the same reads in the slot sends its actions with this method as they are decided and ends
        the slot with ``submit_actions`` (usually with an empty list).
        """
        context = ActionContext(
            current_round_id=self.current_round_id, day=self.day, slot=self.slot
        )
        results = [self.action_router.route(action, context) for action in actions]
        self.services.annotator.drain()  # the annotations of the batch are written before the answer (F7)
        return results

    # ------------------------------------------------ services (route-named)

    def register_users(self, batch: list) -> list:
        """Register many users in one call (answers of ``/register``, in order): population start-up (F5).

        An item may also carry ``interests`` (names) and ``round`` (the round they are set in) and the recommenders
        ``recsys_type`` and ``frecsys_type``: the calls ``/set_user_interests`` and ``/update_user`` that the reference
        client makes right after ``/register``. They are applied only to a user that did not exist yet, so loading
        an existing roster again changes nothing.
        """
        users = self.services.user_service
        answers = []
        for item in batch:
            known = users.repo.find_user(username=item.get("name"), email=item.get("email"))
            answer = users.register(item)
            user_id = answer.get("id") if isinstance(answer, dict) else None
            if user_id and known is None:
                if item.get("interests") and item.get("round"):
                    self.services.interest_service.set_user_interests(
                        {"user_id": user_id, "interests": item["interests"], "round": item["round"]}
                    )
                values = {k: item[k] for k in ("recsys_type", "frecsys_type") if k in item}
                if values:
                    users.update_user({"username": item["name"], "email": item["email"], **values})
            answers.append(answer)
        return answers

    def add_follows(self, batch: list) -> int:
        """Apply many follow edges (payloads of ``/follow``) in one call; the number that were accepted (F5)."""
        done = 0
        for item in batch:
            try:
                self.services.follow_service.add_follow(item)
                done += 1
            except Exception as exc:  # an edge that cannot be applied does not stop the others
                self.logger.warning(f"follow edge refused: {exc}")
        return done

    # ------------------------------------------------ human participants (F11)

    def human_lookup(self, username, email) -> Dict[str, Any]:
        """The account named by ``username`` and ``email`` (gateway of the people)."""
        return self.human.lookup(username, email)

    def human_register(self, key, account) -> Dict[str, Any]:
        """Create the account of a person; ``key`` is the id of the user of YWeb (federation identity ``human:<key>``)."""
        return self.human.register(key, account)

    def human_state(self, user_id) -> Dict[str, Any]:
        """The account of a person and the round of the experiment."""
        return self.human.state(user_id)

    def human_apply(self, user_id, actions) -> Dict[str, Any]:
        """Carry out the actions of a person with the processors of the agents (see ``YServer/human.py``)."""
        return self.human.apply(user_id, actions)

    def get_post_community(self, post_id: str) -> Dict[str, Any]:
        """Topic ids and names (the community) of a post or comment."""
        return self.services.thread_service.get_post_community(post_id)

    # ------------------------------------------------------------- shutdown

    @staticmethod
    def _actor_exit_hook():
        """``ray.actor.exit_actor`` when the server runs as a Ray actor, else None (nothing to stop)."""
        try:
            if ray.is_initialized() and ray.get_runtime_context().get_actor_id():
                return ray.actor.exit_actor
        except Exception:
            pass
        return None

    def set_shutdown_hook(self, hook) -> None:
        """Install the function that ends the process that hosts the server (a launcher does this)."""
        self._shutdown_hook = hook

    def shutdown(self) -> Dict[str, Any]:
        """``/shutdown``: close the database and end the hosting process.

        The reference stops its Werkzeug server and answers 500 when it does not run under Werkzeug (always so under the
        test client). Here a server that has no hosting process to end (no Ray actor, no hook) refuses with a
        ``RuntimeError``; a Ray actor exits after the database is closed.
        """
        if self._shutdown_hook is None:
            raise RuntimeError("the server is not running as a stoppable process")
        self.logger.info("Shutdown requested")
        self.database.close()
        self._shutdown_hook()
        return {"status": 200}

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
        gate = self._federation_gate
        if gate is not None and not gate.on_barrier_ready(self._federation_round()):
            return  # the coordinator holds the round back; get_instruction asks again
        self.round_manager.advance_simulation()
        self.client_manager.clear_submitted_clients()
        if gate is not None:
            gate.on_round_opened(self._federation_round())

    # ------------------------------------------------------------ federation (F11)

    def _federation_round(self):
        """The round the gate is told: the stored clock of the rounds table (base 0), as the reference reports it."""
        return (self.day - DAY_ORIGIN_OFFSET, self.slot - DAY_ORIGIN_OFFSET)

    def federation_inactive_users(self, data=None):
        """``GET /federation/inactive_users``."""
        return self.federation_service.inactive_users(data)

    def federation_destinations(self, data=None):
        """``GET /federation/destinations``."""
        return self.federation_service.destinations(data)

    def federation_provisioned(self, data=None):
        """``GET /federation/provisioned``."""
        return self.federation_service.provisioned(data)

    def federation_provisioned_adopted(self, data=None):
        """``POST /federation/provisioned/adopted``."""
        return self.federation_service.provisioned_adopted(data)

    def federation_attention(self, data=None):
        """``GET /federation/attention``."""
        return self.federation_service.attention(data)


# methods named after the routes of the reference: (method, service, service method)
SERVICE_METHODS = (
    ("register_user", "user_service", "register"),
    ("get_user", "user_service", "get_user"),
    ("get_user_id", "user_service", "get_user_id"),
    ("user_exists", "user_service", "user_exists"),
    ("update_user", "user_service", "update_user"),
    ("get_user_from_post", "user_service", "get_user_from_post"),
    ("get_username_from_post", "user_service", "get_username_from_post"),
    ("get_timeline", "user_service", "timeline"),
    ("add_post", "post_service", "create_post"),
    ("add_comment", "post_service", "create_comment"),
    ("post_thread", "thread_service", "post_thread"),
    ("get_thread_tree", "thread_service", "get_thread_tree"),
    ("get_thread_root", "thread_service", "get_thread_root"),
    ("get_post", "thread_service", "get_post"),
    ("add_reaction", "reaction_service", "add_reaction"),
    ("add_follow", "follow_service", "add_follow"),
    ("check_follow_relationship", "follow_service", "check_follow_relationship"),
    ("get_followers", "follow_service", "followers"),
    ("report_post", "report_service", "report_post"),
    ("read", "recommendation_service", "read"),
    ("search", "recommendation_service", "search"),
    ("read_mentions", "recommendation_service", "read_mentions"),
    ("follow_suggestions", "recommendation_service", "follow_suggestions"),
    ("get_active_system_messages", "system_message_service", "get_active_system_messages"),
    # brought forward from F7/F8 to F5 (Q-29)
    ("set_interests", "interest_service", "set_interests"),
    ("get_topics", "interest_service", "get_topics"),
    ("create_topic", "interest_service", "create_topic"),
    ("crosspost_thread", "interest_service", "crosspost_thread"),
    ("set_user_interests", "interest_service", "set_user_interests"),
    ("get_user_interests", "interest_service", "get_user_interests"),
    ("get_post_topics", "interest_service", "get_post_topics"),
    ("get_post_topics_name", "interest_service", "get_post_topics_name"),
    ("cast_preference", "interest_service", "cast_preference"),
    ("churn_agents", "interest_service", "churn_agents"),
    # F7: annotations
    ("get_sentiment", "interest_service", "get_sentiment"),
    # F8: opinions, custom features, stress/reward
    ("get_user_opinions", "opinion_service", "get_user_opinions"),
    ("get_users_opinions", "opinion_service", "get_users_opinions"),
    ("set_user_opinions", "opinion_service", "set_user_opinions"),
    ("set_user_custom_features", "opinion_service", "set_user_custom_features"),
    ("get_user_custom_features", "opinion_service", "get_user_custom_features"),
    ("get_stress_reward", "stress_reward_service", "get_stress_reward"),
    ("set_stress_reward_variations", "stress_reward_service", "set_stress_reward_variations"),
    # F9: agent memory and decision log
    ("memory_reset", "memory_service", "reset"),
    ("memory_event", "memory_service", "event"),
    ("memory_social_upsert", "memory_service", "social_upsert"),
    ("memory_thread_upsert", "memory_service", "thread_upsert"),
    ("memory_community_get", "memory_service", "community_get"),
    ("memory_community_update", "memory_service", "community_update"),
    ("memory_item_upsert", "memory_service", "item_upsert"),
    ("memory_search", "memory_service", "search"),
    ("memory_get_context", "memory_service", "get_context"),
    ("memory_events_recent", "memory_service", "events_recent"),
    ("log_agent_decision", "decision_log_service", "log_agent_decision"),
    # F10: news and images
    ("comment_news", "news_service", "comment_news"),
    ("get_article", "news_service", "get_article"),
    ("get_article_by_title", "news_service", "article_by_title"),
    ("share", "news_service", "share"),
    ("create_image_post", "image_service", "create_image_post"),
    ("get_image_post", "image_service", "get_image_post"),
    ("comment_image", "image_service", "comment_image"),
)


def _service_method(name: str, service: str, method: str):
    def call(self, data=None):
        target = getattr(getattr(self.services, service), method)
        if name in HIDING_ROUTES and self._federation_adapter is not None:
            # the accounts that are dormant or left on the federation are left out of what the agents see
            with hiding(self._federation_adapter.inactive_user_ids()):
                return target(data)
        return target(data)

    call.__name__ = name
    call.__qualname__ = f"ForumServerCore.{name}"
    call.__doc__ = (
        f"Route of the reference served by ``{service}.{method}`` (plain data in and out)."
    )
    return call


for _name, _service, _method in SERVICE_METHODS:
    setattr(ForumServerCore, _name, _service_method(_name, _service, _method))

ForumServer = ray.remote(ForumServerCore)
