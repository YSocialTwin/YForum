"""F9: the /memory/* routes as a service: write policies (cold start, scaffold filter), retrieval, indexing."""

import logging

import pytest

from tests.support.mini_forum import MiniForum
from YForum.YServer.memory_embedding import FakeEmbeddingProvider
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit

RUN = "run-1"


@pytest.fixture
def world(sqlite_engine):
    forum = MiniForum(sqlite_engine)
    users = [forum.user(f"u{i}") for i in range(3)]
    posts = [forum.post(users[0], forum.round()) for _ in range(2)]
    services = build_services(
        sqlite_engine, ServiceConfig(memory_indexer=False), logging.getLogger("t")
    )
    return forum, users, posts, services.memory_service, services


def event(users, **extra):
    body = {
        "run_id": RUN,
        "round_id": 1,
        "actor_user_id": users[0],
        "event_type": "comment",
        "event_text": "I argued about climate policy with someone",
        "target_user_id": users[1],
    }
    body.update(extra)
    return body


def test_event_needs_run_actor_round_and_a_valid_type(world):
    _, users, _, svc, _ = world
    for bad in (
        {"run_id": ""},
        {"round_id": None},
        {"actor_user_id": "nope"},
        {"event_type": "share"},
    ):
        with pytest.raises(InvalidRequest) as err:
            svc.event(event(users, **bad))
        assert err.value.status == 400 and err.value.body["status"] == 400


def test_cold_start_window_imprints_then_decays(world):
    _, users, _, svc, _ = world
    out = [
        svc.event(event(users, round_id=i, event_text=f"event number {i}", cold_start_window=2))
        for i in range(1, 5)
    ]
    assert [o["cold_start"] for o in out] == [True, True, False, False]
    assert [o["cold_start_decay_level"] for o in out] == [0, 0, 1, 2]
    assert out[2]["cold_start_importance_cap"] == pytest.approx(0.62)
    assert out[3]["cold_start_importance_cap"] == pytest.approx(0.54)
    assert [o["interaction_event_count"] for o in out] == [1, 2, 3, 4]
    items = svc.search(
        {"run_id": RUN, "agent_user_id": users[0], "query_text": "event number", "k": 10}
    )["items"]
    first = [i for i in items if i["text"] in ("event number 1", "event number 2")]
    assert all(i["importance"] <= 0.54 + 1e-9 for i in first)  # capped by the latest decay level


def test_scaffold_text_is_refused_with_422(world):
    _, users, _, svc, _ = world
    with pytest.raises(InvalidRequest) as err:
        svc.item_upsert(
            {
                "run_id": RUN,
                "agent_user_id": users[0],
                "item_type": "reflection",
                "text": "memory context",
            }
        )
    assert err.value.status == 422 and err.value.body["field"] == "text"
    # an event whose text is scaffold gets the normalised text instead (as the reference does), never the scaffold
    svc.event(event(users, event_text="Memory tier A: be nice"))
    stored = svc.events_recent({"run_id": RUN})["events"][0]["event_text"]
    assert stored.startswith("comment event | actor:") and "tier" not in stored


def test_event_text_is_built_when_missing_and_importance_estimated(world):
    _, users, _, svc, _ = world
    out = svc.event(event(users, event_text="", relation_label="hostile", salient_claim="x"))
    ctx = svc.events_recent({"run_id": RUN})["events"]
    assert ctx[0]["event_text"].startswith("comment event | actor:")
    assert out["cold_start"] and ctx[0]["importance"] == pytest.approx(0.45 + 0.20 + 0.05)


def test_search_is_lexical_without_embeddings_and_semantic_with_them(world):
    _, users, _, svc, services = world
    svc.event(event(users, event_text="discussion about dungeons and dragons campaigns"))
    svc.event(event(users, round_id=2, event_text="a recipe for tomato soup"))
    query = {"run_id": RUN, "agent_user_id": users[0], "query_text": "DnD campaign"}
    lexical = svc.search(query)
    assert lexical["retrieval_meta"]["fallback_channel_used"] == "lexical"
    assert lexical["retrieval_meta"]["embedding_degraded"] is True
    assert "d&d" in lexical["retrieval_meta"]["query_variants"]
    assert lexical["items"][0]["text"].startswith("discussion about dungeons")
    svc.set_embedder(FakeEmbeddingProvider())
    assert svc.indexer.run_once() == 2
    semantic = svc.search(dict(query, query_text="dungeons and dragons campaigns"))
    meta = semantic["retrieval_meta"]
    assert (
        meta["fallback_channel_used"] == "semantic"
        and meta["embedding_status_summary"]["ready"] == 2
    )
    assert semantic["items"][0]["text"].startswith("discussion about dungeons")


