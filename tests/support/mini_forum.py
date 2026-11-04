"""A tiny hand-built forum for the unit tests of the recommenders (identifiers carry no order, ``seq`` does).

Rows are written through the ORM so that ``seq`` is assigned by the server's listener, in call order: the n-th post
created has the n-th ``seq``, whatever its UUID. Every method returns the id of the row it created.
"""

from sqlalchemy.orm import Session

from YForum.ids import new_id
from YForum.YServer.classes import models as m


class MiniForum:
    def __init__(self, engine):
        self.engine = engine
        self.rounds = []

    def _add(self, obj):
        with Session(self.engine, expire_on_commit=False) as session:
            session.add(obj)
            session.commit()
        return getattr(obj, "id", None) or obj.iid

    def round(self) -> str:
        n = len(self.rounds)
        rid = self._add(m.Round(id=new_id(), day=n // 24, hour=n % 24))
        self.rounds.append(rid)
        return rid

    def user(self, name: str, leaning: str = "left", is_page: int = 0, **extra) -> str:
        fields = dict(
            id=new_id(),
            username=name,
            email=f"{name}@example.org",
            password="x",
            leaning=leaning,
            age=30,
            joined_on=self.rounds[0] if self.rounds else "-1",
            is_page=is_page,
            language="en",
        )
        fields.update(extra)
        return self._add(m.User_mgmt(**fields))

    def post(self, user: str, rnd: str, parent=None, news=None, reactions: int = 0) -> str:
        pid = new_id()
        thread = pid
        if parent is not None:
            with Session(self.engine) as session:
                thread = session.get(m.Post, parent).thread_id
        return self._add(
            m.Post(
                id=pid,
                tweet=f"p-{pid[:6]}",
                round=rnd,
                user_id=user,
                comment_to=parent or m.NO_VALUE,
                thread_id=thread,
                news_id=news,
                reaction_count=reactions,
            )
        )

    def react(self, user: str, post: str, kind: str = "like", rnd: str = None) -> str:
        return self._add(
            m.Reactions(
                id=new_id(), round=rnd or self.rounds[-1], user_id=user, post_id=post, type=kind
            )
        )

    def follow(self, user: str, target: str, action: str = "follow") -> str:
        """``user`` follows ``target``: stored as the reference stores it (``user_id`` = follower, ``follower_id`` = target)."""
        return self._add(
            m.Follow(
                id=new_id(),
                user_id=user,
                follower_id=target,
                round=self.rounds[-1],
                action=action,
            )
        )

    def interest(self, name: str) -> str:
        return self._add(m.Interests(iid=new_id(), interest=name))

    def user_interest(self, user: str, interest: str) -> str:
        return self._add(
            m.User_interest(
                id=new_id(), user_id=user, interest_id=interest, round_id=self.rounds[0]
            )
        )

    def topic(self, post: str, interest: str) -> str:
        return self._add(m.Post_topics(id=new_id(), post_id=post, topic_id=interest))

    def hashtag(self, name: str) -> str:
        return self._add(m.Hashtags(id=new_id(), hashtag=name))

    def tag(self, post: str, hashtag: str) -> str:
        return self._add(m.Post_hashtags(id=new_id(), post_id=post, hashtag_id=hashtag))

    def mention(self, user: str, post: str, rnd: str, answered: int = 0) -> str:
        return self._add(
            m.Mentions(id=new_id(), user_id=user, post_id=post, round=rnd, answered=answered)
        )

    def article(self, website: str = None) -> str:
        with Session(self.engine) as session:
            site = website or new_id()
            if session.get(m.Websites, site) is None:
                session.add(
                    m.Websites(
                        id=site,
                        name="site",
                        rss="r",
                        leaning="left",
                        category="news",
                        last_fetched=self.rounds[0],
                        language="en",
                        country="it",
                    )
                )
                session.commit()
        return self._add(
            m.Articles(
                id=new_id(),
                title="t",
                summary="s",
                website_id=site,
                link="l",
                fetched_on=self.rounds[0],
            )
        )
