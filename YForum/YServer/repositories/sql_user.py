"""SQL implementation of the user repository (SQLite and PostgreSQL through SQLAlchemy)."""

from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from YForum.ids import new_id_for
from YForum.YServer.classes.models import Post, Reactions, User_mgmt
from YForum.YServer.repositories.base_repository import UserRepository
from YForum.YServer.repositories.sql_base import SQLRepository, row_dict


class SQLUserRepository(SQLRepository, UserRepository):
    def add_user(self, values: Dict[str, Any]) -> Optional[str]:
        user_id = values.get("id") or new_id_for("user_mgmt")
        try:
            with self.session() as session:
                session.add(User_mgmt(**{**values, "id": user_id}))
        except IntegrityError:
            return None
        return user_id

    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            user = session.get(User_mgmt, str(user_id))
            return row_dict(user) if user is not None else None

    def find_user(self, username=None, email=None) -> Optional[Dict[str, Any]]:
        query = select(User_mgmt).order_by(User_mgmt.seq)
        if username is not None:
            query = query.where(User_mgmt.username == username)
        if email is not None:
            query = query.where(User_mgmt.email == email)
        with self.session() as session:
            user = session.scalars(query).first()
            return row_dict(user) if user is not None else None

    def update_user(self, user_id: str, values: Dict[str, Any]) -> bool:
        with self.session() as session:
            user = session.get(User_mgmt, str(user_id))
            if user is None:
                return False
            for key, value in values.items():
                setattr(user, key, value)
            return True

    def get_post_author(self, post_id: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            post = session.get(Post, str(post_id))
            if post is None:
                return None
            user = session.get(User_mgmt, post.user_id)
            return row_dict(user) if user is not None else None

    def post_exists(self, post_id: str) -> bool:
        with self.session() as session:
            return session.get(Post, str(post_id)) is not None

    def get_timeline(self, user_id: str) -> List[Dict[str, Any]]:
        def count(session, model, *conditions):
            return session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0

        with self.session() as session:
            posts = session.scalars(
                select(Post).where(Post.user_id == str(user_id)).order_by(Post.seq.desc())
            ).all()
            return [
                {
                    "post_id": post.id,
                    "post": post.tweet,
                    "round": post.round,
                    "reposts": count(session, Post, Post.shared_from == post.id),
                    "likes": count(
                        session, Reactions, Reactions.post_id == post.id, Reactions.type == "like"
                    ),
                    "dislikes": count(
                        session,
                        Reactions,
                        Reactions.post_id == post.id,
                        Reactions.type == "dislike",
                    ),
                    "comments": count(session, Post, Post.comment_to == post.id),
                }
                for post in posts
            ]
