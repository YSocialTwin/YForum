"""Image annotation and emotion-annotation regressions (ported from YClientReddit ``tests/test_image_annotation_regressions.py``).

The tests of the text-cleaning and emotion-payload methods run unchanged on the copied methods
(``Agent`` of ``llm_agent/reference_methods.py``). ``test_annotator_accepts_string_payload`` runs on the copy of
``Annotator``. ``test_select_image_uses_uppercase_news_action_key`` belongs to the news and image flow of F10 (the
agent has no ``select_image`` before it) and is skipped with that reason.
"""

from types import SimpleNamespace

import pytest

from YForum.YClient.annotator import Annotator
from YForum.YClient.llm_agent.reference_methods import Agent

pytestmark = pytest.mark.unit


class _Proxy:
    def initiate_chat(self, *args, **kwargs):
        return None


def test_annotator_accepts_string_payload():
    ann = Annotator.__new__(Annotator)

    ann.user_proxy = _Proxy()
    ann.image_agent = SimpleNamespace(
        chat_messages={ann.user_proxy: [{"content": "plain description"}]}
    )

    assert ann.annotate("http://example.test/image.png") == "plain description"


def test_annotator_joins_the_text_chunks_of_a_list_payload():
    ann = Annotator.__new__(Annotator)
    proxy = _Proxy()
    ann.user_proxy = proxy
    ann.image_agent = SimpleNamespace(
        chat_messages={proxy: [{"content": [{"text": " one "}, "two", {"text": ""}]}]}
    )
    assert ann.annotate("http://example.test/image.png") == "one\ntwo"


@pytest.mark.skip(reason="news and image selection (select_image, content store) arrive with F10")
def test_select_image_uses_uppercase_news_action_key():
    raise AssertionError("not ported before F10")


def test_clean_text_strips_trailing_emotion_fragments():
    agent = Agent.__new__(Agent)
    agent.name = "tommy96"
    agent.emotions = ["fear", "anger", "joy", "sadness"]

    cleaned = agent._Agent__clean_text(
        "found this gem at a congressional hearing yesterday, (fear, anger"
    )

    assert cleaned == "found this gem at a congressional hearing yesterday"


def test_emotion_payload_detection_rejects_label_lists():
    agent = Agent.__new__(Agent)
    agent.emotions = [
        "admiration",
        "amusement",
        "anger",
        "annoyance",
        "approval",
        "caring",
        "confusion",
        "curiosity",
        "desire",
        "disappointment",
        "disapproval",
        "disgust",
        "embarrassment",
        "excitement",
        "fear",
        "gratitude",
        "grief",
        "joy",
        "love",
        "nervousness",
        "optimism",
        "pride",
        "realization",
        "relief",
        "remorse",
        "sadness",
        "surprise",
        "trust",
    ]

    assert agent._looks_like_emotion_payload("anger, disgust")
    assert agent._looks_like_emotion_payload("(desperation, fear)\n(amusement, concern)")
    assert agent._looks_like_emotion_payload(
        "Admiration, disappointment, disgust, grief, irritation, outrage, sadness, sorrow"
    )
    assert agent._looks_like_emotion_payload("No emotions were found in this annotated sentence.")
    assert not agent._looks_like_emotion_payload(
        "I cannot annotate emotions with this text. Is there something else I can help you with?"
    )


def test_generated_content_ignores_trailing_emotion_annotation_message():
    agent = Agent.__new__(Agent)
    agent.emotions = [
        "admiration",
        "amusement",
        "anger",
        "annoyance",
        "approval",
        "caring",
        "confusion",
        "curiosity",
        "desire",
        "disappointment",
        "disapproval",
        "disgust",
        "embarrassment",
        "excitement",
        "fear",
        "gratitude",
        "grief",
        "joy",
        "love",
        "nervousness",
        "optimism",
        "pride",
        "realization",
        "relief",
        "remorse",
        "sadness",
        "surprise",
        "trust",
    ]

    class _ChatOwner:
        def __init__(self):
            self.chat_messages = {
                object(): [
                    {"content": "Real post body about policy and money."},
                    {"content": "No emotions were found in this annotated sentence."},
                ]
            }

        def last_message(self, peer_agent):
            return {"content": "No emotions were found in this annotated sentence."}

    owner = _ChatOwner()
    peer = next(iter(owner.chat_messages))

    extracted = agent._extract_generated_chat_content(
        owner,
        peer,
        prompt_hint="prompt",
        skip_emotion_like=True,
    )

    assert extracted == "Real post body about policy and money."


def test_generated_text_usable_rejects_emotion_annotations():
    agent = Agent.__new__(Agent)
    agent.name = "forumuser"
    agent.emotions = [
        "admiration",
        "amusement",
        "anger",
        "annoyance",
        "approval",
        "caring",
        "confusion",
        "curiosity",
        "desire",
        "disappointment",
        "disapproval",
        "disgust",
        "embarrassment",
        "excitement",
        "fear",
        "gratitude",
        "grief",
        "joy",
        "love",
        "nervousness",
        "optimism",
        "pride",
        "realization",
        "relief",
        "remorse",
        "sadness",
        "surprise",
        "trust",
    ]

    assert not agent._is_generated_text_usable("No emotions were found in this annotated sentence.")
    assert not agent._is_generated_text_usable("anger, disgust")
    assert agent._is_generated_text_usable("This is a normal forum comment.")
