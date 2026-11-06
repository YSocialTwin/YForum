"""F2: the 33 models, UUID identifiers, server-assigned ``seq``, constraints, reference data and the legacy-id mapping.

The reference data check ports the idea of ``YServerReddit/tests`` (the clean database ships the emotions) and runs only
when the reference is checked out.
"""

import sqlite3
import uuid

import pytest
from sqlalchemy import create_engine, insert, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.conftest import reference_root
from YForum import ids
from YForum.legacy_ids import MAX_LEGACY_ID, decode_legacy_id, legacy_id, map_reference
from YForum.YServer.classes import models as m
from YForum.YServer.classes.schema_migrations import apply_migrations
from YForum.YServer.classes.seed_data import EMOTIONS, seed_reference_data
from YForum.YServer.classes.sequences import allocator_for, forget
from YForum.YServer.federation import tables as federation

pytestmark = pytest.mark.unit


@pytest.fixture
def engine(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    apply_migrations(eng)
    ids.configure(1, 0)
    yield eng
    forget(eng)
    eng.dispose()


def _user(name="ann"):
    return m.User_mgmt(
        username=name,
        email=f"{name}@x.org",
        password="pw",
        joined_on="r",  # round id, see the model
    )


def test_there_are_33_models_and_11_federation_tables():
    assert set(m.MODEL_TABLES) <= set(m.Base.metadata.tables)
    assert len(m.MODEL_TABLES) == 33 and len(set(m.MODEL_TABLES)) == 33
    assert len(federation.TABLES) == 11
    assert set(federation.FederationBase.metadata.tables).isdisjoint(m.Base.metadata.tables)


def test_every_primary_key_is_a_string_uuid_column():
    for name in m.MODEL_TABLES:
        table = m.Base.metadata.tables[name]
        for column in table.primary_key.columns:
            assert str(column.type) == "VARCHAR(36)", f"{name}.{column.name}"


def test_no_integer_id_column_is_left_except_the_documented_ones():
    """Integer columns are counters, flags, days, hours, durations or memory round numbers, never row ids."""
    allowed_integer = {
        ("memory_interaction_events", "round_id"),
        ("memory_interaction_events", "last_accessed_round"),
        ("memory_social_cards", "last_round_id"),
        ("memory_social_cards", "last_updated_round"),
        ("memory_thread_cards", "last_seen_round_id"),
        ("memory_community_digests", "round_id"),
        ("memory_items", "round_id"),
        ("memory_items", "recency_anchor_round"),
        ("memory_items", "last_accessed_round"),
        ("images", "remote_article_id"),
    }
    suspicious = []
    for name in m.MODEL_TABLES:
        for column in m.Base.metadata.tables[name].columns:
            if str(column.type) != "INTEGER" or column.name == "seq":
                continue
            looks_like_id = column.name.endswith("_id") or column.name in {"round", "tid", "uid"}
            if looks_like_id and (name, column.name) not in allowed_integer:
                suspicious.append(f"{name}.{column.name}")
    assert suspicious == []


def test_seq_exists_exactly_on_the_listed_tables():
    with_seq = {name for name, t in m.Base.metadata.tables.items() if "seq" in t.c}
    assert with_seq == set(m.SEQ_TABLES)
    for name in m.SEQ_TABLES:
        column = m.Base.metadata.tables[name].c.seq
        assert str(column.type) == "INTEGER" and column.nullable is False and column.unique


def test_orm_inserts_get_uuid_ids_and_increasing_seq(engine):
    with Session(engine) as s:
        for i in range(5):
            s.add(_user(f"u{i}"))
        s.commit()
        rows = s.scalars(select(m.User_mgmt).order_by(m.User_mgmt.seq)).all()
    assert [r.seq for r in rows] == [1, 2, 3, 4, 5]
    assert [r.username for r in rows] == [f"u{i}" for i in range(5)]
    for row in rows:
        assert str(uuid.UUID(row.id)) == row.id
    assert len({r.id for r in rows}) == 5


def test_seq_is_per_table_and_never_reused_after_a_rollback(engine):
    with Session(engine) as s:
        s.add(_user("a"))
        s.add(m.Interests(interest="chess"))
        s.commit()
        s.add(_user("b"))
        s.flush()
        s.rollback()
        s.add(_user("c"))
        s.commit()
        seqs = dict(s.execute(select(m.User_mgmt.username, m.User_mgmt.seq)).all())
        assert s.scalar(select(m.Interests.seq)) == 1
    assert seqs == {"a": 1, "c": 3}  # a gap, not a reuse


def test_seq_continues_from_the_data_after_a_restart(engine, tmp_path):
    with Session(engine) as s:
        s.add_all([_user("a"), _user("b")])
        s.commit()
    forget(engine)
    other = create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with Session(other) as s:
        s.add(_user("c"))
        s.commit()
        assert s.scalar(select(m.User_mgmt.seq).where(m.User_mgmt.username == "c")) == 3
    other.dispose()


def test_two_engines_on_one_file_share_the_counter(engine, tmp_path):
    other = create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    assert allocator_for(engine) is allocator_for(other)
    other.dispose()


def test_next_block_gives_consecutive_numbers_for_core_inserts(engine):
    alloc = allocator_for(engine)
    first = alloc.next_block("post", 3)
    assert first == [1, 2, 3] and alloc.next("post") == 4 and alloc.current("post") == 4
    with pytest.raises(KeyError):
        alloc.next("hashtags")  # no seq column
    alloc.reset("post")
    assert alloc.next("post") == 1  # nothing stored: restarts from the data


def test_an_explicit_seq_is_kept_and_must_be_unique(engine):
    with Session(engine) as s:
        s.add(m.Interests(interest="a", seq=10))
        s.commit()
        s.add(m.Interests(interest="b", seq=10))
        with pytest.raises(IntegrityError):
            s.commit()


def test_sentinel_defaults_are_the_string_minus_one(engine):
    with Session(engine) as s:
        user = _user()
        s.add(user)
        s.flush()
        post = m.Post(tweet="hello", round="r", user_id=user.id)
        s.add(post)
        s.flush()
        assert (post.comment_to, post.shared_from) == ("-1", "-1")
        s.refresh(post)
        assert post.comment_to == "-1" and post.thread_id is None
        opinion = m.Agent_Opinion(agent_id=user.id, tid="r", topic_id="t", opinion=0.5)
        s.add(opinion)
        s.flush()
        assert (opinion.id_post, opinion.id_interacted_with) == ("-1", "-1")


def test_comment_dedupe_indexes_of_the_reference(engine):
    """One comment per (author, parent, round, dedupe_key) and one post per (author, client action id)."""
    with Session(engine) as s:
        user = _user()
        s.add(user)
        s.flush()

        def comment(**kw):
            base = dict(tweet="x", round="r1", user_id=user.id, dedupe_key="k", comment_to="p1")
            base.update(kw)
            return m.Post(**base)

        s.add_all([comment(comment_to="-1"), comment(comment_to="-1")])  # root posts: no uniqueness
        s.commit()
        s.add(comment())
        s.commit()
        s.add(comment())
        with pytest.raises(IntegrityError):
            s.commit()
        s.rollback()
        s.add(comment(round="r2"))  # another round: fine
        s.commit()
        s.add_all([comment(client_action_id="a1", dedupe_key=None)])
        s.commit()
        s.add(comment(client_action_id="a1", dedupe_key=None, comment_to="-1"))
        with pytest.raises(IntegrityError):
            s.commit()


def test_stress_reward_check_constraints_of_the_reference(engine):
    with Session(engine) as s:
        user = _user()
        s.add(user)
        s.flush()

        def row(**kw):
            base = dict(uid=user.id, variable="stress", value=0.5, type="aggregate", tid="r")
            base.update(kw)
            return m.StressReward(**base)

        s.add(row())
        s.commit()
        for bad in (
            row(variable="x"),
            row(type="x"),
            row(value=1.5),
            row(type="variation", value=-1.5),
        ):
            s.add(bad)
            with pytest.raises(IntegrityError):
                s.commit()
            s.rollback()
        s.add(row(type="variation", value=-0.5))
        s.commit()


def test_memory_card_uniqueness_of_the_reference(engine):
    with Session(engine) as s:
        s.add(m.MemoryCommunityDigest(run_id="run"))
        s.commit()
        s.add(m.MemoryCommunityDigest(run_id="run"))
        with pytest.raises(IntegrityError):
            s.commit()


def test_emotions_are_seeded_once_with_legacy_ids(engine):
    with engine.connect() as c:
        rows = c.execute(text("SELECT id, emotion, icon FROM emotions")).all()
    assert len(rows) == 28 == len(EMOTIONS)
    assert {r[0] for r in rows} == {legacy_id("emotions", n) for n, _, _ in EMOTIONS}
    assert seed_reference_data(engine) == 0  # idempotent


def test_emotion_seed_equals_the_reference_database():
    source = reference_root() / "YServerReddit" / "data_schema" / "database_clean_server.db"
    if not source.is_file():
        pytest.skip("YServerReddit is not checked out (set YFORUM_REF_ROOT)")
    with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as conn:
        rows = conn.execute("SELECT id, emotion, icon FROM emotions ORDER BY id").fetchall()
    assert tuple(tuple(r) for r in rows) == EMOTIONS


def test_federation_tables_are_created_on_demand(engine):
    assert not [t for t in inspect(engine).get_table_names() if t.startswith("federation_")]
    federation.ensure_tables(engine)
    federation.ensure_tables(engine)  # idempotent
    names = {t for t in inspect(engine).get_table_names() if t.startswith("federation_")}
    assert len(names) == 11
    columns = {
        c["name"]: str(c["type"]) for c in inspect(engine).get_columns("federation_membership")
    }
    assert columns["user_id"] == "VARCHAR(36)"
    with engine.begin() as c:
        c.execute(insert(federation.FederationExport), [{"post_id": "p", "tick": 1, "seq": 1}])


# ----------------------------------------------------------------------------- legacy id mapping


@pytest.mark.parametrize("table", ["post", "user_mgmt", "rounds"])
@pytest.mark.parametrize("old", [0, 1, 7, 12345, MAX_LEGACY_ID])
def test_legacy_id_is_deterministic_and_reversible(table, old):
    new = legacy_id(table, old)
    assert new == legacy_id(table, old)
    assert str(uuid.UUID(new)) == new and uuid.UUID(new).version == 8
    assert decode_legacy_id(new, ["post", "user_mgmt", "rounds"]) == (table, old)


def test_legacy_id_differs_between_tables_and_ids():
    values = {legacy_id(t, n) for t in ("post", "user_mgmt", "rounds", "follow") for n in range(50)}
    assert len(values) == 200


def test_ids_made_by_new_id_are_never_decoded_as_legacy():
    ids.configure(3, 0)
    assert all(decode_legacy_id(ids.new_id(), ["post", "user_mgmt"]) is None for _ in range(200))


def test_map_reference_keeps_none_and_the_sentinel_and_existing_uuids():
    assert map_reference("post", None) is None
    assert map_reference("post", -1) == "-1" == map_reference("post", "-1")
    assert map_reference("post", 5) == legacy_id("post", 5) == map_reference("post", "5")
    existing = str(uuid.uuid4())
    assert map_reference("stress_reward", existing) == existing


def test_legacy_id_refuses_out_of_range_ids():
    with pytest.raises(ValueError):
        legacy_id("post", -2)
    with pytest.raises(ValueError):
        legacy_id("post", MAX_LEGACY_ID + 1)


def test_next_number_follows_rows_written_by_another_process(engine):
    """A front end (the humans of YWeb) takes seq numbers of its own: the server must continue after them."""
    alloc = allocator_for(engine)
    assert alloc.next("interests") == 1
    with Session(engine) as s:
        s.add(m.Interests(interest="written elsewhere", seq=50))
        s.commit()
    assert alloc.next("interests") == 51
    assert alloc.next_block("interests", 2) == [52, 53]
