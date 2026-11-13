"""Golden steps, group B: content, feeds, annotation and news routes.

Covers /post /comment /post_thread /get_thread_tree /get_thread_root /get_post /read (13 modes) /search
/read_mentions /report /get_active_system_messages /get_post_topics /get_post_topics_name /get_topics
/get_sentiment /news /get_article_by_title /get_article /share.

State assumptions (seed = s00_seed, fresh database, nothing but s00 before this group):
  * user ids: 1 = Admin, 2..7 = u1..u6 (the seed's "user_id: i" is the literal id, so seed "user 1" is
    Admin and "u1" is id 2; usernames are what mentions use).
  * posts 1..4 roots (by users 1..4), comments 5..7, no Rounds row, no Interests row.
This group ONLY ADDS rows: two news pages (users 8 and 9), interests 1 and 2, rounds row 1 (via
/current_time, needed because /read dereferences the current round), posts/comments 8.. and a few
reactions/follows used as feed fodder.  Literal ids 8, 9 (pages) and post ids 8.. below hold only when
no other group created users/posts before this one (runner limitation: no way to capture ids).

Determinism: /read default mode and /search order by random(); they are only exercised where the
candidate set has at most one element (articles of a single page, or a single hashtag match) or limit 0.
No wall clock values are used.

Not covered: see tests/parity/golden-exclusions-B.md (/share normal: share disabled in the runner
config; /get_active_system_messages with rows: no route creates sys_messages).
"""

VR = 1000  # visibility_rounds wide enough to see every round regardless of the current round id


def _user(i, name, leaning, page=0):
    return {
        "name": name, "email": f"{name}@example.org", "password": "pw", "leaning": leaning, "age": 30 + i,
        "user_type": "llm_agent", "oe": "high", "co": "medium", "ex": "low", "ag": "medium", "ne": "low",
        "language": "en", "education_level": "bachelor", "joined_on": 0, "round_actions": 3,
        "owner": "golden", "gender": "female", "nationality": "Italian", "toxicity": "none",
        "daily_activity_level": 1, "profession": "journalist", "is_page": page,
    }


STEPS = []


def S(name, path, json=None, kind="normal", method="POST", query=None):
    st = {"name": name, "path": path, "kind": kind, "method": method}
    if json is not None:
        st["json"] = json
    if query:
        st["query"] = query
    STEPS.append(st)


def post(name, uid, text, tid, kind="normal", **kw):
    body = {"user_id": uid, "tweet": text, "tid": tid, "topics": kw.get("topics", []),
            "hashtags": kw.get("hashtags", []), "emotions": kw.get("emotions", []),
            "mentions": kw.get("mentions", [])}
    S(name, "/post", body, kind)


def comment(name, uid, pid, text, tid, kind="normal", **kw):
    body = {"user_id": uid, "post_id": pid, "text": text, "tid": tid, "emotions": kw.get("emotions", []),
            "hashtags": kw.get("hashtags", []), "mentions": kw.get("mentions", [])}
    body.update(kw.get("extra", {}))
    S(name, "/comment", body, kind)


def news(name, uid, tweet, tid, link, title, rss="https://feeds.example.org/a.xml", leaning="right", kind="normal",
         **extra):
    body = {"user_id": uid, "tweet": tweet, "emotions": [], "hashtags": [], "mentions": [], "tid": tid,
            "title": title, "summary": "Summary of " + title, "link": link, "publisher": "Example Daily",
            "rss": rss, "leaning": leaning, "country": "IT", "language": "en", "category": "politics",
            "fetched_on": 5}
    body.update(extra)
    S(name, "/news", body, kind)


def read(name, mode, uid, limit=5, kind="normal", vr=VR, **extra):
    body = {"mode": mode, "uid": uid, "limit": limit, "visibility_rounds": vr}
    body.update(extra)
    S(name, "/read", body, kind)


# ---------------------------------------------------------------- setup (additive only)
S("setup current_time creates round", "/current_time", method="GET")
S("setup interests climate+elections", "/set_interests", ["climate", "elections"])
S("setup register news page right (id 8)", "/register", _user(8, "page_right", "right", 1))
S("setup register news page left (id 9)", "/register", _user(9, "page_left", "left", 1))
for uid, ints in [(2, [1]), (3, [1]), (4, [1, 2]), (5, [2]), (6, [1])]:
    S(f"setup user {uid} interests {ints}", "/set_user_interests", {"user_id": uid, "interests": ints, "round": 1})

