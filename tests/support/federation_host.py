"""A small forum server (no Ray) with three users, three topics and the federation adapter, for the federation tests.

The reference tests build a Flask application over a clean database with users 1..3 (``u1``..``u3``; ``u2`` writes in
Italian) and the topics ``sport``, ``music`` and ``Cinema``; here the same data are rows of a ``ForumServerCore``, and the
integer ids become UUIDs: ``Forum.users[1]`` is the id of ``u1`` and ``Forum.topics[3]`` the id of ``Cinema``.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from YForum.YServer.classes.models import Interests, User_mgmt
from YForum.YServer.server import ForumServerCore

DB = {"type": "sqlite", "sqlite": {"filename": "server.db"}}


class Forum:
    def __init__(self, folder, config=None):
        self.server = ForumServerCore(
            DB,
            str(folder),
            1,
            "srv",
            60,
            {"seed": 3, "simulation": {"num_slots_per_day": 3}, **(config or {})},
        )
        self.server.register_client("c1", 5)
        self.users, self.topics = {}, {}
        with Session(self.server.engine) as s:
            for i in (1, 2, 3):
                s.add(
                    User_mgmt(
                        username=f"u{i}",
                        password="x",
                        email=f"u{i}@x.org",
                        joined_on=self.server.current_round_id,
                        language="it" if i == 2 else "en",
                    )
                )
            for i, name in ((1, "sport"), (2, "music"), (3, "Cinema")):
                s.add(Interests(interest=name))
            s.commit()
            for i in (1, 2, 3):
                self.users[i] = s.scalar(select(User_mgmt.id).where(User_mgmt.username == f"u{i}"))
            for i, row in enumerate(
                s.scalars(select(Interests).order_by(Interests.seq)).all(), start=1
            ):
                self.topics[i] = row.iid

    @property
    def engine(self):
        return self.server.engine

    @property
    def accounts(self):
        return {f"g{i}": self.users[i] for i in (1, 2, 3)}

    def session(self):
        return Session(self.server.engine, expire_on_commit=False)

    def post(self, user, text, **extra):
        """``/post`` through the service of the server (the route of the reference); returns the post id."""
        body = {
            "user_id": self.users[user],
            "tweet": text,
            "emotions": [],
            "hashtags": [],
            "mentions": [],
            "topics": [],
            "tid": self.server.current_round_id,
        }
        body.update(extra)
        out = self.server.add_post(body)
        assert out["status"] == 200
        return out["post_id"]
