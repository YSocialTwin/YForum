"""The simulator against an in-process server: population, a day of activity, the daily tasks, restart and reproducibility."""

import csv
import json
import sqlite3
import sys
from pathlib import Path

import pytest

from tests.support.client_stub import LocalRun, client_config

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import yforum_metrics as ym  # noqa: E402

pytestmark = pytest.mark.integration


def test_the_initial_population_is_registered_with_its_interests_and_recommenders(tmp_path):
    run = LocalRun(tmp_path, client_config()).start()
    assert len(run.simulator.roster) == 40
    assert run.sql("select count(*) from user_mgmt")[0][0] == 40
    assert run.sql("select recsys_type, frecsys_type, count(*) from user_mgmt group by 1, 2") == [
        ("ReverseChronoFollowersPopularity", "PreferentialAttachment", 40)
    ]
    assert run.sql("select count(distinct user_id) from user_interest")[0][0] == 40
    # the global topics of the experiment are known to the server
    assert run.sql("select count(*) from interests")[0][0] == len(run.config["agents"]["interests"])
    assert all(
        a.user_id and a.recsys.content_rec_sys.params["uid"] == a.user_id
        for a in run.simulator.roster
    )


def test_a_day_produces_posts_comments_and_reactions_and_the_server_accepts_every_action(tmp_path):
    run = LocalRun(tmp_path, client_config(simulation={"starting_agents": 100})).start().run_days(2)
    batch = run.simulator.batch
    assert batch.rejected == 0 and batch.sent > 50
    assert {"POST", "COMMENT", "SET_INTERESTS"} <= set(batch.by_type) and {"LIKE", "DISLIKE"} & set(
        batch.by_type
    )
    m = ym.compute_metrics(run.db_path, 2, 100)
    assert m["posts"] > 0 and m["comments"] > 0 and m["reactions_total"] > 0
    assert (
        m["follows"] == 0 and m["reports"] == 0 and m["hashtag_uses"] == 0
    )  # the rule-based reference never does these
    assert m["distinct_texts"] == 2  # "sample post" and "comment"
    assert (
        m["posts_with_topic"] == m["posts"] + m["comments"]
    )  # comments carry the topics of their thread (as in the baseline)
    assert (
        run.sql("select count(*) from rounds")[0][0] == 49
    )  # 48 slots and the one the clock moved to
    assert run.sql("select min(day), max(day), min(hour), max(hour) from rounds")[0] == (
        0,
        2,
        0,
        23,
    )


def test_the_active_agents_per_slot_follow_the_hourly_activity(tmp_path):
    run = LocalRun(tmp_path, client_config(simulation={"starting_agents": 100})).start()
    ins = run.server.get_instruction("c1")
    out = run.simulator.run_slot(ins.day, ins.slot)
    assert out["active"] == max(int(100 * run.config["simulation"]["hourly_activity"]["0"]), 1)


def test_end_of_day_adds_and_removes_agents_by_the_configured_percentages(tmp_path):
    cfg = client_config(
        simulation={
            "starting_agents": 100,
            "percentage_new_agents_iteration": 0.1,
            "percentage_removed_agents_iteration": 0.05,
        }
    )
    run = LocalRun(tmp_path, cfg).start().run_days(1)
    active = len(run.simulator.daily_active)
    removed = max(1, int(100 * 0.05))
    added = max(1, int(active * 0.1))
    assert run.sql("select count(*) from user_mgmt where left_on is not null")[0][0] == removed
    assert run.sql("select count(*) from user_mgmt")[0][0] == 100 + added
    assert len(run.simulator.roster) == 100 - removed + added
    saved = json.loads(run.simulator.agents_file.read_text())["agents"]
    assert len(saved) == len(
        run.simulator.roster
    )  # the roster file holds the agents that are still in


def test_the_network_file_is_applied_when_the_population_is_created(tmp_path):
    names = [f"user_{i}" for i in range(5)]
    population = {
        "agents": [
            {
                "name": n,
                "email": f"{n}@x.org",
                "password": "p",
                "type": "",
                "leaning": "Democrat",
                "age": 30,
                "interests": ["music"],
                "oe": "a",
                "co": "b",
                "ex": "c",
                "ag": "d",
                "ne": "e",
                "language": "en",
                "owner": "admin",
                "education_level": "bachelor",
                "round_actions": 1,
                "gender": "male",
                "nationality": "American",
                "toxicity": "no",
                "is_page": 0,
            }
            for n in names
        ]
    }
    (tmp_path / "pop.json").write_text(json.dumps(population))
    with open(tmp_path / "network.csv", "w", newline="") as handle:
        csv.writer(handle).writerows(
            [["user_0", "user_1"], ["user_1", "user_0"], ["user_2", "user_1"], ["user_2", "nobody"]]
        )
    cfg = client_config(population={"file": "pop.json", "network_file": "network.csv"})
    run = LocalRun(tmp_path, cfg).start()
    assert len(run.simulator.roster) == 5
    edges = run.sql(
        "select a.username, b.username from follow f join user_mgmt a on a.id = f.user_id "
        "join user_mgmt b on b.id = f.follower_id order by a.username, b.username"
    )
    assert edges == [
        ("user_0", "user_1"),
        ("user_1", "user_0"),
        ("user_2", "user_1"),
    ]  # stored as "user_id follows follower_id"


