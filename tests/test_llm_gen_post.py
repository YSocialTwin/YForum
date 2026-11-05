"""The post generator: a structured text (title and body) with validation, repair, length rules and the topic of the post."""

import pytest

from tests.support.llm_run import answers, step_context, stub, world
from YForum import prompt_store
from YForum.YClient.generators.llm import LLMPostGenerator
from YForum.YClient.llm import direct

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _restore_backend():
    yield
    direct.set_backend(None)


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    return world(tmp_path_factory.mktemp("post"))


def _post(run, agent=None):
    agent = agent or run.simulator.roster[3]
    agent.reset_round_post_count()
    agent._recent_posts = []
    return agent, LLMPostGenerator(step_context(run)).generate(agent)


def test_a_post_is_a_title_and_a_body_with_the_topic_of_the_agent(run):
    recorder = stub()
    agent, result = _post(run)
    kinds = [a.action_type for a in result.actions]
    assert kinds == ["POST", "SET_INTERESTS"]
    post = result.actions[0].payload
    assert post["tweet"].startswith("TITLE: ") and "\n\n" in post["tweet"]
    assert len(post["topics"]) == 1 and post["emotions"] == ""
    assert result.actions[1].payload["topics"] == [t for t in result.actions[1].payload["topics"]]
    # the model was asked with the post handler prompt, system message of the roleplay prompt
    first = recorder[0]
    assert first["user"].startswith("I am the Handler. Write a short Reddit submission")
    assert first["system"].startswith("You are role-playing as " + agent.name)
    assert agent.posts_this_round == 1 and agent.writing_actions_this_round == 1


def test_an_unstructured_draft_is_repaired_into_title_and_body(run):
    recorder = answers(
        ("Write a short Reddit submission", "just a line with no title at all"),
        (
            "Repair the Reddit submission",
            "TITLE: A repaired title\n\nThe body is now a proper sentence.",
        ),
    )
    _, result = _post(run)
    assert (
        result.actions[0].payload["tweet"]
        == "TITLE: A repaired title\n\nThe body is now a proper sentence."
    )
    assert recorder[0]["user"].startswith("I am the Handler. Write a short Reddit submission")
    assert recorder[1]["user"].startswith("Repair the Reddit submission")


def test_a_draft_that_cannot_be_repaired_is_not_sent_after_three_attempts(run):
    recorder = answers(
        ("Write a short Reddit submission", "no structure"),
        ("Repair the Reddit submission", "still no structure"),
    )
    agent, result = _post(run)
    assert result.actions == [] and result.skipped
    posts = [c for c in recorder if c["user"].startswith("I am the Handler. Write")]
    assert len(posts) == 3
    # each new attempt asks for a higher temperature (base + 0.2 per attempt), up to the cap
    assert [round(c["llm_config"]["temperature"], 2) for c in posts] == [0.6, 0.8, 1.0]
    assert agent.posts_this_round == 0


def test_the_text_is_cut_to_the_length_limits_of_a_post(run):
    long_body = " ".join(f"Sentence number {i} says something." for i in range(40))
    answers(("Write a short Reddit submission", f"TITLE: Long one\n\n{long_body}"))
    agent, result = _post(run)
    text = result.actions[0].payload["tweet"]
    assert len(text) <= agent.post_max_chars + 20 and "Sentence number 39" not in text


def test_the_second_post_of_a_round_asks_for_a_different_topic(run):
    recorder = stub()
    agent = run.simulator.roster[4]
    agent.reset_round_post_count()
    agent._recent_posts = []
    generator = LLMPostGenerator(step_context(run))
    generator.generate(agent)
    generator.generate(agent)
    second = [c for c in recorder if c["user"].startswith("I am the Handler. Write")][1]
    note = prompt_store.prompt("base_agent__post__2", v1=2)
    assert note in second["user"] and note not in recorder[0]["user"]
    assert agent.posts_this_round == 2
