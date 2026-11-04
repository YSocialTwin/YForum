"""Property tests of the threads (F3 validation): every comment has a valid root, ``thread_id`` is coherent, no cycles.

Hypothesis runs with ``derandomize=True`` (a fixed sequence of examples, no randomness between runs). Each example
extends one database with random posts and comments (any existing post or comment can be the parent, including the
very first row) and then checks the invariants on the whole database, through the repository and through the
``get_thread_tree`` / ``get_thread_root`` / ``post_thread`` services.
"""

import logging
import tempfile

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import text

from tests.test_post_service import TID, user_payload
from YForum.legacy_ids import legacy_id
from YForum.utils.init_db import create_database_engine
from YForum.YServer.classes.models import Base
from YForum.YServer.service_factory import build_services
from YForum.YServer.services.post_service import resolve_thread_root_id

pytestmark = pytest.mark.unit

OPERATION = st.tuples(
    st.sampled_from(["post", "comment", "comment", "comment"]),
    st.integers(0, 2),
    st.floats(0, 0.999999),
)


def rows(engine):
    with engine.connect() as conn:
        return [
            dict(r._mapping)
            for r in conn.execute(text("SELECT id, comment_to, thread_id, seq FROM post"))
        ]


def check_invariants(services, engine):
    by_id = {r["id"]: r for r in rows(engine)}
    roots = {i for i, r in by_id.items() if r["comment_to"] == "-1"}
    for pid, row in by_id.items():
        # the thread id is always set, and names a root post
        assert row["thread_id"] in roots, pid
        # the walk up comment_to ends at that root without repeating a post
        seen, current = set(), row
        while current["comment_to"] != "-1":
            assert current["id"] not in seen, f"cycle through {pid}"
            seen.add(current["id"])
            parent = by_id[current["comment_to"]]  # the parent exists
            assert parent["seq"] < current["seq"]  # and was written before
            assert parent["thread_id"] == row["thread_id"]
            current = parent
        assert current["id"] == row["thread_id"]
        assert services.thread_service.get_thread_root({"post_id": pid}) == row["thread_id"]
    for root in roots:
        members = [i for i, r in by_id.items() if r["thread_id"] == root]
        tree = services.thread_service.get_thread_tree({"post_id": root, "limit": 2000})
        assert tree["thread_root_id"] == root
        assert [p["post_id"] for p in tree["posts"]] == sorted(
            members, key=lambda i: by_id[i]["seq"]
        )
        assert len(services.thread_service.post_thread({"post_id": root})) == len(members)


@settings(
    derandomize=True,
    max_examples=40,
    deadline=None,
    suppress_health_check=list(HealthCheck),
)
@given(st.lists(OPERATION, min_size=1, max_size=14))
def test_random_threads_keep_their_invariants(operations):
    with tempfile.TemporaryDirectory() as folder:
        engine = create_database_engine({"type": "sqlite", "sqlite": {"filename": "p.db"}}, folder)
        Base.metadata.create_all(engine)
        services = build_services(engine, logger=logging.getLogger("t"))
        users = [services.user_service.register(user_payload(f"u{i}"))["id"] for i in range(3)]
        created = []
        for n, (kind, who, pick) in enumerate(operations):
            if kind == "post" or not created:
                created.append(
                    services.post_service.create_post(
                        {"user_id": users[who], "tweet": f"post number {n}", "tid": TID}
                    )["post_id"]
                )
            else:
                parent = created[int(pick * len(created))]
                created.append(
                    services.post_service.create_comment(
                        {
                            "user_id": users[who],
                            "post_id": parent,
                            "text": f"comment number {n}",
                            "tid": TID,
                        }
                    )["comment_id"]
                )
        check_invariants(services, engine)
        engine.dispose()


def test_a_cycle_in_comment_to_ends_the_walk(sqlite_engine):
    """A damaged database (A answers B, B answers A, no thread ids) must not hang the root resolution."""
    services = build_services(sqlite_engine, logger=logging.getLogger("t"))
    user = services.user_service.register(user_payload("u0"))["id"]
    a, b = legacy_id("post", 1), legacy_id("post", 2)
    with sqlite_engine.begin() as conn:
        for pid, parent in ((a, b), (b, a)):
            conn.execute(
                text(
                    "INSERT INTO post (id, tweet, round, user_id, comment_to, seq, reaction_count, moderated,"
                    " is_moderation_comment) VALUES (:i, 't', :r, :u, :p, :s, 0, 0, 0)"
                ),
                {"i": pid, "r": TID, "u": user, "p": parent, "s": 1 if pid == a else 2},
            )
    root = resolve_thread_root_id(services.post_repo, services.post_repo.get_post(a))
    assert root in (a, b)
    assert services.thread_service.get_thread_root({"post_id": a}) in (a, b)


def test_a_comment_on_a_missing_parent_chain_has_no_root(sqlite_engine):
    services = build_services(sqlite_engine, logger=logging.getLogger("t"))
    user = services.user_service.register(user_payload("u0"))["id"]
    orphan = legacy_id("post", 5)
    with sqlite_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO post (id, tweet, round, user_id, comment_to, seq, reaction_count, moderated,"
                " is_moderation_comment) VALUES (:i, 't', :r, :u, :p, 1, 0, 0, 0)"
            ),
            {"i": orphan, "r": TID, "u": user, "p": legacy_id("post", 404)},
        )
    # the reference answers null for a thread whose parent is gone: nothing to list
    assert services.thread_service.get_thread_root({"post_id": orphan}) is None
    assert services.thread_service.post_thread({"post_id": orphan}) == []
