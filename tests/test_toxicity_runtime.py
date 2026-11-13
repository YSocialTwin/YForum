"""Toxicity at run time: flags, scorer cache, fallback without a model, the annotation pool and its ordered writes.

Ported from YServerReddit ``tests/test_toxicity_runtime.py`` (the cases that do not depend on the Flask application:
the flags default to false, a disabled toxicity skips the model, the Detoxify scorer is created once, the flag reaches
the configuration); the source-text checks of the reference (the routes call the helpers) become checks of the
services; the cases for the pool, the ordered writes and the fallback are new.
"""

import logging
import sys
import threading
import time

import pytest

from tests.test_post_service import TID, user_payload
from YForum.YServer.annotation import textual_data
from YForum.YServer.annotation.pool import AnnotationService
from YForum.YServer.service_factory import ServiceConfig, build_services

pytestmark = pytest.mark.unit


def test_should_annotate_toxicity_defaults_false():
    assert textual_data.should_annotate_toxicity({}) is False
    assert textual_data.should_annotate_toxicity({"toxicity_annotation": False}) is False
    assert textual_data.should_annotate_toxicity({"toxicity_annotation": True}) is True


def test_should_annotate_sentiment_and_emotions_default_false():
    assert textual_data.should_annotate_sentiment({}) is False
    assert textual_data.should_annotate_sentiment({"sentiment_annotation": True}) is True
    assert textual_data.should_annotate_emotions({}) is False
    assert textual_data.should_annotate_emotions({"emotion_annotation": True}) is True


def test_toxicity_disabled_skips_detoxify(monkeypatch):
    called = {"detoxify": 0, "persist": 0}

    def _fake_detoxify(_text):
        called["detoxify"] += 1
        return {"toxicity": 0.1}

    monkeypatch.setattr(textual_data, "_detoxify_scores", _fake_detoxify)

    textual_data.toxicity("hello", None, 1, lambda row: called.update(persist=1), enabled=False)

    assert called == {"detoxify": 0, "persist": 0}


def test_detoxify_scorer_is_cached(monkeypatch):
    created = {"count": 0}

    class _FakeDetoxify:
        def __init__(self, _name):
            created["count"] += 1

        def predict(self, _text):
            return {"toxicity": 0.2}

    monkeypatch.setattr(textual_data, "_DETOXIFY_SCORER", None)
    monkeypatch.setitem(sys.modules, "detoxify", type("_M", (), {"Detoxify": _FakeDetoxify})())

    first = textual_data._detoxify_scores("one")
    second = textual_data._detoxify_scores("two")

    assert first["toxicity"] == 0.2
    assert second["toxicity"] == 0.2
    assert created["count"] == 1


def test_a_missing_model_leaves_the_text_without_a_row(monkeypatch):
    """The reference prints the error and writes nothing: the request does not fail."""
    monkeypatch.setattr(textual_data, "_DETOXIFY_SCORER", None)
    monkeypatch.setitem(sys.modules, "detoxify", None)  # import raises ImportError
    rows = []
    textual_data.toxicity("hello", None, "p1", rows.append)
    assert rows == []


def test_the_row_columns_follow_the_reference_mapping():
    detoxify = {
        "toxicity": 0.9,
        "obscene": 0.4,
        "sexual_explicit": 0.1,
        "insult": 0.3,
        "threat": 0.2,
        "identity_attack": 0.05,
        "FLIRTATION": 0.0,
    }
    values = textual_data.toxicity_values(detoxify)
    assert values["profanity"] == 0.4 and values["sexually_explicit"] == 0.1
    assert (
        values["severe_toxicity"] == 0.0
    )  # absent key: 0 (_detoxify_scores fills it from toxicity first)
    perspective = {
        "TOXICITY": [0.7],
        "PROFANITY": 0.6,
        "FLIRTATION": 0.2,
        "SEXUALLY_EXPLICIT": "0.3",
    }
    values = textual_data.toxicity_values(perspective)
    assert values["toxicity"] == 0.7 and values["profanity"] == 0.6
    assert values["flirtation"] == 0.2 and values["sexually_explicit"] == 0.3


def test_the_flag_reaches_the_service_configuration():
    config = ServiceConfig.from_simulation({"simulation": {"toxicity_annotation": True}})
    assert config.toxicity_annotation is True
    assert ServiceConfig.from_simulation({}).toxicity_annotation is False


