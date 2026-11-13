"""Client-side recommender descriptors: names, parameters, per-agent copies, per-experiment assignment."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

from YForum.YClient.recsys import (
    CONTENT_RECSYS,
    FOLLOW_RECSYS,
    AgentRecsys,
    ExperimentRecsys,
    build_content_recsys,
    build_follow_recsys,
)

pytestmark = pytest.mark.unit

REFERENCE = Path(os.environ.get("YFORUM_REF_ROOT", "")) / "YClientReddit" / "y_client" / "recsys"


def load_reference(name):
    path = REFERENCE / f"{name}.py"
    if not path.is_file():
        pytest.skip("the reference YClientReddit is not checked out (set YFORUM_REF_ROOT)")
    pytest.importorskip("requests")
    spec = importlib.util.spec_from_file_location(f"_ref_{name}", path)
    module = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(module)
    return module


def test_there_are_thirteen_content_and_five_follow_recommenders():
    assert len(CONTENT_RECSYS) == 13 and len(FOLLOW_RECSYS) == 5
    assert {c().params["mode"] for c in CONTENT_RECSYS.values()} == {
        "default", "rchrono", "rchrono_popularity", "rchrono_followers", "rchrono_followers_popularity", "top",
        "hot", "most_commented", "rchrono_comments", "common_interests", "common_user_interests",
        "similar_users_react", "similar_users_posts",
    }  # fmt: skip


def test_content_descriptors_have_the_reference_names_and_parameters():
    reference = load_reference("ContentRecSys")
    assert sorted(reference.CONTENT_RECSYS) == sorted(CONTENT_RECSYS)
    for name in CONTENT_RECSYS:
        ours, theirs = CONTENT_RECSYS[name](), getattr(reference, name)()
        assert (ours.name, ours.params) == (theirs.name, theirs.params), name
    tuned = {
        "n_posts": 4,
        "visibility_rounds": 9,
        "round_decay": 3,
        "hot_vote_thresh1": 1,
        "hot_longtail_j2": 0.5,
    }
    assert (
        build_content_recsys("HotRanking", **tuned).params == reference.HotRanking(**tuned).params
    )
    assert (
        build_content_recsys("CommonInterests", n_posts=3, followers_ratio=0.2).params
        == reference.CommonInterests(n_posts=3, followers_ratio=0.2).params
    )


def test_follow_descriptors_have_the_reference_names_and_parameters():
    reference = load_reference("FollowRecSys")
    for name in FOLLOW_RECSYS:
        ours, theirs = FOLLOW_RECSYS[name](n_neighbors=7, leaning_bias=3), getattr(reference, name)(
            7, 3
        )
        assert (ours.name, ours.params, ours.n_neighbors) == (
            theirs.name,
            theirs.params,
            theirs.n_neighbors,
        ), name


def test_factories_reject_unknown_names():
    with pytest.raises(ValueError):
        build_content_recsys("Nope")
    with pytest.raises(ValueError):
        build_follow_recsys("Nope")


def test_requests_carry_the_user_and_the_articles_flag_does_not_stick():
    recsys = build_content_recsys("ReverseChronoFollowers", n_posts=5)
    assert recsys.request("u1", articles=True)["articles"] is True
    assert "articles" not in recsys.request("u1")
    assert recsys.request("u1")["uid"] == "u1" and "uid" not in recsys.params
    follow = build_follow_recsys("Jaccard")
    assert follow.request("u1") == {
        "mode": "jaccard",
        "n_neighbors": 10,
        "leaning_biased": 1,
        "user_id": "u1",
    }


def test_each_agent_gets_its_own_copy_and_keeps_what_it_already_has():
    content, follow = build_content_recsys("TopRanking"), build_follow_recsys("AdamicAdar")
    a, b = AgentRecsys("a", content, follow), AgentRecsys("b", content, follow)
    assert a.content_rec_sys is not content and a.content_rec_sys is not b.content_rec_sys
    assert (a.content_rec_sys.params["uid"], b.follow_rec_sys.params["user_id"]) == ("a", "b")
    assert "uid" not in content.params
    assert a.updates == [{"recsys_type": "TopRanking"}, {"frecsys_type": "AdamicAdar"}]
    a.set_rec_sys(build_content_recsys("HotRanking"), None)
    assert a.content_rec_sys.name == "TopRanking"


def test_an_experiment_hands_its_recommenders_to_agents_that_lack_them():
    experiment = ExperimentRecsys()
    experiment.set_recsys(build_content_recsys("MostCommented"), build_follow_recsys("Jaccard"))
    own = experiment.agent("x", build_content_recsys("HotRanking"))
    plain = experiment.agent("y")
    assert (own.content_rec_sys.name, own.follow_rec_sys.name) == ("HotRanking", "Jaccard")
    assert (plain.content_rec_sys.name, plain.content_rec_sys.params["uid"]) == (
        "MostCommented",
        "y",
    )
    experiment.set_recsys(build_content_recsys("TopRanking"), None)
    assert experiment.agent("z").content_rec_sys.name == "TopRanking"
    assert experiment.agent("z").follow_rec_sys is None