def test_indexer_marks_failed_without_a_model_and_empty_text(world):
    _, users, _, svc, _ = world
    svc.event(event(users, event_text="something to remember"))
    assert svc.indexer.run_once() == 1  # no provider configured: failed
    meta = svc.search({"run_id": RUN, "agent_user_id": users[0], "query_text": "remember"})
    assert meta["retrieval_meta"]["embedding_status_summary"] == {
        "ready": 0,
        "pending": 0,
        "failed": 1,
        "query_embedding_available": False,
    }


def test_recency_decays_by_round(world):
    _, users, _, svc, _ = world
    svc.event(event(users, round_id=1, event_text="the same words here", importance=0.5))
    svc.event(event(users, round_id=100, event_text="the same words here", importance=0.5))
    items = svc.search(
        {"run_id": RUN, "agent_user_id": users[0], "query_text": "same words here", "round_id": 100}
    )["items"]
    assert items[0]["round_id"] == 100 and items[0]["recency"] > items[1]["recency"]
    assert items[1]["recency"] == pytest.approx(2 ** (-99 / 96))


def test_cards_digest_and_context(world):
    _, users, posts, svc, _ = world
    svc.event(event(users, relation_label="helpful", thread_root_id=posts[0]))
    svc.social_upsert(
        {
            "run_id": RUN,
            "agent_user_id": users[0],
            "other_user_id": users[1],
            "affinity": 0.4,
            "summary_text": "friendly",
            "evidence_tail": [{"salient_claim": "c"}],
            "event_count": 3,
        }
    )
    svc.thread_upsert(
        {
            "run_id": RUN,
            "agent_user_id": users[0],
            "thread_root_id": posts[0],
            "gist_text": "gist",
            "my_role": "Replier",
        }
    )
    with pytest.raises(InvalidRequest) as err:
        svc.community_get({"run_id": RUN})
    assert err.value.status == 404
    svc.community_update({"run_id": RUN, "round_id": 3, "digest_text": "d", "norms": ["be kind"]})
    svc.community_update(
        {"run_id": RUN, "round_id": 4, "memes": "memory pack", "top_topics": ["a"]}
    )
    digest = svc.community_get({"run_id": RUN})
    assert digest["round_id"] == 4 and digest["digest_text"] == "d" and digest["memes"] is None
    ctx = svc.get_context(
        {
            "run_id": RUN,
            "agent_user_id": users[0],
            "other_user_id": users[1],
            "thread_root_id": posts[0],
        }
    )
    assert ctx["social_card"]["affinity"] == 0.4 and ctx["social_card"]["other_username"] == "u1"
    assert ctx["thread_card"]["my_role"] == "replier"
    assert ctx["recent_pair_events"][0]["relation_label"] == "helpful"
    assert ctx["community_digest"]["round_id"] == 4
    assert svc.reset({"run_id": RUN}) == {"status": 200}
    assert svc.events_recent({"run_id": RUN})["events"] == []


def test_get_context_with_other_user_replicates_the_reference_defect_on_demand(sqlite_engine):
    forum = MiniForum(sqlite_engine)
    a, b = forum.user("a"), forum.user("b")
    cfg = ServiceConfig(memory_indexer=False, extra={"memory_reference_get_context_500": True})
    svc = build_services(sqlite_engine, cfg, logging.getLogger("t")).memory_service
    assert svc.get_context({"run_id": RUN, "agent_user_id": a})["social_card"] is None
    with pytest.raises(InvalidRequest) as err:
        svc.get_context({"run_id": RUN, "agent_user_id": a, "other_user_id": b})
    assert err.value.status == 500


def test_decision_log_strips_reserved_keys(world, caplog):
    _, _, _, _, services = world
    with caplog.at_level(logging.INFO, logger="YForum.agent_decision"):
        assert services.decision_log_service.log_agent_decision(
            {"decision": "vote", "path": "/x", "day": 1, "tid": 3}
        ) == {"status": 200}
        assert services.decision_log_service.log_agent_decision(["a", "list"]) == {"status": 200}
        assert services.decision_log_service.log_agent_decision(None) == {"status": 200}
    record = [r for r in caplog.records if getattr(r, "decision", None) == "vote"][0]
    assert not hasattr(record, "path") and record.tid == 3
