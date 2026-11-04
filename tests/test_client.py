"""The client loop against a fake server (no Ray): registration, slots, heartbeats, completion."""

import logging
import types

import pytest

import YForum.YClient.client as client_module
from YForum.YClient.classes.ray_models import SimulationInstruction
from YForum.YClient.client import SimulationClient

pytestmark = pytest.mark.unit


class _Call:
    def __init__(self, fn):
        self._fn = fn

    def remote(self, *args, **kwargs):
        return self._fn(*args, **kwargs)


class FakeServer:
    """Plays the orchestrator for one client: PROCEED with the next slot until told otherwise."""

    def __init__(self, slots_per_day=3, wait_first=0, registration=None):
        self.slots_per_day = slots_per_day
        self.wait_first = wait_first
        self.day, self.slot = 1, 1
        self.calls = []
        self.submitted = []
        self._registration = registration
        for name in (
            "register_client",
            "heartbeat",
            "get_instruction",
            "submit_actions",
            "complete_client",
        ):
            setattr(self, name, _Call(getattr(self, f"_{name}")))

    def _register_client(self, client_id, num_days):
        self.calls.append("register_client")
        if self._registration is not None:
            return self._registration
        return {"registered": True, "start_day": 1, "start_slot": 1}

    def _heartbeat(self, client_id):
        self.calls.append("heartbeat")
        return True

    def _get_instruction(self, client_id):
        self.calls.append("get_instruction")
        if self.wait_first > 0:
            self.wait_first -= 1
            return SimulationInstruction(status="WAIT")
        return SimulationInstruction(status="PROCEED", day=self.day, slot=self.slot)

    def _submit_actions(self, client_id, actions):
        self.calls.append("submit_actions")
        self.submitted.append((self.day, self.slot, list(actions)))
        self.slot += 1
        if self.slot > self.slots_per_day:
            self.day, self.slot = self.day + 1, 1

    def _complete_client(self, client_id):
        self.calls.append("complete_client")
        return True


@pytest.fixture(autouse=True)
def _ray_get_is_identity(monkeypatch):
    monkeypatch.setattr(client_module.ray, "get", lambda value: value)


def make(server, **config):
    cfg = {"num_days": 2, "num_slots_per_day": 3, "heartbeat_interval": 5, "poll_interval": 0.001}
    cfg.update(config)
    return SimulationClient(cfg, server, "exp:c1", logging.getLogger("test.client"))


def test_runs_every_slot_of_its_days_with_no_actions_and_completes():
    server = FakeServer()
    summary = make(server).run()
    assert summary["slots_run"] == 6
    assert (summary["start_day"], summary["last_day"], summary["last_slot"]) == (1, 2, 3)
    assert all(actions == [] for _, _, actions in server.submitted)
    assert [(d, s) for d, s, _ in server.submitted] == [
        (1, 1),
        (1, 2),
        (1, 3),
        (2, 1),
        (2, 2),
        (2, 3),
    ]
    assert server.calls[0] == "register_client" and server.calls[-1] == "complete_client"
    assert server.calls.count("complete_client") == 1


def test_waits_politely_when_the_server_says_wait():
    server = FakeServer(wait_first=4)
    make(server, num_days=1).run()
    assert (
        server.calls.count("get_instruction") == 3 + 4 + 1
    )  # 3 slots, 4 waits, the one that ends the run


def test_heartbeats_are_sent_at_registration_and_then_by_interval():
    server = FakeServer()
    make(server, heartbeat_interval=1000).run()
    assert server.calls.count("heartbeat") == 1  # the forced one at registration
    server = FakeServer()
    make(server, heartbeat_interval=1e-9).run()
    assert server.calls.count("heartbeat") > 3


def test_refused_registration_raises():
    server = FakeServer(registration={"registered": False, "start_day": 1, "start_slot": 1})
    with pytest.raises(RuntimeError, match="refused"):
        make(server).run()
    with pytest.raises(RuntimeError, match="failed"):
        make(FakeServer(registration={"nonsense": 1})).run()


def test_a_client_that_fails_does_not_report_completion():
    server = FakeServer()

    def boom(client_id, actions):
        raise ValueError("boom")

    server.submit_actions = types.SimpleNamespace(remote=boom)
    with pytest.raises(ValueError):
        make(server).run()
    assert "complete_client" not in server.calls


def test_progress_records_are_logged_for_the_host_monitor(caplog):
    server = FakeServer()
    logger = logging.getLogger("test.client.records")
    records = []

    class Grab(logging.Handler):
        def emit(self, record):
            records.append(record)

    logger.addHandler(Grab())
    logger.setLevel(logging.INFO)
    cfg = {"num_days": 1, "num_slots_per_day": 3, "poll_interval": 0.001}
    SimulationClient(cfg, server, "exp:c1", logger).run()
    hourly = [r for r in records if getattr(r, "extra_data", {}).get("summary_type") == "hourly"]
    assert len(hourly) == 3
    assert any("Client natural completion reached" in r.getMessage() for r in records)