def test_follow_and_follow_back_work_when_their_probabilities_are_set(tmp_path):
    # not the baseline setting (there the follow probabilities are 0): this exercises the follow paths end to end
    cfg = client_config(
        simulation={
            "starting_agents": 100,
            "percentage_new_agents_iteration": 0,
            "percentage_removed_agents_iteration": 0,
        },
        agents={
            "probability_of_daily_follow": 1.0,
            "probability_of_secondary_follow": 1.0,
            "probability_of_follow_back": 1.0,
        },
    )
    run = LocalRun(tmp_path, cfg).start().run_days(3)
    m = ym.compute_metrics(run.db_path, 3, 100)
    assert m["follows"] > 0 and m["unfollows"] >= 0
    assert run.simulator.batch.rejected == 0
    followed = run.sql("select count(distinct follower_id) from follow where action = 'follow'")[0][
        0
    ]
    assert followed > 0


def test_two_runs_with_the_same_seed_and_one_client_leave_the_same_database(tmp_path):
    prints = []
    for name in ("one", "two"):
        folder = tmp_path / name
        folder.mkdir()
        run = (
            LocalRun(folder, client_config(simulation={"starting_agents": 60})).start().run_days(2)
        )
        prints.append(ym.fingerprint(run.db_path))
    assert prints[0][0] == prints[1][0] and prints[0][1] == prints[1][1]
    assert prints[0][1]["post"] > 0


def test_another_seed_leaves_another_database(tmp_path):
    prints = []
    for seed in (1, 2):
        folder = tmp_path / str(seed)
        folder.mkdir()
        run = (
            LocalRun(folder, client_config(seed=seed, simulation={"starting_agents": 60}))
            .start()
            .run_days(1)
        )
        prints.append(ym.fingerprint(run.db_path)[0])
    assert prints[0] != prints[1]


def test_a_restart_resumes_the_saved_agents_and_the_clock(tmp_path):
    cfg = client_config(
        simulation={"starting_agents": 50, "percentage_removed_agents_iteration": 0.04}
    )
    first = LocalRun(tmp_path, cfg).start().run_days(1)
    roster = {a.name: a.user_id for a in first.simulator.roster}
    users_before = first.sql("select count(*) from user_mgmt")[0][0]
    posts_before = first.sql("select count(*) from post")[0][0]

    second = LocalRun(
        tmp_path, cfg
    )  # a new server over the same database, a new client over the same folder
    second.start()
    assert {
        a.name: a.user_id for a in second.simulator.roster
    } == roster  # the same agents with the same ids
    assert (
        second.sql("select count(*) from user_mgmt")[0][0] == users_before
    )  # nobody registered twice
    assert second.server.get_state()["day"] == 2
    second.run_days(1)
    assert second.sql("select count(*) from post")[0][0] >= posts_before
    assert second.sql("select max(day) from rounds")[0][0] == 2


def test_a_restart_does_not_give_the_agents_their_interests_twice(tmp_path):
    cfg = client_config()
    first = LocalRun(tmp_path, cfg).start()
    rows = first.sql("select count(*) from user_interest")[0][0]
    LocalRun(tmp_path, cfg).start()
    assert first.sql("select count(*) from user_interest")[0][0] == rows


def test_a_rule_based_client_refuses_a_list_of_models(tmp_path):  # from F6 the mode is llm
    cfg = client_config()
    cfg["agents"]["llm_agents"] = ["llama3.2"]
    with pytest.raises(ValueError, match="mode rule_based"):
        LocalRun(tmp_path, cfg)


def test_the_follow_edges_and_users_are_visible_to_a_plain_sqlite_reader(tmp_path):
    run = LocalRun(tmp_path, client_config()).start()
    with sqlite3.connect(run.db_path) as con:
        assert (
            con.execute("select count(*) from user_mgmt where user_type = ''").fetchone()[0] == 40
        )


def test_archetype_sampling_is_off_by_default_and_refused_when_enabled(tmp_path):
    from YForum.YClient.simulator import Simulator  # noqa: F401

    cfg = client_config()
    assert cfg["simulation"].get("agent_archetypes", {}).get("enabled", False) is False
    cfg = client_config(simulation={"agent_archetypes": {"enabled": True}})
    with pytest.raises(ValueError, match="archetypes"):
        LocalRun(tmp_path, cfg).start()
