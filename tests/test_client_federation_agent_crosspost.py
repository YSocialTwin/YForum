"""F6.2: cross-post as an agent action on the client: the choice, the rule text, the parsing of recorded model replies.

Port of ``YClientReddit/tests/test_federation_agent_crosspost.py``."""

import json
import random
from pathlib import Path

import pytest

from tests.support.client_stub import StubLink
from YForum import prompt_store
from YForum.YClient import federation

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _off():
    yield
    federation.install({})


def _on(dests, mode="agent_action", propensity=1.0, **kw):
    link = StubLink(federation_destinations={"destinations": dests})
    federation.install(
        {
            "federation": dict(
                enabled=True,
                seed=3,
                member="microblogging",
                crosspost_mode=mode,
                crosspost_propensity=propensity,
                **kw,
            )
        },
        link,
    )
    return link


def test_off_or_other_mode_changes_nothing():
    federation.install({})
    state = random.getstate()
    assert (
        federation.post_fields("u1", "text", lambda d, t: "x") == {} and random.getstate() == state
    )
    _on(["forum"], mode="coordinator_rule")
    assert not federation.agent_action()
    assert federation.post_fields("u1", "text") == {
        "crosspost": True
    }  # the old behaviour, unchanged


def test_agent_action_posts_to_the_chosen_destinations_with_a_text_for_each():
    _on(["forum", "dating"])
    fields = federation.post_fields("u1", "I love the new park downtown. Everyone should go.", None)
    assert fields["crosspost"] is True
    assert [t["member"] for t in fields["crosspost_to"]] == ["dating", "forum"]
    assert fields["crosspost_to"][1]["text"].startswith(
        "I love the new park downtown.\nI love the new park"
    )
    assert fields["crosspost_to"][0]["text"] == "I love the new park downtown. Everyone should go."


def test_the_model_version_is_used_and_a_failure_falls_back_to_the_rule_text():
    _on(["dating", "forum"])
    fields = federation.post_fields(
        "u1", "hello world", lambda dest, text: "from the model" if dest == "dating" else None
    )
    assert {t["member"]: t["text"] for t in fields["crosspost_to"]} == {
        "dating": "from the model",
        "forum": "hello world\nhello world",
    }


def test_one_draw_per_destination_from_the_own_generator():
    _on(["forum", "dating", "photo_sharing"], propensity=0.5)
    state = random.getstate()
    federation.post_fields("u1", "t text")
    assert random.getstate() == state  # the global generator is untouched
    _on(["forum", "dating", "photo_sharing"], propensity=0.5)
    expected = random.Random(3)
    want = [d for d in ["dating", "forum", "photo_sharing"] if expected.random() < 0.5]
    got = federation.post_fields("u1", "t text").get("crosspost_to", [])
    assert [t["member"] for t in got] == want


def test_no_destination_or_zero_propensity_means_no_field():
    _on([])
    assert federation.post_fields("u1", "text") == {}
    _on(["forum"], propensity=0.0)
    assert federation.post_fields("u1", "text") == {}


def test_an_unreachable_server_means_no_cross_post():
    link = _on(["forum"])
    link.answers["federation_destinations"] = lambda *a: (_ for _ in ()).throw(OSError("down"))
    assert federation.post_fields("u1", "text") == {}


@pytest.mark.parametrize(
    "dest,reply,expected",
    [
        ("microblogging", '"Great park! #city #sunny #extra"', "Great park! #city #sunny #extra"),
        ("microblogging", "<think>let me think</think>\nPost: nice day out", "nice day out"),
        ("microblogging", "x" * 400, "x" * 280),
        ("microblogging", "  ", None),
        (
            "forum",
            "Title: The new park\nIt opened last week. Has anyone been?\nTell me what you think.",
            "The new park\nIt opened last week. Has anyone been? Tell me what you think.",
        ),
        ("forum", "# A park\n", "A park\nA park"),
        ("forum", "", None),
        ("photo_sharing", "```\nGolden hour at the park ✨\n```", "Golden hour at the park ✨"),
        ("instant_messaging", "«hey, did you see the park?»", "hey, did you see the park?"),
        (
            "dating",
            "Didascalia: Amo i parchi e le passeggiate lente.",
            "Amo i parchi e le passeggiate lente.",
        ),
        ("dating", "y" * 250, "y" * 200),
    ],
)
def test_recorded_model_replies_are_parsed(dest, reply, expected):
    assert federation.parse_reply(dest, reply) == expected


def test_the_five_prompts_exist_in_both_languages_and_render():
    root = Path(prompt_store.__file__).parent
    for suffix in ("", ".it"):
        pack = json.loads((root / f"prompts_internal{suffix}.json").read_text(encoding="utf-8"))
        for dest in federation.LIMITS:
            assert f"crosspost_adapt_{dest}" in pack
    for dest in federation.LIMITS:
        for lang in ("en", "it"):
            text = prompt_store.prompt(
                federation.adapt_prompt_key(dest),
                language=lang,
                source_platform="forum",
                text="SAMPLE",
            )
            assert "SAMPLE" in text and "forum" in text and "{" not in text
    assert federation.adapt_prompt_key("unknown") is None


def _share_cfg(share=None, federation_section=None):
    cfg = {}
    if share is not None:
        cfg["simulation"] = {"share_enabled": share}
    if federation_section:
        cfg["federation"] = federation_section
    return cfg


def test_the_forum_share_is_closed_by_default_and_opens_only_by_option_or_agent_action():
    federation.install({})
    assert not federation.share_allowed() and federation.share_likelihood(0.4) == 0.0
    federation.install(_share_cfg(share=False))
    assert not federation.share_allowed()
    federation.install(
        _share_cfg(
            federation_section=dict(enabled=True, member="forum", crosspost_mode="coordinator_rule")
        )
    )
    assert not federation.share_allowed()  # federation alone does not open it
    federation.install(_share_cfg(share=True))
    assert federation.share_allowed()
    federation.install(
        _share_cfg(
            federation_section=dict(enabled=True, member="forum", crosspost_mode="agent_action")
        )
    )
    assert federation.share_allowed()


def test_share_likelihood_keeps_the_configured_value_or_the_documented_default():
    federation.install(_share_cfg(share=True))
    assert federation.share_likelihood(0.3) == 0.3
    assert federation.share_likelihood(0.0) == federation.DEFAULT_SHARE_LIKELIHOOD == 0.05
    assert federation.share_likelihood(None) == 0.05


def test_share_fields_only_in_agent_action_and_no_draw_otherwise():
    federation.install({})
    state = random.getstate()
    assert (
        federation.share_fields("u1", "text", lambda d, t: "x") == {} and random.getstate() == state
    )
    _on(["dating"], mode="coordinator_rule")
    assert federation.share_fields("u1", "text") == {}
    _on(["dating"])
    fields = federation.share_fields("u1", "A shared thread worth a look.", None)
    assert fields["crosspost"] is True and [t["member"] for t in fields["crosspost_to"]] == [
        "dating"
    ]
