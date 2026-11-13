"""The orchestrator core without Ray: clock, barrier, heartbeats, logs, resume.

The empty cycle through the real entry points and a real Ray cluster is in ``test_empty_cycle.py``.
"""

import json
import sqlite3
import time
import uuid

import pytest

from YForum.YClient.classes.ray_models import SimulationInstruction
from YForum.YServer.server import ForumServerCore

pytestmark = pytest.mark.unit

DB = {"type": "sqlite", "sqlite": {"filename": "server.db"}}


def make(tmp_path, min_to_start=1, slots=3, timeout=60, **extra):
    sim = {"seed": 5, "simulation": {"num_slots_per_day": slots}, **extra}
    return ForumServerCore(DB, str(tmp_path), min_to_start, "srv", timeout, sim)


def rounds(tmp_path):
    with sqlite3.connect(tmp_path / "server.db") as db:
        return db.execute("select day, hour from rounds order by day, hour").fetchall()


def test_new_server_starts_at_day_1_slot_1(tmp_path):
    server = make(tmp_path)
    assert server.is_ready() is True
    state = server.get_state()
    assert (state["day"], state["slot"]) == (1, 1)
    assert str(uuid.UUID(state["round_id"])) == state["round_id"]  # D-1: string ids
    assert rounds(tmp_path) == [(0, 0)]  # stored from 0 (Q-12 = B), the clock counts from 1


def test_clients_wait_until_min_to_start_are_registered(tmp_path):
    server = make(tmp_path, min_to_start=2)
    server.register_client("a", 1)
    assert server.get_instruction("a") == SimulationInstruction(status="WAIT")
    server.register_client("b", 1)
    assert server.get_instruction("a") == SimulationInstruction(status="PROCEED", day=1, slot=1)


def test_registration_tells_where_the_simulation_is(tmp_path):
    reply = make(tmp_path).register_client("a", 2)
    assert reply == {"registered": True, "start_day": 1, "start_slot": 1}


def test_barrier_advances_only_when_every_client_submitted(tmp_path):
    server = make(tmp_path, min_to_start=2)
    server.register_client("a", 1)
    server.register_client("b", 1)
    server.submit_actions("a", [])
    assert (server.day, server.slot) == (1, 1)
    assert server.get_instruction("a").status == "WAIT"  # a already submitted
    server.submit_actions("b", [])
    assert (server.day, server.slot) == (1, 2)
    assert server.get_instruction("a") == SimulationInstruction(status="PROCEED", day=1, slot=2)


def test_day_rolls_over_after_the_last_slot(tmp_path):
    server = make(tmp_path, slots=3)
    server.register_client("a", 1)
    for _ in range(3):
        server.submit_actions("a", [])
    assert (server.day, server.slot) == (2, 1)
    assert rounds(tmp_path) == [(0, 0), (0, 1), (0, 2), (1, 0)]


def test_completed_client_stops_blocking_the_barrier(tmp_path):
    server = make(tmp_path, min_to_start=1)
    server.register_client("a", 1)
    server.register_client("b", 1)
    server.submit_actions("a", [])
    assert server.complete_client("b") is True  # b leaves: a alone is enough
    assert (server.day, server.slot) == (1, 2)


def test_stale_client_is_dropped_from_the_barrier(tmp_path):
    server = make(tmp_path, timeout=1)
    server.register_client("a", 1)
    server.register_client("b", 1)
    server.client_manager.last_heartbeat["b"] = time.time() - 10
    server.submit_actions("a", [])
    server.get_instruction("a")  # asks the manager to look for stale clients
    server._check_barrier_and_advance()
    assert (server.day, server.slot) == (1, 2)


def test_heartbeat_and_deregister(tmp_path):
    server = make(tmp_path)
    assert server.heartbeat("ghost") is False
    server.register_client("a", 1)
    assert server.heartbeat("a") is True
    assert server.deregister_client("a") is True
    assert server.get_state()["registered_clients"] == []


def test_an_action_that_cannot_be_carried_out_is_counted_as_rejected(tmp_path):
    server = make(tmp_path)
    server.register_client("a", 1)
    server.submit_actions("a", [{"action_type": "POST"}])
    log = (tmp_path / "logs" / "srv_actor.log").read_text()
    assert '"accepted": 0' in log and '"rejected": 1' in log
    assert (server.day, server.slot) == (1, 2)  # the client's turn still counts


