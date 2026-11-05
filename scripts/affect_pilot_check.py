"""G8: checks on the tables that F8 fills in a pilot run with stress/reward, opinions and churn switched on.

    python scripts/affect_pilot_check.py --yforum-db <database_server.db> [--min-opinions N]

Exit 0 when every check holds: opinions written (with the latest value per user and topic inside [0, 1]), stress/reward
variations written (|value| <= 1) and aggregates rebuilt from them (inside [0, 1]), every row pointing at an existing
user, and the users that left have a round in ``left_on`` that exists.
"""

import argparse
import sqlite3
import sys


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--yforum-db", required=True)
    parser.add_argument("--min-opinions", type=int, default=1)
    args = parser.parse_args(argv)
    con = sqlite3.connect(args.yforum_db)
    one = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    checks = {
        "opinions written": one("SELECT COUNT(*) FROM agent_opinion") >= args.min_opinions,
        "opinions inside [0, 1]": one(
            "SELECT COUNT(*) FROM agent_opinion WHERE opinion < 0 OR opinion > 1"
        )
        == 0,
        "opinions of existing users": one(
            "SELECT COUNT(*) FROM agent_opinion WHERE agent_id NOT IN (SELECT id FROM user_mgmt)"
        )
        == 0,
        "variations written": one("SELECT COUNT(*) FROM stress_reward WHERE type = 'variation'")
        > 0,
        "variations inside [-1, 1]": one(
            "SELECT COUNT(*) FROM stress_reward WHERE type = 'variation' AND ABS(value) > 1"
        )
        == 0,
        "aggregates written": one("SELECT COUNT(*) FROM stress_reward WHERE type = 'aggregate'")
        > 0,
        "aggregates inside [0, 1]": one(
            "SELECT COUNT(*) FROM stress_reward WHERE type = 'aggregate' AND (value < 0 OR value > 1)"
        )
        == 0,
        "stress/reward of existing users": one(
            "SELECT COUNT(*) FROM stress_reward WHERE uid NOT IN (SELECT id FROM user_mgmt)"
        )
        == 0,
        "left_on is a round": one(
            "SELECT COUNT(*) FROM user_mgmt WHERE left_on IS NOT NULL AND left_on NOT IN (SELECT id FROM rounds)"
        )
        == 0,
    }
    for name, ok in checks.items():
        print(("ok   " if ok else "FAIL ") + name)
    print(
        "rows: opinions={}, variations={}, aggregates={}, left={}".format(
            one("SELECT COUNT(*) FROM agent_opinion"),
            one("SELECT COUNT(*) FROM stress_reward WHERE type = 'variation'"),
            one("SELECT COUNT(*) FROM stress_reward WHERE type = 'aggregate'"),
            one("SELECT COUNT(*) FROM user_mgmt WHERE left_on IS NOT NULL"),
        )
    )
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
