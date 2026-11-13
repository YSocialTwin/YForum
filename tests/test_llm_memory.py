"""Agent memory, decision log and proactive affect in the language-model agent (F9).

The reference methods are copied (``reference_methods.py``); what is YForum's is the plumbing: the memory writes are
actions of the batch (``MEMORY_WRITE``), the reads go through the server link, ids are UUID strings, every client
process of an experiment shares one run id.
"""

import logging

import pytest

from tests.support.llm_run import world
from YForum.YClient.llm import direct

pytestmark = pytest.mark.integration

ON = dict(
    memory_enabled=True,
    proactive_affect_enabled=True,
    decision_logging_enabled=True,
    memory_run_id="t-run",
)


@pytest.fixture(autouse=True)
def _restore_backend():
    yield
    direct.set_backend(None)


@pytest.fixture(scope="module")
def on(tmp_path_factory):
    log = logging.getLogger("YForum.agent_decision")
    lines = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(record)

    handler = Keep(level=logging.INFO)
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    from tests.support.client_stub import LocalRun
    from tests.support.llm_run import llm_client_config

    folder = tmp_path_factory.mktemp("memon")
    config = llm_client_config(simulation={"starting_agents": 40}, agents=ON)
    run = LocalRun(folder, config).start().run_days(2)
    yield run, lines
    log.removeHandler(handler)


def test_events_cards_and_items_are_written_for_the_run(on):
    run, _ = on
    assert run.sql("select count(*) from memory_interaction_events")[0][0] > 0
    assert run.sql("select count(*) from memory_items")[0][0] > 0
    assert run.sql("select count(*) from memory_social_cards")[0][0] > 0
    assert {r[0] for r in run.sql("select distinct run_id from memory_interaction_events")} == {
        "t-run"
    }


def test_memory_rows_name_forum_users_by_their_ids(on):
    run, _ = on
    users = {r[0] for r in run.sql("select id from user_mgmt")}
    actors = {r[0] for r in run.sql("select distinct actor_user_id from memory_interaction_events")}
    assert actors and actors <= users
    posts = {r[0] for r in run.sql("select id from post")}
    roots = {
        r[0]
        for r in run.sql(
            "select distinct thread_root_id from memory_interaction_events where thread_root_id is not null"
        )
    }
    assert roots <= posts


def test_the_cold_start_window_imprints_the_first_events(on):
    run, _ = on
    rows = run.sql(
        "select actor_user_id, min(importance) from memory_interaction_events group by actor_user_id"
    )
    assert rows and all(importance >= 0.25 for _, importance in rows)


def test_decisions_are_logged(on):
    _, lines = on
    assert lines, "no agent_decision line was logged"


def test_memory_can_be_read_back_through_the_link(on):
    run, _ = on
    agent = run.simulator.roster[0]
    events = run.link.call("memory_events_recent", {"run_id": "t-run", "limit": 5})
    assert events["status"] == 200 and events["events"]
    ctx = run.link.call(
        "memory_get_context",
        {"run_id": "t-run", "agent_user_id": events["events"][0]["actor_user_id"]},
    )
    assert ctx["status"] == 200 and "community_digest" in ctx
    assert agent.memory_run_id == "t-run"


def test_with_memory_off_nothing_is_written(tmp_path):
    run = world(tmp_path, agents=30, days=1)
    assert run.sql("select count(*) from memory_interaction_events")[0][0] == 0
    assert run.sql("select count(*) from memory_items")[0][0] == 0
