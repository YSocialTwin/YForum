"""INV-17 in the forum server: accounts are reported by username and the global id comes from the coordinator, never from the local id.

Port of ``YServerReddit/tests/federation_bindings_impl.py`` (accounts created on request included; INV-19). Skipped without the SDK.
"""

import pytest
from sqlalchemy import select

from tests.support import federation_sdk

federation_sdk.require()

from ysocial_federation.schemas import MembershipChange  # noqa: E402

from tests.support.federation_host import Forum  # noqa: E402
from YForum.YServer.classes.models import (  # noqa: E402
    Interests,
    Post,
    User_interest,
    User_mgmt,
)
from YForum.YServer.federation.adapter import YForumAdapter  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture()
def forum(tmp_path):
    return Forum(tmp_path)


@pytest.fixture()
def bound(forum, tmp_path):
    a = YForumAdapter(
        "forum",
        1,
        host=forum.server,
        bindings_file=str(tmp_path / "bindings.db"),
        export_policy="all",
    )
    forum.server.services.config.extra["federation_adapter"] = a
    return a


def offered_names(adapter):
    return sorted(o["username"] for o in adapter.account_bindings())


def test_accounts_are_offered_by_username_once(forum, bound):
    offered = bound.account_bindings()
    assert sorted((o["username"], o["local_account_id"]) for o in offered) == sorted(
        (f"u{i}", forum.users[i]) for i in (1, 2, 3)
    )
    bound.bindings_reported(
        offered,
        [
            {"global_agent_id": "12", "local_account_id": forum.users[1]},
            {"global_agent_id": "30", "local_account_id": forum.users[3]},
        ],
    )
    assert bound.account_bindings() == []
    with forum.session() as s:
        s.add(
            User_mgmt(
                username="u4",
                password="x",
                email="u4@x.org",
                joined_on=forum.server.current_round_id,
            )
        )
        s.commit()
        u4 = s.scalar(select(User_mgmt.id).where(User_mgmt.username == "u4"))
    offered = bound.account_bindings()
    assert offered == [{"username": "u4", "local_account_id": u4}]
    bound.bindings_reported(offered, [])
    assert bound.account_bindings() == []
    assert {"username": "u4", "local_account_id": u4} in bound.account_bindings(retry=True)


def test_the_global_id_is_the_bound_one_and_never_the_local_id(forum, bound):
    u = forum.users
    bound.bindings_reported(
        bound.account_bindings(), [{"global_agent_id": "12", "local_account_id": u[1]}]
    )
    assert bound.agent_of(u[1]) == "12" and bound.user_of("12") == u[1]
    assert bound.agent_of(u[2]) == f"unbound:{u[2]}"
    assert bound.user_of(u[2]) is None and bound.user_of(u[3]) is None


def test_membership_reaches_the_account_of_the_bound_agent(forum, bound):
    u = forum.users
    bound.bindings_reported(
        bound.account_bindings(), [{"global_agent_id": "12", "local_account_id": u[1]}]
    )
    bound.apply_membership(
        [
            MembershipChange("12", "dormant", 0, "initial"),
            MembershipChange(u[3], "dormant", 0, "initial"),
        ]
    )
    assert bound.is_active(u[1]) is False and bound.is_active(u[3]) is True


def test_only_bound_accounts_are_exported(forum, bound):
    u = forum.users
    bound.bindings_reported(
        bound.account_bindings(), [{"global_agent_id": "12", "local_account_id": u[1]}]
    )
    bound.export_outbox(0)  # fixes the watermark
    forum.post(1, "from a federation agent")
    forum.post(2, "from an account the federation does not know")
    out = bound.export_outbox(3)
    assert [e.payload["global_agent_id"] for e in out] == ["12"]


def test_a_restart_keeps_the_bindings(forum, tmp_path):
    path = str(tmp_path / "again.db")
    first = YForumAdapter("forum", 1, host=forum.server, bindings_file=path)
    first.bindings_reported(
        first.account_bindings(), [{"global_agent_id": "12", "local_account_id": forum.users[2]}]
    )
    second = YForumAdapter("forum", 1, host=forum.server, bindings_file=path)
    assert second.agent_of(forum.users[2]) == "12" and second.account_bindings() == []


def test_without_a_bindings_file_nothing_changes(forum):
    a = YForumAdapter("forum", 1, host=forum.server)
    u2 = forum.users[2]
    assert a.account_bindings() == [] and a.agent_of(u2) == u2 and a.user_of(u2) == u2


