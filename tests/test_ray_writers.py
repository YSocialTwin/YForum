"""Two Ray clients write in parallel to the server actor (F3 validation, marked ``ray``).

The real ``ForumServer`` actor runs on a local cluster; two writer actors send posts, comments, reactions and a shared
idempotency token at the same time. Nothing may be duplicated or lost and ``seq`` stays unique. Kept out of the GitHub CI
like the other ray tests (``scripts/run_gate_tests.sh G3`` runs it).
"""

import os
import sqlite3

import pytest

from tests.ray_helpers import ray_processes, wait_for_no_new_ray_processes
from tests.test_post_service import user_payload

pytestmark = [pytest.mark.ray, pytest.mark.timeout(300)]

DB = {"type": "sqlite", "sqlite": {"filename": "ray_writers.db"}}
PER_WRITER = 20


@pytest.fixture(autouse=True)
def _local_ray(monkeypatch):
    monkeypatch.setenv("RAY_AUTH_MODE", os.environ.get("RAY_AUTH_MODE", "disabled"))


def test_two_ray_clients_write_in_parallel_without_duplicates_or_losses(tmp_path):
    import ray

    from YForum.YClient.classes.ray_models import ActionDTO
    from YForum.YServer.server import ForumServer

    before = ray_processes()
    ray.init(num_cpus=4, include_dashboard=False, logging_level="ERROR", ignore_reinit_error=True)
    try:
        server = ForumServer.remote(DB, str(tmp_path), 1, "srv", 60, {"seed": 11, "simulation": {}})
        assert ray.get(server.is_ready.remote())
        state = ray.get(server.get_state.remote())
        users = []
        for name in ("w1", "w2"):
            data = dict(user_payload(name), joined_on=state["round_id"])
            users.append(ray.get(server.register_user.remote(data))["id"])
        root = ray.get(
            server.add_post.remote({"user_id": users[0], "tweet": "root", "tid": state["round_id"]})
        )["post_id"]

        @ray.remote
        class Writer:
            def __init__(self, server, user_id, root, round_id, name):
                self.server, self.user_id, self.root, self.round_id, self.name = (
                    server,
                    user_id,
                    root,
                    round_id,
                    name,
                )

            def run(self, count):
                made = []
                for n in range(count):
                    answer = ray.get(
                        self.server.add_comment.remote(
                            {
                                "user_id": self.user_id,
                                "post_id": self.root,
                                "tid": self.round_id,
                                "text": f"{self.name} comment {n}",
                            }
                        )
                    )
                    made.append(answer["comment_id"])
                    ray.get(
                        self.server.add_reaction.remote(
                            {
                                "user_id": self.user_id,
                                "post_id": self.root,
                                "type": "like",
                                "tid": self.round_id,
                            }
                        )
                    )
                # the same action from both writers: it must exist once
                shared = ray.get(
                    self.server.add_comment.remote(
                        {
                            "user_id": self.user_id,
                            "post_id": self.root,
                            "tid": self.round_id,
                            "text": f"{self.name} says the shared thing",
                            "client_action_id": "shared",
                        }
                    )
                )
                return made, shared

        writers = [
            Writer.remote(server, users[0], root, state["round_id"], "w1"),
            Writer.remote(server, users[0], root, state["round_id"], "w2"),
        ]
        (made1, shared1), (made2, shared2) = ray.get([w.run.remote(PER_WRITER) for w in writers])
        assert len(set(made1 + made2)) == 2 * PER_WRITER  # ids are all different
        assert shared1["comment_id"] == shared2["comment_id"] and {
            shared1["deduped"],
            shared2["deduped"],
        } == {
            True,
            False,
        }
        # the typed path returns the created ids as well
        results = ray.get(
            server.submit_actions.remote("c", [ActionDTO(users[1], "POST", {"content": "typed"})])
        )
        assert results[0].success and len(results[0].new_ids) == 1

        with sqlite3.connect(tmp_path / "ray_writers.db") as db:
            posts, seqs = db.execute("select count(*), count(distinct seq) from post").fetchone()
            reactions, rseqs = db.execute(
                "select count(*), count(distinct seq) from reactions"
            ).fetchone()
            count = db.execute("select reaction_count from post where id = ?", (root,)).fetchone()[
                0
            ]
        assert (
            posts == seqs == 1 + 2 * PER_WRITER + 1 + 1
        )  # root, comments, the shared action once, the typed post
        assert reactions == rseqs == count == 2 * PER_WRITER
        ray.kill(server)
    finally:
        ray.shutdown()
    assert wait_for_no_new_ray_processes(before) == {}
