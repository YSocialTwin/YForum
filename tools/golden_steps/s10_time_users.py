"""Group s10: time_management + user_managment routes (everything except /reset, /change_db, /shutdown).

Relies only on s00_seed. Notes on the seed as it actually comes out of the reference (fresh DB):
  * the clean schema ships an `Admin` user with id 1, so seed users u1..u6 have ids 2..7 (not 1..6);
    seed posts carry user_id 1..4 (Admin, u1, u2, u3). Literal ids used here: users 1 (Admin, has post 1
    with a like and comments) and 2 (u1, has post 2) are only READ.
  * seed leaves the Rounds table empty (posts carry tid directly), the Interests table empty.
This group CREATES: users g10a..g10e (ids 8..12 when run right after s00), interests g10_alpha/beta/gamma,
interest/opinion/custom-feature rows for those users, follows 8->9, 8->10, and sync rounds.
It MUTATES no seed entity. Side effect on shared state: the Rounds table ends with 5 rows (ids 1..5,
current round = id 5, day 0 hour 4); every client row is deregistered at the end (SimulationClient empty,
which matters because its float timestamps are not normalised in the DB snapshot).
"""


def _u(name, email, **over):
    d = {
        "name": name, "email": email, "password": "pw", "leaning": "neutral", "age": 30,
        "user_type": "llm_agent", "oe": "high", "co": "medium", "ex": "low", "ag": "medium", "ne": "low",
        "language": "en", "education_level": "master", "joined_on": 0, "round_actions": 3,
        "owner": "golden", "gender": "male", "nationality": "French", "toxicity": "none",
    }
    d.update(over)
    return d


def S(name, path, json=None, kind="normal", method="POST", query=None):
    st = {"name": name, "path": path, "kind": kind, "method": method}
    if json is not None:
        st["json"] = json
    if query is not None:
        st["query"] = query
    return st