def test_provisioned_accounts_are_created_bound_and_offered_to_a_client_once(forum, bound):
    from YForum.YServer.federation import visibility

    req = {
        "global_agent_id": "40",
        "username": "newcomer",
        "interests": ["jazz", "sport"],
        "oe": "inventive/curious",
        "leaning": "Democrat",
        "age": 31,
        "gender": "female",
        "nationality": "Italian",
        "toxicity": "no",
        "profession": "nurse",
        "language": "it",
        "profile": {"co": "organized/efficient"},
    }
    done = bound.provision_accounts(
        [
            req,
            {"global_agent_id": "41", "username": "u1", "interests": []},  # already an account
            {"global_agent_id": "42", "username": "x" * 16, "interests": []},
        ]
    )  # not a username
    by = {d["global_agent_id"]: d["local_account_id"] for d in done}
    assert set(by) == {"40", "41"} and by["41"] == forum.users[1]
    uid = by["40"]
    assert (
        bound.agent_of(uid) == "40" and bound.user_of("40") == uid
    )  # bound: the agent acts, no `unbound:` id
    assert bound._federated(uid) and bound.is_active(uid)
    with forum.session() as s:
        user = s.get(User_mgmt, uid)
        assert (
            user.oe,
            user.co,
            user.leaning,
            user.age,
            user.gender,
            user.nationality,
            user.profession,
            user.language,
            user.toxicity,
        ) == (
            "inventive/curious",
            "organized/efficient",
            "Democrat",
            31,
            "female",
            "Italian",
            "nurse",
            "it",
            "no",
        )
        assert (
            user.owner == "federation"
            and user.user_type == "user"
            and user.email == "newcomer@federation.local"
        )
        names = {i.iid: i.interest for i in s.scalars(select(Interests))}
        assert sorted(
            names[r.interest_id] for r in s.scalars(select(User_interest).filter_by(user_id=uid))
        ) == ["jazz", "sport"]
    assert [(p["username"], p["interests"]) for p in bound.provisioned_accounts()] == [
        ("newcomer", ["jazz", "sport"])
    ]
    assert all(
        o["username"] != "newcomer" for o in bound.account_bindings()
    )  # known: never offered again
    forum.server.federation_service = visibility.FederationService(bound)
    assert [a["username"] for a in forum.server.federation_provisioned()["accounts"]] == [
        "newcomer"
    ]
    assert forum.server.federation_provisioned_adopted({"user_ids": [uid]}) == {"ok": True}
    assert forum.server.federation_provisioned()["accounts"] == []
    assert [
        a["username"] for a in forum.server.federation_provisioned({"all": "1"})["accounts"]
    ] == ["newcomer"]
    bound.mark_adopted([uid])
    assert bound.provisioned_accounts() == []


def test_provisioning_twice_gives_the_same_account_and_creates_nothing_new(forum, bound):
    req = [{"global_agent_id": "40", "username": "newcomer", "interests": ["jazz"]}]
    first = bound.provision_accounts(req)
    with forum.session() as s:
        users = s.query(User_mgmt).count()
    assert bound.provision_accounts(req) == first
    with forum.session() as s:
        assert s.query(User_mgmt).count() == users
    assert len(bound.provisioned_accounts()) == 1


def test_a_provisioned_account_survives_a_restart_and_acts_through_the_normal_routes(
    forum, tmp_path
):
    path = str(tmp_path / "prov.db")
    first = YForumAdapter("forum", 1, host=forum.server, bindings_file=path)
    uid = first.provision_accounts(
        [{"global_agent_id": "40", "username": "newcomer", "interests": []}]
    )[0]["local_account_id"]
    assert YForumAdapter("forum", 1, host=forum.server, bindings_file=path).agent_of(uid) == "40"
    assert all(
        o["username"] != "newcomer" for o in first.account_bindings()
    )  # the coordinator already knows it
    out = forum.server.add_post(
        {
            "user_id": uid,
            "tweet": "hello from a provisioned agent",
            "emotions": [],
            "hashtags": [],
            "mentions": [],
            "topics": [],
            "tid": forum.server.current_round_id,
        }
    )  # the normal route accepts the new account
    assert out["status"] == 200
    with forum.session() as s:
        assert s.query(Post).filter_by(user_id=uid).count() == 1
    got = forum.server.get_user({"username": "newcomer", "email": "newcomer@federation.local"})
    assert got["id"] == uid  # what the client's load=True path reads


def test_provisioning_without_a_bindings_file_still_creates_the_account_and_changes_nothing_else(
    forum,
):
    a = YForumAdapter("forum", 1, host=forum.server)
    done = a.provision_accounts(
        [{"global_agent_id": "40", "username": "newcomer", "interests": []}]
    )
    assert done[0]["global_agent_id"] == "40" and a.agent_of(done[0]["local_account_id"]) == "40"
    u2 = forum.users[2]
    assert a.agent_of(u2) == u2 and a.user_of(u2) == u2  # the rest of the identity map is unchanged


def test_a_provisioned_account_gets_the_recommenders_most_used_on_the_platform(forum, bound):
    """The model's placeholder "default" is not a recommender: the client could not read the account back on a restart."""
    with forum.session() as s:
        for i, (rec, frec) in enumerate(
            (
                ("CommonInterests", "FollowRecSys"),
                ("CommonInterests", "FollowRecSys"),
                ("ReverseChrono", "Jaccard"),
            )
        ):
            s.add(
                User_mgmt(
                    username=f"maj{i}",
                    password="x",
                    email=f"maj{i}@x.org",
                    joined_on=forum.server.current_round_id,
                    recsys_type=rec,
                    frecsys_type=frec,
                )
            )
        s.commit()
        assert bound._majority_recsys(s) == {
            "recsys_type": "CommonInterests",
            "frecsys_type": "FollowRecSys",
        }
    bound.provision_accounts([{"global_agent_id": "88", "username": "newcomer3", "interests": []}])
    with forum.session() as s:
        user = s.query(User_mgmt).filter_by(username="newcomer3").one()
        assert (user.recsys_type, user.frecsys_type) == ("CommonInterests", "FollowRecSys")
