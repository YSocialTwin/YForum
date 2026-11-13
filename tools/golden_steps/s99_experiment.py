"""Group s99: experiment-level routes /reset, /change_db, /shutdown (+ a deterministic /churn n_users run).

Must run LAST: /reset wipes every table and /change_db rebinds the DB session to another file.
Relies only on s00_seed (churn part uses seed user ids 1..4 that own posts). Mutates seed entities
(left_on on users 1,2; then everything is deleted by /reset), which is why it is the last group.

/change_db: the target is a fixed path outside the reference, /tmp/yforum_golden_changedb/database_server.db,
a copy of the reference's clean schema made when this module is imported (cwd is the reference dir then).
The handler creates the log dir, so the directory /tmp/yforum_golden_changedb/ is a side effect.
OBSERVED: the reference's change_db returns 200 but the Flask-SQLAlchemy session keeps reading the OLD
database (db.session.configure(bind=...) is not honoured), so the step right after it still sees round id 2 /
day 3 and the runner snapshot is unaffected. Parity target = that observable behaviour.

/shutdown: under the Flask test client request.environ has no 'werkzeug.server.shutdown', so the handler
raises RuntimeError (HTTP 500); it can never really stop the process. See tests/parity/golden-exclusions-A.md.
"""
import os
import shutil

_TARGET_DIR = "/tmp/yforum_golden_changedb"
_TARGET = _TARGET_DIR + "/database_server.db"
os.makedirs(_TARGET_DIR, exist_ok=True)
shutil.copyfile(os.path.join(os.getcwd(), "data_schema", "database_clean_server.db"), _TARGET)


def S(name, path, json=None, kind="normal", method="POST"):
    st = {"name": name, "path": path, "kind": kind, "method": method}
    if json is not None:
        st["json"] = json
    return st


def post(uid, tid):
    return S(f"setup post by user {uid} at tid {tid}", "/post",
             {"user_id": uid, "tweet": f"churn ordering {uid}", "tid": tid, "topics": [], "hashtags": [], "emotions": [], "mentions": []})


STEPS = [
    # distinct latest-post rounds so the churn ordering (oldest activity first) has no ties: 1 < 2 < 3 < 4
    post(1, 50), post(2, 51), post(3, 52), post(4, 53),
    S("churn n_users=2 removes the two least recently active (users 1, 2)", "/churn", {"n_users": 2, "left_on": 9}),
    S("churn n_users=2 again skips already-left users (users 3, 4)", "/churn", {"n_users": 2, "left_on": 10}, kind="edge"),
    S("churn n_users=2 when nobody is left to churn", "/churn", {"n_users": 2, "left_on": 11}, kind="edge"),
    S("get_user_id before reset (u1 exists)", "/get_user_id", {"username": "u1"}),

    S("reset wrong method GET -> 405", "/reset", method="GET", kind="edge"),
    S("reset wipes the experiment", "/reset"),
    S("reset again on an empty DB is idempotent", "/reset", kind="edge"),
    S("get_user_id after reset -> null", "/get_user_id", {"username": "u1"}, kind="edge"),
    S("current_time after reset recreates round 0/0", "/current_time", method="GET"),

    S("shutdown under test client -> RuntimeError 500 (cannot stop the process)", "/shutdown", kind="normal"),
    S("shutdown wrong method GET -> 405", "/shutdown", method="GET", kind="edge"),

    S("update_time creates round day 3 / round 3 in the pre-change DB", "/update_time", {"day": 3, "round": 3}),
    S("current_time shows that round (id 2)", "/current_time", method="GET"),
    S("change_db missing path -> 500 with traceback", "/change_db", {}, kind="edge"),
    S("change_db non-string path -> 500 with traceback", "/change_db", {"path": 5}, kind="edge"),
    S("change_db wrong method GET -> 405", "/change_db", method="GET", kind="edge"),
    S("change_db to a copy of the clean schema", "/change_db", {"path": _TARGET}),
    S("current_time after change_db (reference still answers from the old rows: round id 2 / day 3)", "/current_time", method="GET"),
]
