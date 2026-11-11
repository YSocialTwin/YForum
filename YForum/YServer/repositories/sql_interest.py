"""SQL repository of the interests of the users, the topics of the posts, votes and churn (brought forward to F5, Q-29)."""

from typing import Any, Dict, List, Optional

from sqlalchemy import func, select

from YForum.ids import new_id_for, new_ids_for
from YForum.YServer.classes.models import (
    Interests,
    Post,
    Post_topics,
    Round,
    User_interest,
    User_mgmt,
    Voting,
)
from YForum.YServer.repositories.sql_base import SQLRepository
from YForum.YServer.services.common import round_seq


class SQLInterestRepository(SQLRepository):
    def ensure_interest(self, name: str) -> str:
        """Id of the interest called ``name`` (the first one when several exist), created when missing."""
        with self.session() as session:
            row = session.scalars(
                select(Interests).where(Interests.interest == name).order_by(Interests.seq)
            ).first()
            if row is None:
                row = Interests(iid=new_id_for("interests"), interest=name)
                session.add(row)
            return row.iid

    def add_interest(self, name: str, iid: Optional[str] = None) -> str:
        """A new interest row (a second one with the same name is allowed, as in the reference).

        ``iid`` lets a batched client name the topic it founds (the id is derived from the name); a row that already
        has that id is left as it is.
        """
        with self.session() as session:
            if iid is not None and session.get(Interests, iid) is not None:
                return iid
            row = Interests(iid=iid or new_id_for("interests"), interest=name)
            session.add(row)
            return row.iid

    def find_interest_id(self, name: str) -> Optional[str]:
        """Id of the first interest called ``name``; ``None`` when there is none (nothing is created)."""
        with self.session() as session:
            row = session.scalars(
                select(Interests).where(Interests.interest == name).order_by(Interests.seq)
            ).first()
            return row.iid if row is not None else None

    def list_interests(self) -> List[Dict[str, Any]]:
        with self.session() as session:
            rows = session.execute(
                select(Interests.iid, Interests.interest).order_by(Interests.seq)
            ).all()
            return [{"id": iid, "name": name} for iid, name in rows]

    def interest_exists(self, iid: str) -> bool:
        with self.session() as session:
            return session.get(Interests, str(iid)) is not None

    def add_user_interests(self, user_id: str, interest_ids: List[str], round_id: str) -> int:
        with self.session() as session:
            for row_id, iid in zip(new_ids_for("user_interest", len(interest_ids)), interest_ids):
                session.add(
                    User_interest(
                        id=row_id,
                        user_id=user_id,
                        interest_id=iid,
                        round_id=round_id,
                    )
                )
        return len(interest_ids)

    # set by the replay of the golden traces: round ids made by ``legacy_ids`` with no row in ``rounds``
    legacy_round_ids = False

    def round_seq(self, round_id: str) -> Optional[int]:
        with self.session() as session:
            if self.legacy_round_ids:
                return round_seq(session, round_id)
            row = session.scalar(select(Round.seq).where(Round.id == str(round_id)))
            return int(row) if row is not None else None

    def user_interest_counts(
        self, user_id: str, low_seq: int, high_seq: int
    ) -> List[Dict[str, Any]]:
        """Interests of the user between two round numbers (inclusive), most frequent first (ties: first created)."""
        count = func.count(User_interest.id)
        with self.session() as session:
            if self.legacy_round_ids:
                return self._counts_by_legacy_round(session, user_id, low_seq, high_seq)
            rows = session.execute(
                select(User_interest.interest_id, Interests.interest, count.label("n"))
                .join(Interests, User_interest.interest_id == Interests.iid)
                .join(Round, User_interest.round_id == Round.id)
                .where(
                    User_interest.user_id == str(user_id),
                    Round.seq >= low_seq,
                    Round.seq <= high_seq,
                )
                .group_by(User_interest.interest_id, Interests.interest, Interests.seq)
                .order_by(count.desc(), Interests.seq)
            ).all()
            return [{"id": r[0], "topic": r[1], "count": int(r[2])} for r in rows]

    def _counts_by_legacy_round(
        self, session, user_id: str, low_seq: int, high_seq: int
    ) -> List[Dict[str, Any]]:
        counts: Dict[str, int] = {}
        for interest_id, round_id in session.execute(
            select(User_interest.interest_id, User_interest.round_id).where(
                User_interest.user_id == str(user_id)
            )
        ).all():
            seq = round_seq(session, round_id)
            if seq is not None and low_seq <= seq <= high_seq:
                counts[interest_id] = counts.get(interest_id, 0) + 1
        names = {
            iid: (name, seq)
            for iid, name, seq in session.execute(
                select(Interests.iid, Interests.interest, Interests.seq)
            ).all()
        }
        ordered = sorted((i for i in counts if i in names), key=lambda i: (-counts[i], names[i][1]))
        return [{"id": i, "topic": names[i][0], "count": counts[i]} for i in ordered]

    def post_topics(self, post_id: str) -> List[str]:
        with self.session() as session:
            rows = session.execute(
                select(Post_topics.topic_id).where(Post_topics.post_id == str(post_id))
            ).all()
            return [r[0] for r in rows]

    def interest_names(self, ids: List[str]) -> List[str]:
        out = []
        with self.session() as session:
            for iid in ids:
                name = session.scalar(select(Interests.interest).where(Interests.iid == iid))
                if name is not None:
                    out.append(name)
        return out

    def add_vote(self, values: Dict[str, Any]) -> str:
        vid = new_id_for("voting")
        with self.session() as session:
            session.add(Voting(vid=vid, **values))
        return vid

    def post_exists(self, post_id: str) -> bool:
        with self.session() as session:
            return session.get(Post, str(post_id)) is not None

    def user_exists(self, user_id: str) -> bool:
        with self.session() as session:
            return session.get(User_mgmt, str(user_id)) is not None

    def least_recently_active(self, limit: int) -> List[str]:
        """Active non-page users that posted, by the round of their last post, oldest first (ties: first to post)."""
        last = func.max(Post.seq)
        with self.session() as session:
            rows = session.execute(
                select(Post.user_id, last)
                .join(User_mgmt, Post.user_id == User_mgmt.id)
                .where(User_mgmt.left_on.is_(None), User_mgmt.is_page == 0)
                .group_by(Post.user_id)
                .order_by(last.asc())
                .limit(limit)
            ).all()
            return [r[0] for r in rows]

    def mark_left(self, user_id: str, round_id: str) -> bool:
        with self.session() as session:
            user = session.get(User_mgmt, str(user_id))
            if user is None:
                return False
            user.left_on = round_id
            return True
