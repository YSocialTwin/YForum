"""Write path of the annotations against the reference server: the same posts and comments, the same rows.

The reference (YServerReddit, run through ``tools/ref_oracle_worker.py`` with the annotation flags on) and YForum
(services over the converted database) receive the same ``/post`` and ``/comment`` payloads, as the reference client
builds them (hashtags and mentions extracted by the copied client method, one topic per post, emotion labels). Then the
rows the annotations left are compared one by one: the final text, ``post_sentiment`` (the four VADER scores, the flags,
``sentiment_parent``), ``post_topics``, ``post_emotions``, ``post_hashtags``, ``mentions``, and the answers of
``/get_sentiment``. Texts are unique, so a row is identified by its text and its topic or tag.
"""

import json
import random
import sqlite3
import uuid
from pathlib import Path

import pytest

from tests.support.differential import NAMESPACE, ReferenceBackend, YForumBackend, reference_root
from tests.support.synth_forum import generate
from YForum.YClient.llm_agent.reference_methods import Agent
from YForum.YServer.annotation import textual_data
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.integration

EMOTIONS = ["joy", "anger", "fear", "trust", "sadness", "optimism", "surprise", "love"]
WORDS_EN = [
    "I really love this idea, great work!",
    "This is terrible and I hate how it was handled.",
    "Not sure about it, maybe fine.",
    "What a wonderful day for the community",
    "Honestly the worst take I have seen this week...",
    "Neutral statement about the schedule of the meeting",
    "Non mi piace per niente, pessima scelta",
    "Che bella notizia, sono felicissimo!",
]


def _texts(rnd, users, tags, count, tag):
    out = []
    for i in range(count):
        parts = [rnd.choice(WORDS_EN), f"[{tag}{i}]"]
        for _ in range(rnd.randint(0, 2)):
            parts.append("#" + rnd.choice(tags))
        if rnd.random() < 0.5:
            parts.append("@" + rnd.choice(users))
        if rnd.random() < 0.1:
            parts.append("@nosuchuser")
        out.append(" ".join(parts))
    return out


def _payload(agent, rnd, body, **extra):
    return {
        "hashtags": agent._Agent__extract_components(body, c_type="hashtags"),
        "mentions": agent._Agent__extract_components(body, c_type="mentions"),
        "emotions": rnd.sample(EMOTIONS, rnd.randint(0, 3)),
        **extra,
    }


def _rows(con, sql):
    return sorted(tuple(r) for r in con.execute(sql).fetchall())


QUERIES = {
    "texts": "select p.tweet from post p where p.tweet like '%[%'",
    "sentiment": (
        "select p.tweet, i.interest, round(s.pos,6), round(s.neg,6), round(s.neu,6), round(s.compound,6), "
        "coalesce(s.sentiment_parent,''), s.is_post, s.is_comment, s.is_reaction "
        "from post_sentiment s join post p on p.id = s.post_id join interests i on i.iid = s.topic_id "
        "where p.tweet like '%[%'"
    ),
    "topics": (
        "select p.tweet, i.interest from post_topics t join post p on p.id = t.post_id "
        "join interests i on i.iid = t.topic_id where p.tweet like '%[%'"
    ),
    "emotions": (
        "select p.tweet, e.emotion from post_emotions x join post p on p.id = x.post_id "
        "join emotions e on e.id = x.emotion_id where p.tweet like '%[%'"
    ),
    "hashtags": (
        "select p.tweet, lower(h.hashtag) from post_hashtags x join post p on p.id = x.post_id "
        "join hashtags h on h.id = x.hashtag_id where p.tweet like '%[%'"
    ),
    "mentions": (
        "select p.tweet, u.username from mentions m join post p on p.id = m.post_id "
        "join user_mgmt u on u.id = m.user_id where p.tweet like '%[%'"
    ),
}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    pytest.importorskip("nltk", reason="nltk is not installed (requirements-reference.txt)")
    lexicon = textual_data._ensure_vader_lexicon()
    if not textual_data.vader_available():
        pytest.skip("nltk or its VADER lexicon is not available")
    root = reference_root()
    if not (root / "y_server").exists():
        pytest.skip("the reference server is not checked out")
    work = tmp_path_factory.mktemp("annot")
    import os

    os.environ["YF_ORACLE_APP_CONFIG"] = json.dumps(
        {"sentiment_annotation": True, "emotion_annotation": True, "toxicity_annotation": False}
    )
    if lexicon:
        os.environ["NLTK_DATA"] = lexicon
    dataset = generate(60, seed=5, n_rounds=48)
    reference = ReferenceBackend(dataset, work)
    (work / "y").mkdir()
    yforum = YForumBackend(dataset, reference.database, work / "y")
    yforum.services = build_services(
        yforum.engine,
        ServiceConfig(sentiment_annotation=True, emotion_annotation=True),
    )
    _run((dataset, reference, yforum))
    yield dataset, reference, yforum
    yforum.close()
    os.environ.pop("YF_ORACLE_APP_CONFIG", None)
    if lexicon:
        os.environ.pop("NLTK_DATA", None)


