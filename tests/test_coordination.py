"""The copied coordination layer, run against the YForum database adapter.

Ported from YDating/tests/test_coordination.py (the layer is the one copied from YSimulator).
"""

import time

import pytest

from YForum.YServer.coordination import (
    ArchetypeManager,
    BarrierHandler,
    ClientManager,
    RoundManager,
)
from YForum.YServer.database_adapter import DatabaseAdapter

pytestmark = pytest.mark.unit


class _NoInterests:
    def set_current_round(self, round_id):
        self.round_id = round_id


class TestClientManager:
    def test_register_and_complete(self):
        manager = ClientManager(timeout_seconds=60)
        reply = manager.register_client("a", num_days=2, current_day=1, current_slot=1)
        assert reply == {"registered": True, "start_day": 1, "start_slot": 1}
        assert manager.get_active_clients() == {"a"}
        manager.complete_client("a")
        assert manager.get_active_clients() == set()

    def test_completed_client_can_register_again(self):
        manager = ClientManager(timeout_seconds=60)
        manager.register_client("a", 1, 1, 1)
        manager.complete_client("a")
        manager.register_client("a", 1, 2, 5)
        assert manager.get_active_clients() == {"a"}

    def test_stale_client_stops_blocking(self):
        manager = ClientManager(timeout_seconds=1)
        manager.register_client("a", 1, 1, 1)
        manager.last_heartbeat["a"] = time.time() - 10
        manager.check_for_stale_clients()
        assert manager.get_active_clients() == set()

    def test_heartbeat_of_unknown_client_is_refused(self):
        assert ClientManager(timeout_seconds=60).heartbeat("ghost") is False

    def test_deregister_forgets_the_client(self):
        manager = ClientManager(timeout_seconds=60)
        manager.register_client("a", 1, 1, 1)
        manager.mark_client_submitted("a")
        manager.deregister_client("a")
        assert "a" not in manager.registered_clients and "a" not in manager.submitted_clients


class TestBarrier:
    def test_waits_for_every_active_client(self):
        barrier = BarrierHandler()
        assert barrier.check_barrier_and_should_advance({"a", "b"}, {"a"}) is False
        assert barrier.check_barrier_and_should_advance({"a", "b"}, {"a", "b"}) is True

    def test_no_active_clients_never_advances(self):
        assert BarrierHandler().check_barrier_and_should_advance(set(), set()) is False

    def test_completed_clients_do_not_block(self):
        # "c" completed: it is not in the active set, so the others are enough.
        assert BarrierHandler().check_barrier_and_should_advance({"a"}, {"a", "c"}) is True


class TestRoundManager:
    def _manager(self, engine, slots=3):
        return RoundManager(
            db_adapter=DatabaseAdapter(engine),
            interest_manager=_NoInterests(),
            visibility_rounds=0,
            num_slots_per_day=slots,
        )

    def test_new_database_starts_at_day_1_slot_1(self, sqlite_engine):
        manager = self._manager(sqlite_engine)
        manager.initialize_from_persisted_state()
        assert manager.get_current_state()["day"] == 1
        assert manager.get_current_state()["slot"] == 1

    def test_day_rolls_over_after_the_last_slot(self, sqlite_engine):
        manager = self._manager(sqlite_engine, slots=3)
        manager.initialize_from_persisted_state()
        results = [manager.advance_simulation() for _ in range(3)]
        assert [r["day_completed"] for r in results] == [False, False, True]
        assert (manager.day, manager.slot) == (2, 1)

    def test_restart_resumes_from_the_latest_round(self, sqlite_engine):
        first = self._manager(sqlite_engine)
        first.initialize_from_persisted_state()
        first.advance_simulation()
        first.advance_simulation()
        second = self._manager(sqlite_engine)
        second.initialize_from_persisted_state()
        assert (second.day, second.slot) == (first.day, first.slot)
        assert second.current_round_id == first.current_round_id

    def test_round_ids_are_uuid_strings(self, sqlite_engine):
        import uuid

        manager = self._manager(sqlite_engine)
        manager.initialize_from_persisted_state()
        assert str(uuid.UUID(manager.current_round_id)) == manager.current_round_id


class TestArchetypeManager:
    def test_disabled_manager_does_nothing(self, sqlite_engine):
        manager = ArchetypeManager(
            db_adapter=DatabaseAdapter(sqlite_engine), archetypes_enabled=False
        )
        assert manager.should_perform_transitions(1) is False


class TestDatabaseAdapter:
    def test_get_or_create_round_is_idempotent(self, sqlite_engine):
        adapter = DatabaseAdapter(sqlite_engine)
        assert adapter.get_or_create_round(1, 5) == adapter.get_or_create_round(1, 5)
        assert adapter.get_or_create_round(1, 6) != adapter.get_or_create_round(1, 5)

    def test_latest_round_and_info(self, sqlite_engine):
        adapter = DatabaseAdapter(sqlite_engine)
        assert adapter.get_latest_round() is None
        adapter.get_or_create_round(1, 24)
        round_id = adapter.get_or_create_round(2, 1)
        assert adapter.get_latest_round()["id"] == round_id
        assert adapter.get_round_info(round_id) == {"day": 2, "hour": 1}
        assert adapter.get_round_info("missing") is None

    def test_redis_hooks_do_nothing(self, sqlite_engine):
        adapter = DatabaseAdapter(sqlite_engine)
        assert adapter.consolidate_redis_to_sqlite(1) == {}
        assert adapter.cleanup_old_posts_from_redis(2, 1) == {}

    def test_no_users_yet(self, sqlite_engine):
        """The users table arrives with the data model (F2); until then the archetype hooks are empty."""
        adapter = DatabaseAdapter(sqlite_engine)
        assert adapter.get_all_users() == []
        assert adapter.update_user_archetype("u", "x") is False