# ---------------------------------------------------------------- /post (ids 8..13)
post("post normal: topics, hashtags, known mention", 5, "Transit funding should be ring-fenced #transit #city", 1,
     topics=[1], hashtags=["#transit", "#city"], mentions=["@u1"])                                   # 8
post("post normal: topic 2, emotion, hashtag", 6, "Turnout in local elections keeps falling", 2,
     topics=[2], hashtags=["#elections"], emotions=["joy"])                                          # 9
post("post normal: two topics, mention without @", 7, "Housing and climate are one debate", 3,
     topics=[1, 2], mentions=["u2"])                                                                 # 10
post("post normal: quotes and dashes stripped", 3, '"--A quoted claim--"', 3)                         # 11
post("post normal: unknown mention removed, hashtag reused", 2, "Hello @ghost world #climate", 3,
     hashtags=["#climate"], mentions=["@ghost"])                                                     # 12
post("post normal: thread root for deep thread", 2, "Should cities ban cars downtown?", 3, topics=[1])  # 13
# ---------------------------------------------------------------- /comment (ids 14..21): depth-5 thread on 13
comment("comment normal: depth1 on root 13", 3, 13, "Only with better transit first", 3)               # 14
comment("comment normal: depth2 (comment on a comment)", 4, 14, "Transit takes years to build", 3)      # 15
comment("comment normal: depth3", 5, 15, "Buses can be rolled out in months", 3)                       # 16
comment("comment normal: depth4", 6, 16, "Buses without lanes get stuck", 3)                           # 17
comment("comment normal: depth5", 7, 17, "Then paint the lanes first", 3)                              # 18
comment("comment normal: sibling branch with hashtag and mention", 2, 14, "Agreed with the transit point", 3,
        hashtags=["#debate"], mentions=["@u4"])                                                      # 19
comment("comment normal: on seed root 4", 5, 4, "Great news for families", 3)                          # 20
comment("comment normal: unknown mention stays when text has more words", 3, 2, "Nice one @nobody really", 3,
        mentions=["@nobody"])                                                                        # 21
# ---------------------------------------------------------------- comment edges
comment("comment edge: unknown post -> 400", 3, 9999, "Orphan comment", 3, kind="edge")
comment("comment edge: unknown user -> 400", 999, 1, "Ghost comment", 3, kind="edge")
comment("comment edge: scaffold text -> 422", 3, 1, "Memory context says hello", 3, kind="edge")
comment("comment edge: empty text -> 422", 3, 1, "   ", 3, kind="edge")
comment("comment edge: duplicate same parent/round/text is deduped", 3, 13, "Only with better transit first", 3,
        kind="edge")
comment("comment edge: client_action_id first", 4, 13, "Idempotency probe text", 3, kind="edge",
        extra={"client_action_id": "act-1"})                                                         # 26
comment("comment edge: client_action_id replay deduped", 4, 13, "Different text same token", 3, kind="edge",
        extra={"client_action_id": "act-1"})
S("comment edge: missing tid -> reference 500", "/comment", {"user_id": 3, "post_id": 1, "text": "hi"}, "edge")
S("comment edge: GET with body works", "/comment", {"user_id": 5, "post_id": 7, "text": "GET comment on comment",
  "tid": 3, "emotions": [], "hashtags": [], "mentions": []}, "edge", method="GET")                    # 27

# ---------------------------------------------------------------- post edges (create no rows except where noted)
S("post edge: scaffold tweet -> 422", "/post", {"user_id": 3, "tweet": "Write a new caption now", "tid": 3}, "edge")
S("post edge: empty tweet -> 422", "/post", {"user_id": 3, "tweet": "---", "tid": 3}, "edge")
S("post edge: unknown user -> reference 500", "/post", {"user_id": 999, "tweet": "ghost", "tid": 3}, "edge")
S("post edge: missing tid -> reference 500", "/post", {"user_id": 3, "tweet": "no tid"}, "edge")
S("post edge: null lists and short hashtag ignored", "/post", {"user_id": 4, "tweet": "Null lists ok", "tid": 3,
  "topics": None, "hashtags": ["#a", "##", "#ok1"], "emotions": None, "mentions": None}, "edge")     # 28
