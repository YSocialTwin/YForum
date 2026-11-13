"""ActionRouter and the orchestrator with the services: actions in, ``ActionResult`` with the created ids out."""

import pytest

from tests.test_post_service import user_payload
from YForum.YClient.classes.ray_models import ActionDTO
from YForum.YServer.action_processors import ActionContext, ActionRouter
from YForum.YServer.server import SERVICE_METHODS, ForumServer, ForumServerCore

pytestmark = pytest.mark.unit

DB = {"type": "sqlite", "sqlite": {"filename": "server.db"}}


@pytest.fixture
def server(tmp_path):
    srv = ForumServerCore(
        DB, str(tmp_path), 1, "srv", 60, {"seed": 3, "simulation": {"num_slots_per_day": 3}}
    )
    srv.register_client("c1", 5)
    return srv


def make_users(server):
    out = {}
    for name in ("ann", "ben"):
        data = user_payload(name)
        data["joined_on"] = server.current_round_id
        out[name] = server.register_user(data)["id"]
    return out


def test_every_action_type_has_a_processor_and_unknown_ones_are_rejected(server):
    router = server.action_router
    assert {"POST", "COMMENT", "LIKE", "DISLIKE", "FOLLOW", "UNFOLLOW", "REPORT"} <= set(
        router.processors
    )
    context = ActionContext(server.current_round_id, 1, 1)
    result = router.route(ActionDTO("a", "TELEPORT", {}), context)
    assert not result.success and "unsupported" in result.error
    assert not router.route(object(), context).success


def test_a_slot_of_actions_returns_the_created_ids(server):
    users = make_users(server)
    results = server.submit_actions(
        "c1", [ActionDTO(users["ann"], "POST", {"content": "Hello forum", "hashtags": ["#intro"]})]
    )
    assert [r.success for r in results] == [True] and len(results[0].new_ids) == 1
    post_id = results[0].metadata["post_id"]
    assert server.get_post({"post_id": post_id}) == "Hello forum"
    server.register_client("c1", 5)
    actions = [
        ActionDTO(
            users["ben"],
            "COMMENT",
            {"post_id": post_id, "content": "Welcome", "client_action_id": "k1"},
        ),
        {"agent_id": users["ben"], "action_type": "LIKE", "payload": {"post_id": post_id}},
        ActionDTO(users["ben"], "FOLLOW", {"target": users["ann"]}),
        ActionDTO(users["ben"], "REPORT", {"post_id": post_id, "type": "toxic"}),
        ActionDTO(users["ben"], "UNFOLLOW", {"target": users["ann"]}),
        ActionDTO(users["ben"], "DANCE", {}),
    ]
    results = server.submit_actions("c1", actions)
    assert [r.success for r in results] == [True, True, True, True, True, False]
    comment_id = results[0].metadata["comment_id"]
    assert server.get_thread_root({"post_id": comment_id}) == post_id
    assert all(r.new_ids for r in results[:5])
    assert server.get_post_community(post_id) == {"topic_ids": [], "names": {}}
    assert (
        server.check_follow_relationship({"follower_id": users["ann"], "user_id": users["ben"]})[
            "is_following"
        ]
        is False
    )


def test_the_action_uses_the_round_of_the_clock(server):
    users = make_users(server)
    round_before = server.current_round_id
    post_id = server.submit_actions(
        "c1", [ActionDTO(users["ann"], "POST", {"content": "Round probe"})]
    )[0].metadata["post_id"]
    assert server.services.post_repo.get_post(post_id)["round"] == round_before
    assert server.current_round_id != round_before  # the only client submitted: the clock advanced


def test_routes_are_methods_of_the_server_and_of_the_actor_class(server):
    for name, _service, _method in SERVICE_METHODS:
        assert callable(getattr(server, name)) and callable(getattr(ForumServerCore, name))
        assert hasattr(ForumServer, name), name  # the Ray actor class exposes them too
    assert server.get_user_id({"username": "nobody"}) == {"id": None}
    assert server.get_active_system_messages({"user_id": None}) == []


def test_shutdown_needs_something_to_stop(server):
    with pytest.raises(RuntimeError):
        server.shutdown()
    stopped = []
    server.set_shutdown_hook(lambda: stopped.append(True))
    assert server.shutdown() == {"status": 200} and stopped == [True]


def test_services_follow_a_database_change(server, tmp_path):
    make_users(server)
    server.change_database({"type": "sqlite", "sqlite": {"filename": "other.db"}})
    assert server.get_user_id({"username": "ann"}) == {"id": None}
