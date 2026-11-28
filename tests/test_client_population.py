"""Population loaders (YWeb and standalone formats), the network file and the generator of new agents."""

import csv
import json
import random

import pytest

from YForum.config_validation import validate
from YForum.YClient.population import (
    detect_format,
    generate_from_config,
    generate_profile,
    is_rule_based,
    load_network,
    load_population,
    sample_extra_interests,
)

pytestmark = pytest.mark.unit


from tests.support.client_stub import TOPICS  # noqa: E402


def config(**agents):
    topics = list(TOPICS)
    cfg = validate(
        {"agents": {"llm_agents": [None], "interests": topics, **agents}}, "config/client_config"
    )
    return cfg


YWEB = {
    "agents": [
        {
            "name": "ann",
            "email": "ann@x.org",
            "password": "pw",
            "type": "",
            "leaning": "Democrat",
            "age": 31,
            "interests": [["music", "art"], [3, 1]],
            "oe": "inventive/curious",
            "co": "efficient/organized",
            "ex": "outgoing/energetic",
            "ag": "friendly/compassionate",
            "ne": "resilient/confident",
            "rec_sys": "ReverseChrono",
            "frec_sys": "Jaccard",
            "language": "english",
            "owner": "admin",
            "education_level": "master",
            "round_actions": 2,
            "gender": "female",
            "nationality": "Italian",
            "toxicity": "no",
            "joined_on": 0,
            "is_page": 0,
            "daily_activity_level": 3,
            "profession": "nurse",
            "activity_profile": "Always On",
        },
        {"name": "page", "email": "p@x.org", "is_page": 1, "interests": []},
        {"name": "bob", "email": "bob@x.org", "interests": ["sport"], "type": "llama3.2"},
    ]
}
STANDALONE = {
    "agents": [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "username": "carol",
            "leaning": "neutral",
            "age": 40,
            "oe": "high",
            "recsys_type": "random",
            "frecsys_type": "default",
            "interests": [["music"], 2],
            "daily_activity_level": 2,
            "profession": "Engineer",
            "toxicity": "no",
        }
    ],
    "generation_config": {"num_additional_agents": 3},
}


def test_the_yweb_format_gives_every_field_of_the_reference_agent(tmp_path):
    path = tmp_path / "pop.json"
    path.write_text(json.dumps(YWEB))
    profiles, generation = load_population(path)
    assert [p.name for p in profiles] == ["ann", "bob"]  # the page is skipped
    ann = profiles[0]
    assert (ann.email, ann.password, ann.leaning, ann.age) == ("ann@x.org", "pw", "Democrat", 31)
    assert (ann.oe, ann.co, ann.ex, ann.ag, ann.ne) == (
        "inventive/curious",
        "efficient/organized",
        "outgoing/energetic",
        "friendly/compassionate",
        "resilient/confident",
    )
    assert (ann.education_level, ann.nationality, ann.toxicity, ann.language) == (
        "master",
        "Italian",
        "no",
        "english",
    )
    assert (ann.daily_activity_level, ann.profession, ann.round_actions, ann.is_page) == (
        3,
        "nurse",
        2,
        0,
    )
    assert ann.interests == ["music", "art"] and (ann.rec_sys, ann.frec_sys) == (
        "ReverseChrono",
        "Jaccard",
    )
    assert profiles[1].interests == ["sport"] and profiles[1].user_type == "llama3.2"
    assert generation == {}


def test_the_standalone_format_is_detected_and_read(tmp_path):
    assert detect_format(YWEB) == "yweb" and detect_format(STANDALONE) == "standalone"
    path = tmp_path / "pop.json"
    path.write_text(json.dumps(STANDALONE))
    profiles, generation = load_population(path)
    assert (
        len(profiles) == 1
        and profiles[0].name == "carol"
        and profiles[0].email == "carol@simulation.local"
    )
    assert (
        profiles[0].interests == ["music"] and profiles[0].rec_sys is None
    )  # "random" is the format's default
    assert generation["num_additional_agents"] == 3
    extra = generate_from_config(generation, config(), random.Random(1), {"carol"}, "admin")
    assert len(extra) == 3 and len({p.name for p in extra}) == 3