S("post edge: self mention removed from text", "/post", {"user_id": 4, "tweet": "Note to @u3 myself", "tid": 3,
  "mentions": ["@u3"]}, "edge")                                                                       # 29
S("post edge: 600 chars accepted (column 500, sanitizer cap 4000)", "/post",
  {"user_id": 4, "tweet": "x" * 600, "tid": 3}, "edge")                                               # 30

# ---------------------------------------------------------------- feed fodder (reactions / follows), no coverage claim
for uid, pid, t in [(3, 8, "like"), (4, 8, "like"), (6, 8, "like"), (2, 9, "dislike"), (5, 13, "like"),
                    (7, 13, "like"), (3, 13, "like"), (6, 12, "like"), (2, 10, "like"), (5, 14, "like")]:
    S(f"setup reaction {t} u{uid} on {pid}", "/reaction", {"user_id": uid, "post_id": pid, "type": t, "tid": 3})
for uid, tgt in [(5, 2), (5, 3), (6, 2), (3, 5)]:
    S(f"setup follow {uid}->{tgt}", "/follow", {"user_id": uid, "target": tgt, "action": "follow", "tid": 3})

# ---------------------------------------------------------------- /report
S("report normal: offensive on post 9", "/report", {"user_id": 3, "post_id": 9, "type": "offensive", "tid": 3})
S("report normal: type case/space normalised, on a comment", "/report",
  {"user_id": 4, "post_id": 17, "type": " Toxic ", "tid": 3})
S("report edge: invalid type", "/report", {"user_id": 3, "post_id": 9, "type": "spam", "tid": 3}, "edge")
S("report edge: unknown post -> 404", "/report", {"user_id": 3, "post_id": 9999, "type": "toxic", "tid": 3}, "edge")
S("report edge: unknown user -> 404", "/report", {"user_id": 999, "post_id": 9, "type": "toxic", "tid": 3}, "edge")
S("report edge: missing type -> reference 500", "/report", {"user_id": 3, "post_id": 9, "tid": 3}, "edge")

# ---------------------------------------------------------------- /read: 13 modes, normal
read("read default mode (random) articles single candidate", "default", 2, 5, articles=True)
read("read rchrono", "rchrono", 3, 6)
read("read rchrono_popularity", "rchrono_popularity", 3, 6)
read("read rchrono_followers ratio 0.5", "rchrono_followers", 3, 4, followers_ratio=0.5)
read("read rchrono_followers ratio 1 (followed only)", "rchrono_followers", 3, 4, followers_ratio=1)
read("read rchrono_followers_popularity ratio 0.5", "rchrono_followers_popularity", 3, 4, followers_ratio=0.5)
read("read top", "top", 3, 6)
read("read hot", "hot", 3, 6)
read("read most_commented", "most_commented", 3, 6)
read("read rchrono_comments ratio 0.5", "rchrono_comments", 3, 4, followers_ratio=0.5)
read("read common_interests ratio 0.5", "common_interests", 4, 6, followers_ratio=0.5)
read("read common_user_interests ratio 0.5", "common_user_interests", 3, 6, followers_ratio=0.5)
read("read similar_users_react", "similar_users_react", 3, 6)
read("read similar_users_posts", "similar_users_posts", 3, 6)
# hot tuning
read("read hot custom decay and longtail params", "hot", 5, 6, round_decay=3.5, hot_vote_thresh1=1,
     hot_vote_thresh2=2, hot_longtail_j1=0.5, hot_longtail_j2=2.0)
read("read hot invalid tuning falls back to defaults", "hot", 5, 6, kind="edge", round_decay=-1,
     hot_vote_thresh1=-4, hot_vote_thresh2="x", hot_longtail_j1=-1, hot_longtail_j2="y")
