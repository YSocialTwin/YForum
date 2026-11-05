"""The language-model agent: the attributes of the reference agent, the shim to the server, a whole client on the stub."""

import json

import pytest

from tests.support.client_stub import LocalRun
from tests.support.llm_run import llm_client_config, make_llm_agent, prompts, stub
from YForum import prompt_store
from YForum.YClient.generators import ActionContext
from YForum.YClient.llm import direct
from YForum.YClient.llm_agent import http_shim
from YForum.YClient.llm_agent.agent import LLMClientAgent
from YForum.YClient.llm_agent.reference_methods import NO_EM_EN_DASH_PROMPT_RULE

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _restore_backend():
    yield
    direct.set_backend(None)


# ---- the agent object -----------------------------------------------------------------------------------------------


def test_the_agent_has_the_defaults_and_clamps_of_the_reference():
    agent = make_llm_agent()
    assert (agent.comment_max_chars, agent.comment_max_sentences) == (220, 2)
    assert (agent.post_max_chars, agent.post_max_sentences) == (420, 3)
    assert agent.reply_rewrite_max_attempts == 1 and agent.reply_trim_fallback_enabled
    assert agent.anti_repetition_enabled and agent.anti_repetition_window_comments == 6
    assert (agent.max_replies_per_round, agent.reply_cooldown_rounds) == (2, 2)
    assert (agent.max_reply_chain_depth, agent.max_absolute_reply_depth) == (5, 5)
    assert agent.thread_browse_mode == "llm" and agent.thread_browse_top_k == 6
    assert agent.max_thread_context_chars == 3200
    assert (agent._base_temperature, agent._temperature_step, agent._temperature_cap) == (
        0.6,
        0.05,
        1.5,
    )
    assert agent.llm_config["config_list"][0]["model"] == "stubmodel"
    assert agent.llm_config["max_tokens"] == 800 and agent.llm_config["cache_seed"] is None


def test_thread_browse_values_are_clamped_as_the_reference_does():
    config = llm_client_config(
        agents={
            "thread_browse_max_nodes": 99999,
            "thread_browse_chunk_size": 0,
            "thread_browse_top_k": -3,
            "thread_browse_max_llm_steps": 50,
        }
    )
    agent = make_llm_agent(config=config)
    assert agent.thread_browse_max_nodes == 2000  # above the maximum
    assert agent.thread_browse_chunk_size == 20  # not positive: the default
    assert agent.thread_browse_top_k == 6
    assert agent.thread_browse_max_llm_steps == 10


def test_profile_values_are_the_attributes_the_prompts_read():
    agent = make_llm_agent()
    assert (agent.name, agent.user_id, agent.age, agent.type) == (
        "agent_one",
        "u1",
        33,
        "stubmodel",
    )
    assert agent.interests == ["gardening", "chess"] and agent.profession == "nurse"
    with pytest.raises(AttributeError):
        agent.not_an_attribute  # noqa: B018


def test_memory_affect_and_decision_log_are_on_by_default_as_in_the_reference():
    """F9 lifts the refusal of F6 (DV-6): the reference agent starts with all three on, and each can be turned off."""
    config = llm_client_config()
    for key in ("memory_enabled", "proactive_affect_enabled", "decision_logging_enabled"):
        config["agents"].pop(key)
    agent = make_llm_agent(config=config)
    assert (
        agent.memory_enabled and agent.proactive_affect_enabled and agent.decision_logging_enabled
    )
    assert (
        agent.memory_run_id and agent.memory_prompt_mode == "subtle_forum"
    )  # the default of the reference
    config = llm_client_config()
    config["agents"].update(
        memory_enabled=False, proactive_affect_enabled=False, decision_logging_enabled=False
    )
    off = make_llm_agent(config=config)
    assert not (off.memory_enabled or off.proactive_affect_enabled or off.decision_logging_enabled)
    assert off.memory_run_id is None


def test_every_client_process_derives_the_same_memory_run_id():
    on = llm_client_config(agents={"memory_enabled": True})
    first, second = make_llm_agent(config=on), make_llm_agent(config=on)
    assert first.memory_run_id == second.memory_run_id
    on["agents"]["memory_run_id"] = "my-run"
    assert make_llm_agent(config=on).memory_run_id == "my-run"


