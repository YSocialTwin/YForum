"""Port of ``test_content_recsys`` of the reference client.

The reference classes send the ``/read`` request themselves; in YForum a recommender is a descriptor and the client
sends the request, so the assertions on the parameters are the same and the ones on the HTTP call become assertions on
``request()``. ``test_client_recsys.py`` (F4) checks the names and defaults against the reference checkout.
"""

import copy

import pytest

import YForum.YClient.recsys as recsys

pytestmark = pytest.mark.unit

EXPECTED_MODES = {
    "ContentRecSys": "default",
    "ReverseChrono": "rchrono",
    "ReverseChronoPopularity": "rchrono_popularity",
    "ReverseChronoFollowers": "rchrono_followers",
    "ReverseChronoFollowersPopularity": "rchrono_followers_popularity",
    "ReverseChronoComments": "rchrono_comments",
    "CommonInterests": "common_interests",
    "CommonUserInterests": "common_user_interests",
    "SimilarUsersReactions": "similar_users_react",
    "SimilarUsersPosts": "similar_users_posts",
    "HotRanking": "hot",
    "TopRanking": "top",
    "MostCommented": "most_commented",
}


def test_registry_lists_every_class():
    assert set(recsys.CONTENT_RECSYS) == set(EXPECTED_MODES)


@pytest.mark.parametrize("name,mode", sorted(EXPECTED_MODES.items()))
def test_class_exists_and_sends_mode(name, mode):
    inst = recsys.CONTENT_RECSYS[name]()
    assert inst.name == name
    assert inst.params["mode"] == mode
    assert inst.request("u1")["mode"] == mode


@pytest.mark.parametrize("name", sorted(EXPECTED_MODES))
def test_n_posts_is_honoured(name):
    assert recsys.CONTENT_RECSYS[name](n_posts=25).params["limit"] == 25
    assert recsys.CONTENT_RECSYS[name](n_posts=25).request("u1")["limit"] == 25


def test_articles_flag_does_not_stick():
    inst = recsys.CONTENT_RECSYS["ReverseChrono"]()
    assert inst.request("u1", articles=True)["articles"] is True
    assert "articles" not in inst.request("u1")


def test_agents_get_independent_copies():
    shared = recsys.CONTENT_RECSYS["ReverseChrono"]()
    a, b = copy.deepcopy(shared), copy.deepcopy(shared)
    a.add_user_id("1")
    b.add_user_id("2")
    assert a.params["uid"] == "1" and b.params["uid"] == "2"