read("read hot without uid (viewer -1)", "hot", None, 6, kind="edge")
# edges: limit boundaries
read("read edge: limit 0 rchrono", "rchrono", 3, 0, kind="edge")
read("read edge: limit 0 default mode", "default", 3, 0, kind="edge")
read("read edge: limit 1 top", "top", 3, 1, kind="edge")
read("read edge: limit -1 rchrono (SQLite: unbounded)", "rchrono", 3, -1, kind="edge")
read("read edge: limit huge rchrono", "rchrono", 3, 10 ** 6, kind="edge")
read("read edge: limit huge hot (candidate cap 4000)", "hot", 3, 10 ** 6, kind="edge")
read("read edge: limit non-numeric falls back to 10", "rchrono", 3, "abc", kind="edge")
read("read edge: limit missing falls back to 10", "rchrono", 3, kind="edge", **{})
STEPS[-1]["json"].pop("limit")
read("read edge: limit 1 with ratio 0.5 (quota 0 + 1)", "rchrono_followers", 3, 1, kind="edge", followers_ratio=0.5)
read("read edge: ratio 0 (all from everybody)", "rchrono_followers", 3, 4, kind="edge", followers_ratio=0)
read("read edge: ratio above 1", "rchrono_followers", 3, 4, kind="edge", followers_ratio=1.5)
read("read edge: ratio negative", "rchrono_followers", 3, 4, kind="edge", followers_ratio=-0.5)
read("read edge: ratio non-numeric falls back to 1", "rchrono_followers", 3, 4, kind="edge", followers_ratio="x")
# edges: visibility
read("read edge: visibility 0 (only recent rounds)", "rchrono", 3, 10, kind="edge", vr=0)
read("read edge: visibility negative (nothing visible)", "rchrono", 3, 10, kind="edge", vr=-100)
read("read edge: visibility huge", "top", 3, 10, kind="edge", vr=10 ** 9)
# edges: user without followers / unknown / null
read("read edge: user without followers rchrono_followers", "rchrono_followers", 7, 4, kind="edge",
     followers_ratio=0.5)
read("read edge: user without followers rchrono_followers ratio 1", "rchrono_followers", 7, 4, kind="edge")
read("read edge: user without followers rchrono_comments", "rchrono_comments", 7, 4, kind="edge",
     followers_ratio=0.5)
read("read edge: user without interests common_interests", "common_interests", 7, 4, kind="edge",
     followers_ratio=0.5)
read("read edge: user without interests common_user_interests", "common_user_interests", 7, 4, kind="edge",
     followers_ratio=0.5)
read("read edge: unknown uid rchrono (nothing excluded)", "rchrono", 9999, 3, kind="edge")
read("read edge: unknown uid top", "top", 9999, 3, kind="edge")
read("read edge: uid null rchrono", "rchrono", None, 3, kind="edge")
read("read edge: uid non-numeric treated as null", "rchrono", "abc", 3, kind="edge")
read("read edge: unknown uid similar_users_react -> reference 500", "similar_users_react", 9999, 3, kind="edge")
read("read edge: unknown uid similar_users_posts -> reference 500", "similar_users_posts", 9999, 3, kind="edge")
read("read edge: unknown uid with articles -> no pages", "rchrono", 9999, 3, kind="edge", articles=True)
read("read edge: user with no same-leaning page (articles)", "rchrono", 3, 3, kind="edge", articles=True)
read("read edge: unknown mode with articles falls to random branch (1 candidate)", "no_such_mode", 2, 5,
     kind="edge", articles=True)
read("read edge: unknown mode limit 0", "no_such_mode", 2, 0, kind="edge")
read("read edge: mode empty string limit 0", "", 2, 0, kind="edge")
read("read edge: mode case sensitive (RCHRONO is unknown) limit 0", "RCHRONO", 2, 0, kind="edge")
S("read edge: missing mode -> reference 500", "/read", {"uid": 3, "limit": 3, "visibility_rounds": VR}, "edge")
S("read edge: missing visibility_rounds -> reference 500", "/read", {"mode": "rchrono", "uid": 3}, "edge")
S("read edge: visibility_rounds non-numeric -> reference 500", "/read",
  {"mode": "rchrono", "uid": 3, "visibility_rounds": "many"}, "edge")
