# Provenance: adapted from YServerReddit y_server/routes/news_management.py (commit efc237a).
# Changes: the queries the routes /news, /get_article, /get_article_by_title, /share, /comment_image, /image_post and /get_image_post run inline (websites, articles, images, image posts, article topics, shared posts) as one repository over the YForum models; identifiers are UUID strings (D-1); insertion order is ``seq`` (Q-2)
"""SQL repository of the external contents (F10): websites, articles, images, image posts, article topics."""

from typing import Any, Dict, Optional

from sqlalchemy import select

from YForum.ids import new_id_for
from YForum.YServer.classes.models import (
    Article_topics,
    Articles,
    ImagePosts,
    Images,
    Post,
    Websites,
)
from YForum.YServer.repositories.sql_base import SQLRepository, row_dict


class SQLNewsRepository(SQLRepository):
    # ---- websites and articles -----------------------------------------------------------------------------------------

    def website_by_rss(self, rss: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            row = session.scalars(select(Websites).where(Websites.rss == rss)).first()
            return row_dict(row) if row is not None else None

    def create_website(self, values: Dict[str, Any]) -> str:
        website_id = new_id_for("websites")
        with self.session() as session:
            session.add(Websites(id=website_id, **values))
        return website_id

    def article_by_link(self, link: str, website_id: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            row = session.scalars(
                select(Articles)
                .where(Articles.link == link, Articles.website_id == website_id)
                .order_by(Articles.seq)
            ).first()
            return row_dict(row) if row is not None else None

    def create_article(self, values: Dict[str, Any]) -> str:
        article_id = values.pop("id", None) or new_id_for("articles")
        with self.session() as session:
            session.add(Articles(id=article_id, **values))
        return article_id

    def get_article(self, article_id: Optional[str]) -> Optional[Dict[str, Any]]:
        if article_id is None:
            return None
        with self.session() as session:
            row = session.get(Articles, str(article_id))
            return row_dict(row) if row is not None else None

    def article_by_title(self, title: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            row = session.scalars(
                select(Articles).where(Articles.title == title).order_by(Articles.seq)
            ).first()
            return row_dict(row) if row is not None else None

    def link_article_topic(self, article_id: str, topic_id: str) -> bool:
        """One ``article_topics`` row per (article, topic); False when it already exists."""
        with self.session() as session:
            found = session.scalars(
                select(Article_topics).where(
                    Article_topics.article_id == article_id, Article_topics.topic_id == topic_id
                )
            ).first()
            if found is not None:
                return False
            session.add(
                Article_topics(
                    id=new_id_for("article_topics"), article_id=article_id, topic_id=topic_id
                )
            )
            return True

    # ---- images of articles and standalone images ------------------------------------------------------------------------

    def image_of_article(self, article_id: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            row = session.scalars(
                select(Images).where(Images.article_id == article_id).order_by(Images.seq)
            ).first()
            return row_dict(row) if row is not None else None

    def image_by_url(self, url: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            row = session.scalars(
                select(Images).where(Images.url == url).order_by(Images.seq)
            ).first()
            return row_dict(row) if row is not None else None

    def create_image(self, values: Dict[str, Any]) -> str:
        image_id = new_id_for("images")
        with self.session() as session:
            session.add(Images(id=image_id, **values))
        return image_id

    def image_post_by_url(self, url: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            row = session.scalars(select(ImagePosts).where(ImagePosts.url == url)).first()
            return row_dict(row) if row is not None else None

    def get_image_post(self, image_post_id: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            row = session.get(ImagePosts, str(image_post_id))
            return row_dict(row) if row is not None else None

    def create_image_post(self, values: Dict[str, Any]) -> str:
        image_post_id = new_id_for("image_posts")
        with self.session() as session:
            session.add(ImagePosts(id=image_post_id, **values))
        return image_post_id

    def update_image_post(self, image_post_id: str, values: Dict[str, Any]) -> None:
        with self.session() as session:
            row = session.get(ImagePosts, str(image_post_id))
            for key, value in values.items():
                setattr(row, key, value)

    # ---- shared posts ----------------------------------------------------------------------------------------------------

    def news_post_of(
        self, user_id: str, round_id: str, article_id: str
    ) -> Optional[Dict[str, Any]]:
        """The root post of ``user_id`` in ``round_id`` that carries ``article_id`` (the share-link duplicate)."""
        with self.session() as session:
            row = session.scalars(
                select(Post)
                .where(
                    Post.user_id == user_id,
                    Post.round == round_id,
                    Post.comment_to == "-1",
                    Post.news_id == article_id,
                )
                .order_by(Post.seq)
            ).first()
            return row_dict(row) if row is not None else None

    def share_of(self, user_id: str, shared_from: str) -> Optional[Dict[str, Any]]:
        with self.session() as session:
            row = session.scalars(
                select(Post)
                .where(Post.user_id == user_id, Post.shared_from == shared_from)
                .order_by(Post.seq)
            ).first()
            return row_dict(row) if row is not None else None
