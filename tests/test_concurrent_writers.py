"""Parallel writers (F3 validation): no duplicates, no lost writes, idempotent comments.

Several threads of one process write through the same services and database (the thread flavor of "two clients writing
in parallel"); ``tests/test_ray_writers.py`` does the same with two Ray actors against the real server actor.
"""

import logging
import threading

import pytest
from sqlalchemy import text

from tests.test_post_service import TID, user_payload
from YForum.utils.init_db import create_database_engine
from YForum.YServer.classes.models import Base
from YForum.YServer.service_factory import build_services

pytestmark = pytest.mark.integration

THREADS = 8


@pytest.fixture
def world(tmp_path):
    engine = create_database_engine({"type": "sqlite", "sqlite": {"filename": "c.db"}}, tmp_path)
    Base.metadata.create_all(engine)
    services = build_services(engine, logger=logging.getLogger("t"))
    users = [services.user_service.register(user_payload(f"w{i}"))["id"] for i in range(THREADS)]
    yield services, engine, users
    engine.dispose()


def run_parallel(count, work):
    """Run ``work(i)`` in ``count`` threads released together; return the results and re-raise the first error."""
    barrier, results, errors = threading.Barrier(count), [None] * count, []

    def target(i):
        try:
            barrier.wait()
            results[i] = work(i)
        except Exception as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    threads = [threading.Thread(target=target, args=(i,)) for i in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        raise errors[0]
    return results


def scalar(engine, sql):
    with engine.connect() as conn:
        return conn.execute(text(sql)).scalar()


def test_parallel_writers_lose_nothing_and_never_duplicate(world):
    services, engine, users = world
    root = services.post_service.create_post({"user_id": users[0], "tweet": "root", "tid": TID})[
        "post_id"
    ]
    per_thread = 12

    def work(i):
        made = []
        for n in range(per_thread):
            if n % 3 == 0:
                made.append(
                    services.post_service.create_post(
                        {"user_id": users[i], "tweet": f"post {i}-{n}", "tid": TID}
                    )["post_id"]
                )
            else:
                made.append(
                    services.post_service.create_comment(
                        {
                            "user_id": users[i],
                            "post_id": root,
                            "text": f"comment {i}-{n}",
                            "tid": TID,
                        }
                    )["comment_id"]
                )
            services.reaction_service.add_reaction(
                {"user_id": users[i], "post_id": root, "type": "like", "tid": TID}
            )
            services.follow_service.add_follow(
                {
                    "user_id": users[i],
                    "target": users[(i + 1 + n) % THREADS],
                    "action": "follow",
                    "tid": TID,
                }
            )
        return made

    made = [pid for batch in run_parallel(THREADS, work) for pid in batch]
    assert (
        len(made) == len(set(made)) == THREADS * per_thread
    )  # every write answered with its own id
    assert scalar(engine, "SELECT count(*) FROM post") == THREADS * per_thread + 1  # none lost
    assert scalar(engine, "SELECT count(DISTINCT seq) FROM post") == THREADS * per_thread + 1
    assert scalar(engine, "SELECT count(*) FROM reactions") == THREADS * per_thread
    assert scalar(engine, "SELECT count(DISTINCT seq) FROM reactions") == THREADS * per_thread
    assert (
        services.post_repo.get_post(root)["reaction_count"] == THREADS * per_thread
    )  # no lost increment
    assert scalar(engine, "SELECT count(DISTINCT seq) FROM follow") == scalar(
        engine, "SELECT count(*) FROM follow"
    )
    assert scalar(engine, "SELECT count(*) FROM post WHERE thread_id IS NULL") == 0


def test_the_same_client_action_is_written_once(world):
    services, engine, users = world
    root = services.post_service.create_post({"user_id": users[0], "tweet": "root", "tid": TID})[
        "post_id"
    ]

    def work(i):  # the same author retries the same action from several places
        return services.post_service.create_comment(
            {
                "user_id": users[1],
                "post_id": root,
                "text": f"attempt {i} of the same action",
                "tid": TID,
                "client_action_id": "action-1",
            }
        )

    answers = run_parallel(THREADS, work)
    assert len({a["comment_id"] for a in answers}) == 1
    assert sum(1 for a in answers if not a["deduped"]) == 1
    assert scalar(engine, "SELECT count(*) FROM post WHERE client_action_id = 'action-1'") == 1


def test_the_same_text_on_the_same_parent_and_round_is_written_once(world):
    services, engine, users = world
    root = services.post_service.create_post({"user_id": users[0], "tweet": "root", "tid": TID})[
        "post_id"
    ]

    def work(i):
        return services.post_service.create_comment(
            {"user_id": users[2], "post_id": root, "text": "Exactly the same words!", "tid": TID}
        )

    answers = run_parallel(THREADS, work)
    assert (
        len({a["comment_id"] for a in answers}) == 1
        and sum(1 for a in answers if not a["deduped"]) == 1
    )
    assert (
        scalar(engine, "SELECT count(*) FROM post WHERE comment_to = :p".replace(":p", f"'{root}'"))
        == 1
    )


def test_the_same_user_registered_in_parallel_exists_once(world):
    services, engine, _ = world
    answers = run_parallel(THREADS, lambda i: services.user_service.register(user_payload("same")))
    assert {a["status"] for a in answers} <= {200, 404}  # 404: the clash answer of the reference
    assert scalar(engine, "SELECT count(*) FROM user_mgmt WHERE username = 'same'") == 1
    assert scalar(engine, "SELECT count(DISTINCT seq) FROM user_mgmt") == scalar(
        engine, "SELECT count(*) FROM user_mgmt"
    )


def test_a_lost_race_falls_back_to_the_row_that_won(world, monkeypatch):
    """The pre-check misses (another writer inserted between check and insert): the unique index refuses the second
    row and the service answers with the first one, as the reference does on IntegrityError."""
    services, engine, users = world
    root = services.post_service.create_post({"user_id": users[0], "tweet": "root", "tid": TID})[
        "post_id"
    ]
    data = {
        "user_id": users[1],
        "post_id": root,
        "text": "one action",
        "tid": TID,
        "client_action_id": "k",
    }
    first = services.post_service.create_comment(data)
    real = services.post_repo.find_comment_by_action
    calls = []

    def blind_first_time(user_id, action_id):
        calls.append(1)
        return None if len(calls) == 1 else real(user_id, action_id)

    monkeypatch.setattr(services.post_repo, "find_comment_by_action", blind_first_time)
    monkeypatch.setattr(services.post_repo, "find_comment_by_dedupe", lambda *a: None)
    second = services.post_service.create_comment({**data, "text": "another text, same action"})
    assert second == {"status": 200, "comment_id": first["comment_id"], "deduped": True}
    assert len(calls) == 2
    assert scalar(engine, "SELECT count(*) FROM post WHERE client_action_id = 'k'") == 1