S("read edge: body not json -> reference 500", "/read", None, "edge")

# ---------------------------------------------------------------- /search (single-match cases only)
S("search normal: uid 1 climate tag -> single match", "/search", {"uid": 1, "visibility_rounds": VR})
S("search edge: user with posts but no hashtags", "/search", {"uid": 7, "visibility_rounds": VR}, "edge")
S("search edge: unknown user", "/search", {"uid": 9999, "visibility_rounds": VR}, "edge")
S("search edge: visibility negative", "/search", {"uid": 1, "visibility_rounds": -100}, "edge")
S("search edge: visibility 0 (window only newest round)", "/search", {"uid": 1, "visibility_rounds": 0}, "edge")
S("search edge: uid as numeric string", "/search", {"uid": "1", "visibility_rounds": VR}, "edge")
S("search edge: missing uid -> reference 500", "/search", {"visibility_rounds": VR}, "edge")
S("search edge: non-numeric uid -> reference 500", "/search", {"uid": "x", "visibility_rounds": VR}, "edge")

# ---------------------------------------------------------------- /read_mentions (one unanswered mention per user)
S("read_mentions normal: u1 (id 2) mention from post 8", "/read_mentions", {"uid": 2, "visibility_rounds": VR})
S("read_mentions edge: same user again, already answered -> 404", "/read_mentions",
  {"uid": 2, "visibility_rounds": VR}, "edge")
S("read_mentions normal: id 3 mention from post 10", "/read_mentions", {"uid": 3, "visibility_rounds": VR})
S("read_mentions normal: id 5 mention on comment 19", "/read_mentions", {"uid": 5, "visibility_rounds": VR})
S("read_mentions edge: user never mentioned (unknown mention was dropped)", "/read_mentions",
  {"uid": 4, "visibility_rounds": VR}, "edge")
S("read_mentions edge: unknown user", "/read_mentions", {"uid": 9999, "visibility_rounds": VR}, "edge")
S("read_mentions edge: negative visibility", "/read_mentions", {"uid": 7, "visibility_rounds": -50}, "edge")
S("read_mentions edge: missing uid -> reference 500", "/read_mentions", {"visibility_rounds": VR}, "edge")

# ---------------------------------------------------------------- thread routes
S("post_thread normal: from root 13", "/post_thread", {"post_id": 13})
S("post_thread normal: from deep comment 18 (same thread)", "/post_thread", {"post_id": 18}, "edge")
S("post_thread normal: seed thread via GET with body", "/post_thread", {"post_id": 1}, method="GET")
S("post_thread edge: unknown post -> status 404 in body", "/post_thread", {"post_id": 9999}, "edge")
S("post_thread edge: invalid id -> status 400 in body", "/post_thread", {"post_id": "abc"}, "edge")
S("post_thread edge: missing post_id", "/post_thread", {}, "edge")
S("post_thread edge: empty body", "/post_thread", None, "edge")
S("post_thread edge: post with no comments", "/post_thread", {"post_id": 11}, "edge")
S("get_thread_tree normal: depth-5 thread from root", "/get_thread_tree", {"post_id": 13})
S("get_thread_tree normal: from deep comment resolves root", "/get_thread_tree", {"post_id": 18, "limit": 3})
S("get_thread_tree normal: seed thread GET", "/get_thread_tree", {"post_id": 1}, method="GET")
S("get_thread_tree edge: limit 0 -> 200", "/get_thread_tree", {"post_id": 13, "limit": 0}, "edge")
S("get_thread_tree edge: limit negative -> 200", "/get_thread_tree", {"post_id": 13, "limit": -5}, "edge")
S("get_thread_tree edge: limit huge clamped", "/get_thread_tree", {"post_id": 13, "limit": 10 ** 9}, "edge")
S("get_thread_tree edge: limit non-numeric", "/get_thread_tree", {"post_id": 13, "limit": "x"}, "edge")
S("get_thread_tree edge: limit 1", "/get_thread_tree", {"post_id": 13, "limit": 1}, "edge")
S("get_thread_tree edge: unknown post 404", "/get_thread_tree", {"post_id": 9999}, "edge")
S("get_thread_tree edge: invalid id 400", "/get_thread_tree", {"post_id": None}, "edge")
S("get_thread_tree edge: post_id numeric string", "/get_thread_tree", {"post_id": "13", "limit": 2}, "edge")
S("get_thread_tree edge: empty body", "/get_thread_tree", None, "edge")
S("get_thread_root normal: comment resolves to root", "/get_thread_root", {"post_id": 18}, method="GET")
S("get_thread_root normal: root resolves to itself", "/get_thread_root", {"post_id": 13}, method="GET")
S("get_thread_root edge: unknown post", "/get_thread_root", {"post_id": 9999}, "edge", method="GET")
S("get_thread_root edge: missing post_id -> reference 500", "/get_thread_root", {}, "edge", method="GET")
S("get_thread_root edge: POST not allowed (405)", "/get_thread_root", {"post_id": 13}, "edge")
S("get_post normal: root", "/get_post", {"post_id": 13})
S("get_post normal: comment via GET", "/get_post", {"post_id": 18}, method="GET")
S("get_post normal: tweet with stripped quotes", "/get_post", {"post_id": 11})
S("get_post edge: unknown post -> reference 500", "/get_post", {"post_id": 9999}, "edge")
S("get_post edge: missing post_id -> reference 500", "/get_post", {}, "edge")

