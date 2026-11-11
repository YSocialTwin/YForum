"""SQL implementation of the post repository: posts, comments, annotations, thread reads, reactions."""

from typing import Any, Dict, List, Optional

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from YForum.ids import new_id_for
from YForum.YServer.classes.models import (
    Emotions,
    Hashtags,
    ImagePosts,
    Interests,
    Mentions,
    Post,
    Post_emotions,
    Post_hashtags,
    Post_Sentiment,
    NO_VALUE,
    Post_topics,
    Post_Toxicity,
    Reactions,
    User_mgmt,
)
from YForum.YServer.repositories.base_repository import PostRepository
from YForum.YServer.repositories.sql_base import SQLRepository, row_dict


class SQLPostRepository(SQLRepository, PostRepository):
    def get_post(self, post_id: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            post = session.get(Post, str(post_id))
            return row_dict(post) if post is not None else None

    def create_post(self, values: Dict[str, Any]) -> Optional[str]:
        post_id = values.get("id") or new_id_for("post")
        values = {**values, "id": post_id}
        try:
            with self.session() as session:
                session.add(Post(**values))
        except IntegrityError:
            return None
        return post_id

    def update_post(self, post_id: str, values: Dict[str, Any]) -> bool:
        with self.session() as session:
            result = session.execute(update(Post).where(Post.id == str(post_id)).values(**values))
            return result.rowcount > 0

    def delete_post(self, post_id: str) -> bool:
        with self.session() as session:
            post = session.get(Post, str(post_id))
            if post is None:
                return False
            session.delete(post)
            return True

    def find_comment_by_action(self, user_id, client_action_id) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            post = session.scalars(
                select(Post)
                .where(Post.user_id == user_id, Post.client_action_id == client_action_id)
                .order_by(Post.seq)
            ).first()
            return row_dict(post) if post is not None else None

    def find_comment_by_dedupe(self, user_id, parent_id, round_id, dedupe_key):
        with self.session() as session:
            post = session.scalars(
                select(Post)
                .where(
                    Post.user_id == user_id,
                    Post.comment_to == parent_id,
                    Post.round == round_id,
                    Post.dedupe_key == dedupe_key,
                )
                .order_by(Post.seq)
            ).first()
            return row_dict(post) if post is not None else None

    def add_post_topic(self, post_id: str, topic_id: str) -> str:
        link_id = new_id_for("post_topics")
        with self.session() as session:
            session.add(Post_topics(id=link_id, post_id=post_id, topic_id=topic_id))
        return link_id

    def get_post_topic_ids(self, post_id: str) -> List[str]:
        # post_topics has no seq: the order of the reference (rowid) is the order of insertion, kept by the database
        with self.session() as session:
            rows = session.execute(
                select(Post_topics.topic_id).where(Post_topics.post_id == str(post_id))
            ).all()
            return [row[0] for row in rows]

    def get_topic_names(self, topic_ids: List[str]) -> Dict[str, str]:
        if not topic_ids:
            return {}
        with self.session() as session:
            rows = session.execute(
                select(Interests.iid, Interests.interest).where(Interests.iid.in_(topic_ids))
            ).all()
            return {iid: name for iid, name in rows}

    def latest_root_post(self, user_id: str, round_id: str) -> Optional[str]:
        """Id of the last original thread root the user wrote in the round (``None`` when there is none)."""
        with self.session() as session:
            return session.scalar(
                select(Post.id)
                .where(
                    Post.user_id == str(user_id),
                    Post.round == str(round_id),
                    Post.comment_to == NO_VALUE,
                    Post.shared_from == NO_VALUE,
                )
                .order_by(Post.seq.desc())
                .limit(1)
            )

    def find_crosspost(self, original_id: str, topic_id: str) -> Optional[str]:
        """Id of a share of ``original_id`` already placed in ``topic_id`` (``None`` when there is none)."""
        with self.session() as session:
            return session.scalar(
                select(Post.id)
                .join(Post_topics, Post_topics.post_id == Post.id)
                .where(Post.shared_from == str(original_id), Post_topics.topic_id == str(topic_id))
                .limit(1)
            )

    def add_post_emotion(self, post_id: str, emotion: str) -> bool:
        with self.session() as session:
            found = session.scalars(select(Emotions).where(Emotions.emotion == emotion)).first()
            if found is None:
                return False
            session.add(
                Post_emotions(id=new_id_for("post_emotions"), post_id=post_id, emotion_id=found.id)
            )
            return True

    def link_hashtag(self, post_id: str, hashtag: str) -> str:
        with self.session() as session:
            found = session.scalars(
                select(Hashtags).where(func.lower(Hashtags.hashtag) == hashtag.lower())
            ).first()
            if found is None:
                found = Hashtags(id=new_id_for("hashtags"), hashtag=hashtag)
                session.add(found)
                session.flush()
            session.add(
                Post_hashtags(id=new_id_for("post_hashtags"), post_id=post_id, hashtag_id=found.id)
            )
            return found.id

    def add_mention(self, user_id: str, post_id: str, round_id: str) -> str:
        mention_id = new_id_for("mentions")
        with self.session() as session:
            session.add(Mentions(id=mention_id, user_id=user_id, post_id=post_id, round=round_id))
        return mention_id

    def get_sentiment_rows(self, post_id: str) -> List[Dict[str, Any]]:
        with self.session() as session:
            rows = session.scalars(
                select(Post_Sentiment)
                .where(Post_Sentiment.post_id == str(post_id), Post_Sentiment.is_reaction == 0)
                .order_by(Post_Sentiment.seq)
            ).all()
            return [row_dict(row) for row in rows]

    def add_post_sentiment(self, values: Dict[str, Any]) -> str:
        row_id = values.get("id") or new_id_for("post_sentiment")
        with self.session() as session:
            session.add(Post_Sentiment(**{**values, "id": row_id}))
        return row_id

    def latest_sentiment(self, user_id: str, topic_id: str) -> Optional[Dict[str, Any]]:
        """The last sentiment row (any kind) of the user on a topic, by insertion order; ``None`` when there is none."""
        with self.session() as session:
            row = session.scalars(
                select(Post_Sentiment)
                .where(
                    Post_Sentiment.user_id == str(user_id), Post_Sentiment.topic_id == str(topic_id)
                )
                .order_by(Post_Sentiment.seq.desc())
            ).first()
            return row_dict(row) if row is not None else None

    def add_post_toxicity(self, values: Dict[str, Any]) -> str:
        row_id = values.get("id") or new_id_for("post_toxicity")
        with self.session() as session:
            session.add(Post_Toxicity(**{**values, "id": row_id}))
        return row_id

    def get_thread_posts(self, thread_root_id: str, limit: Optional[int] = None):
        query = (
            select(Post, User_mgmt.username, ImagePosts.description)
            .join(User_mgmt, User_mgmt.id == Post.user_id)
            .outerjoin(ImagePosts, ImagePosts.id == Post.image_post_id)
            .where(Post.thread_id == str(thread_root_id))
            .order_by(Post.seq)
        )
        if limit is not None:
            query = query.limit(limit)
        with self.session() as session:
            return [
                {**row_dict(post), "username": username, "image_description": description}
                for post, username, description in session.execute(query).all()
            ]

    def add_reaction(self, values: Dict[str, Any]) -> Optional[str]:
        reaction_id = values.get("id") or new_id_for("reactions")
        try:
            with self.session() as session:
                session.add(Reactions(**{**values, "id": reaction_id}))
        except IntegrityError:
            return None
        return reaction_id

    def increment_reaction_count(self, post_id: str) -> bool:
        with self.session() as session:
            result = session.execute(
                update(Post)
                .where(Post.id == str(post_id))
                .values(reaction_count=func.coalesce(Post.reaction_count, 0) + 1)
            )
            return result.rowcount > 0
