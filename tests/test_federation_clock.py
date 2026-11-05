"""Federated clock hooks of the forum server (F2.4 of the reference). The gate is replaced by a stub: no coordinator, no network.

Port of ``YServerReddit/tests/federation_clock_impl.py``: the barrier asks the gate before the round advances, the opening is
reported after, the day boundary uses the numbering of the rounds table (base 0), the end of the run is reported once.
"""

import pytest

from tests.support import federation_sdk
from tests.support.federation_host import DB
from YForum.YServer.server import ForumServerCore

pytestmark = pytest.mark.unit


class StubGate:
    def __init__(self):
        self.allowed = True
        self.calls = []

    def on_barrier_ready(self, local_round):
        self.calls.append(("barrier", tuple(local_round)))
        return self.allowed

    def on_round_opened(self, local_round):
        self.calls.append(("opened", tuple(local_round)))

    def on_finished(self):
        self.calls.append(("finished",))

    def start(self, local_round):
        self.calls.append(("start", tuple(local_round)))


@pytest.fixture()
def server(tmp_path):
    return ForumServerCore(
        DB, str(tmp_path), 1, "srv", 60, {"seed": 3, "simulation": {"num_slots_per_day": 24}}
    )


@pytest.fixture()
def gate(server):
    g = StubGate()
    server._federation_gate = g
    return g


def submit(server, client="a"):
    server.submit_actions(client, [])


def test_standalone_by_default(server):
    assert server._federation_gate is None and server._federation_adapter is None


def test_gate_holds_the_round_and_the_next_poll_releases_it(server, gate):
    server.register_client("a", 5)
    start = server.current_round_id
    gate.allowed = False
    submit(server)
    assert gate.calls == [("barrier", (0, 0))]
    assert server.current_round_id == start  # held
    server.get_instruction("a")  # a poll while the gate is closed: still held
    assert server.current_round_id == start
    gate.allowed = True
    server.get_instruction("a")  # the poll retries the advance
    assert server.current_round_id != start and (server.day, server.slot) == (1, 2)
    assert ("opened", (0, 1)) in gate.calls


def test_open_gate_advances_at_once_and_reports_the_new_round(server, gate):
    server.register_client("a", 5)
    start = server.current_round_id
    submit(server)
    assert server.current_round_id != start
    assert gate.calls == [("barrier", (0, 0)), ("opened", (0, 1))]


def test_day_boundary_is_reported_in_the_runtime_numbering(server, gate):
    server.register_client("a", 5)
    for _ in range(24):
        submit(server)
    assert gate.calls[-2:] == [("barrier", (0, 23)), ("opened", (1, 0))]


def test_barrier_not_asked_while_local_clients_are_missing(server, gate):
    server.register_client("a", 5)
    server.register_client("b", 5)
    submit(server, "a")
    assert gate.calls == []  # the local barrier comes first (step 1 of the tick)


def test_end_of_run_is_reported_once_all_clients_completed(server, gate):
    server.register_client("a", 5)
    server.register_client("b", 5)
    server.complete_client("a")
    assert ("finished",) not in gate.calls
    server.complete_client("b")
    assert ("finished",) in gate.calls


def test_build_gate_is_a_noop_without_the_section(server):
    from YForum.YServer.federation import build_gate

    assert build_gate(server, {}) is None
    assert build_gate(server, {"federation": {"enabled": False, "member": "x"}}) is None
    assert server._federation_gate is None


def test_safe_gate_swallows_opening_errors():
    from YForum.YServer.federation.gate import SafeGate

    class Broken(StubGate):
        def on_round_opened(self, r):
            raise RuntimeError("coordinator down")

        def on_finished(self):
            raise RuntimeError("coordinator down")

    safe = SafeGate(Broken())
    safe.on_round_opened((0, 1))  # logged, not raised
    safe.on_finished()
    assert safe.on_barrier_ready((0, 0)) is True
    safe.start((0, 0))
    assert safe.gate.calls[-1] == ("start", (0, 0))


def test_adapter_clock_and_conformance(server):
    federation_sdk.require()
    from ysocial_federation.testing.conformance import CHECKS, ConformanceCase

    from YForum.YServer.federation.adapter import YForumAdapter

    case = ConformanceCase(
        lambda: YForumAdapter("forum", 1, host=server),
        (0, 0),
        lambda r: (r[0], r[1] + 1) if r[1] < 23 else (r[0] + 1, 0),
        "forum",
        1,
    )
    for name in (
        "platform",
        "first_round_is_tick_zero",
        "consecutive_ticks",
    ):  # the clock part; the whole suite runs in test_federation_bus.py
        CHECKS[name](case)