def test_rendering_localises_the_profile_and_appends_the_dash_rule():
    agent = make_llm_agent()
    rendered = agent._Agent__effify(
        "{self.name} is {self.age}, {self.leaning}. {interests}", interests=["a"]
    )
    assert rendered.startswith("agent_one is 33, Independent.")
    assert rendered.endswith(NO_EM_EN_DASH_PROMPT_RULE)
    assert prompt_store.get("base_agent__module__1") == NO_EM_EN_DASH_PROMPT_RULE


def test_the_roleplay_prompts_carry_the_custom_features_marker():
    agent = make_llm_agent()
    for key in ("agent_roleplay", "agent_roleplay_simple", "agent_roleplay_base"):
        assert agent.prompts[key].rstrip().endswith("{custom_features_clause}")
    # the file's own dict is not touched (every agent has a copy)
    assert "{custom_features_clause}" not in prompts()["agent_roleplay_base"]
    agent.custom_features = {"hobby": "chess"}
    assert "hobby: chess" in agent._Agent__effify(agent.prompts["agent_roleplay_base"])


def test_round_state_is_reset_after_the_agents_round():
    agent = make_llm_agent()
    agent.posts_this_round, agent.writing_actions_this_round, agent.replies_this_round = 2, 3, 1
    agent._recent_generated_comments.append("x")
    agent.llm_config["temperature"] = 1.1
    agent.reset_round_post_count()
    assert (agent.posts_this_round, agent.writing_actions_this_round, agent.replies_this_round) == (
        0,
        0,
        0,
    )
    assert agent._recent_generated_comments == [] and agent.llm_config["temperature"] == 0.6


def test_write_actions_ramp_the_temperature_per_round():
    agent = make_llm_agent()
    agent.writing_actions_this_round = 4
    assert agent._get_llm_config_for_write_action()["temperature"] == pytest.approx(0.8)
    agent.writing_actions_this_round = 100
    assert agent._get_llm_config_for_write_action()["temperature"] == 1.5  # the cap


# ---- the shim -------------------------------------------------------------------------------------------------------


class _Link:
    def __init__(self, **answers):
        self.answers, self.calls = answers, []

    def call(self, method, *args):
        self.calls.append((method, args))
        if method not in self.answers:
            raise AttributeError(method)
        answer = self.answers[method]
        return answer(*args) if callable(answer) else answer


def _binding(link=None, **kw):
    import random

    agent = make_llm_agent()
    return http_shim.Binding(
        link or _Link(), agent, random.Random(1), round_id=kw.pop("round_id", "round-uuid"), **kw
    )


def test_write_routes_become_actions_and_never_reach_the_server():
    binding = _binding()
    base = "yforum://server/"
    with http_shim.bind(binding):
        for route, body in (
            (
                "post",
                {
                    "tweet": "t",
                    "emotions": "joy",
                    "hashtags": ["#a"],
                    "mentions": [],
                    "topics": ["x"],
                },
            ),
            ("comment", {"post_id": "p1", "text": "c", "client_action_id": "k"}),
            ("reaction", {"post_id": "p1", "type": "like"}),
            ("reaction", {"post_id": "p2", "type": "dislike"}),
            ("follow", {"target": "u9", "action": "follow"}),
            ("follow", {"target": "u9", "action": "unfollow"}),
            ("report", {"post_id": "p1", "type": "toxic"}),
            ("set_user_interests", {"interests": ["a", "b"], "round": 3}),
            ("cast_preference", {"post_id": "p1", "vote": "R"}),
        ):
            assert http_shim.post(base + route, data=json.dumps(body)).status_code == 200
    assert binding.link.calls == []
    assert [(a.action_type, a.agent_id) for a in binding.actions] == [
        ("POST", "u1"),
        ("COMMENT", "u1"),
        ("LIKE", "u1"),
        ("DISLIKE", "u1"),
        ("FOLLOW", "u1"),
        ("UNFOLLOW", "u1"),
        ("REPORT", "u1"),
        ("SET_INTERESTS", "u1"),
        ("CAST", "u1"),
    ]
    post, comment = binding.actions[0].payload, binding.actions[1].payload
    assert post == {
        "tweet": "t",
        "emotions": "joy",
        "hashtags": ["#a"],
        "mentions": [],
        "topics": ["x"],
    }
    assert (
        comment["post_id"] == "p1" and comment["text"] == "c" and comment["client_action_id"] == "k"
    )
    assert binding.actions[4].payload == {"target": "u9"} and binding.actions[7].payload == {
        "topics": ["a", "b"]
    }


