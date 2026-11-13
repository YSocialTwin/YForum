"""The synthetic datasets of the differential tests are deterministic and have the features the recommenders react to."""

import pytest

from tests.support import differential as d
from tests.support.synth_forum import generate, sample_users

pytestmark = pytest.mark.unit


def test_the_same_seed_gives_the_same_rows_and_another_seed_does_not():
    assert generate(100, seed=3).tables == generate(100, seed=3).tables
    assert generate(100, seed=3).tables != generate(100, seed=4).tables


@pytest.fixture(scope="module")
def forum():
    return generate(1000, seed=7)


def test_ids_follow_creation_time_as_the_autoincrement_of_the_reference_does(forum):
    posts = forum.rows("post")
    assert [p["id"] for p in posts] == list(range(1, len(posts) + 1))
    assert [p["round"] for p in posts] == sorted(p["round"] for p in posts)


def test_threads_are_deep_and_have_comments(forum):
    by_id = {p["id"]: p for p in forum.rows("post")}

    def depth(post):
        steps = 0
        while post["comment_to"] != -1:
            post = by_id[post["comment_to"]]
            steps += 1
        return steps

    assert max(depth(p) for p in by_id.values()) >= 4
    assert all(by_id[p["thread_id"]]["comment_to"] == -1 for p in by_id.values())


def test_the_data_has_ties_votes_pages_and_edge_users(forum):
    posts = forum.rows("post")
    counts = [p["reaction_count"] for p in posts]
    assert counts.count(0) > 10 and counts.count(1) > 10  # ties for the popularity modes
    assert {r["type"] for r in forum.rows("reactions")} == {"like", "dislike"}
    pages = {u["id"] for u in forum.rows("user_mgmt") if u["is_page"]}
    news = [p for p in posts if p["news_id"] is not None]
    assert pages and news and all(p["user_id"] in pages for p in news)
    assert {u["leaning"] for u in forum.rows("user_mgmt") if u["is_page"]} >= {"left", "right"}
    followed = {f["follower_id"] for f in forum.rows("follow")}
    authors = {p["user_id"] for p in posts}
    interested = {i["user_id"] for i in forum.rows("user_interest")}
    users = {u["id"] for u in forum.rows("user_mgmt") if not u["is_page"]}
    assert users - followed and users - authors and users - interested
    assert {f["action"] for f in forum.rows("follow")} == {"follow", "unfollow"}
    assert forum.rows("mentions") and {m["answered"] for m in forum.rows("mentions")} == {0, 1}
    assert forum.rows("post_hashtags") and forum.rows("post_topics")


def test_the_sample_is_fixed_and_holds_the_edge_users(forum):
    first = sample_users(forum, 40)
    assert first == sample_users(forum, 40)
    followed = {f["follower_id"] for f in forum.rows("follow")}
    pages = {u["id"] for u in forum.rows("user_mgmt") if u["is_page"]}
    assert any(u not in followed and u not in pages for u in first)
    assert pages & set(first)
    assert sample_users(forum, 5000) == forum.user_ids


@pytest.mark.integration
def test_the_reference_serves_the_generated_database(tmp_path):
    """The oracle answers: ``rchrono`` returns the newest posts of the file, by descending id."""
    if not (d.reference_root() / "y_server").is_dir():
        pytest.skip("the reference YServerReddit is not checked out (set YFORUM_REF_ROOT)")
    dataset = generate(100, seed=7)
    folder = tmp_path / "ref"
    folder.mkdir()
    reference = d.ReferenceBackend(dataset, folder)
    request = {
        "path": "/read",
        "json": {"limit": 5, "mode": "rchrono", "uid": 3, "visibility_rounds": 1000},
    }
    (answer,) = reference.run([request])
    newest = [p["id"] for p in reversed(dataset.rows("post")) if p["user_id"] != 3][:5]
    assert answer["status"] == 200 and answer["body"] == newest
    assert answer["ms"] > 0
    bad = reference.run([{"path": "/read", "json": {"mode": "rchrono"}}])[0]
    assert bad["status"] == 500 and bad["body"] is None