# ---------------------------------------------------------------- topics / sentiment / system messages
S("get_topics normal: GET", "/get_topics", method="GET")
S("get_topics edge: POST with ignored body", "/get_topics", {"junk": 1}, "edge")
S("get_post_topics normal: root with direct topic", "/get_post_topics", {"post_id": 8}, method="GET")
S("get_post_topics normal: comment inherits via root", "/get_post_topics", {"post_id": 18}, method="GET")
S("get_post_topics edge: post without topics", "/get_post_topics", {"post_id": 11}, "edge", method="GET")
S("get_post_topics edge: unknown post", "/get_post_topics", {"post_id": 9999}, "edge", method="GET")
S("get_post_topics edge: POST not allowed (405)", "/get_post_topics", {"post_id": 8}, "edge")
S("get_post_topics edge: missing post_id -> reference 500", "/get_post_topics", {}, "edge", method="GET")
S("get_post_topics_name normal: two topics", "/get_post_topics_name", {"post_id": 10})
S("get_post_topics_name normal: comment via GET", "/get_post_topics_name", {"post_id": 16}, method="GET")
S("get_post_topics_name edge: unknown post", "/get_post_topics_name", {"post_id": 9999}, "edge")
S("get_post_topics_name edge: missing post_id -> reference 500", "/get_post_topics_name", {}, "edge")
S("get_sentiment normal: topics known (annotation disabled -> empty)", "/get_sentiment",
  {"user_id": 3, "interests": ["climate", "elections"]})
S("get_sentiment edge: unknown interest", "/get_sentiment", {"user_id": 3, "interests": ["nope"]}, "edge")
S("get_sentiment edge: empty interests", "/get_sentiment", {"user_id": 3, "interests": []}, "edge")
S("get_sentiment edge: unknown user", "/get_sentiment", {"user_id": 9999, "interests": ["climate"]}, "edge",
  method="GET")
S("get_sentiment edge: missing interests -> reference 500", "/get_sentiment", {"user_id": 3}, "edge")
S("get_active_system_messages normal: no messages", "/get_active_system_messages", {"user_id": 3, "tid": 1})
S("get_active_system_messages normal: tid omitted uses current round", "/get_active_system_messages",
  {"user_id": 3})
S("get_active_system_messages edge: null user", "/get_active_system_messages", {"user_id": None}, "edge")
S("get_active_system_messages edge: unknown user", "/get_active_system_messages", {"user_id": 9999, "tid": 0},
  "edge")
S("get_active_system_messages edge: tid non-numeric", "/get_active_system_messages",
  {"user_id": 3, "tid": "x"}, "edge")
S("get_active_system_messages edge: GET not allowed (405)", "/get_active_system_messages", {"user_id": 3}, "edge",
  method="GET")
S("get_active_system_messages edge: empty body -> reference 500", "/get_active_system_messages", None, "edge")