def test_reads_go_to_the_link_and_the_round_the_agent_counts_becomes_the_servers_round_id():
    link = _Link(get_user_interests=lambda body: [body])
    binding = _binding(link, clock=57)
    with http_shim.bind(binding):
        answer = http_shim.get(
            "yforum://server/get_user_interests", data=json.dumps({"round_id": 57, "n": 1})
        )
    assert answer.json() == [{"round_id": "round-uuid", "n": 1}]
    assert answer.__dict__["_content"] == answer._content  # what the reference reads


def test_a_route_the_server_does_not_have_answers_404_and_an_empty_list():
    binding = _binding()
    with http_shim.bind(binding):
        answer = http_shim.post("yforum://server/get_sentiment", data=json.dumps({"interests": []}))
    assert (answer.status_code, answer.json()) == (404, [])
    assert binding.unavailable == {"get_sentiment": 1}


def test_a_call_outside_a_generator_has_no_server_to_talk_to():
    with pytest.raises(RuntimeError, match="no server link"):
        http_shim.post("yforum://server/get_post", data="{}")


# ---- a whole client on the stub -------------------------------------------------------------------------------------


def _run(tmp_path, days=1, **kw):
    return LocalRun(tmp_path, llm_client_config(**kw)).start().run_days(days)


def test_language_model_agents_run_a_day_and_the_server_accepts_every_action(tmp_path):
    run = _run(tmp_path, simulation={"starting_agents": 80})
    batch = run.simulator.batch
    assert all(isinstance(a, LLMClientAgent) for a in run.simulator.roster)
    assert batch.rejected == 0 and batch.sent > 30
    assert {"POST", "SET_INTERESTS"} <= set(batch.by_type) and {"LIKE", "DISLIKE"} & set(
        batch.by_type
    )
    assert run.sql("select count(*) from post")[0][0] > 0
    # every text a model wrote went through the length rules
    texts = [t for (t,) in run.sql("select tweet from post where comment_to is not null")]
    assert all(
        len(t) <= 220 + 40 for t in texts
    )  # a comment is cut to comment_max_chars (a mention is added)
    assert len(run.simulator.recorder) > 100


def test_the_first_call_of_a_step_is_the_action_choice_with_the_reference_messages(tmp_path):
    run = _run(tmp_path)
    first = run.simulator.recorder[0]
    assert first["user"].startswith("Select one among the following comma-separated words")
    assert "##INPUT START##" in first["user"] and first["user"].rstrip().endswith(
        NO_EM_EN_DASH_PROMPT_RULE
    )
    assert first["system"].startswith("Act as requested by the Handler.")
    assert first["llm_config"]["config_list"][0]["model"] == "stubmodel"


def test_two_runs_with_the_same_seeds_write_the_same_database_content(tmp_path):
    def content(folder):
        folder.mkdir()
        run = _run(folder, simulation={"starting_agents": 40})
        return (
            run.sql("select tweet from post order by tweet"),
            run.sql("select count(*) from reactions"),
            [c["user"] for c in run.simulator.recorder][:60],
        )

    a = content(tmp_path / "a")
    b = content(tmp_path / "b")
    assert a[0] == b[0] and a[1] == b[1] and a[2] == b[2]


def test_the_mode_and_the_list_of_models_must_agree(tmp_path):
    (tmp_path / "x").mkdir()
    (tmp_path / "y").mkdir()
    with pytest.raises(ValueError, match="mode llm"):
        LocalRun(tmp_path / "x", llm_client_config(agents={"llm_agents": [None]}))
    with pytest.raises(ValueError, match="mode rule_based"):
        LocalRun(tmp_path / "y", llm_client_config(mode="rule_based"))


def test_the_agent_calls_the_model_once_per_prompt_with_the_agents_system_message(tmp_path):
    recorder = stub()
    agent = make_llm_agent()
    from tests.support.llm_run import llm_context
    from YForum.YClient.generators.llm import LLMSelectActionGenerator

    link = _Link(read=[], search=[], read_mentions=[], follow_suggestions={})
    generator = LLMSelectActionGenerator(llm_context(link), ["NONE"])
    result = generator.generate(agent)
    assert result.actions == [] and len(recorder) == 1
    assert recorder[0]["system"] == agent._Agent__effify(agent.prompts["agent_roleplay_base"])
    assert isinstance(agent, LLMClientAgent) and isinstance(llm_context(link), ActionContext)
