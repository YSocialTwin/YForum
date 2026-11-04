"""Reference data that every YForum database holds from the start: the emotion labels and their icons.

The same 28 rows (emotion, icon) as the ``emotions`` table of ``YServerReddit/data_schema/database_clean_server.db``,
which the reference never deletes (its ``/reset`` leaves the table alone) and YWeb reads for the icons;
``tests/test_models.py`` compares this list with that file when the reference is checked out. The id of each row is
``legacy_id("emotions", n)``, so a database created new and one converted from the reference have the same ids.
"""

from sqlalchemy import insert, inspect, select

from YForum.legacy_ids import legacy_id
from YForum.YServer.classes.models import Emotions

EMOTIONS = (
    (1, "amusement", "mdi-emoticon-happy"),
    (2, "admiration", "mdi-weather-sunny"),
    (3, "anger", "mdi-emoticon-devil"),
    (4, "annoyance", "mdi-emoticon-tongue"),
    (5, "approval", "mdi-thumb-up-outline"),
    (6, "caring", "mdi-cake"),
    (7, "confusion", "mdi-emoticon-neutral"),
    (8, "curiosity", "mdi-beaker-outline"),
    (9, "desire", "mdi-cash-multiple"),
    (10, "disappointment", "mdi-close-circle"),
    (11, "disapproval", "mdi-thumb-down-outline"),
    (12, "disgust", "mdi-emoticon-poop"),
    (13, "embarrassment", "mdi-minus-circle"),
    (14, "excitement", "mdi-rocket"),
    (15, "fear", "mdi-weather-lightning"),
    (16, "gratitude", "mdi-panda"),
    (17, "grief", "mdi-weather-pouring"),
    (18, "joy", "mdi-emoticon"),
    (19, "love", "mdi-heart"),
    (20, "nervousness", "mdi-alert"),
    (21, "optimism", "mdi-leaf"),
    (22, "pride", "mdi-emoticon-cool"),
    (23, "realization", "mdi-lightbulb-outline"),
    (24, "relief", "mdi-weather-sunset-up"),
    (25, "remorse", "mdi-ambulance"),
    (26, "sadness", "mdi-emoticon-sad"),
    (27, "surprise", "mdi-wallet-giftcard"),
    (28, "trust", "mdi-brightness-5"),
)


def seed_reference_data(engine) -> int:
    """Insert the emotions that are missing (by id); return how many rows were added. Idempotent."""
    if not inspect(engine).has_table(Emotions.__tablename__):
        return 0
    with engine.begin() as conn:
        present = set(conn.execute(select(Emotions.id)).scalars())
        rows = [
            {"id": legacy_id("emotions", old), "emotion": name, "icon": icon}
            for old, name, icon in EMOTIONS
            if legacy_id("emotions", old) not in present
        ]
        if rows:
            conn.execute(insert(Emotions), rows)
    return len(rows)
