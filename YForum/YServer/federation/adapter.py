# Provenance: adapted from YServerReddit y_server/federation/adapter.py (commit efc237a); structure of the host access from YDating YDating/YServer/federation/adapter.py (commit 7279981).
# Changes: the Flask/SQLAlchemy application (db.session, y_server.modals) becomes sessions over the engine of a host (the ForumServerCore) and the YForum models; identifiers are UUID strings (D-1): ids are strings, the reference's integer order is the seq column (post watermark, latest round), a round is a UUID and rounds.seq orders them, the "no parent" sentinel is NO_VALUE; every method opens its own session so that no transaction stays open between calls; accounts created on request go through the same columns as /register; human accounts get a federation identity from a `human:<id>` row of federation_membership (the gateway registers it) instead of a table of their own; the clock is the stored clock of the rounds table (base 0) as in the reference; the logger is YForum.federation
"""PlatformAdapter of YForum (forum).

Clock (F2.3): canonical time of the rounds table, base 0 (day 0, hour 0 is the first round; F0.4): the stored day and
hour, that is the clock of the server minus ``DAY_ORIGIN_OFFSET``.
Bus and membership (F3.4a):
- apply_membership stores the state of each account in federation_membership; accounts that are not active are
  invisible (see visibility.py) and the clients are told which they are (/federation/inactive_users) so they do not act.
- export_outbox turns the root posts that the agents marked for cross-post (optional `crosspost` field of /post), or all
  root posts of active authors with export_policy = "all", into content.v1 for the coordinator.
- ingest_inbox materialises crosspost.v1 as a thread root of the author on this platform (the forum has no community table: a
  community is a topic, the one in common with the content that has the lowest id, none = the default board), once per fed_msg_id (INV-05), and records it in
  federation_ref.
Exposures (F4.4b, option emit_exposures): views and interactions with materialised cross-posts as exposure.v1.
Affective report (F4.1): native stress/reward read from the stress_reward table. Attention (F4.3): multipliers stored per account, read by the clients.

`host` is the object that owns the database: it needs `engine`, `current_round_id`, `day` and `slot` (the
ForumServerCore; a small stand-in in tests)."""

import hashlib
import json
import logging
import secrets
from collections import Counter

from sqlalchemy import desc, false, func, or_, select
from sqlalchemy.orm import Session
from ysocial_federation import content_policy
from ysocial_federation import quoted as fed_quoted
from ysocial_federation.adapter import IngestReport, PlatformAdapter
from ysocial_federation.bindings import BoundAccountsMixin
from ysocial_federation.envelope import COORDINATOR, Envelope
from ysocial_federation.schemas import LINK_MAX, TEXT_EXCERPT_MAX
from ysocial_federation.timebase import ZERO_BASED

from YForum.ids import new_id, new_id_for
from YForum.YServer.classes.models import (
    NO_VALUE,
    Articles,
    Follow,
    Images,
    Interests,
    Post,
    Post_topics,
    Reactions,
    Recommendations,
    Rounds,
    StressReward,
    User_interest,
    User_mgmt,
)
from YForum.YServer.database_adapter import DAY_ORIGIN_OFFSET

from .tables import (
    FederationAttention,
    FederationCrosspost,
    FederationExport,
    FederationExposure,
    FederationMembership,
    FederationProvisioned,
    FederationQuoted,
    FederationRef,
    FederationState,
    FederationTopic,
    FederationTopicOrigin,
    ensure_tables,
)

log = logging.getLogger("YForum.federation")


HUMAN_PREFIX = "human:"
POST_TEXT_MAX = 500  # Post.tweet is a String(500)
NO_PARENT = (None, "", NO_VALUE)


