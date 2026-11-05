"""Client side of the federation: off by default, hides inactive agents, the agent's cross-post choice, attention, adoption.

Port of ``YClientReddit/tests/test_federation_client.py``. The client reaches the federation methods of the server through
its ``ServerLink`` (a ``StubLink`` with canned answers here, a real server in the adoption tests); account ids are UUID
strings."""

import logging
import random
from types import SimpleNamespace

import pytest

from tests.support.client_stub import LocalRun, StubLink, client_config
from tests.support.federation_client import run_with_adapter
from YForum.YClient import federation

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _off():
    yield
    federation.install({})


def _agents(n=6):
    return [SimpleNamespace(user_id=f"u{i}") for i in range(1, n + 1)]


def _on(inactive, **section):
    link = StubLink(federation_inactive_users={"inactive": inactive})
    federation.install({"federation": dict(enabled=True, seed=3, **section)}, link)
    return link


def test_off_by_default_changes_nothing_draws_nothing_and_calls_nothing():
    link = StubLink()
    federation.install({}, link)
    agents = _agents()
    state = random.getstate()
    assert (
        federation.filter_pool(agents) is agents
        and federation.post_fields() == {}
        and federation.inactive_ids() == set()
    )
    assert random.getstate() == state and not federation.enabled() and link.calls == []
    federation.install({"federation": {"enabled": False, "crosspost_propensity": 1.0}}, link)
    assert (
        federation.post_fields() == {}
        and federation.scale_actions(4, "u1") == 4
        and link.calls == []
    )
    assert federation.adopt_provisioned(object()) == 0 and link.calls == []


def test_inactive_agents_are_left_out_of_the_pool():
    _on(["u2", "u5"])
    agents = _agents()
    assert [a.user_id for a in federation.filter_pool(agents)] == ["u1", "u3", "u4", "u6"]
    _on([])
    assert (
        federation.filter_pool(agents) is agents
    )  # nobody hidden: the same list, same sampling as standalone


def test_the_last_known_list_is_kept_when_the_server_is_unreachable():
    link = _on(["u4"])
    assert federation.inactive_ids() == {"u4"}
    link.answers["federation_inactive_users"] = lambda *a: (_ for _ in ()).throw(OSError("down"))
    assert federation.inactive_ids() == {"u4"}


def test_crosspost_choice_is_a_seeded_draw_with_its_own_generator():
    _on([], crosspost_propensity=0.5)
    state = random.getstate()
    first = [bool(federation.post_fields()) for _ in range(40)]
    assert random.getstate() == state  # the global generator is untouched
    _on([], crosspost_propensity=0.5)
    assert first == [bool(federation.post_fields()) for _ in range(40)] and 0 < sum(first) < 40
    _on([], crosspost_propensity=0.0)
    assert federation.post_fields() == {}
    _on([], crosspost_propensity=1.0)
    assert federation.post_fields() == {"crosspost": True}


def test_attention_multiplier_scales_the_actions_with_its_own_generator():
    answers = {
        "federation_attention": {"multipliers": {"u1": 2.0, "u2": 0.5, "u3": 1.0}},
        "federation_inactive_users": {"inactive": []},
    }
    federation.install({"federation": {"enabled": True, "seed": 3}}, StubLink(**answers))
    state = random.getstate()
    assert federation.scale_actions(3, "u1") == 3  # nothing known yet: unchanged
    federation.filter_pool(_agents())  # reads the multipliers with the pool
    assert (
        federation.scale_actions(3, "u1") == 6
        and federation.scale_actions(3, "u3") == 3
        and federation.scale_actions(3, "u9") == 3
    )
    half = [federation.scale_actions(1, "u2") for _ in range(200)]
    assert set(half) == {0, 1} and 70 < sum(half) < 130  # 1 * 0.5 rounded at random, can be 0
    assert (
        min(federation.scale_actions(1, "u1") for _ in range(20)) == 2
        and random.getstate() == state
    )
    federation.install({"federation": {"enabled": True, "seed": 3}}, StubLink(**answers))
    federation.filter_pool(_agents())
    assert [federation.scale_actions(1, "u2") for _ in range(200)] == half  # reproducible
    federation.install({})
    assert federation.scale_actions(5, "u1") == 5  # federation off: identity


