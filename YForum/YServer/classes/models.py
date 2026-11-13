"""SQLAlchemy models of the YForum database.

The 33 models of ``YServerReddit/y_server/modals.py`` (``tests/parity/schema.md``) with the column names and logical
types of the reference. Every difference from the reference schema is listed in ``tests/parity/schema_allowlist.md``
and approved at gate G2; ``scripts/schema_diff.py`` fails on any difference that the list does not cover.

Identifier strategy (D-1 = UUID strings, Q-2):

* every primary key, every foreign key and every column that holds the id of another row is a ``String(36)`` UUID
  (``YForum.ids.new_id``), including the columns that hold a round id (``post.round``, ``user_mgmt.joined_on``, ...);
* the "no value" sentinel of the reference, ``-1`` in ``comment_to``, ``shared_from``, ``agent_opinion.id_post`` and
  ``agent_opinion.id_interacted_with``, is the string ``'-1'``;
* where the reference orders by the autoincrement id (insertion order) the table has ``seq``, an integer assigned by
  the server (``YForum.YServer.classes.sequences``), unique and monotonic: ordering and tie-breaks use ``seq``, never
  the UUID;
* the round columns of the memory tables (``round_id``, ``last_accessed_round``, ...) stay integers and hold
  ``rounds.seq``: the memory code subtracts rounds to measure recency, which a UUID cannot do.

Reference columns that the reference declares in a different place (``websites.fetch_images_*``, ``stress_reward.action``,
``post.moderated``, ...) are plain columns here and ``schema_migrations`` adds them to an older database.
"""