class YForumAdapter(BoundAccountsMixin, PlatformAdapter):
    platform = "forum"

    def __init__(
        self,
        member,
        federation_id=1,
        host=None,
        accounts=None,
        export_policy="marked",
        emit_exposures=False,
        crosspost_mode="coordinator_rule",
        topic_migration=False,
        bindings_file=None,
        crosspost_content=None,
    ):
        """accounts: {global_agent_id: local user id}; without an entry the global id is the local user id.

        bindings_file (INV-17): agents are bound by username; the accounts are reported to the coordinator, whose answer is kept in
        this file. Then the local id is never the global id: an account that is not bound acts as usual and is not exported.
        """
        if export_policy not in ("marked", "all"):
            raise ValueError("export_policy must be 'marked' or 'all'")
        self.member = member
        self.federation_id = federation_id
        self.host = host
        self.export_policy = export_policy
        self.emit_exposures = bool(emit_exposures)
        if crosspost_mode not in ("coordinator_rule", "agent_action"):
            raise ValueError("crosspost_mode must be 'coordinator_rule' or 'agent_action'")
        self.crosspost_mode = crosspost_mode
        self.crosspost_content = content_policy.normalize(
            crosspost_content
        )  # P13: with "news" the article link travels
        self.topic_migration = bool(
            topic_migration
        )  # a topic of a cross-post that does not exist here is created
        self._destinations = (
            {}
        )  # {global_agent_id: [{"member", "local_account_id"}]}, set by the gate before each export
        self._accounts = {str(k): str(v) for k, v in (accounts or {}).items()}
        self._by_user = {v: k for k, v in self._accounts.items()}
        self._tables_ready = False
        self._load_human_identities()
        self._init_bindings(bindings_file, self._enumerate_accounts, cast=str)

    # -- database --------------------------------------------------------------------------------
    def _session(self):
        """A session over the engine of the host (the tables of the federation exist from here on)."""
        engine = self.host.engine
        if not self._tables_ready or getattr(self, "_ready_engine", None) is not engine:
            ensure_tables(engine)
            self._tables_ready, self._ready_engine = True, engine
        return Session(engine, expire_on_commit=False)

    def _load_human_identities(self):
        """The `human:<id>` identities the gateway registered (rows of federation_membership): a restart keeps them."""
        if self.host is None:
            return
        try:
            with self._session() as s:
                rows = s.execute(
                    select(
                        FederationMembership.user_id, FederationMembership.global_agent_id
                    ).where(FederationMembership.global_agent_id.like(HUMAN_PREFIX + "%"))
                ).all()
        except Exception:  # noqa: BLE001 - a database without the tables: nobody registered yet
            return
        for uid, gid in rows:
            self._accounts.setdefault(str(gid), str(uid))
            self._by_user.setdefault(str(uid), str(gid))

    def register_human(self, user_id, human_id):
        """The account of a person takes the federation identity `human:<id>` (the gateway calls this at registration).

        'ok', or 'conflict' when the account or the identity belongs to another one. The identity is stored as an active
        federation_membership row, so it survives a restart; a person never takes part in the rules of the agents (INV-15).
        """
        uid, gid = str(user_id), str(human_id)
        if not gid.startswith(HUMAN_PREFIX):
            return "conflict"
        with self._session() as s:
            row = s.get(FederationMembership, uid)
            other = s.scalar(
                select(FederationMembership.user_id).where(
                    FederationMembership.global_agent_id == gid
                )
            )
            if (row is not None and row.global_agent_id != gid) or (
                other is not None and other != uid
            ):
                return "conflict"
            if row is None:
                s.add(
                    FederationMembership(
                        user_id=uid,
                        global_agent_id=gid,
                        state="active",
                        since_tick=0,
                        reason="human",
                    )
                )
                s.commit()
        self._accounts[gid], self._by_user[uid] = uid, gid
        return "ok"

    def _enumerate_accounts(self, after):
        """Ids are UUIDs: the marker is the largest `seq` of user_mgmt seen, so a round without new accounts costs one query."""
        with self._session() as s:
            query = select(User_mgmt.username, User_mgmt.id, User_mgmt.user_type, User_mgmt.seq)
            if after is not None:
                query = query.where(User_mgmt.seq > int(after))
            rows = s.execute(query.order_by(User_mgmt.seq)).all()
        return [(u, i) for u, i, t, _ in rows if t != "human" and i not in self._by_user], (
            rows[-1][3] if rows else after
        )

    def _round_of(self, s, day, hour):
        return s.scalars(
            select(Rounds).where(Rounds.day == int(day), Rounds.hour == int(hour))
        ).first()

    def _current_round(self, s):
        rid = getattr(self.host, "current_round_id", None)
        row = s.get(Rounds, rid) if rid else None
        return row or s.scalars(select(Rounds).order_by(desc(Rounds.seq))).first()

    # -- clock -------------------------------------------------------------------------
    def to_tick(self, local_round):
        day, hour = local_round
        return ZERO_BASED.to_tick(int(day), int(hour))

    def from_tick(self, tick):
        return ZERO_BASED.from_tick(tick)

    def local_round(self):
        """The (day, hour) of the gate for the current round of the host: the stored clock (base 0)."""
        return (int(self.host.day) - DAY_ORIGIN_OFFSET, int(self.host.slot) - DAY_ORIGIN_OFFSET)

    # -- identity ----------------------------------------------------------------------
    def user_of(self, global_agent_id):
        gid = str(global_agent_id)
        if gid in self._accounts:
            return self._accounts[gid]
        if (
            self._is_bound_mode
        ):  # INV-17: the global id comes from the coordinator, never from the local id
            return None
        if not gid or gid.startswith(HUMAN_PREFIX):
            return None
        with (
            self._session() as s
        ):  # without an entry the global id is the local id, when such an account exists
            return gid if s.get(User_mgmt, gid) is not None else None

    def agent_of(self, user_id):
        """Global id of a local account. An account of a person (user_type "human") that is not in the identity map never
        falls back to its local id, which could be the id of an agent: it gets a `human:local-<id>` marker instead.
        """
        uid = str(user_id)
        gid = self._by_user.get(uid)
        if gid is not None:
            return gid
        if self._is_human(uid):
            return f"human:local-{uid}"
        return self._unbound_id(uid) if self._is_bound_mode else uid

    def _is_human(self, user_id, s=None):
        """True for the account of a person: its global id starts with `human:` or, without an entry in the identity map,
        its user_type is "human". Persons never take part in the rules of the agents (attention, churn, affective report,
        exposures)."""
        uid = str(user_id)
        gid = self._by_user.get(uid)
        if gid is not None:
            return gid.startswith(HUMAN_PREFIX)
        try:
            if s is not None:
                user = s.get(User_mgmt, uid)
            else:
                with self._session() as own:
                    user = own.get(User_mgmt, uid)
        except Exception:  # noqa: BLE001 - without a database nothing marks the account as a person
            return False
        return user is not None and user.user_type == "human"

    # -- accounts created on request (protocol 1.2, INV-19) ---------------------------------
    # Columns of User_mgmt a request may fill, with their length; absent or empty values keep the column default.
    _PROFILE_TEXT = (
        ("leaning", 10),
        ("language", 10),
        ("gender", 10),
        ("nationality", 15),
        ("profession", 50),
        ("toxicity", 10),
        ("education_level", 10),
        ("oe", 50),
        ("co", 50),
        ("ex", 50),
        ("ag", 50),
        ("ne", 50),
    )

    @classmethod
    def _profile_of(cls, req):
        """Platform extras of a new account from the request payload (top level or nested in `profile`); only what is present."""
        source = dict(req.get("profile") or {}) if isinstance(req.get("profile"), dict) else {}
        source.update({k: v for k, v in req.items() if k != "profile"})
        out = {}
        for key, size in cls._PROFILE_TEXT:
            if source.get(key) not in (None, ""):
                out[key] = str(source[key])[:size]
        try:
            if source.get("age") not in (None, ""):
                out["age"] = int(source["age"])
        except (TypeError, ValueError):
            pass
        return out

    def _majority_recsys(self, s):
        """{recsys_type, frecsys_type} most used by the accounts of this platform (never the placeholder "default"), so a
        provisioned account gets the recommenders of the majority; {} when no account has one yet.
        """
        out = {}
        for column in ("recsys_type", "frecsys_type"):
            counts = Counter(
                v
                for (v,) in s.execute(select(getattr(User_mgmt, column))).all()
                if v and v != "default"
            )
            if counts:
                out[column] = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        return out

    def provision_accounts(self, requests):
        """Create the account of each agent that decided to join this platform (username = the agent's name) and tell which
        were created. A name that is already an account here is bound as it is, never duplicated; one that cannot be a
        username is skipped. The interests of the request become the interests of the account."""
        done = []
        with self._session() as s:
            current = self._current_round(s)
            last = current.id if current is not None else NO_VALUE
            majority = self._majority_recsys(s)
            for req in requests:
                gid, name = str(req["global_agent_id"]), str(req["username"])
                user = s.scalars(select(User_mgmt).filter_by(username=name)).first()
                if user is None:
                    if not name or len(name) > 15:
                        log.warning(
                            "federation: cannot create an account named %r (1-15 characters)", name
                        )
                        continue
                    interests = [str(t) for t in (req.get("interests") or [])]
                    user = User_mgmt(
                        username=name,
                        email=f"{name}@federation.local",
                        password=secrets.token_hex(8),
                        joined_on=last,
                        owner="federation",
                        round_actions=3,
                        **{**majority, **self._profile_of(req)},
                    )
                    s.add(user)
                    s.flush()
                    for topic in dict.fromkeys(interests):
                        row = s.scalars(select(Interests).filter_by(interest=topic)).first()
                        if row is None:
                            row = Interests(interest=topic)
                            s.add(row)
                            s.flush()
                        s.add(User_interest(user_id=user.id, interest_id=row.iid, round_id=last))
                    s.add(
                        FederationProvisioned(
                            user_id=user.id,
                            global_agent_id=gid,
                            username=name,
                            interests_json=json.dumps(interests)[:1000],
                        )
                    )
                s.commit()
                self.record_provisioned(gid, user.id, name)
                done.append({"global_agent_id": gid, "local_account_id": str(user.id)})
        return done

    def provisioned_accounts(self, include_adopted=False):
        """[{user_id, username, interests, global_agent_id}] created here and not adopted by a client yet (all of them with
        `include_adopted`: a client that restarts gives an agent again to the accounts it had adopted).
        """
        with self._session() as s:
            query = select(FederationProvisioned)
            if not include_adopted:
                query = query.where(FederationProvisioned.adopted.is_(False))
            return [
                {
                    "user_id": r.user_id,
                    "username": r.username,
                    "global_agent_id": r.global_agent_id,
                    "interests": json.loads(r.interests_json or "[]"),
                }
                for r in s.scalars(query.order_by(FederationProvisioned.user_id)).all()
            ]

    def mark_adopted(self, user_ids):
        with self._session() as s:
            for uid in user_ids:
                row = s.get(FederationProvisioned, str(uid))
                if row is not None:
                    row.adopted = True
            s.commit()

    # -- membership --------------------------------------------------------------------
    def apply_membership(self, changes):
        with self._session() as s:
            for ch in changes:
                uid = self.user_of(ch.global_agent_id)
                if uid is None:
                    log.warning(
                        "federation: membership change for unknown agent %s ignored",
                        ch.global_agent_id,
                    )
                    continue
                row = s.get(FederationMembership, uid)
                if row is None:
                    s.add(
                        FederationMembership(
                            user_id=uid,
                            global_agent_id=str(ch.global_agent_id),
                            state=ch.state,
                            since_tick=ch.tick,
                            reason=ch.reason,
                        )
                    )
                else:
                    row.state, row.since_tick, row.reason = ch.state, ch.tick, ch.reason
            s.commit()

    # -- bus: export -------------------------------------------------------------------
    def _active(self, s, user_id):
        row = s.get(FederationMembership, str(user_id))
        return row is None or row.state == "active"

    def is_active(self, user_id):
        """True when the federation sees the account as active (an account with no row is)."""
        with self._session() as s:
            return self._active(s, user_id)

    def _watermark(self, s):
        row = s.get(FederationState, "post_watermark")
        if row is None:  # posts that exist when the federation starts are not exported
            last = s.scalar(select(Post.seq).order_by(desc(Post.seq)).limit(1)) or 0
            row = FederationState(key="post_watermark", value=str(last))
            s.add(row)
            s.commit()
        return int(row.value)

    def _content(self, s, post):
        user = s.get(User_mgmt, post.user_id)
        # a share has no topics of its own: it carries the ones of the thread it shares
        topic_post = post.id
        if (
            post.shared_from not in NO_PARENT
            and s.scalar(select(Post_topics.id).where(Post_topics.post_id == post.id)) is None
        ):
            topic_post = post.shared_from
        topics = [
            i.interest
            for i in s.scalars(
                select(Interests)
                .join(Post_topics, Post_topics.topic_id == Interests.iid)
                .where(Post_topics.post_id == topic_post)
                .order_by(Interests.seq)
            ).all()
        ]
        image = s.get(Images, post.image_id) if post.image_id else None
        content = {
            "global_agent_id": self.agent_of(post.user_id),
            "source_ref": f"ysocial://{self.federation_id}/{self.member}/post/{post.id}",
            "kind": "post",
            "text_excerpt": (post.tweet or "")[:TEXT_EXCERPT_MAX],
            "image_ref": image.url if image is not None and image.url else None,
            "topics": topics,
            "lang": (user.language if user is not None and user.language else "en"),
        }
        link = self._news_link(s, post) if "news" in self.crosspost_content else None
        if link:
            content["link"] = (
                link  # P13: written only when the policy asks for news (otherwise the message is unchanged)
            )
        return content

    def _news_link(self, s, post):
        """Link of the article the post is about (or, for a share, of the post it shares); None when there is none."""
        for p in (
            post,
            s.get(Post, post.shared_from) if post.shared_from not in NO_PARENT else None,
        ):
            if p is not None and p.news_id not in NO_PARENT:
                art = s.get(Articles, p.news_id)
                if art is not None and art.link:
                    return art.link[:LINK_MAX]
        return None

    def export_outbox(self, tick):
        with self._session() as s:
            watermark = self._watermark(s)
            already = s.scalars(
                select(FederationExport)
                .where(FederationExport.tick == tick)
                .order_by(FederationExport.seq)
            ).all()
            if (
                not already
            ):  # first call for this tick: choose the posts and fix their sequence numbers
                exported = select(FederationExport.post_id).where(
                    FederationExport.tick.is_not(None)
                )
                materialised = select(FederationRef.local_id).where(
                    FederationRef.local_kind == "post"
                )
                marked_ids = select(
                    FederationExport.post_id
                )  # a share leaves only when the agent marked it (agent_action)
                query = select(Post).where(
                    Post.seq > watermark,
                    Post.comment_to == NO_VALUE,
                    or_(
                        Post.shared_from == NO_VALUE,
                        (
                            Post.id.in_(marked_ids)
                            if self.crosspost_mode == "agent_action"
                            else false()
                        ),
                    ),
                    Post.moderated == 0,
                    Post.id.not_in(exported),
                    Post.id.not_in(materialised),
                )
                pending = [
                    p
                    for p in s.scalars(query.order_by(Post.seq)).all()
                    if self._active(s, p.user_id)
                    and not self._unmapped_human(p.user_id, s)
                    and self._federated(p.user_id)
                    and (self.export_policy == "all" or self._marked(s, p.id))
                ]
                for seq, post in enumerate(pending):
                    s.merge(FederationExport(post_id=post.id, tick=tick, seq=seq))
                s.commit()
                if self.crosspost_mode == "agent_action":
                    self._fix_crossposts(s, tick, pending, len(pending))
                already = s.scalars(
                    select(FederationExport)
                    .where(FederationExport.tick == tick)
                    .order_by(FederationExport.seq)
                ).all()
            out = []
            asked = self._crossposts_of(s, tick) if self.crosspost_mode == "agent_action" else []
            by_post = {r.post_id for r in asked}
            for row in already:
                if (
                    row.post_id in by_post
                ):  # the agent chose where to post it: the cross-posts are the message
                    continue
                post = s.get(Post, row.post_id)
                out.append(
                    Envelope.create(
                        self.federation_id,
                        self.member,
                        COORDINATOR,
                        tick,
                        row.seq,
                        "content.v1",
                        self._content(s, post),
                    )
                )
            for req in asked:
                post = s.get(Post, req.post_id)
                content = self._content(s, post)
                if req.text:
                    content["text_excerpt"] = req.text[:TEXT_EXCERPT_MAX]
                body = dict(content, target_account_id=req.account_id)
                quoted = self._quoted(s, post)
                if quoted is not None:
                    body["quoted"] = quoted
                out.append(
                    Envelope.create(
                        self.federation_id,
                        self.member,
                        req.member,
                        tick,
                        req.seq,
                        "crosspost.v1",
                        body,
                    )
                )
            if self.emit_exposures:
                quoting = self._quote_pairs(s, asked)
                rows = self._exposure_rows(s, tick)
                if quoting:
                    rows = rows + self._ensure_quote_exposures(s, tick, rows, quoting)
                front = []
                for row in rows:
                    if not self._federated(row.viewer_uid):
                        continue
                    env = Envelope.create(
                        self.federation_id,
                        self.member,
                        COORDINATOR,
                        tick,
                        max((e.seq for e in out + front), default=-1) + 1,
                        "exposure.v1",
                        {
                            "viewer_global_agent_id": self.agent_of(row.viewer_uid),
                            "source_ref": row.source_ref,
                            "tick": tick,
                            "exact": bool(row.exact),
                            "kind": row.kind,
                            "tie": row.tie,
                        },
                    )
                    (front if (row.viewer_uid, row.source_ref) in quoting else out).append(env)
                # the exposure of the agent to the foreign content it quotes leaves before the cross-post that quotes it
                first = min(
                    (
                        i
                        for i, e in enumerate(out)
                        if e.payload_type == "crosspost.v1" and e.payload.get("quoted")
                    ),
                    default=len(out),
                )
                out[first:first] = front
            return out

    def _quote_pairs(self, s, asked):
        """{(viewer account, source_ref)} of the cross-posts that quote content materialised on this platform (seen here
        by the quoting agent, who is neither a person nor inactive)."""
        pairs = set()
        for req in asked:
            post = s.get(Post, req.post_id)
            quoted = self._quoted(s, post)
            if (
                quoted is None
                or self._is_human(post.user_id, s)
                or not self._active(s, post.user_id)
            ):
                continue
            if (
                s.scalar(
                    select(FederationRef.local_id).where(
                        FederationRef.local_kind == "post",
                        FederationRef.source_ref == quoted["source_ref"],
                    )
                )
                is not None
            ):
                pairs.add((post.user_id, quoted["source_ref"]))
        return pairs

    def _ensure_quote_exposures(self, s, tick, rows, pairs):
        """An interact exposure (exact) for each (viewer, ref) pair with no exposure of that viewer to that content yet
        (this tick or an earlier one). Stored in federation_exposure after the rows of the tick, so a retry gives the same.
        """
        have = {
            (r.viewer_uid, r.source_ref)
            for r in s.scalars(
                select(FederationExposure).where(FederationExposure.tick <= tick)
            ).all()
        }
        seq = max((r.seq for r in rows), default=-1) + 1
        added = []
        for viewer, ref in sorted(pairs - have):
            local = s.scalar(
                select(FederationRef.local_id).where(
                    FederationRef.local_kind == "post", FederationRef.source_ref == ref
                )
            )
            author = s.get(Post, local).user_id
            row = FederationExposure(
                tick=tick,
                seq=seq,
                viewer_uid=viewer,
                source_ref=ref,
                kind="interact",
                tie=self._tie(s, viewer, author),
                exact=True,
            )
            s.add(row)
            added.append(row)
            seq += 1
        s.commit()
        return added

    def _quoted(self, s, post):
        """`quoted` of a post that shares another one (None for any other post): the original author, this platform and
        the original text. The author is a federation identity only when the account is in the identity map and is not a person.
        """
        if post.shared_from in NO_PARENT:
            return None
        original = s.get(Post, post.shared_from)
        if original is None:
            return None
        author = s.get(User_mgmt, original.user_id)
        gid = self._by_user.get(str(original.user_id))
        ref = s.scalar(
            select(FederationRef.source_ref).where(
                FederationRef.local_kind == "post", FederationRef.local_id == original.id
            )
        )
        ref = ref or f"ysocial://{self.federation_id}/{self.member}/post/{original.id}"
        return fed_quoted.build(
            author.username if author is not None else "unknown",
            gid,
            self.member,
            ref,
            original.tweet,
        )

    def _tie(self, s, viewer, author):
        """none / follow / mutual between a viewer and the author of a post, from the latest follow rows."""

        def follows(a, b):
            row = s.scalars(
                select(Follow).filter_by(user_id=a, follower_id=b).order_by(Follow.seq.desc())
            ).first()
            return row is not None and row.action == "follow"

        if not follows(viewer, author):
            return "none"
        return "mutual" if follows(author, viewer) else "follow"

    def _exposure_rows(self, s, tick):
        """Views (posts recommended in the round: approximate, exact = false) and interactions (reaction, comment or share:
        exact) of active accounts with the materialised cross-posts of the round of the tick, in a stable order.
        """
        done = s.get(FederationState, "exposure_tick")
        if done is not None and int(done.value) >= tick:
            return list(
                s.scalars(
                    select(FederationExposure)
                    .where(FederationExposure.tick == tick)
                    .order_by(FederationExposure.seq)
                ).all()
            )
        day, hour = self.from_tick(tick)
        rnd = self._round_of(s, day, hour)
        found = {}
        refs = (
            {
                r.local_id: r.source_ref
                for r in s.scalars(
                    select(FederationRef).where(FederationRef.local_kind == "post")
                ).all()
            }
            if rnd is not None
            else {}
        )
        if refs:
            author = {
                pid: uid
                for pid, uid in s.execute(
                    select(Post.id, Post.user_id).where(Post.id.in_(list(refs)))
                ).all()
            }

            def add(viewer, pid, kind, exact):
                if (
                    viewer is None
                    or viewer == author.get(pid)
                    or not self._active(s, viewer)
                    or self._is_human(viewer, s)
                ):
                    return
                found.setdefault((viewer, refs[pid], kind), exact)

            for rec in s.scalars(
                select(Recommendations).where(Recommendations.round == rnd.id)
            ).all():
                for raw in (rec.post_ids or "").split(","):
                    if raw.strip() in refs:
                        add(rec.user_id, raw.strip(), "view", False)
            for r in s.scalars(
                select(Reactions).where(
                    Reactions.round == rnd.id, Reactions.post_id.in_(list(refs))
                )
            ).all():
                add(r.user_id, r.post_id, "interact", True)
            for c in s.scalars(
                select(Post).where(
                    Post.round == rnd.id,
                    (Post.comment_to.in_(list(refs))) | (Post.shared_from.in_(list(refs))),
                )
            ).all():
                add(
                    c.user_id,
                    c.comment_to if c.comment_to in refs else c.shared_from,
                    "interact",
                    True,
                )
            by_ref = {v: k for k, v in refs.items()}
            for seq, ((viewer, ref, kind), exact) in enumerate(
                sorted(found.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2]))
            ):
                s.add(
                    FederationExposure(
                        tick=tick,
                        seq=seq,
                        viewer_uid=viewer,
                        source_ref=ref,
                        kind=kind,
                        tie=self._tie(s, viewer, author[by_ref[ref]]),
                        exact=exact,
                    )
                )
        if done is None:
            s.add(FederationState(key="exposure_tick", value=str(tick)))
        else:
            done.value = str(tick)
        s.commit()
        return list(
            s.scalars(
                select(FederationExposure)
                .where(FederationExposure.tick == tick)
                .order_by(FederationExposure.seq)
            ).all()
        )

    def _unmapped_human(self, user_id, s=None):
        """A person with no identity of the federation (no `human:` entry): nothing of it leaves the platform."""
        return str(user_id) not in self._by_user and self._is_human(user_id, s)

    def _marked(self, s, post_id):
        row = s.get(FederationExport, post_id)
        return row is not None and row.tick is None

    def mark_for_export(self, post_id, targets=None):
        """The agent chose to cross-post this post (D-07): it will be exported at the next barrier.

        targets (crosspost.mode = agent_action): [{"member", "text"}], where the agent wants it and with which text.
        """
        post_id = str(post_id)
        with self._session() as s:
            if s.get(FederationExport, post_id) is None:
                s.add(FederationExport(post_id=post_id, tick=None, seq=None))
            if self.crosspost_mode == "agent_action":
                for target in targets or []:
                    member = str(target.get("member") or "")
                    if (
                        member
                        and member != self.member
                        and s.get(FederationCrosspost, (post_id, member)) is None
                    ):
                        s.add(
                            FederationCrosspost(
                                post_id=post_id, member=member, text=str(target.get("text") or "")
                            )
                        )
            s.commit()

    # -- agent-action cross-posts (F6.2) -------------------------------------------------
    def set_destinations(self, destinations):
        self._destinations = {str(k): list(v) for k, v in (destinations or {}).items()}

    def destination_members(self, user_id):
        """Members where this account's agent could cross-post now (as of the last barrier)."""
        return sorted(d["member"] for d in self._destinations.get(self.agent_of(user_id), []))

    def destination_info(self, user_id):
        """P15: the same destinations with the platform type and the label of each: [{member, platform, name}], sorted by member.
        Several members may share a platform type, so a client cannot read the type from the member name.
        """
        return sorted(
            (
                {
                    "member": d["member"],
                    "platform": d.get("platform") or d["member"],
                    "name": d.get("name") or d["member"],
                }
                for d in self._destinations.get(self.agent_of(user_id), [])
            ),
            key=lambda i: i["member"],
        )

    def _fix_crossposts(self, s, tick, posts, first_seq):
        """First export of the tick: give each requested cross-post its account, tick and sequence number (a request
        for a platform where the author has no active account is dropped)."""
        seq = first_seq
        for post in posts:
            wanted = self._destinations.get(self.agent_of(post.user_id), [])
            rows = s.scalars(
                select(FederationCrosspost)
                .where(FederationCrosspost.post_id == post.id, FederationCrosspost.tick.is_(None))
                .order_by(FederationCrosspost.member)
            ).all()
            for row in rows:
                account = next(
                    (d["local_account_id"] for d in wanted if d["member"] == row.member), None
                )
                row.tick = tick
                if account is None:
                    log.info(
                        "federation: cross-post of post %s to %s dropped: no active account",
                        post.id,
                        row.member,
                    )
                    continue
                row.account_id, row.seq = str(account), seq
                seq += 1
        s.commit()

    def _crossposts_of(self, s, tick):
        return list(
            s.scalars(
                select(FederationCrosspost)
                .where(FederationCrosspost.tick == tick, FederationCrosspost.seq.is_not(None))
                .order_by(FederationCrosspost.seq)
            ).all()
        )

    # -- bus: ingest -------------------------------------------------------------------
    @staticmethod
    def _norm(raw):
        return " ".join(str(raw).split())

    def _topics_in_common(self, s, names):
        """Ids of the local topics named like the content's topics (case-insensitive), oldest first. A long name
        that was migrated before is found through the name it was created with."""
        wanted = set()
        for n in names:
            key = self._norm(n).lower()
            wanted.add(key)
            if len(key) > 20:
                origin = s.get(FederationTopicOrigin, key)
                if origin is not None:
                    wanted.add(origin.name.strip().lower())
        rows = s.scalars(select(Interests).order_by(Interests.seq)).all()
        return [r.iid for r in rows if (r.interest or "").strip().lower() in wanted]

    def _find(self, s, name):
        for row in s.scalars(select(Interests).order_by(Interests.seq)).all():
            if (row.interest or "").strip().lower() == name.lower():
                return row.iid
        return None

    def _migrated_topic(self, s, names, tick, source_member):
        """Topic migration: the first topic of the content, created on this platform when no local topic carries any of
        the content's names (case-insensitive). Returns its id, or None when there is nothing to create.

        `interests.interest` holds 20 characters. A longer name is cut; when the cut name already belongs to another
        topic it is cut shorter and gets `~` and 4 hex digits of the hash of the full name, so two different long names
        never end up as one topic, and the same name always gives the same topic (the full name is recorded in
        federation_topic_origin)."""
        for raw in names:
            full = self._norm(raw)
            if not full:
                continue
            if len(full) <= 20:
                found = self._find(s, full)
                if found is not None:
                    return found
                name, original = full, None
            else:
                original = full.lower()
                known = s.get(FederationTopicOrigin, original)
                if known is not None:
                    found = self._find(s, known.name)
                    if found is not None:
                        return found
                name = full[:20].strip()
                if (
                    self._find(s, name) is not None
                ):  # the cut name is another topic: a stable, distinct name
                    name = (
                        full[:15].rstrip()
                        + "~"
                        + hashlib.sha1(original.encode("utf-8")).hexdigest()[:4]
                    )
                    found = self._find(s, name)
                    if found is not None:
                        s.merge(
                            FederationTopicOrigin(
                                original=original, name=name, source_member=str(source_member)
                            )
                        )
                        return found
            topic = Interests(interest=name)
            s.add(topic)
            s.flush()
            s.merge(
                FederationTopic(
                    name=name.lower(), created_tick=int(tick), source_member=str(source_member)
                )
            )
            if original is not None:
                s.merge(
                    FederationTopicOrigin(
                        original=original, name=name, source_member=str(source_member)
                    )
                )
            return topic.iid
        return None

    def ingest_inbox(self, tick, envelopes):
        report = IngestReport()

        def skip(reason):
            report.skipped[reason] = report.skipped.get(reason, 0) + 1

        with self._session() as s:
            for env in envelopes:
                if env.payload_type != "crosspost.v1":
                    skip("skipped_unsupported")
                    continue
                if (
                    s.scalar(
                        select(FederationRef.local_id).where(
                            FederationRef.fed_msg_id == env.fed_msg_id
                        )
                    )
                    is not None
                ):
                    report.duplicates += 1  # INV-05: already materialised
                    continue
                payload = env.payload
                uid = payload.get("target_account_id")
                user = s.get(User_mgmt, str(uid)) if uid not in (None, "") else None
                if user is None or not self._active(s, user.id):
                    skip("skipped_ineligible")
                    continue
                current = self._current_round(s)
                quoted = payload.get("quoted")
                text = (
                    fed_quoted.render(payload["text_excerpt"], quoted, limit=POST_TEXT_MAX)
                    if quoted
                    else payload["text_excerpt"]
                )
                post_id = new_id_for("post")
                s.add(
                    Post(
                        id=post_id,
                        tweet=text,
                        round=current.id if current else NO_VALUE,
                        user_id=user.id,
                        comment_to=NO_VALUE,
                        thread_id=post_id,
                    )
                )
                s.flush()
                if quoted:
                    s.add(
                        FederationQuoted(
                            post_id=post_id,
                            author_name=quoted["author_name"],
                            global_agent_id=quoted["global_agent_id"],
                            member=quoted["member"],
                            source_ref=quoted["source_ref"],
                            text_excerpt=quoted["text_excerpt"],
                        )
                    )
                topic_ids = self._topics_in_common(s, payload.get("topics") or [])[
                    :1
                ]  # community = topic; oldest on a tie
                if not topic_ids and self.topic_migration:
                    created = self._migrated_topic(
                        s, payload.get("topics") or [], tick, env.source_member
                    )
                    topic_ids = [created] if created is not None else []
                for topic_id in topic_ids:
                    s.add(Post_topics(post_id=post_id, topic_id=topic_id))
                s.add(
                    FederationRef(
                        local_kind="post",
                        local_id=post_id,
                        source_ref=payload["source_ref"],
                        fed_msg_id=env.fed_msg_id,
                    )
                )
                s.commit()  # post and reference together: a crash leaves neither, so the message comes again
                report.materialized += 1
        return report

    def affective_report(self, day):
        """Native stress/reward of the active accounts at the end of the canonical day (F4.1), read from the runtime's
        stress_reward table with the rule of /get_stress_reward (latest aggregate + later variations, clamped), without
        writing; actions = posts and reactions of the account in the day, exposures = posts recommended to it.
        """
        from ysocial_federation.schemas import AffectiveSample

        with self._session() as s:
            rounds = list(
                s.execute(
                    select(Rounds.id, Rounds.seq).where(Rounds.day == int(day)).order_by(Rounds.seq)
                ).all()
            )
            if not rounds:
                return []
            ids = [r[0] for r in rounds]
            lo_seq, hi_seq = rounds[0][1], rounds[-1][1]
            seq_of = dict(s.execute(select(Rounds.id, Rounds.seq)).all())

            def value(uid, variable):
                anchors = s.scalars(
                    select(StressReward).where(
                        StressReward.uid == uid,
                        StressReward.variable == variable,
                        StressReward.type == "aggregate",
                    )
                ).all()
                anchors = sorted(
                    (a for a in anchors if seq_of.get(a.tid, 0) < hi_seq),
                    key=lambda a: seq_of.get(a.tid, 0),
                )
                anchor = anchors[-1] if anchors else None
                base, anchor_seq = (
                    (float(anchor.value), seq_of.get(anchor.tid, 0))
                    if anchor is not None
                    else (0.0, lo_seq - 1)
                )
                total = sum(
                    float(v.value)
                    for v in s.scalars(
                        select(StressReward).where(
                            StressReward.uid == uid,
                            StressReward.variable == variable,
                            StressReward.type == "variation",
                        )
                    ).all()
                    if anchor_seq < seq_of.get(v.tid, 0) <= hi_seq
                )
                return max(0.0, min(1.0, base + float(total or 0.0)))

            out = []
            for row in s.scalars(
                select(FederationMembership)
                .where(FederationMembership.state == "active")
                .order_by(FederationMembership.user_id)
            ).all():
                uid = row.user_id
                if self._is_human(uid, s):
                    continue  # persons are not part of the affective report (INV-15)
                posts = s.scalar(
                    select(func.count(Post.id)).where(Post.user_id == uid, Post.round.in_(ids))
                )
                reacts = s.scalar(
                    select(func.count(Reactions.id)).where(
                        Reactions.user_id == uid, Reactions.round.in_(ids)
                    )
                )
                exposures = sum(
                    len([p for p in (r.post_ids or "").split(",") if p.strip()])
                    for r in s.scalars(
                        select(Recommendations).where(
                            Recommendations.user_id == uid, Recommendations.round.in_(ids)
                        )
                    ).all()
                )
                out.append(
                    AffectiveSample(
                        self.agent_of(uid),
                        int(day),
                        value(uid, "stress"),
                        value(uid, "reward"),
                        int(posts or 0) + int(reacts or 0),
                        int(exposures),
                    )
                )
            return out

    def churned_agents(self, day):
        """Agents of this platform that left on their own (users.left_on set at a round up to the end of the day, F4.5): the
        coordinator records them as left with reason churn. Only accounts the federation still sees as active.
        """
        with self._session() as s:
            last = s.scalar(select(func.max(Rounds.seq)).where(Rounds.day <= int(day)))
            if last is None:
                return []
            seq_of = dict(s.execute(select(Rounds.id, Rounds.seq)).all())
            out = []
            for row in s.scalars(
                select(FederationMembership).where(FederationMembership.state == "active")
            ).all():
                user = s.get(User_mgmt, row.user_id)
                if self._is_human(row.user_id, s):
                    continue  # a person never churns on its own (INV-15)
                if (
                    user is not None
                    and user.left_on not in NO_PARENT
                    and seq_of.get(user.left_on, last + 1) <= last
                ):
                    out.append(row.global_agent_id)
            return sorted(out)

    def apply_attention(self, day, multipliers):
        """Store the multipliers of the day (F4.3): accounts that are not in the dictionary go back to 1; unknown agents are
        ignored. The clients read them with GET /federation/attention and apply them where they choose how much an agent acts.
        """
        wanted = {}
        with self._session() as s:
            for gid, value in (multipliers or {}).items():
                uid = self.user_of(gid)
                if uid is not None and float(value) != 1.0 and not self._is_human(uid, s):
                    wanted[uid] = float(value)
            for row in s.scalars(select(FederationAttention)).all():
                s.delete(row)
            for uid, value in sorted(wanted.items()):
                s.add(FederationAttention(user_id=uid, day=int(day), multiplier=value))
            s.commit()

    def attention_multipliers(self):
        """{local user id: multiplier} of the current day (accounts not listed: 1)."""
        with self._session() as s:
            return {r.user_id: r.multiplier for r in s.scalars(select(FederationAttention)).all()}

    def inactive_user_ids(self):
        """Ids of the accounts whose state is dormant or left."""
        with self._session() as s:
            return sorted(
                s.scalars(
                    select(FederationMembership.user_id)
                    .where(FederationMembership.state != "active")
                    .execution_options(federation_skip=True)
                ).all()
            )