def test_every_request_is_logged_as_json(tmp_path):
    server = make(tmp_path)
    server.register_client("a", 1)
    server.heartbeat("a")
    entries = [
        json.loads(line)
        for line in (tmp_path / "logs" / "_server.log").read_text().splitlines()
        if line.strip()
    ]
    assert [e["path"] for e in entries] == ["register_client", "heartbeat"]
    assert all(e["status_code"] == 200 and e["client_name"] == "a" for e in entries)


def test_logs_can_be_switched_off(tmp_path):
    server = make(tmp_path, logging={"enable_actor_log": False, "enable_request_log": False})
    server.register_client("a", 1)
    assert not (tmp_path / "logs" / "srv_actor.log").exists()
    assert not (tmp_path / "logs" / "_server.log").exists()


def test_restart_resumes_from_the_persisted_round_with_fresh_ids(tmp_path):
    first = make(tmp_path)
    first.register_client("a", 1)
    first.submit_actions("a", [])
    first.submit_actions("a", [])
    second = make(tmp_path)
    assert (second.day, second.slot) == (first.day, first.slot)
    second.register_client("a", 1)
    second.submit_actions("a", [])
    ids = [r[0] for r in sqlite3.connect(tmp_path / "server.db").execute("select id from rounds")]
    assert len(ids) == len(set(ids)) == 4


def test_a_client_that_finished_still_counts_for_min_to_start(tmp_path):
    """Found by the 3-client ray test (Q-11): the last client to ask must still be told the final day.

    With min_to_start equal to the number of clients, the first client that completed made the others see
    "too few active clients" and WAIT for ever, if they had not yet asked for the instruction after the last slot.
    """
    server = make(tmp_path, min_to_start=2, slots=2)
    server.register_client("a", 1)
    server.register_client("b", 1)
    for _ in range(2):
        server.submit_actions("a", [])
        server.submit_actions("b", [])
    assert server.get_instruction("a") == SimulationInstruction(status="PROCEED", day=2, slot=1)
    server.complete_client("a")  # a saw day 2 >= its last day and finished
    assert server.get_instruction("b") == SimulationInstruction(status="PROCEED", day=2, slot=1)


def test_a_finished_client_that_registers_again_is_an_active_client(tmp_path):
    server = make(tmp_path, min_to_start=2, slots=2)
    server.register_client("a", 1)
    server.register_client("b", 1)
    server.complete_client("a")
    server.complete_client("b")
    server.register_client("a", 1)  # a resumes: one active client plus b, which finished
    assert server.get_instruction("a").status == "PROCEED"
    server.deregister_client("b")  # b is gone for good: now a is alone and the minimum is not met
    assert server.get_instruction("a").status == "WAIT"


def test_a_stale_client_still_does_not_count_for_min_to_start(tmp_path):
    """The reference behaviour for a crashed client is kept: the others pause."""
    server = make(tmp_path, min_to_start=2, timeout=1)
    server.register_client("a", 1)
    server.register_client("b", 1)
    server.client_manager.last_heartbeat["b"] = time.time() - 10
    assert server.get_instruction("a").status == "WAIT"


def test_rounds_are_stored_from_zero_with_seq_from_one_and_the_clock_resumes_from_them(tmp_path):
    """Q-12 = B: the table is written like the reference (day 0, hour 0 first); the clock and ``seq`` count from 1."""
    server = make(tmp_path, slots=3)
    server.register_client("a", 1)
    for _ in range(4):
        server.submit_actions("a", [])
    assert (server.day, server.slot) == (2, 2)
    with sqlite3.connect(tmp_path / "server.db") as db:
        stored = db.execute("select day, hour, seq from rounds order by seq").fetchall()
    assert stored == [(0, 0, 1), (0, 1, 2), (0, 2, 3), (1, 0, 4), (1, 1, 5)]
    adapter = server.database.adapter
    assert adapter.get_latest_round()["day"] == 2 and adapter.get_latest_round()["hour"] == 2
    assert adapter.get_round_info(server.round_manager.current_round_id) == {"day": 2, "hour": 2}
    assert adapter.get_or_create_round(1, 1) == adapter.get_or_create_round(
        1, 1
    )  # the first round, no new row
    with sqlite3.connect(tmp_path / "server.db") as db:
        assert db.execute("select count(*) from rounds").fetchone() == (5,)