def test_adoption_is_off_unless_configured_and_adopts_each_account_once():
    class Client:
        def __init__(self):
            self.adopted = []

        def adopt_federated_account(self, account):
            self.adopted.append(account["username"])
            return (
                SimpleNamespace(user_id=account["user_id"])
                if account["username"] != "broken"
                else None
            )

    accounts = [
        {"user_id": "id-7", "username": "newcomer"},
        {"user_id": "id-8", "username": "broken"},
    ]
    link = StubLink(
        federation_provisioned={"accounts": accounts}, federation_provisioned_adopted={"ok": True}
    )
    federation.install({"federation": {"enabled": True}}, link)
    c = Client()
    assert (
        federation.adopt_provisioned(c) == 0 and c.adopted == [] and link.calls == []
    )  # no `adopt`: nothing asked
    federation.install({"federation": {"enabled": True, "adopt": True}}, link)
    assert federation.adopt_provisioned(c) == 1 and c.adopted == ["newcomer", "broken"]
    assert link.calls == [
        ("federation_provisioned", ({},)),
        ("federation_provisioned_adopted", ({"user_ids": ["id-7"]},)),
    ]
    federation.adopt_provisioned(c, include_adopted=True)
    assert link.calls[-2] == (
        "federation_provisioned",
        ({"all": 1},),
    )  # a restart lists the accounts adopted before too
    federation.install({})
    assert federation.adopt_provisioned(c) == 0


def test_an_unreachable_server_adopts_nobody_and_raises_nothing():
    link = StubLink(federation_provisioned=lambda *a: (_ for _ in ()).throw(OSError("down")))
    federation.install({"federation": {"enabled": True, "adopt": True}}, link)
    assert federation.adopt_provisioned(SimpleNamespace()) == 0


# -- the simulator against a real server ---------------------------------------------------------------------------------
def _run_with_adapter(tmp_path, **section):
    return run_with_adapter(tmp_path, client_section=section)


def test_the_simulator_loads_the_adopted_account_by_name_without_registering_it_twice(tmp_path):
    run, adapter = _run_with_adapter(tmp_path, adopt=True)
    adapter.provision_accounts(
        [{"global_agent_id": "g9", "username": "newcomer", "interests": ["jazz"]}]
    )
    before = run.sql("select count(*) from user_mgmt")[0][0]
    assert federation.adopt_provisioned(run.simulator) == 1
    agent = [a for a in run.simulator.roster if a.name == "newcomer"][0]
    assert agent.user_id and agent.simulation_client is run.simulator
    assert (
        run.sql("select count(*) from user_mgmt")[0][0] == before
    )  # loaded, never registered again
    assert run.sql("select count(*) from user_mgmt where username = 'newcomer'")[0][0] == 1
    assert adapter.provisioned_accounts() == []  # reported as adopted: not offered again
    assert [a["username"] for a in adapter.provisioned_accounts(include_adopted=True)] == [
        "newcomer"
    ]
    assert (
        run.simulator.adopt_federated_account({"user_id": agent.user_id, "username": "newcomer"})
        is agent
    )
    assert (
        len([a for a in run.simulator.roster if a.name == "newcomer"]) == 1
    )  # offered again: not duplicated


def test_an_adopted_account_acts_from_the_next_slot_and_the_pool_hides_the_inactive(tmp_path):
    run, adapter = _run_with_adapter(tmp_path, adopt=True)
    adapter.provision_accounts([{"global_agent_id": "g9", "username": "newcomer", "interests": []}])
    run.run_days(1)
    assert any(a.name == "newcomer" for a in run.simulator.roster)
    assert run.simulator.batch.rejected == 0
    hidden = run.simulator.roster[0]
    from sqlalchemy.orm import Session

    from YForum.YServer.federation.tables import FederationMembership

    with Session(run.server.engine) as s:
        s.add(
            FederationMembership(
                user_id=hidden.user_id,
                global_agent_id="g1",
                state="dormant",
                since_tick=0,
                reason="test",
            )
        )
        s.commit()
    pool = federation.filter_pool(run.simulator.roster)
    assert hidden not in pool and len(pool) == len(run.simulator.roster) - 1


def test_a_restart_adopts_the_accounts_adopted_before(tmp_path):
    run, adapter = _run_with_adapter(tmp_path, adopt=True)
    adapter.provision_accounts([{"global_agent_id": "g9", "username": "newcomer", "interests": []}])
    federation.adopt_provisioned(run.simulator)
    run.simulator.lifecycle.save_agents(
        run.simulator.agents_file, [a for a in run.simulator.roster if a.name != "newcomer"]
    )
    restarted = LocalRun.__new__(LocalRun)
    restarted.__dict__.update(run.__dict__)
    from YForum.YClient.simulator import Simulator

    restarted.simulator = Simulator(
        run.config, run.link, "c1", logging.getLogger("test"), base_path=run.folder
    )
    restarted.simulator.setup(
        resume=True
    )  # the file does not hold the account: the server lists it again
    assert [a.name for a in restarted.simulator.roster].count("newcomer") == 1


def test_without_a_federation_the_simulator_is_exactly_what_it_was(tmp_path):
    cfg = client_config(simulation={"starting_agents": 20})
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a, b = LocalRun(tmp_path / "a", cfg), LocalRun(tmp_path / "b", cfg)
    a.start().run_days(1)
    b.start().run_days(1)
    assert a.sql("select tweet, user_id is not null from post order by seq") == b.sql(
        "select tweet, user_id is not null from post order by seq"
    )
    assert not federation.enabled() and not federation.share_allowed()
