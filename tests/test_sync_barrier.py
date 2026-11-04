"""The barrier contract of the Flask reference, on the Ray orchestrator.

Ported from YServerReddit/tests/test_sync_barrier.py (the six tests, same names). The mapping of the HTTP
routes of ``routes.csv`` (phase F1) to the Ray calls is:

=================  ===================================================================
``/current_time``  ``get_state()`` (round id, day, slot); polling it is ``get_instruction``
``/register_client``  ``register_client``
``/heartbeat``     ``heartbeat``
``/submit_round``  ``submit_actions`` (an empty list: the empty cycle); ``advanced`` = the round changed
``/complete_client``  ``complete_client``
``/deregister_client``  ``deregister_client``
``/update_time``   no counterpart: the clock only moves through the barrier (Q-12 in docs/decisions.md)
=================  ===================================================================

Two differences are deliberate and recorded in docs/decisions.md: round ids are UUID strings (D-1), and the first
slot of the copied coordination layer is 1, not 0 (Q-12), so the ``round`` counted from 0 in the reference is
``slot - 1`` here.
"""

import time

import pytest

from YForum.YServer.server import ForumServerCore

pytestmark = pytest.mark.unit

DB = {"type": "sqlite", "sqlite": {"filename": "server.db"}}


@pytest.fixture
def make(tmp_path):
    def _make(timeout=300, slots=24):
        return ForumServerCore(
            DB, str(tmp_path), 1, "srv", timeout, {"simulation": {"num_slots_per_day": slots}}
        )

    return _make


def submit(server, client_id):
    """``/submit_round``: the answer of the reference as a dict (``advanced``, the round, the client counts)."""
    before = server.current_round_id
    server.submit_actions(client_id, [])
    state = server.get_state()
    return {
        "advanced": state["round_id"] != before,
        "id": state["round_id"],
        "round": state["slot"] - 1,  # the reference counts the hour from 0 (Q-12)
        "active_clients": len(server.client_manager.get_active_clients()),
        "submitted_clients": len(server.submitted_clients),
    }


def test_single_client_submit_advances_immediately(make):
    server = make()
    current = server.get_state()
    reg = server.register_client("client-a")
    assert (reg["start_day"], reg["start_slot"]) == (current["day"], current["slot"])

    result = submit(server, "client-a")
    assert result["advanced"] is True
    assert result["id"] != current["round_id"]


def test_two_clients_require_barrier_before_advancing(make):
    server = make()
    current = server.get_state()
    server.register_client("client-a")
    server.register_client("client-b")

    submit_a = submit(server, "client-a")
    assert submit_a["advanced"] is False
    assert server.get_state()["round_id"] == current["round_id"]

    submit_b = submit(server, "client-b")
    assert submit_b["advanced"] is True
    assert submit_b["id"] != current["round_id"]


def test_completed_client_does_not_block_barrier(make):
    server = make()
    server.register_client("client-a")
    server.register_client("client-b")

    assert server.complete_client("client-b") is True

    assert submit(server, "client-a")["advanced"] is True


def test_remaining_client_continues_after_other_client_completes(make):
    server = make()
    server.register_client("client-a")
    server.register_client("client-b")

    assert submit(server, "client-a")["advanced"] is False
    submit_b = submit(server, "client-b")
    assert submit_b["advanced"] is True
    assert submit_b["round"] == 1

    submit_a = submit(server, "client-a")
    assert submit_a["advanced"] is False
    assert submit_a["round"] == 1
    assert submit_a["active_clients"] == 2
    assert submit_a["submitted_clients"] == 1

    before = server.current_round_id
    assert server.complete_client("client-b") is True
    assert server.current_round_id != before  # complete_client released the barrier
    state = server.get_state()
    assert state["slot"] - 1 == 2
    assert len(server.client_manager.get_active_clients()) == 1

    submit_a = submit(server, "client-a")
    assert submit_a["advanced"] is True
    assert submit_a["round"] == 3
    assert submit_a["active_clients"] == 1


def test_stale_client_is_removed_from_blocking_set(make):
    server = make(timeout=0.05)
    server.register_client("client-a")
    server.register_client("client-b")

    time.sleep(0.08)
    assert server.heartbeat("client-a") is True

    assert submit(server, "client-a")["advanced"] is True


def test_polling_the_clock_advances_when_the_missing_client_goes_stale(make):
    """A client that was killed never submits: once it is stale the clients that already submitted, which only poll
    the clock (``get_instruction``), must be released."""
    server = make(timeout=0.05)
    current = server.get_state()
    server.register_client("dead")
    server.register_client("alive")
    assert submit(server, "alive")["advanced"] is False
    assert server.get_state()["round_id"] == current["round_id"]

    time.sleep(0.08)
    server.heartbeat("alive")
    server.get_instruction("alive")  # the poll of the waiting client
    assert server.get_state()["round_id"] != current["round_id"]