def _run(world):
    dataset, reference, yforum = world
    rnd = random.Random(21)
    agent = Agent.__new__(Agent)
    people = [u for u in dataset.rows("user_mgmt") if not u["is_page"]]
    usernames = [u["username"] for u in people]
    tags = ["climate", "Climate", "music", "ab", "c'e", "Sport_2"]
    topics = [row["iid"] for row in dataset.rows("interests")]
    rounds = [r["id"] for r in dataset.rows("rounds")]
    roots = [p["id"] for p in dataset.rows("post") if p["comment_to"] == -1]
    mapper = yforum.mapper

    def ids(payload, user, tid, post=None, topic_list=None):
        ref = dict(payload, user_id=user["id"], tid=tid)
        yf = dict(payload, user_id=mapper("user_mgmt", user["id"]), tid=mapper("rounds", tid))
        if post is not None:
            ref["post_id"] = post
            yf["post_id"] = mapper("post", post)
        if topic_list is not None:
            ref["topics"] = topic_list
            yf["topics"] = [mapper("interests", t) for t in topic_list]
        return ref, yf

    def play(kind, ref_payload, yf_payload):
        answer = reference.run([{"method": "POST", "path": f"/{kind}", "json": ref_payload}])[0]
        try:
            (
                yforum.services.post_service.create_post
                if kind == "post"
                else yforum.services.post_service.create_comment
            )(yf_payload)
            status = 200
        except InvalidRequest as exc:
            status = exc.status
        assert answer["status"] == status, (kind, ref_payload, answer)

    texts = _texts(rnd, usernames, tags, 24, "P")
    for text in texts:
        user = rnd.choice(people)
        ref, yf = ids(
            _payload(agent, rnd, text, tweet=text),
            user,
            rnd.choice(rounds),
            topic_list=[rnd.choice(topics)],
        )
        play("post", ref, yf)

    # the comments answer the new posts (their sentiment is the parent sentiment) and posts of the dataset
    new_ref = _rows(
        sqlite3.connect(reference.database),
        "select p.id, p.tweet from post p where p.tweet like '%[P%'",
    )
    new_yf = dict(
        (tweet, pid)
        for pid, tweet in _yf_rows(yforum, "select id, tweet from post where tweet like '%[P%'")
    )
    targets = [(rid, new_yf[tweet]) for rid, tweet in new_ref if tweet in new_yf]
    assert len(targets) > 10
    comment_texts = _texts(rnd, usernames, tags, 30, "C")
    for i, text in enumerate(comment_texts):
        user = rnd.choice(people)
        if i % 3 == 2:
            parent = rnd.choice(roots)
            ref, yf = ids(
                _payload(agent, rnd, text, text=text), user, rnd.choice(rounds), post=parent
            )
        else:
            rid, yid = rnd.choice(targets)
            ref, yf = ids(_payload(agent, rnd, text, text=text), user, rnd.choice(rounds))
            ref["post_id"], yf["post_id"] = rid, yid
        play("comment", ref, yf)


def _yf_rows(yforum, sql):
    from sqlalchemy import text as sa_text

    with yforum.engine.connect() as con:
        return [tuple(r) for r in con.execute(sa_text(sql)).fetchall()]


def test_the_rows_of_every_annotation_table_match_the_reference(world):
    _, reference, yforum = world
    ref_con = sqlite3.connect(reference.database)
    for name, sql in QUERIES.items():
        ref_rows = _rows(ref_con, sql)
        yf_rows = sorted(_yf_rows(yforum, sql))
        assert len(ref_rows) > 0 or name == "mentions", name
        assert yf_rows == ref_rows, f"{name}: differences"
    # the two stacks must actually have produced sentiment parents and mentions, or the comparison proves nothing
    assert any(r[6] for r in _rows(ref_con, QUERIES["sentiment"]))
    assert len(_rows(ref_con, QUERIES["mentions"])) > 0


def test_get_sentiment_matches_the_reference(world):
    dataset, reference, yforum = world
    mapper = yforum.mapper
    people = [u for u in dataset.rows("user_mgmt") if not u["is_page"]]
    names = [row["interest"] for row in dataset.rows("interests")] + ["nosuchtopic"]
    requests, yf_answers = [], []
    for user in people[:60]:
        requests.append(
            {
                "method": "POST",
                "path": "/get_sentiment",
                "json": {"user_id": user["id"], "interests": names},
            }
        )
        yf_answers.append(
            yforum.services.interest_service.get_sentiment(
                {"user_id": mapper("user_mgmt", user["id"]), "interests": names}
            )
        )
    answers = reference.run(requests)
    assert all(a["status"] == 200 for a in answers)
    assert [a["body"] for a in answers] == yf_answers
    assert any(
        a["body"] for a in answers
    ), "no user has a sentiment row: the comparison proves nothing"