STEPS = [
    # ------------------------------------------------------------------ /register
    S("register g10a (full, with activity+profession)", "/register",
      _u("g10a", "g10a@example.org", daily_activity_level=2, profession="engineer")),
    S("register g10b (leaning left)", "/register",
      _u("g10b", "g10b@example.org", leaning="left", daily_activity_level=3, profession="nurse", gender="female")),
    S("register g10c (page account)", "/register",
      _u("g10c", "g10c@example.org", is_page=1, daily_activity_level=1, profession="media")),
    S("register g10d (no daily_activity_level -> profession forced to 'unknown')", "/register",
      _u("g10d", "g10d@example.org", profession="ignored-by-reference")),
    S("register duplicate name+email is a silent no-op", "/register",
      _u("g10a", "g10a@example.org", age=99), kind="edge"),
    S("register same username different email hits UNIQUE -> status 404 body", "/register",
      _u("g10a", "other@example.org"), kind="edge"),
    S("register boundary age 0 / joined_on -1 / round_actions 0", "/register",
      _u("g10e", "g10e@example.org", age=0, joined_on=-1, round_actions=0, daily_activity_level=0, profession=""), kind="edge"),
    S("register missing age -> KeyError", "/register",
      {k: v for k, v in _u("g10x", "g10x@example.org").items() if k != "age"}, kind="edge"),
    S("register non-numeric age -> ValueError", "/register",
      _u("g10y", "g10y@example.org", age="abc"), kind="edge"),
    S("register daily_activity_level given but profession missing -> KeyError", "/register",
      _u("g10z", "g10z@example.org", daily_activity_level=1), kind="edge"),

    # ------------------------------------------------------------------ /user_exists
    S("user_exists g10a", "/user_exists", {"name": "g10a", "email": "g10a@example.org"}),
    S("user_exists seed u1", "/user_exists", {"name": "u1", "email": "u1@example.org"}),
    S("user_exists wrong email -> 404 body", "/user_exists", {"name": "g10a", "email": "nobody@example.org"}, kind="edge"),
    S("user_exists unknown user", "/user_exists", {"name": "ghost", "email": "ghost@example.org"}, kind="edge"),
    S("user_exists missing email -> KeyError", "/user_exists", {"name": "g10a"}, kind="edge"),

    # ------------------------------------------------------------------ /get_user_id
    S("get_user_id g10b (POST)", "/get_user_id", {"username": "g10b"}),
    S("get_user_id seed u3 (GET with body)", "/get_user_id", {"username": "u3"}, method="GET"),
    S("get_user_id unknown -> id null", "/get_user_id", {"username": "ghost"}, kind="edge"),
    S("get_user_id empty username", "/get_user_id", {"username": ""}, kind="edge"),
    S("get_user_id missing username -> KeyError", "/get_user_id", {}, kind="edge"),

    # ------------------------------------------------------------------ /get_user
    S("get_user g10b", "/get_user", {"username": "g10b", "email": "g10b@example.org"}),
    S("get_user g10c (page)", "/get_user", {"username": "g10c", "email": "g10c@example.org"}),
    S("get_user g10d (defaults)", "/get_user", {"username": "g10d", "email": "g10d@example.org"}),
    S("get_user g10e (boundary values)", "/get_user", {"username": "g10e", "email": "g10e@example.org"}),
    S("get_user seed u2", "/get_user", {"username": "u2", "email": "u2@example.org"}),
    S("get_user wrong email -> 404", "/get_user", {"username": "g10b", "email": "wrong@example.org"}, kind="edge"),
    S("get_user missing email -> KeyError", "/get_user", {"username": "g10b"}, kind="edge"),

    # ------------------------------------------------------------------ /update_user
    S("update_user recsys_type", "/update_user", {"username": "g10a", "email": "g10a@example.org", "recsys_type": "ReverseChrono"}),
    S("update_user frecsys_type + recsys_type", "/update_user",
      {"username": "g10b", "email": "g10b@example.org", "recsys_type": "PopularityRecSys", "frecsys_type": "FollowRecSys"}),
    S("get_user g10a after update", "/get_user", {"username": "g10a", "email": "g10a@example.org"}),
    S("get_user g10b after update", "/get_user", {"username": "g10b", "email": "g10b@example.org"}),
    S("update_user unknown user is still 200", "/update_user", {"username": "ghost", "email": "ghost@example.org", "recsys_type": "x"}, kind="edge"),
    S("update_user no updatable field", "/update_user", {"username": "g10a", "email": "g10a@example.org"}, kind="edge"),
    S("update_user missing username -> KeyError", "/update_user", {"email": "g10a@example.org"}, kind="edge"),

    # ------------------------------------------------------------------ /get_user_from_post  (user_managment.py ~318)
    S("get_user_from_post post 1 (author Admin)", "/get_user_from_post", {"post_id": 1}),
    S("get_user_from_post post 3 (GET with body)", "/get_user_from_post", {"post_id": 3}, method="GET"),
    S("get_user_from_post unknown post -> 200 body error 404", "/get_user_from_post", {"post_id": 99999}, kind="edge"),
    S("get_user_from_post missing post_id -> KeyError", "/get_user_from_post", {}, kind="edge"),

    # ------------------------------------------------------------------ /get_username_from_post  (~343)
    S("get_username_from_post post 2", "/get_username_from_post", {"post_id": 2}),
    S("get_username_from_post numeric string id", "/get_username_from_post", {"post_id": "6"}),
    S("get_username_from_post unknown post", "/get_username_from_post", {"post_id": 99999}, kind="edge"),
    S("get_username_from_post non-numeric -> body status 400", "/get_username_from_post", {"post_id": "abc"}, kind="edge"),
    S("get_username_from_post missing post_id -> body status 400", "/get_username_from_post", {}, kind="edge"),
    S("get_username_from_post null post_id", "/get_username_from_post", {"post_id": None}, kind="edge"),

    # ------------------------------------------------------------------ /churn
    S("churn single user g10e", "/churn", {"user_id": 12, "left_on": 5}),
    S("churn n_users=0 (limit 0 removes nobody)", "/churn", {"n_users": 0, "left_on": 6}, kind="edge"),
    S("churn unknown user_id -> 404 body", "/churn", {"user_id": 99999, "left_on": 5}, kind="edge"),
    S("churn missing left_on -> KeyError", "/churn", {"user_id": 12}, kind="edge"),
    S("churn neither user_id nor n_users -> KeyError", "/churn", {"left_on": 5}, kind="edge"),
    S("get_user g10e still readable after churn", "/get_user", {"username": "g10e", "email": "g10e@example.org"}),

    # ------------------------------------------------------------------ /timeline
    S("timeline user 1 (Admin: post 1, likes + comments)", "/timeline", {"user_id": 1}, method="GET"),
    S("timeline user 2 (u1: post 2)", "/timeline", {"user_id": 2}, method="GET"),
    S("timeline user without posts -> []", "/timeline", {"user_id": 8}, method="GET", kind="edge"),
    S("timeline unknown user -> AttributeError", "/timeline", {"user_id": 99999}, method="GET", kind="edge"),
    S("timeline missing user_id -> KeyError", "/timeline", {}, method="GET", kind="edge"),
    S("timeline wrong method POST -> 405", "/timeline", {"user_id": 1}, kind="edge"),

    # ------------------------------------------------------------------ /set_interests
    S("set_interests two names", "/set_interests", ["g10_alpha", "g10_beta"]),
    S("set_interests empty list", "/set_interests", [], kind="edge"),
    S("set_interests dict iterates keys", "/set_interests", {"g10_gamma": 1}, kind="edge"),
    S("set_interests null body -> TypeError", "/set_interests", None, kind="edge"),
    S("set_interests duplicate name is inserted again (no uniqueness)", "/set_interests", ["g10_beta"], kind="edge"),

    # ------------------------------------------------------------------ /set_user_interests + /get_user_interests
    S("set_user_interests user 8 round 1 (names; unknown name auto-created)", "/set_user_interests",
      {"user_id": 8, "interests": ["g10_alpha", "g10_delta"], "round": 1}),
    S("set_user_interests user 8 round 2", "/set_user_interests", {"user_id": 8, "interests": ["g10_alpha"], "round": 2}),
    S("set_user_interests user 8 round 3", "/set_user_interests", {"user_id": 8, "interests": ["g10_alpha", "g10_delta"], "round": 3}),
    S("set_user_interests user 9 by interest id", "/set_user_interests", {"user_id": 9, "interests": [1], "round": 1}),
    S("set_user_interests empty list", "/set_user_interests", {"user_id": 9, "interests": [], "round": 1}, kind="edge"),
    S("set_user_interests unmapped interest id 99999 (row stored, joins away)", "/set_user_interests",
      {"user_id": 11, "interests": [99999], "round": 1}, kind="edge"),
    S("set_user_interests missing round -> KeyError", "/set_user_interests", {"user_id": 8, "interests": ["g10_alpha"]}, kind="edge"),
    S("set_user_interests missing interests -> KeyError", "/set_user_interests", {"user_id": 8, "round": 1}, kind="edge"),
    S("get_user_interests user 8 window covering rounds 1..3", "/get_user_interests",
      {"user_id": 8, "round_id": 3, "n_interests": 5, "time_window": 5}, method="GET"),
    S("get_user_interests n_interests does not truncate (n=1)", "/get_user_interests",
      {"user_id": 8, "round_id": 3, "n_interests": 1, "time_window": 5}, method="GET"),
    S("get_user_interests user 9 (by id)", "/get_user_interests",
      {"user_id": 9, "round_id": 1, "n_interests": 3, "time_window": 1}, method="GET"),
    S("get_user_interests time_window 0 -> only round 2", "/get_user_interests",
      {"user_id": 8, "round_id": 2, "n_interests": 5, "time_window": 0}, method="GET", kind="edge"),
    S("get_user_interests negative window -> empty", "/get_user_interests",
      {"user_id": 8, "round_id": 3, "n_interests": 5, "time_window": -1}, method="GET", kind="edge"),
    S("get_user_interests user without interests", "/get_user_interests",
      {"user_id": 12, "round_id": 3, "n_interests": 5, "time_window": 5}, method="GET", kind="edge"),
    S("get_user_interests unmapped interest id gives []", "/get_user_interests",
      {"user_id": 11, "round_id": 3, "n_interests": 5, "time_window": 5}, method="GET", kind="edge"),
    S("get_user_interests non-numeric round_id -> ValueError", "/get_user_interests",
      {"user_id": 8, "round_id": "x", "n_interests": 5, "time_window": 5}, method="GET", kind="edge"),
    S("get_user_interests missing time_window -> KeyError", "/get_user_interests",
      {"user_id": 8, "round_id": 3, "n_interests": 5}, method="GET", kind="edge"),

    # ------------------------------------------------------------------ /set_user_opinions + /get_user_opinions
    S("set_user_opinions user 9 round 1 (by topic name)", "/set_user_opinions",
      {"user_id": 9, "round": 1, "opinions": {"g10_alpha": 0.5, "g10_beta": -0.25}}),
    S("set_user_opinions user 9 round 2 overrides alpha", "/set_user_opinions",
      {"user_id": 9, "round": 2, "opinions": {"g10_alpha": 0.8}, "id_interacted_with": 10, "id_post": 3}),
    S("set_user_opinions user 10 round 1 (topic given as numeric id string)", "/set_user_opinions",
      {"user_id": 10, "round": 1, "opinions": {"1": -0.3}}),
    S("set_user_opinions user 8 stubborn topic g10_beta (list form)", "/set_user_opinions",
      {"user_id": 8, "round": 1, "opinions": {"g10_beta": 0.1}, "stubborn_topics": ["g10_beta"]}),
    S("set_user_opinions user 8 stubborn value frozen (dict form, new value ignored)", "/set_user_opinions",
      {"user_id": 8, "round": 2, "opinions": {"g10_beta": 0.9}, "stubborn_topics": {"g10_beta": True, "g10_alpha": False}}),
    S("set_user_opinions unknown name auto-creates interest", "/set_user_opinions",
      {"user_id": 8, "round": 3, "opinions": {"g10_epsilon": 0.33}}, kind="edge"),
    S("set_user_opinions unknown numeric id string becomes a name", "/set_user_opinions",
      {"user_id": 11, "round": 1, "opinions": {"99999": 0.7}}, kind="edge"),
    S("set_user_opinions empty opinions", "/set_user_opinions", {"user_id": 11, "round": 1}, kind="edge"),
    S("set_user_opinions boundary values (-1 / 1 / 0, same round twice)", "/set_user_opinions",
      {"user_id": 12, "round": 0, "opinions": {"g10_alpha": 1, "g10_gamma": -1, "g10_delta": 0}}, kind="edge"),
    S("set_user_opinions non-numeric opinion -> 400 with rollback", "/set_user_opinions",
      {"user_id": 12, "round": 1, "opinions": {"g10_alpha": 0.9, "g10_beta": "abc"}}, kind="edge"),
    S("set_user_opinions opinions as list -> 400", "/set_user_opinions",
      {"user_id": 12, "round": 1, "opinions": [1, 2]}, kind="edge"),
    S("set_user_opinions missing round -> TypeError (500)", "/set_user_opinions",
      {"user_id": 12, "opinions": {"g10_alpha": 0.1}}, kind="edge"),
    S("set_user_opinions missing user_id -> TypeError (500)", "/set_user_opinions",
      {"round": 1, "opinions": {"g10_alpha": 0.1}}, kind="edge"),
    S("get_user_opinions user 9 (latest tid wins)", "/get_user_opinions", {"user_id": 9}),
    S("get_user_opinions user 8 (stubborn kept 0.1)", "/get_user_opinions", {"user_id": 8}),
    S("get_user_opinions user 10", "/get_user_opinions", {"user_id": 10}),
    S("get_user_opinions user 12 (boundary values)", "/get_user_opinions", {"user_id": 12}, kind="edge"),
    S("get_user_opinions user without opinions -> {}", "/get_user_opinions", {"user_id": 7}, kind="edge"),
    S("get_user_opinions missing user_id -> KeyError", "/get_user_opinions", {}, kind="edge"),
    S("get_user_opinions non-numeric user_id -> ValueError", "/get_user_opinions", {"user_id": "abc"}, kind="edge"),

    # ------------------------------------------------------------------ /get_users_opinions (followee opinions)
    S("setup follow 8 -> 9", "/follow", {"user_id": 8, "target": 9, "action": "follow", "tid": 1}),
    S("setup follow 8 -> 10", "/follow", {"user_id": 8, "target": 10, "action": "follow", "tid": 1}),
    S("get_users_opinions followees of 8 on g10_alpha", "/get_users_opinions", {"user_id": 8, "topic": "g10_alpha"}),
    S("setup unfollow 8 -> 10", "/follow", {"user_id": 8, "target": 10, "action": "unfollow", "tid": 2}),
    S("get_users_opinions after unfollow (unfollowed user still counted?)", "/get_users_opinions",
      {"user_id": 8, "topic": "g10_alpha"}, kind="edge"),
    S("get_users_opinions topic nobody holds opinion on", "/get_users_opinions", {"user_id": 8, "topic": "g10_gamma"}, kind="edge"),
    S("get_users_opinions unknown topic -> []", "/get_users_opinions", {"user_id": 8, "topic": "no-such-topic"}, kind="edge"),
    S("get_users_opinions user without followees -> []", "/get_users_opinions", {"user_id": 9, "topic": "g10_alpha"}, kind="edge"),
    S("get_users_opinions missing topic -> KeyError", "/get_users_opinions", {"user_id": 8}, kind="edge"),
    S("get_users_opinions non-numeric user_id -> ValueError", "/get_users_opinions", {"user_id": "abc", "topic": "g10_alpha"}, kind="edge"),

    # ------------------------------------------------------------------ custom features
    S("set_user_custom_features dict form (None value -> '')", "/set_user_custom_features",
      {"user_id": 8, "custom_features": {"hobby": "chess", "pet": None, "n": 3}}),
    S("set_user_custom_features list form with feature_type", "/set_user_custom_features",
      {"user_id": 9, "custom_features": [
          {"feature_type": "goal", "key": "g1", "value": "win"},
          {"key": "g2", "value": 5},
          {"feature_type": "", "key": " trimmed ", "value": None},
          {"key": "", "value": "dropped"},
          "not-a-dict",
      ]}),
    S("get_user_custom_features user 8", "/get_user_custom_features", {"user_id": 8}),
    S("get_user_custom_features user 9", "/get_user_custom_features", {"user_id": 9}),
    S("set_user_custom_features replaces previous set", "/set_user_custom_features",
      {"user_id": 8, "custom_features": {"hobby": "go"}}, kind="edge"),
    S("get_user_custom_features user 8 after replace", "/get_user_custom_features", {"user_id": 8}),
    S("set_user_custom_features non-container clears features", "/set_user_custom_features",
      {"user_id": 9, "custom_features": "oops"}, kind="edge"),
    S("get_user_custom_features user 9 after clear -> []", "/get_user_custom_features", {"user_id": 9}, kind="edge"),
    S("set_user_custom_features missing custom_features deletes only", "/set_user_custom_features", {"user_id": 10}, kind="edge"),
    S("set_user_custom_features unknown user id (FK not enforced)", "/set_user_custom_features",
      {"user_id": 99999, "custom_features": {"k": "v"}}, kind="edge"),
    S("get_user_custom_features for that unknown id", "/get_user_custom_features", {"user_id": 99999}, kind="edge"),
    S("set_user_custom_features missing user_id -> TypeError", "/set_user_custom_features", {"custom_features": {"k": "v"}}, kind="edge"),
    S("get_user_custom_features missing user_id -> TypeError", "/get_user_custom_features", {}, kind="edge"),
    S("get_user_custom_features non-numeric user_id -> ValueError", "/get_user_custom_features", {"user_id": "abc"}, kind="edge"),

    # ------------------------------------------------------------------ time / sync (stateful, keep order)
    S("current_time on empty Rounds creates round 0/0", "/current_time", method="GET"),
    S("current_time wrong method POST -> 405", "/current_time", {}, kind="edge"),
    S("update_time to existing round 0/0 (no clients)", "/update_time", {"day": 0, "round": 0}),
    S("update_time missing round -> KeyError", "/update_time", {"day": 0}, kind="edge"),
    S("update_time non-numeric day -> ValueError", "/update_time", {"day": "x", "round": 0}, kind="edge"),

    S("register_client gc-a", "/register_client", {"client_id": "gc-a"}),
    S("register_client gc-a again re-activates", "/register_client", {"client_id": "gc-a"}, kind="edge"),
    S("register_client empty client_id -> 400", "/register_client", {"client_id": ""}, kind="edge"),
    S("register_client whitespace client_id -> 400", "/register_client", {"client_id": "   "}, kind="edge"),
    S("register_client missing client_id -> 400", "/register_client", {}, kind="edge"),
    S("register_client body is a JSON string -> AttributeError", "/register_client", "gc-a", kind="edge"),
    S("register_client integer client_id is stringified", "/register_client", {"client_id": 7}, kind="edge"),
    S("deregister_client 7 (cleanup of the integer client)", "/deregister_client", {"client_id": "7"}),
    S("current_time with active client", "/current_time", method="GET"),
    S("heartbeat gc-a", "/heartbeat", {"client_id": "gc-a"}),
    S("heartbeat unregistered -> 404", "/heartbeat", {"client_id": "gc-none"}, kind="edge"),
    S("heartbeat empty client_id -> 400", "/heartbeat", {"client_id": ""}, kind="edge"),
    S("update_time without force while a client is active -> 409", "/update_time", {"day": 0, "round": 0}, kind="edge"),
    S("update_time force=true overrides barrier (existing round 0/0)", "/update_time", {"day": 0, "round": 0, "force": True}),

    S("submit_round wrong round id -> 409 round_mismatch", "/submit_round", {"client_id": "gc-a", "round_id": 999}, kind="edge"),
    S("submit_round missing round_id -> 400", "/submit_round", {"client_id": "gc-a"}, kind="edge"),
    S("submit_round non-numeric round_id -> 400", "/submit_round", {"client_id": "gc-a", "round_id": "abc"}, kind="edge"),
    S("submit_round empty client_id -> 400", "/submit_round", {"client_id": "", "round_id": 1}, kind="edge"),
    S("submit_round unregistered client -> 404", "/submit_round", {"client_id": "gc-none", "round_id": 1}, kind="edge"),
    S("submit_round single client advances round 1 -> 2", "/submit_round", {"client_id": "gc-a", "round_id": 1}),
    S("submit_round now-stale round id -> 409", "/submit_round", {"client_id": "gc-a", "round_id": 1}, kind="edge"),
    S("current_time after advance", "/current_time", method="GET"),

    # two-client barrier: round id 2 -> 3 only when both submitted
    S("register_client gc-b", "/register_client", {"client_id": "gc-b"}),
    S("barrier: gc-a submits round 2 (1/2, not advanced)", "/submit_round", {"client_id": "gc-a", "round_id": 2}),
    S("barrier: gc-a submits again (idempotent, not advanced)", "/submit_round", {"client_id": "gc-a", "round_id": 2}, kind="edge"),
    S("barrier: update_time without force -> 409 with 2 active", "/update_time", {"day": 0, "round": 5}, kind="edge"),
    S("barrier: gc-b submits round 2 (2/2, advanced)", "/submit_round", {"client_id": "gc-b", "round_id": 2}),
    S("barrier: current_time is round id 3", "/current_time", method="GET"),

    # completion releases a barrier: round id 3 -> 4
    S("barrier2: gc-a submits round 3", "/submit_round", {"client_id": "gc-a", "round_id": 3}),
    S("complete_client gc-b releases the barrier (advanced)", "/complete_client", {"client_id": "gc-b"}),
    S("submit_round from completed client -> 409 client_not_active", "/submit_round", {"client_id": "gc-b", "round_id": 4}, kind="edge"),
    S("heartbeat from completed client stays completed", "/heartbeat", {"client_id": "gc-b"}, kind="edge"),
    S("complete_client unregistered -> 404", "/complete_client", {"client_id": "gc-none"}, kind="edge"),
    S("complete_client empty client_id -> 400", "/complete_client", {"client_id": ""}, kind="edge"),
    S("complete_client gc-b twice (idempotent)", "/complete_client", {"client_id": "gc-b"}, kind="edge"),

    # deregistration releases a barrier: round id 4 -> 5
    S("register_client gc-c", "/register_client", {"client_id": "gc-c"}),
    S("barrier3: gc-a submits round 4 (1/2)", "/submit_round", {"client_id": "gc-a", "round_id": 4}),
    S("deregister_client gc-c releases the barrier (advanced)", "/deregister_client", {"client_id": "gc-c"}),
    S("deregister_client unknown client is a 200 no-op", "/deregister_client", {"client_id": "gc-none"}, kind="edge"),
    S("deregister_client empty client_id -> 400", "/deregister_client", {"client_id": ""}, kind="edge"),
    S("complete_client gc-a (last active)", "/complete_client", {"client_id": "gc-a"}),
    S("deregister_client gc-a", "/deregister_client", {"client_id": "gc-a"}),
    S("deregister_client gc-b", "/deregister_client", {"client_id": "gc-b"}),
    S("update_time with no active clients, existing round 0/0 (does not move the current round)", "/update_time", {"day": 0, "round": 0}),
    S("current_time final (round id 5, day 0 round 4)", "/current_time", method="GET"),
]
