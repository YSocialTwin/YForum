"""Tables of the federation inside the YForum database (all additive; created only when federation is on).

The same eleven tables as ``YServerReddit/y_server/federation/tables.py`` with the identifiers of D-1: ``user_id``,
``post_id`` and ``local_id`` are UUID strings (``String(36)``). They live in a metadata of their own, so that the
data model and its creation do not change when the federation is off (as in YDating).

federation_membership: state of each local account as the coordinator told it (dormant, active, left).
federation_ref:        every content materialised from a cross-post (origin = federation) with its source.
federation_export:     posts handed to the bus, with the tick and the sequence number they were exported with, so that
                       exporting the same tick again gives the same messages (INV-05). ``seq`` here is the sequence
                       number of the export, as in the reference: it is not the insertion-order ``seq`` of the data model.
federation_state:      small key/value store (watermark of the posts that existed before the federation started).
"""

from sqlalchemy import Boolean, Column, Float, Integer, String, Text
from sqlalchemy.orm import declarative_base

FederationBase = declarative_base()


class FederationMembership(FederationBase):
    __tablename__ = "federation_membership"

    user_id = Column(String(36), primary_key=True)
    global_agent_id = Column(String(64), nullable=False, unique=True)
    state = Column(String(10), nullable=False)
    since_tick = Column(Integer, nullable=False, default=0)
    reason = Column(String(16), nullable=False, default="initial")


class FederationRef(FederationBase):
    __tablename__ = "federation_ref"

    local_kind = Column(String(16), primary_key=True)
    local_id = Column(String(36), primary_key=True)
    source_ref = Column(String(200), nullable=False)
    fed_msg_id = Column(String(200), nullable=False, unique=True)


class FederationQuoted(FederationBase):
    """Structured reference of the content of another agent that a cross-post shares (the thread ``post_id``)."""

    __tablename__ = "federation_quoted"

    post_id = Column(String(36), primary_key=True)
    author_name = Column(String(200), nullable=False)
    global_agent_id = Column(String(64), nullable=True)
    member = Column(String(64), nullable=False)
    source_ref = Column(String(200), nullable=True)
    text_excerpt = Column(Text, nullable=False, default="")


class FederationTopic(FederationBase):
    """Topics created on this platform because a cross-post brought them (topic migration)."""

    __tablename__ = "federation_topic"

    name = Column(String(20), primary_key=True)  # lower case, the name matched case-insensitively
    created_tick = Column(Integer, nullable=True)
    source_member = Column(String(64), nullable=False)


class FederationTopicOrigin(FederationBase):
    """Full name of a migrated topic longer than the 20 characters of ``interests``, and the name it was created with."""

    __tablename__ = "federation_topic_origin"

    original = Column(String(400), primary_key=True)  # lower case, spaces collapsed
    name = Column(String(20), nullable=False)  # the Interests.interest created for it
    source_member = Column(String(64), nullable=False)


class FederationExport(FederationBase):
    __tablename__ = "federation_export"

    post_id = Column(String(36), primary_key=True)
    tick = Column(Integer, nullable=True)
    seq = Column(Integer, nullable=True)


class FederationCrosspost(FederationBase):
    """The agent chose to cross-post a post to another platform with this text (crosspost.mode = agent_action).

    account_id, tick and seq are fixed at the first export of the post, so that a retry sends the same message.
    """

    __tablename__ = "federation_crosspost"

    post_id = Column(String(36), primary_key=True)
    member = Column(String(64), primary_key=True)
    text = Column(Text, nullable=False, default="")
    account_id = Column(String(64), nullable=True)
    tick = Column(Integer, nullable=True)
    seq = Column(Integer, nullable=True)


class FederationAttention(FederationBase):
    """Attention multiplier of the day for each account; an account without a row has multiplier 1."""

    __tablename__ = "federation_attention"

    user_id = Column(String(36), primary_key=True)
    day = Column(Integer, nullable=False)
    multiplier = Column(Float, nullable=False)


class FederationExposure(FederationBase):
    """exposure.v1 handed to the bus for a tick, fixed on the first export so that a retry sends the same messages."""

    __tablename__ = "federation_exposure_log"

    tick = Column(Integer, primary_key=True)
    seq = Column(Integer, primary_key=True)
    viewer_uid = Column(String(36), nullable=False)
    source_ref = Column(String(200), nullable=False)
    kind = Column(String(10), nullable=False)
    tie = Column(String(10), nullable=False)
    exact = Column(Boolean, nullable=False)


class FederationState(FederationBase):
    __tablename__ = "federation_state"

    key = Column(String(32), primary_key=True)
    value = Column(String(64), nullable=False)


class FederationProvisioned(FederationBase):
    """Accounts created here because the coordinator asked for them (INV-19); ``adopted`` tells which a client took."""

    __tablename__ = "federation_provisioned"

    user_id = Column(String(36), primary_key=True)
    global_agent_id = Column(String(64), nullable=False, unique=True)
    username = Column(String(50), nullable=False)
    interests_json = Column(String(1000), nullable=False, default="[]")
    adopted = Column(Boolean, nullable=False, default=False)


TABLES = (
    FederationMembership,
    FederationProvisioned,
    FederationRef,
    FederationExport,
    FederationState,
    FederationAttention,
    FederationExposure,
    FederationCrosspost,
    FederationQuoted,
    FederationTopic,
    FederationTopicOrigin,
)


def ensure_tables(engine) -> None:
    """CREATE TABLE IF NOT EXISTS for the federation tables on ``engine``."""
    FederationBase.metadata.create_all(engine, tables=[model.__table__ for model in TABLES])