def test_the_network_file_keeps_known_pairs_and_skips_the_rest(tmp_path):
    path = tmp_path / "network.csv"
    with open(path, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerows(
            [
                ["follower", "followed"],
                ["ann", "bob"],
                ["bob", "ann"],
                ["ann", "zed"],
                ["ann", "ann"],
                [],
                ["bob"],
            ]
        )
    assert load_network(path, ["ann", "bob"]) == [("ann", "bob"), ("bob", "ann")]


def test_the_generator_makes_agents_inside_the_configured_ranges():
    cfg = config()
    used = set()
    rng = random.Random(7)
    profiles = [generate_profile(cfg, rng, "admin", used) for _ in range(60)]
    agents = cfg["agents"]
    assert len({p.name for p in profiles}) == 60 and used == {p.name for p in profiles}
    for p in profiles:
        assert 3 <= len(p.name) <= 15 and p.name == p.name.lower()
        assert agents["age"]["min"] <= p.age <= agents["age"]["max"]
        assert agents["n_interests"]["min"] <= len(p.interests) <= agents["n_interests"]["max"]
        assert set(p.interests) <= set(agents["interests"])
        assert p.leaning in agents["political_leanings"] and p.toxicity in agents["toxicity_levels"]
        assert p.oe in agents["big_five"]["oe"] and p.ne in agents["big_five"]["ne"]
        assert agents["round_actions"]["min"] <= p.round_actions <= agents["round_actions"]["max"]
        assert p.email.startswith(p.name + "@") and p.user_type == "" and p.is_page == 0


def test_the_generator_is_reproducible_with_the_same_random_source():
    cfg = config()
    first = generate_profile(cfg, random.Random(3), "admin", set())
    again = generate_profile(cfg, random.Random(3), "admin", set())
    other = generate_profile(cfg, random.Random(4), "admin", set())
    assert first == again and first != other


def test_extra_interests_are_a_sample_of_the_topics_of_the_experiment():
    cfg = config()
    sample = sample_extra_interests(cfg, random.Random(1))
    assert 1 <= len(sample) <= cfg["agents"]["n_interests"]["max"] and len(set(sample)) == len(
        sample
    )
    assert sample_extra_interests({"agents": {"interests": []}}, random.Random(1)) == []


def test_rule_based_means_llm_agents_is_a_single_null():
    assert is_rule_based({"agents": {"llm_agents": [None]}})
    assert not is_rule_based({"agents": {"llm_agents": ["llama3.2"]}})
    assert not is_rule_based({"agents": {"llm_agents": []}})
    assert not is_rule_based({})


def test_the_opinions_and_stubborn_topics_of_the_population_reach_the_profile(tmp_path):
    """YWeb's opinion page writes ``opinions`` ({topic: value}) and ``stubborn_topics`` per agent: both are kept."""
    agents = [
        {
            "username": "u1",
            "email": "u1@x",
            "interests": [["politics", "sport"], 2],
            "opinions": {"politics": 0.8, "sport": 1.7, "bad": "x"},
            "stubborn_topics": {"politics": True, "sport": False},
        },
        {"username": "u2", "email": "u2@x", "interests": [["sport"], 1], "opinions": None},
    ]
    for key, fmt in (("username", "standalone"), ("name", "yweb")):
        entries = [{**a, key: a["username"]} for a in agents]
        if key == "name":
            for e in entries:
                e.pop("username")
        path = tmp_path / f"{fmt}.json"
        path.write_text(json.dumps({"agents": entries}))
        profiles, _generation = load_population(path, fmt, "admin")
        first, second = profiles
        assert first.opinions == {"politics": 0.8, "sport": 1.0}  # clamped; unusable values dropped
        assert first.stubborn_topics == ["politics"]
        assert second.opinions is None and second.stubborn_topics == []


def test_agents_without_a_configured_model_get_one_from_the_client():
    from YForum.YClient.population import assign_models, load_population

    config = {"seed": 5, "agents": {"llm_agents": ["m1", "m2"]}}
    profiles = [
        _profile_named("a", "agent"),  # the placeholder of the YSocial populations
        _profile_named("b", "m2"),  # already a configured model: kept
        _profile_named("c", ""),
    ]
    assign_models(profiles, config)
    assert profiles[1].user_type == "m2"
    assert {p.user_type for p in profiles} <= {"m1", "m2"}
    again = [_profile_named("a", "agent"), _profile_named("c", "")]
    assign_models(again, config)
    assert [p.user_type for p in again] == [profiles[0].user_type, profiles[2].user_type]
    rule_based = [_profile_named("x", "agent")]
    assign_models(rule_based, {"agents": {"llm_agents": [None]}})
    assert rule_based[0].user_type == "agent"  # nothing to assign


def _profile_named(name, user_type):
    from YForum.YClient.classes.ray_models import AgentProfile

    return AgentProfile(name=name, email=f"{name}@x", password="p", user_type=user_type)
