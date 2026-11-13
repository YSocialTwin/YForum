"""P13: crosspost.content is additive (OR): the agent is offered the cross-post of a share only when it can be eligible.

Port of ``YClientReddit/tests/test_federation_crosspost_content.py``."""

import pytest

from tests.support.client_stub import StubLink
from YForum.YClient import federation

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _off():
    yield
    federation.install({})


def _on(**kw):
    section = dict(
        enabled=True,
        seed=3,
        member="microblogging",
        crosspost_mode="agent_action",
        crosspost_propensity=1.0,
        **kw,
    )
    federation.install(
        {"federation": section}, StubLink(federation_destinations={"destinations": ["forum"]})
    )


@pytest.mark.parametrize(
    "content",
    [
        None,
        ["all"],
        ["news"],
        ["images"],
        ["own_content", "news"],
        ["own_content", "images"],
        ["news", "images"],
    ],
)
def test_a_share_is_offered_with_all_or_with_news_or_images(content):
    _on(**({} if content is None else {"crosspost_content": content}))
    assert federation.share_fields("u1", "nice one")["crosspost_to"][0]["member"] == "forum"


@pytest.mark.parametrize("content", [["own_content"], ["own_posts"]])  # own_posts: legacy alias
def test_a_share_is_not_offered_with_only_own_content_and_a_post_still_is(content):
    _on(crosspost_content=content)
    rng_before = federation._state["rng"].getstate()
    assert (
        federation.share_fields("u1", "nice one") == {}
        and federation._state["rng"].getstate() == rng_before
    )
    assert federation.post_fields("u1", "my own words")["crosspost_to"][0]["member"] == "forum"
