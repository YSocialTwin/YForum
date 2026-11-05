"""The client that runs the forum installs the federation and wires it into the slot (the same contract as the reference clients).

Port of ``YClientReddit/tests/test_client_web_federation.py`` (``YClientWeb``): there the web client never called
``federation.install(config)``, so ``post_fields()`` returned {} whatever the configuration said. Here the ``Simulator`` is the
client: it installs the federation with its link, opens the forum share with the agent-action mode, hides the inactive accounts
from the pool, scales the steps of an agent by the attention of the federation and sends the cross-post fields in its posts.
"""

import pytest
from sqlalchemy.orm import Session

from tests.support.client_stub import LocalRun, client_config
from tests.support.federation_client import run_with_adapter
from YForum.YClient import federation

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _off():
    yield
    federation.install({})


def test_the_simulator_installs_the_federation_and_a_post_carries_the_cross_post_fields(tmp_path):
    run, adapter = run_with_adapter(
        tmp_path,
        crosspost_mode="agent_action",
        client_section={"crosspost_propensity": 1.0, "member": "forum"},
    )
    assert federation.enabled() and federation.agent_action()
    adapter.set_destinations(
        {a.user_id: [{"member": "micro", "local_account_id": "9"}] for a in run.simulator.roster}
    )
    adapter.export_outbox(0)
    run.run_days(1)
    assert run.simulator.batch.rejected == 0
    sent = adapter.export_outbox(60)
    assert (
        sent
        and {e.payload_type for e in sent} == {"crosspost.v1"}
        and {e.target_member for e in sent} == {"micro"}
    )
    assert {e.payload["text_excerpt"] for e in sent} <= {
        "sample post"
    }  # the post of the rule-based agent, nothing else leaves


def test_without_a_federation_the_posts_carry_no_cross_post_field_and_the_share_stays_closed(
    tmp_path,
):
    run = LocalRun(tmp_path, client_config(simulation={"starting_agents": 10})).start()
    assert (
        not federation.enabled()
        and federation.post_fields("u", "text") == {}
        and not run.simulator.share_enabled
    )
    run.run_days(1)
    assert run.sql("select count(*) from post")[0][0] > 0


def test_the_agent_action_mode_opens_the_forum_share_and_gives_it_the_default_likelihood(tmp_path):
    run, _ = run_with_adapter(
        tmp_path,
        crosspost_mode="agent_action",
        simulation={"actions_likelihood": {"post": 0.5, "comment": 0.5, "share": 0.0}},
    )
    assert run.simulator.share_enabled and federation.share_allowed()
    assert (
        run.simulator.scheduler.actions_likelihood["SHARE"] > 0
    )  # 0.05 of the reference, after the normalisation
    (tmp_path / "b").mkdir()
    run2, _ = run_with_adapter(
        tmp_path / "b",
        crosspost_mode="coordinator_rule",
        simulation={"actions_likelihood": {"post": 0.5, "share": 0.4}},
    )
    assert (
        not run2.simulator.share_enabled
        and run2.simulator.scheduler.actions_likelihood.get("SHARE", 0.0) == 0.0
    )


def test_the_simulator_has_the_adoption_hook(tmp_path):
    run, _ = run_with_adapter(tmp_path, client_section={"adopt": True})
    assert callable(run.simulator.adopt_federated_account)


def test_an_inactive_account_does_not_act_and_the_attention_scales_the_steps(tmp_path):
    from YForum.YServer.federation.tables import FederationMembership

    run, adapter = run_with_adapter(tmp_path, agents=20)
    hidden = run.simulator.roster[0]
    with Session(run.server.engine) as s:
        s.add(
            FederationMembership(
                user_id=hidden.user_id,
                global_agent_id="g-hidden",
                state="dormant",
                since_tick=0,
                reason="test",
            )
        )
        s.commit()
    run.run_days(1)
    assert (
        run.sql("select count(*) from post where user_id = ?", hidden.user_id)[0][0] == 0
    )  # it never acted
    assert run.sql("select count(*) from post")[0][0] > 0
    # attention 0 for everybody: the agents of the slot take no step
    adapter.apply_attention(1, {a.user_id: 0.0 for a in run.simulator.roster})
    before = run.simulator.batch.sent
    instruction = run.server.get_instruction("c1")
    run.simulator.run_slot(instruction.day, instruction.slot)
    assert run.simulator.batch.sent == before