# ---------------------------------------------------------------- news (LAST creations: the reference answers 500 here,
# see exclusions: websites.fetch_images_from_url is missing from the clean schema; if it is ever fixed these
# steps create posts 27.. and the article reads below start returning ids, without shifting any id above)
news("news normal: page right article+post", 8, "Breaking: council approves budget", 2,
     "https://example.org/budget", "Council approves budget")                                        # 22
news("news normal: page left first article, topic", 9, "Reform bill splits parliament", 2,
     "https://example.org/reform", "Reform bill splits parliament", rss="https://feeds.example.org/b.xml",
     leaning="left", topics=["climate"], image_url="https://img.example.org/reform.png")             # 23
news("news normal: page left second article, new topic", 9, "Energy prices fall again", 3,
     "https://example.org/energy", "Energy prices fall", rss="https://feeds.example.org/b.xml", leaning="left",
     topics=["energy"], hashtags=["#energy"], mentions=["@u3"])                                       # 24
news("news normal: empty tweet only saves article", 8, "", 3, "https://example.org/saved", "Saved article only")
news("news normal: same link again reuses article, new post", 4, "Second take on the budget", 3,
     "https://example.org/budget", "Council approves budget")                                        # 25
news("news normal: share link duplicate suppressed", 4, "Second take on the budget", 3,
     "https://example.org/budget", "Council approves budget", is_share_link=True)
news("news edge: prompt scaffold text rejected (422)", 4, "I am the handler of memory context", 3,
     "https://example.org/x", "Scaffold", kind="edge")
news("news edge: unknown user -> reference 500", 99, "text", 3, "https://example.org/y", "Ghost user", kind="edge")
S("news edge: missing keys -> reference 500", "/news", {"user_id": 4, "tweet": "x"}, "edge")
S("news edge: invalid json -> reference 500", "/news", None, "edge")


# articles variants (news pages of the user's leaning)
read("read rchrono articles (left pages)", "rchrono", 4, 5, articles=True)
read("read rchrono_popularity articles", "rchrono_popularity", 4, 5, articles=True)
read("read top articles legacy key 'article'", "top", 4, 5, article=True)
read("read rchrono_followers articles", "rchrono_followers", 4, 5, articles=True, followers_ratio=0.5)
read("read common_interests articles", "common_interests", 4, 5, articles=True, followers_ratio=0.5)
read("read similar_users_posts articles", "similar_users_posts", 4, 5, articles=True)

# ---------------------------------------------------------------- news lookups
S("get_article_by_title normal: existing title (reference bug?)", "/get_article_by_title",
  {"title": "Council approves budget"})
S("get_article_by_title edge: unknown title -> 404 body", "/get_article_by_title", {"title": "No such"}, "edge",
  method="GET")
S("get_article_by_title edge: missing title -> reference 500", "/get_article_by_title", {}, "edge")
S("get_article normal: news post 27 (needs working /news, see exclusions)", "/get_article", {"post_id": 27})
S("get_article normal: news post 28 via GET (needs working /news)", "/get_article", {"post_id": 28}, method="GET")
S("get_article edge: comment without article -> 404 body", "/get_article", {"post_id": 22}, "edge")
S("get_article edge: post without article -> 404 body", "/get_article", {"post_id": 1}, "edge")
S("get_article edge: unknown post -> reference 500", "/get_article", {"post_id": 9999}, "edge")
S("get_article edge: missing post_id -> reference 500", "/get_article", {}, "edge")
S("share edge: disabled by config -> 403", "/share", {"user_id": 3, "post_id": 8, "text": "sharing", "emotions": [],
  "hashtags": [], "mentions": [], "tid": 3}, "edge")
S("share edge: GET also 403", "/share", {"user_id": 3, "post_id": 22}, "edge", method="GET")

# ---------------------------------------------------------------- last: creation that may delete its own row
comment("comment edge: one-word comment with unknown mention is deleted again", 3, 2, "@nobody", 3, kind="edge",
        mentions=["@nobody"])
S("read edge: after the deleted comment, rchrono unaffected", "/read",
  {"mode": "rchrono", "uid": 3, "limit": 3, "visibility_rounds": VR}, "edge")
