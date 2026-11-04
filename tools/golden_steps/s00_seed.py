"""Seed state shared by every golden group (runs first, in the same database).

After this group (fresh database): the clean schema already holds user 1 "Admin", so u1..u6 are
users 2..7; seed posts 1..4 are authored by users 1..4 (Admin, u1, u2, u3), comments are posts 5..7,
post 1 and 3 carry topic ids 1 and 2, plus follows and reactions. The Rounds and Interests tables
are empty after the seed.
Later groups may rely on these literal ids; they must not rely on each other.
"""


def user(i, leaning="neutral"):
    return {
        "name": f"u{i}", "email": f"u{i}@example.org", "password": "pw", "leaning": leaning, "age": 20 + i,
        "user_type": "llm_agent", "oe": "high", "co": "medium", "ex": "low", "ag": "medium", "ne": "low",
        "language": "en", "education_level": "bachelor", "joined_on": 0, "round_actions": 3,
        "owner": "golden", "gender": "female" if i % 2 else "male", "nationality": "Italian",
        "toxicity": "none", "daily_activity_level": 1, "profession": "teacher",
    }


STEPS = (
    [{"name": f"seed register u{i}", "path": "/register", "json": user(i, ["left", "right", "neutral"][i % 3])}
     for i in range(1, 7)]
    + [
        {"name": "seed post 1", "path": "/post", "json": {"user_id": 1, "tweet": "Climate policy needs bold targets #climate", "tid": 0, "topics": [1], "hashtags": ["#climate"], "emotions": ["hope"], "mentions": []}},
        {"name": "seed post 2", "path": "/post", "json": {"user_id": 2, "tweet": "Markets reward steady investment", "tid": 0, "topics": [], "hashtags": [], "emotions": [], "mentions": []}},
        {"name": "seed post 3", "path": "/post", "json": {"user_id": 3, "tweet": "Local elections matter more than people think", "tid": 1, "topics": [2], "hashtags": [], "emotions": ["anger"], "mentions": []}},
        {"name": "seed post 4", "path": "/post", "json": {"user_id": 4, "tweet": "New park opens downtown this weekend", "tid": 1, "topics": [], "hashtags": [], "emotions": [], "mentions": []}},
        {"name": "seed comment on 1", "path": "/comment", "json": {"user_id": 2, "post_id": 1, "text": "Agreed, but costs must be shared fairly", "tid": 1, "emotions": [], "hashtags": [], "mentions": []}},
        {"name": "seed comment on 1 by u3", "path": "/comment", "json": {"user_id": 3, "post_id": 1, "text": "Targets without enforcement are empty", "tid": 2, "emotions": [], "hashtags": [], "mentions": []}},
        {"name": "seed nested comment", "path": "/comment", "json": {"user_id": 1, "post_id": 5, "text": "Fair point on cost sharing", "tid": 2, "emotions": [], "hashtags": [], "mentions": []}},
        {"name": "seed follow 1->2", "path": "/follow", "json": {"user_id": 1, "target": 2, "action": "follow", "tid": 1}},
        {"name": "seed follow 3->1", "path": "/follow", "json": {"user_id": 3, "target": 1, "action": "follow", "tid": 1}},
        {"name": "seed follow 4->1", "path": "/follow", "json": {"user_id": 4, "target": 1, "action": "follow", "tid": 2}},
        {"name": "seed like post 1", "path": "/reaction", "json": {"user_id": 2, "post_id": 1, "type": "like", "tid": 1}},
        {"name": "seed dislike post 3", "path": "/reaction", "json": {"user_id": 1, "post_id": 3, "type": "dislike", "tid": 2}},
    ]
)