# ---------------------------------------------------------------------------------------------------------------
# the pool
# ---------------------------------------------------------------------------------------------------------------


def _slow_scorer(text, _key):
    time.sleep(0.02 if text.endswith("a") else 0.001)  # the first texts finish last
    return {"toxicity": float(len(text)), "profanity": 0.0}


def test_rows_are_written_in_submission_order_whatever_the_workers_do():
    rows = []
    pool = AnnotationService(True, rows.append, workers=4, queue_size=64, scorer=_slow_scorer)
    texts = [f"text {i}{'a' if i % 2 == 0 else 'b'}" for i in range(20)]
    for i, text in enumerate(texts):
        pool.submit_toxicity(f"p{i}", text)
    assert pool.drain() == 20
    assert [row["post_id"] for row in rows] == [f"p{i}" for i in range(20)]
    pool.close()


def test_a_full_queue_writes_the_oldest_results_first():
    rows = []
    pool = AnnotationService(True, rows.append, workers=2, queue_size=3, scorer=_slow_scorer)
    for i in range(10):
        pool.submit_toxicity(f"p{i}", f"t{i}")
        assert pool.pending() <= 3
    assert len(rows) == 7  # 10 submitted, 3 still in flight
    pool.drain()
    assert [row["post_id"] for row in rows] == [f"p{i}" for i in range(10)]
    pool.close()


def test_a_text_the_model_cannot_score_has_no_row():
    rows = []
    pool = AnnotationService(True, rows.append, workers=2, scorer=lambda t, k: None)
    pool.submit_toxicity("p1", "hello")
    pool.drain()
    assert rows == [] and pool.skipped == 1


def test_synchronous_and_pooled_runs_write_the_same_rows():
    def run(workers):
        rows = []
        pool = AnnotationService(True, rows.append, workers=workers, scorer=_slow_scorer)
        for i in range(12):
            pool.submit_toxicity(f"p{i}", f"t{i}a")
        pool.drain()
        pool.close()
        return rows

    assert run(0) == run(3)


def test_the_model_is_loaded_once_by_concurrent_workers(monkeypatch):
    created = []

    class _Slow:
        def __init__(self, _name):
            time.sleep(0.05)
            created.append(threading.get_ident())

        def predict(self, _text):
            return {"toxicity": 0.1}

    monkeypatch.setattr(textual_data, "_DETOXIFY_SCORER", None)
    monkeypatch.setitem(sys.modules, "detoxify", type("_M", (), {"Detoxify": _Slow})())
    rows = []
    pool = AnnotationService(True, rows.append, workers=4)
    for i in range(8):
        pool.submit_toxicity(f"p{i}", f"t{i}")
    pool.drain()
    assert len(created) == 1 and len(rows) == 8
    pool.close()


# ---------------------------------------------------------------------------------------------------------------
# the services write the rows (post and comment), the barrier waits
# ---------------------------------------------------------------------------------------------------------------


def _toxicity_rows(engine):
    from sqlalchemy import text

    with engine.connect() as con:
        return con.execute(text("select post_id, toxicity from post_toxicity order by rowid")).all()


def test_posts_and_comments_get_a_toxicity_row_when_the_flag_is_on(sqlite_engine):
    services = build_services(
        sqlite_engine, ServiceConfig(toxicity_annotation=True), logging.getLogger("t")
    )
    services.annotator._scorer = lambda text, key: {"toxicity": 0.5}
    author = services.user_service.register(user_payload("u1"))["id"]
    pid = services.post_service.create_post({"user_id": author, "tweet": "a post", "tid": TID})[
        "post_id"
    ]
    cid = services.post_service.create_comment(
        {"user_id": author, "post_id": pid, "text": "a comment", "tid": TID}
    )["comment_id"]
    services.annotator.drain()
    assert [row[0] for row in _toxicity_rows(sqlite_engine)] == [pid, cid]


def test_no_toxicity_row_when_the_flag_is_off(sqlite_engine):
    services = build_services(sqlite_engine, ServiceConfig(), logging.getLogger("t"))
    author = services.user_service.register(user_payload("u1"))["id"]
    services.post_service.create_post({"user_id": author, "tweet": "a post", "tid": TID})
    services.annotator.drain()
    assert _toxicity_rows(sqlite_engine) == []