from sqlalchemy import (
    REAL,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import declarative_base

from YForum.ids import new_id

Base = declarative_base()

ID_LENGTH = 36
NO_VALUE = "-1"  # the reference's -1 sentinel for "no parent", "not shared", "no post"


def id_column(*args, **kwargs):
    """A ``String(36)`` column that holds the id of a row (primary key when ``primary_key=True``)."""
    if kwargs.get("primary_key"):
        kwargs.setdefault("default", new_id)
    return Column(String(ID_LENGTH), *args, **kwargs)


class SeqMixin:
    """Insertion order assigned by the server (see ``sequences``); never derived from the UUID."""

    seq = Column(Integer, nullable=False, unique=True)


# Tables with a ``seq`` column: those the reference (server or YWeb) orders by their autoincrement id.
SEQ_TABLES = (
    "user_mgmt",
    "rounds",
    "post",
    "follow",
    "reactions",
    "mentions",
    "interests",
    "articles",
    "images",
    "post_sentiment",
    "agent_opinion",
    "memory_interaction_events",
    "memory_items",
    "memory_community_digests",
)


class User_mgmt(SeqMixin, Base):
    __tablename__ = "user_mgmt"

    id = id_column(primary_key=True)
    username = Column(String(15), nullable=False, unique=True)
    email = Column(String(50), nullable=False, unique=True)
    password = Column(String(80), nullable=False)
    leaning = Column(String(10), default="neutral")
    user_type = Column(String(10), nullable=False, default="user")
    age = Column(Integer, default=0)
    oe = Column(String(50))
    co = Column(String(50))
    ex = Column(String(50))
    ag = Column(String(50))
    ne = Column(String(50))
    recsys_type = Column(String(50), default="default")
    frecsys_type = Column(String(50), default="default")
    language = Column(String(10), default="en")
    owner = Column(String(10), default=None)
    education_level = Column(String(10), default=None)
    joined_on = id_column(nullable=False)  # round id
    gender = Column(String(10), default=None)
    nationality = Column(String(15), default=None)
    round_actions = Column(Integer, default=3)
    toxicity = Column(String(10), default="no")
    is_page = Column(Integer, default=0)
    left_on = id_column(default=None)  # round id
    daily_activity_level = Column(Integer(), default=1)
    profession = Column(String(50), default="")
    cover_image = Column(String(400), nullable=False, default="")


class Post(SeqMixin, Base):
    __tablename__ = "post"

    id = id_column(primary_key=True)
    tweet = Column(String(500), nullable=False)
    round = id_column(nullable=False)  # round id
    post_img = Column(String(20))
    user_id = id_column(ForeignKey("user_mgmt.id"), nullable=False)
    comment_to = id_column(default=NO_VALUE)
    thread_id = id_column()
    news_id = id_column(ForeignKey("articles.id"), default=None)
    image_id = id_column(ForeignKey("images.id"), default=None)
    image_post_id = id_column(ForeignKey("image_posts.id"), default=None)
    dedupe_key = Column(String(64), nullable=True, default=None)
    client_action_id = Column(String(96), nullable=True, default=None)
    shared_from = id_column(default=NO_VALUE)
    reaction_count = Column(Integer, default=0)
    moderated = Column(Integer, default=0, nullable=False)
    is_moderation_comment = Column(Integer, default=0, nullable=False)

    __table_args__ = (
        # one comment per (author, client action) and per (author, parent, round, dedupe key): the reference adds
        # both at start-up (``_ensure_comment_dedupe_schema``)
        Index(
            "idx_post_comment_action_id_uniq",
            "user_id",
            "client_action_id",
            unique=True,
            sqlite_where=text("client_action_id IS NOT NULL"),
            postgresql_where=text("client_action_id IS NOT NULL"),
        ),
        Index(
            "idx_post_comment_dedupe_uniq",
            "user_id",
            "comment_to",
            "round",
            "dedupe_key",
            unique=True,
            sqlite_where=text("comment_to <> '-1' AND dedupe_key IS NOT NULL"),
            postgresql_where=text("comment_to <> '-1' AND dedupe_key IS NOT NULL"),
        ),
    )


class Hashtags(Base):
    __tablename__ = "hashtags"

    id = id_column(primary_key=True)
    hashtag = Column(String(20), nullable=False)


class Emotions(Base):
    __tablename__ = "emotions"

    id = id_column(primary_key=True)
    emotion = Column(String(20), nullable=False)
    icon = Column(
        Text, nullable=True
    )  # the reference file declares it TEXT; names such as mdi-thumb-down-outline exceed 20


class Post_emotions(Base):
    __tablename__ = "post_emotions"

    id = id_column(primary_key=True)
    post_id = id_column(ForeignKey("post.id"), nullable=False)
    emotion_id = id_column(ForeignKey("emotions.id"), nullable=False)


class Post_hashtags(Base):
    __tablename__ = "post_hashtags"

    id = id_column(primary_key=True)
    post_id = id_column(ForeignKey("post.id"), nullable=False)
    hashtag_id = id_column(ForeignKey("hashtags.id"), nullable=False)


class Mentions(SeqMixin, Base):
    __tablename__ = "mentions"

    id = id_column(primary_key=True)
    user_id = id_column(ForeignKey("user_mgmt.id"), nullable=False)
    post_id = id_column(ForeignKey("post.id"), nullable=False)
    round = id_column(nullable=False)  # round id
    answered = Column(Integer, default=0)


class Reactions(SeqMixin, Base):
    __tablename__ = "reactions"

    id = id_column(primary_key=True)
    round = id_column(nullable=False)  # round id
    user_id = id_column(ForeignKey("user_mgmt.id"), nullable=False)
    post_id = id_column(ForeignKey("post.id"), nullable=False)
    type = Column(String(10), nullable=False)


class Follow(SeqMixin, Base):
    __tablename__ = "follow"

    id = id_column(primary_key=True)
    user_id = id_column(ForeignKey("user_mgmt.id"), nullable=False)
    follower_id = id_column(ForeignKey("user_mgmt.id"), nullable=False)
    round = id_column(nullable=False)  # round id
    action = Column(String(10), nullable=False)


class Round(SeqMixin, Base):
    """Simulation time tracking: day and hour (the slot of the day), as ``Rounds`` in YServerReddit.

    ``(day, hour)`` is unique (Q-8) and ``seq`` is the round number the reference used as the round id: the memory,
    stress/reward and opinion code that measures time in rounds uses ``seq``.
    """

    __tablename__ = "rounds"

    id = id_column(primary_key=True)
    day = Column(Integer, nullable=False)
    hour = Column(Integer, nullable=False)

    __table_args__ = (UniqueConstraint("day", "hour", name="uq_round_day_hour"),)


Rounds = Round  # the name of the reference model


class SimulationClient(Base):
    __tablename__ = "simulation_client"

    id = id_column(primary_key=True)
    client_id = Column(String(128), nullable=False, unique=True, index=True)
    status = Column(String(16), nullable=False, default="active", index=True)
    last_heartbeat = Column(Float, nullable=False, default=0.0)
    submitted_round_id = id_column(ForeignKey("rounds.id"), nullable=True)
    created_at = Column(Float, nullable=False, default=0.0)
    updated_at = Column(Float, nullable=False, default=0.0)


class Recommendations(Base):
    __tablename__ = "recommendations"

    id = id_column(primary_key=True)
    user_id = id_column(ForeignKey("user_mgmt.id"), nullable=False)
    # ids separated by "|": 500 characters held about 80 integer ids but only 13 UUIDs
    post_ids = Column(Text, nullable=False)
    round = id_column(nullable=False)  # round id


class SysMessage(Base):
    __tablename__ = "sys_messages"

    id = id_column(primary_key=True)
    type = Column(String(50), nullable=False)
    to_uid = id_column(ForeignKey("user_mgmt.id"), nullable=True)
    message = Column(Text, nullable=False)
    from_round = id_column(ForeignKey("rounds.id"), nullable=True)
    duration = Column(Integer, nullable=True)


class Reported(Base):
    __tablename__ = "reported"

    id = id_column(primary_key=True)
    type = Column(String(50), nullable=False)
    to_uid = id_column(ForeignKey("user_mgmt.id"), nullable=True)
    to_post = id_column(ForeignKey("post.id"), nullable=True)
    from_uid = id_column(ForeignKey("user_mgmt.id"), nullable=False)
    tid = id_column(ForeignKey("rounds.id"), nullable=False)


class Websites(Base):
    __tablename__ = "websites"

    id = id_column(primary_key=True)
    name = Column(String(50), nullable=False)
    rss = Column(String(200), nullable=False)
    leaning = Column(String(10), nullable=False)
    category = Column(String(20), nullable=False)
    last_fetched = id_column(nullable=False)  # round id
    language = Column(String(10), nullable=False)
    country = Column(String(10), nullable=False)
    fetch_images_from_url = Column(Boolean, default=False)
    fetch_images_timeout = Column(Integer, default=10)


class Articles(SeqMixin, Base):
    __tablename__ = "articles"

    id = id_column(primary_key=True)
    title = Column(String(200), nullable=False)
    summary = Column(String(500), nullable=False)
    website_id = id_column(ForeignKey("websites.id"), nullable=False)
    link = Column(String(200), nullable=False)
    fetched_on = id_column(nullable=False)  # round id


class Voting(Base):
    __tablename__ = "voting"

    vid = id_column(primary_key=True)
    user_id = id_column(ForeignKey("user_mgmt.id"), nullable=False)
    preference = Column(String(10), nullable=False)
    content_type = Column(String(10), nullable=False)
    content_id = id_column(ForeignKey("post.id"), nullable=False)
    round = id_column(nullable=False)  # round id


class Interests(SeqMixin, Base):
    __tablename__ = "interests"

    iid = id_column(primary_key=True)
    interest = Column(String(20), nullable=False)


class Agent_Opinion(SeqMixin, Base):
    """Opinions that agents form about topics, posts and other agents (a float: the stance)."""

    __tablename__ = "agent_opinion"

    id = id_column(primary_key=True)
    agent_id = id_column(nullable=False, index=True)
    tid = id_column(nullable=False, index=True)  # round id
    topic_id = id_column(ForeignKey("interests.iid"), nullable=False, index=True)
    id_interacted_with = id_column(nullable=False, default=NO_VALUE)
    # no foreign key: the column holds the sentinel '-1' ("no post") and PostgreSQL would refuse it (allowlist A-18)
    id_post = id_column(nullable=False, default=NO_VALUE)
    opinion = Column(REAL, nullable=False)
    stubborn = Column(Integer, nullable=False, default=0)


class StressReward(Base):
    __tablename__ = "stress_reward"
    __table_args__ = (
        CheckConstraint("variable IN ('stress', 'reward')", name="ck_stress_reward_variable"),
        CheckConstraint("type IN ('aggregate', 'variation')", name="ck_stress_reward_type"),
        CheckConstraint(
            "(type = 'aggregate' AND value >= 0 AND value <= 1) "
            "OR (type = 'variation' AND value >= -1 AND value <= 1)",
            name="ck_stress_reward_value",
        ),
    )

    id = id_column(primary_key=True)
    uid = id_column(ForeignKey("user_mgmt.id"), nullable=False, index=True)
    variable = Column(String(16), nullable=False)
    value = Column(Float, nullable=False)
    type = Column(String(16), nullable=False)
    action = Column(String(64), nullable=True)
    tid = id_column(ForeignKey("rounds.id"), nullable=False, index=True)


class Agent_Custom_Feature(Base):
    __tablename__ = "agent_custom_features"

    id = id_column(primary_key=True)
    user_id = id_column(ForeignKey("user_mgmt.id"), nullable=False, index=True)
    feature_type = Column(String(20), nullable=False, default="custom")
    key = Column(String(120), nullable=False)
    value = Column(Text, nullable=True, default="")


# ---------------------------------------------------------------------------
# Run-scoped agent memory (hybrid storage, LLM-on-write on the client). Written only when the memory is on (F9).
# Round columns hold rounds.seq (integers); every other id column is a UUID string.
# ---------------------------------------------------------------------------


class MemoryInteractionEvent(SeqMixin, Base):
    __tablename__ = "memory_interaction_events"
    __table_args__ = (Index("idx_memory_interaction_events_run_id_seq", "run_id", "seq"),)

    id = id_column(primary_key=True)
    run_id = Column(String(64), nullable=False, index=True)
    round_id = Column(Integer, nullable=False, index=True)

    actor_user_id = id_column(nullable=False, index=True)
    target_user_id = id_column(nullable=True, index=True)

    thread_root_id = id_column(nullable=True, index=True)
    target_post_id = id_column(nullable=True, index=True)
    actor_post_id = id_column(nullable=True, index=True)

    event_type = Column(String(16), nullable=False)
    relation_label = Column(String(16), nullable=True)
    tone_label = Column(String(16), nullable=True)

    topics_json = Column(Text, nullable=True)
    salient_claim = Column(String(200), nullable=True)
    weight = Column(Float, default=1.0)
    event_text = Column(Text, nullable=True)
    importance = Column(Float, default=0.0)
    last_accessed_round = Column(Integer, nullable=True, index=True)
    access_count = Column(Integer, default=0)


class MemorySocialCard(Base):
    __tablename__ = "memory_social_cards"
    __table_args__ = (
        UniqueConstraint("run_id", "agent_user_id", "other_user_id", name="uq_memory_social_card"),
    )

    id = id_column(primary_key=True)
    run_id = Column(String(64), nullable=False, index=True)

    agent_user_id = id_column(nullable=False, index=True)
    other_user_id = id_column(nullable=False, index=True)

    affinity = Column(Float, default=0.0)
    conflict = Column(Float, default=0.0)
    humor = Column(Float, default=0.0)
    trust = Column(Float, default=0.0)

    last_relation_label = Column(String(16), nullable=True)
    last_round_id = Column(Integer, nullable=True, index=True)
    last_thread_root_id = id_column(nullable=True, index=True)
    last_updated_round = Column(Integer, nullable=True, index=True)

    event_count = Column(Integer, default=0)
    summary_text = Column(Text, nullable=True)
    evidence_tail_json = Column(Text, nullable=True)


class MemoryThreadCard(Base):
    __tablename__ = "memory_thread_cards"
    __table_args__ = (
        UniqueConstraint("run_id", "agent_user_id", "thread_root_id", name="uq_memory_thread_card"),
    )

    id = id_column(primary_key=True)
    run_id = Column(String(64), nullable=False, index=True)

    agent_user_id = id_column(nullable=False, index=True)
    thread_root_id = id_column(nullable=False, index=True)

    gist_text = Column(Text, nullable=True)
    my_role = Column(String(16), nullable=True)
    participants_top_json = Column(Text, nullable=True)
    entry_points_json = Column(Text, nullable=True)
    last_seen_round_id = Column(Integer, nullable=True, index=True)


class MemoryCommunityDigest(SeqMixin, Base):
    __tablename__ = "memory_community_digests"
    __table_args__ = (UniqueConstraint("run_id", name="uq_memory_community_digest"),)

    id = id_column(primary_key=True)
    run_id = Column(String(64), nullable=False, index=True)
    round_id = Column(Integer, nullable=True, index=True)

    digest_text = Column(Text, nullable=True)
    top_topics_json = Column(Text, nullable=True)
    norms_json = Column(Text, nullable=True)
    memes_json = Column(Text, nullable=True)
    polarizing_issues_json = Column(Text, nullable=True)


class MemoryItem(SeqMixin, Base):
    __tablename__ = "memory_items"
    __table_args__ = (
        Index("idx_memory_items_run_agent", "run_id", "agent_user_id"),
        Index("idx_memory_items_run_agent_round_seq", "run_id", "agent_user_id", "round_id", "seq"),
        Index(
            "idx_memory_items_run_agent_type_round_seq",
            "run_id",
            "agent_user_id",
            "item_type",
            "round_id",
            "seq",
        ),
    )

    id = id_column(primary_key=True)
    run_id = Column(String(64), nullable=False, index=True)
    agent_user_id = id_column(nullable=False, index=True)
    item_type = Column(String(16), nullable=False, index=True)
    text = Column(Text, nullable=False)
    metadata_json = Column(Text, nullable=True)
    source_event_id = id_column(nullable=True, index=True)
    thread_root_id = id_column(nullable=True, index=True)
    other_user_id = id_column(nullable=True, index=True)
    topic_tags_json = Column(Text, nullable=True)
    round_id = Column(Integer, nullable=True, index=True)
    importance = Column(Float, default=0.0, index=True)
    recency_anchor_round = Column(Integer, nullable=True, index=True)
    last_accessed_round = Column(Integer, nullable=True, index=True)
    access_count = Column(Integer, default=0)
    embedding_json = Column(Text, nullable=True)
    embedding_model = Column(String(64), nullable=True)
    embedding_dim = Column(Integer, nullable=True)
    embedding_status = Column(String(16), default="pending", index=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class User_interest(Base):
    __tablename__ = "user_interest"

    id = id_column(primary_key=True)
    user_id = id_column(ForeignKey("user_mgmt.id"), nullable=False)
    interest_id = id_column(ForeignKey("interests.iid"), nullable=False)
    round_id = id_column(ForeignKey("rounds.id"), nullable=False)


class Post_topics(Base):
    __tablename__ = "post_topics"

    id = id_column(primary_key=True)
    post_id = id_column(ForeignKey("post.id"), nullable=False)
    topic_id = id_column(ForeignKey("interests.iid"), nullable=False)


class Images(SeqMixin, Base):
    __tablename__ = "images"

    id = id_column(primary_key=True)
    url = Column(String(200), nullable=True)
    description = Column(String(400), nullable=True)
    article_id = id_column(ForeignKey("articles.id"), nullable=True)
    remote_article_id = Column(
        Integer, nullable=True
    )  # id of the article on the remote platform, not ours


class ImagePosts(Base):
    """Standalone images from image-focused feeds (Reddit RSS, etc.)."""

    __tablename__ = "image_posts"

    id = id_column(primary_key=True)
    url = Column(String(500), nullable=False)
    source_url = Column(String(500), nullable=True)
    title = Column(String(300), nullable=True)
    subreddit = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    fetched_on = Column(String(20), nullable=True)
    used = Column(Boolean, default=False)
    local_path = Column(String(500), nullable=True)
    high_res_url = Column(String(500), nullable=True)


class Article_topics(Base):
    __tablename__ = "article_topics"

    id = id_column(primary_key=True)
    article_id = id_column(ForeignKey("articles.id"), nullable=False)
    topic_id = id_column(ForeignKey("interests.iid"), nullable=False)


class Post_Sentiment(SeqMixin, Base):
    __tablename__ = "post_sentiment"

    id = id_column(primary_key=True)
    post_id = id_column(ForeignKey("post.id"), nullable=False)
    user_id = id_column(ForeignKey("user_mgmt.id"), nullable=False)
    round = id_column(ForeignKey("rounds.id"), nullable=False)
    topic_id = id_column(ForeignKey("interests.iid"), nullable=False)
    is_post = Column(Integer, default=0)
    is_comment = Column(Integer, default=0)
    is_reaction = Column(Integer, default=0)
    neg = Column(REAL)
    neu = Column(REAL)
    pos = Column(REAL)
    compound = Column(REAL)
    sentiment_parent = Column(String(5), default="")


class Post_Toxicity(Base):
    __tablename__ = "post_toxicity"

    id = id_column(primary_key=True)
    post_id = id_column(ForeignKey("post.id"), nullable=False)
    toxicity = Column(REAL, default=0)
    severe_toxicity = Column(REAL, default=0)
    identity_attack = Column(REAL, default=0)
    insult = Column(REAL, default=0)
    profanity = Column(REAL, default=0)
    threat = Column(REAL, default=0)
    sexually_explicit = Column(REAL, default=0)
    flirtation = Column(REAL, default=0)


# The 33 models of the reference, by table name (the federation tables live in YServer/federation/tables.py).
MODEL_TABLES = (
    "user_mgmt",
    "post",
    "hashtags",
    "emotions",
    "post_emotions",
    "post_hashtags",
    "mentions",
    "reactions",
    "follow",
    "rounds",
    "simulation_client",
    "recommendations",
    "sys_messages",
    "reported",
    "articles",
    "websites",
    "voting",
    "interests",
    "agent_opinion",
    "stress_reward",
    "agent_custom_features",
    "memory_interaction_events",
    "memory_social_cards",
    "memory_thread_cards",
    "memory_community_digests",
    "memory_items",
    "user_interest",
    "post_topics",
    "images",
    "image_posts",
    "article_topics",
    "post_sentiment",
    "post_toxicity",
)


# Registers the before_insert listener that assigns ``seq`` (see ``sequences``): importing the models is enough.
from YForum.YServer.classes import sequences  # noqa: E402,F401
