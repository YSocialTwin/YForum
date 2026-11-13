"""Group C (misc): /memory/*, /log/agent_decision, follow routes, /reaction, /cast_preference,
stress/reward, image routes.  Federation routes are excluded (tests/parity/golden-exclusions-C.md).

Relies only on the seed (users 1..6, posts 1..4, comments 5..7, follows 1->2, 3->1, 4->1, reactions).
Only ADDS state.  Own actors: users 1..6.  Own follows are created here (see FOLLOWS below).

Two determinism measures (documented in tests/parity/golden-exclusions-C.md):

* The reference starts a background thread that flips MemoryItem.embedding_status pending -> failed
  when no embedding backend is configured.  That is a race against the recorder, so it is frozen by
  marking the indexer as already started.  Every event item therefore stays "pending", which is also
  what the HTTP responses report.
* /image_post answers with new ids, and the runner cannot chain responses.  A step may therefore carry a
  ``late`` callable that is resolved just before the step is sent (STEPS is a list subclass whose
  iterator resolves it, so len()/indexing/static inspection still work).  The resolved body is what is
  recorded in requests.json, so replays only see literal ids.
"""
try:  # freeze the async embedding indexer (see module docstring)
    import y_server.routes.content_management as _cm

    _cm._MEMORY_INDEXER_STARTED = True
except Exception:  # pragma: no cover - the group is also importable without the reference
    pass

RUN = "golden-run-a"
RUN2 = "golden-run-b"
SCRATCH = "golden-scratch"


def _db_scalar(sql, **params):
    from sqlalchemy import text
    from y_server import app, db

    with app.app_context():
        return db.session.execute(text(sql), params).scalar()


def _image_post_id(url):
    return _db_scalar(
        "SELECT p.id FROM post p JOIN image_posts i ON p.image_post_id = i.id WHERE i.url = :u ORDER BY p.id LIMIT 1",
        u=url,
    )


class _Steps(list):
    """List of step dicts; a dict with a ``late`` callable gets it merged in when iterated."""

    def __iter__(self):
        for st in list.__iter__(self):
            if "late" in st:
                resolved = {k: v for k, v in st.items() if k != "late"}
                resolved.update(st["late"]())
                st = resolved
            yield st


def S(name, path, json=None, kind="normal", method="POST", query=None, **extra):
    st = {"name": name, "path": path, "method": method, "kind": kind}
    if json is not None:
        st["json"] = json
    if query is not None:
        st["query"] = query
    st.update(extra)
    return st


steps = []
add = steps.append

# --------------------------------------------------------------------------------------------------
# /log/agent_decision  (writes to the server log only; always 200)
# --------------------------------------------------------------------------------------------------
add(S("log decision normal", "/log/agent_decision",
      {"tid": 3, "sim_day": 0, "sim_hour": 3, "user_id": 1, "decision": "reply", "target_post": 1, "reason": "agrees"}))
add(S("log decision reserved keys stripped", "/log/agent_decision",
      {"path": "/x", "duration": 9, "day": 1, "hour": 2, "time": "now", "tid": 4, "decision": "vote"}, "edge"))
add(S("log decision non-dict body", "/log/agent_decision", ["a", "list"], "edge"))
add(S("log decision no body", "/log/agent_decision", None, "edge"))
add(S("log decision reserved LogRecord key", "/log/agent_decision", {"message": "clash", "name": "clash"}, "edge"))

# --------------------------------------------------------------------------------------------------
# /memory/*  (embedding backend absent: lexical fallback, items stay "pending")
# --------------------------------------------------------------------------------------------------
# reset: build a scratch run, wipe it, prove it is empty, other runs untouched
add(S("memory event scratch", "/memory/event",
      {"run_id": SCRATCH, "round_id": 0, "actor_user_id": 6, "event_type": "post", "event_text": "scratch note to be wiped"}))
add(S("memory social scratch", "/memory/social/upsert",
      {"run_id": SCRATCH, "agent_user_id": 6, "other_user_id": 5, "affinity": 0.5}))
add(S("memory community scratch", "/memory/community/update", {"run_id": SCRATCH, "round_id": 0, "digest_text": "scratch digest"}))
add(S("memory reset normal", "/memory/reset", {"run_id": SCRATCH}))
add(S("memory events_recent after reset is empty", "/memory/events_recent", {"run_id": SCRATCH}))
add(S("memory community get after reset 404", "/memory/community/get", {"run_id": SCRATCH}, "edge"))
add(S("memory reset unknown run is ok", "/memory/reset", {"run_id": "never-used"}, "edge"))
add(S("memory reset missing run_id", "/memory/reset", {}, "edge"))
add(S("memory reset blank run_id", "/memory/reset", {"run_id": "   "}, "edge"))
add(S("memory reset no body", "/memory/reset", None, "edge"))

# community/get on a run without digest -> 404 (edge), then update, then get
add(S("memory community get before update 404", "/memory/community/get", {"run_id": RUN}, "edge"))
add(S("memory community get missing run_id", "/memory/community/get", {}, "edge"))
add(S("memory community update create", "/memory/community/update",
      {"run_id": RUN, "round_id": 1, "digest_text": "Community talks about climate and local elections",
       "top_topics": ["climate", "elections"], "norms": {"tone": "civil"}, "memes": "park opening",
       "polarizing_issues": ["climate"]}))
add(S("memory community get after update", "/memory/community/get", {"run_id": RUN}))
add(S("memory community update partial and round none", "/memory/community/update",
      {"run_id": RUN, "round_id": "not-an-int", "digest_text": "Updated digest"}, "edge"))
add(S("memory community update scaffold clears field", "/memory/community/update",
      {"run_id": RUN, "round_id": 2, "norms": "memory context: should be dropped", "memes": "   "}, "edge"))
add(S("memory community update missing run_id", "/memory/community/update", {"digest_text": "x"}, "edge"))
add(S("memory community update restore polarizing", "/memory/community/update",
      {"run_id": RUN, "round_id": 2, "digest_text": "Digest r2", "top_topics": ["climate", "elections"],
       "polarizing_issues": ["climate"], "norms": ["civil"], "memes": ["park"]}))
add(S("memory community get after restore", "/memory/community/get", {"run_id": RUN}))

# events (items 1.. are created in this order: event + paired memory item)
add(S("memory event post explicit text", "/memory/event",
      {"run_id": RUN, "round_id": 1, "actor_user_id": 1, "event_type": "post", "thread_root_id": 1, "target_post_id": 1,
       "actor_post_id": 1, "event_text": "u1 posted about climate targets", "importance": 0.4,
       "topics": ["climate"], "salient_claim": "Bold targets needed", "relation_label": "Neutral", "tone_label": "Hopeful"}))
add(S("memory event comment generated text", "/memory/event",
      {"run_id": RUN, "round_id": 1, "actor_user_id": 2, "event_type": "comment", "target_user_id": 1, "thread_root_id": 1,
       "target_post_id": 1, "actor_post_id": 5, "relation_label": "disagree", "tone_label": "snarky",
       "topics": ["climate", "costs"], "salient_claim": "Costs must be shared"}))
add(S("memory event upvote topics string", "/memory/event",
      {"run_id": RUN, "round_id": 2, "actor_user_id": 3, "event_type": "UPVOTE", "target_user_id": 1, "thread_root_id": 1,
       "target_post_id": 1, "topics": "climate"}))
add(S("memory event downvote json topics string", "/memory/event",
      {"run_id": RUN, "round_id": 2, "actor_user_id": 1, "event_type": "downvote", "target_user_id": 3, "thread_root_id": 3,
       "target_post_id": 3, "topics": "[\"elections\", \"local\"]", "weight": "2.5"}))
add(S("memory event polarizing topic importance bump", "/memory/event",
      {"run_id": RUN, "round_id": 2, "actor_user_id": 2, "event_type": "comment", "target_user_id": 3,
       "relation_label": "helpful", "topics": ["climate"], "salient_claim": "Enforcement matters"}))
add(S("memory event minimal", "/memory/event", {"run_id": RUN, "round_id": 3, "actor_user_id": 4, "event_type": "post"}))
add(S("memory event bad window and weight and importance", "/memory/event",
      {"run_id": RUN, "round_id": 3, "actor_user_id": 5, "event_type": "post", "cold_start_window": "abc",
       "weight": "heavy", "importance": 7, "event_text": "importance clamps to 1"}, "edge"))
# cold-start decay for actor 6: window 2, four events
for n in range(1, 5):
    add(S(f"memory event cold-start window 2 #{n}", "/memory/event",
          {"run_id": RUN, "round_id": 3 + n, "actor_user_id": 6, "event_type": "comment", "target_user_id": 1,
           "thread_root_id": 1, "cold_start_window": 2, "importance": 0.9, "event_text": f"u6 comment number {n} on climate"},
          "edge" if n > 2 else "normal"))
add(S("memory event window clamped low", "/memory/event",
      {"run_id": RUN2, "round_id": 1, "actor_user_id": 1, "event_type": "post", "cold_start_window": -5,
       "event_text": "window below 1 is clamped"}, "edge"))
add(S("memory event window clamped high", "/memory/event",
      {"run_id": RUN2, "round_id": 1, "actor_user_id": 2, "event_type": "post", "cold_start_window": 99999,
       "event_text": "window above 1000 is clamped"}, "edge"))
add(S("memory event missing run_id", "/memory/event", {"round_id": 1, "actor_user_id": 1, "event_type": "post"}, "edge"))
add(S("memory event missing actor", "/memory/event", {"run_id": RUN, "round_id": 1, "event_type": "post"}, "edge"))
add(S("memory event non-int round", "/memory/event", {"run_id": RUN, "round_id": "x", "actor_user_id": 1, "event_type": "post"}, "edge"))
add(S("memory event invalid type", "/memory/event", {"run_id": RUN, "round_id": 1, "actor_user_id": 1, "event_type": "share"}, "edge"))
add(S("memory event emotion payload text falls back", "/memory/event",
      {"run_id": RUN, "round_id": 8, "actor_user_id": 4, "event_type": "post", "event_text": "joy anger"}, "edge"))
add(S("memory event scaffold text falls back", "/memory/event",
      {"run_id": RUN, "round_id": 8, "actor_user_id": 4, "event_type": "comment", "event_text": "memory context block",
       "topics": "memory tier a dump", "salient_claim": "I am the handler"}, "edge"))

# social upsert
add(S("memory social upsert create", "/memory/social/upsert",
      {"run_id": RUN, "agent_user_id": 2, "other_user_id": 1, "affinity": 0.2, "conflict": 0.6, "humor": 0.1, "trust": 0.3,
       "last_relation_label": "Disagree", "last_round_id": 1, "last_thread_root_id": 1, "last_updated_round": 1,
       "event_count": 2, "summary_text": "u2 disagrees with u1 on costs", "evidence_tail": [{"salient_claim": "Costs"}]}))
add(S("memory social upsert update", "/memory/social/upsert",
      {"run_id": RUN, "agent_user_id": 2, "other_user_id": 1, "affinity": 0.25, "event_count": 3, "evidence_tail": "string tail"}))
add(S("memory social upsert bad values ignored", "/memory/social/upsert",
      {"run_id": RUN, "agent_user_id": 2, "other_user_id": 3, "affinity": "high", "trust": None, "event_count": "many",
       "last_relation_label": 5, "summary_text": None, "evidence_tail": None}, "edge"))
add(S("memory social upsert scaffold", "/memory/social/upsert",
      {"run_id": RUN, "agent_user_id": 3, "other_user_id": 1, "summary_text": "memory pack leak", "evidence_tail": ["facts pack"],
       "last_relation_label": "a-very-long-relation-label-exceeding-sixteen"}, "edge"))
add(S("memory social upsert missing other", "/memory/social/upsert", {"run_id": RUN, "agent_user_id": 2}, "edge"))
add(S("memory social upsert missing run_id", "/memory/social/upsert", {"agent_user_id": 2, "other_user_id": 1}, "edge"))

# thread upsert
add(S("memory thread upsert create", "/memory/thread/upsert",
      {"run_id": RUN, "agent_user_id": 2, "thread_root_id": 1, "gist_text": "Debate on climate targets and cost sharing",
       "my_role": "Commenter", "participants_top": [1, 2, 3], "entry_points": {"post": 1}, "last_seen_round_id": 2}))
add(S("memory thread upsert update", "/memory/thread/upsert",
      {"run_id": RUN, "agent_user_id": 2, "thread_root_id": 1, "gist_text": "Updated gist", "participants_top": "u1,u2",
       "entry_points": None, "last_seen_round_id": 3}))
add(S("memory thread upsert bad round and scaffold", "/memory/thread/upsert",
      {"run_id": RUN, "agent_user_id": 3, "thread_root_id": 3, "gist_text": "memory search brief", "my_role": 3,
       "participants_top": ["memory context"], "last_seen_round_id": "x"}, "edge"))
add(S("memory thread upsert missing thread", "/memory/thread/upsert", {"run_id": RUN, "agent_user_id": 2}, "edge"))
add(S("memory thread upsert missing run_id", "/memory/thread/upsert", {"agent_user_id": 2, "thread_root_id": 1}, "edge"))

# item upsert (ids of memory items: events above created 1..N)
add(S("memory item upsert reflection new", "/memory/item/upsert",
      {"run_id": RUN, "agent_user_id": 1, "item_type": "reflection", "text": "I tend to push climate arguments hard",
       "round_id": 4, "thread_root_id": 1, "other_user_id": 2, "importance": 0.8, "topic_tags": ["climate"],
       "metadata": {"supporting_event_ids": [1, 2]}}))
add(S("memory item upsert summary default importance", "/memory/item/upsert",
      {"run_id": RUN, "agent_user_id": 1, "item_type": "Summary", "text": "Summary of climate thread", "round_id": 5,
       "topic_tags": "elections", "metadata": "plain metadata"}))
add(S("memory item upsert with embedding ready", "/memory/item/upsert",
      {"run_id": RUN, "agent_user_id": 1, "item_type": "event", "text": "Embedded memory item about parks", "round_id": 5,
       "embedding": [0.1, 0.2, 0.3], "embedding_model": "test-model", "access_count": 2, "last_accessed_round": 6,
       "recency_anchor_round": 4}))
add(S("memory item upsert update by id", "/memory/item/upsert",
      {"run_id": RUN, "agent_user_id": 1, "id": 1, "item_type": "summary", "text": "Rewritten first item", "round_id": 6,
       "importance": 0.55, "source_event_id": 1}))
add(S("memory item upsert id of other agent creates new", "/memory/item/upsert",
      {"run_id": RUN, "agent_user_id": 3, "id": 1, "item_type": "reflection", "text": "u3 cannot overwrite u1 item",
       "round_id": 6}, "edge"))
add(S("memory item upsert force_sync without backend", "/memory/item/upsert",
      {"run_id": RUN, "agent_user_id": 2, "item_type": "event", "text": "Force sync falls back to pending", "round_id": 6,
       "force_sync_embedding": True, "importance": "bad"}, "edge"))
add(S("memory item upsert bad embedding", "/memory/item/upsert",
      {"run_id": RUN, "agent_user_id": 2, "item_type": "event", "text": "Embedding with junk", "round_id": 6,
       "embedding": ["x", "y"]}, "edge"))
add(S("memory item upsert invalid type", "/memory/item/upsert",
      {"run_id": RUN, "agent_user_id": 1, "item_type": "dream", "text": "nope"}, "edge"))
add(S("memory item upsert empty text", "/memory/item/upsert",
      {"run_id": RUN, "agent_user_id": 1, "item_type": "event", "text": "   "}, "edge"))
add(S("memory item upsert scaffold text", "/memory/item/upsert",
      {"run_id": RUN, "agent_user_id": 1, "item_type": "event", "text": "memory tier a: dump"}, "edge"))
add(S("memory item upsert missing agent", "/memory/item/upsert", {"run_id": RUN, "item_type": "event", "text": "x"}, "edge"))
add(S("memory item upsert missing run_id", "/memory/item/upsert", {"agent_user_id": 1, "item_type": "event", "text": "x"}, "edge"))

# search (lexical fallback because no embedding backend)
add(S("memory search lexical", "/memory/search",
      {"run_id": RUN, "agent_user_id": 1, "query_text": "climate targets", "k": 5, "round_id": 6}))
add(S("memory search by other user and thread with window", "/memory/search",
      {"run_id": RUN, "agent_user_id": 2, "query_text": "costs shared", "other_user_id": 1, "thread_root_id": 1,
       "time_window_rounds": 10, "types": "event", "include_evidence_tail": True, "max_chars": 500}))
add(S("memory search topic tags and types list", "/memory/search",
      {"run_id": RUN, "agent_user_id": 1, "query_text": "climate", "types": ["reflection", "summary", "bogus"],
       "topic_tags": ["Climate"], "recency_half_life_rounds": 10}))
add(S("memory search topic tags string json", "/memory/search",
      {"run_id": RUN, "agent_user_id": 1, "query_text": "elections", "topic_tags": "[\"elections\"]", "k": 1}))
add(S("memory search alias query dnd", "/memory/search", {"run_id": RUN, "agent_user_id": 4, "query_text": "DnD night"}, "edge"))
add(S("memory search no candidates", "/memory/search", {"run_id": RUN, "agent_user_id": 5, "query_text": "anything", "other_user_id": 99}, "edge"))
add(S("memory search unknown run", "/memory/search", {"run_id": "no-such-run", "agent_user_id": 1, "query_text": "anything"}, "edge"))
add(S("memory search k and max_chars clamped", "/memory/search",
      {"run_id": RUN, "agent_user_id": 6, "query_text": "comment climate", "k": 9999, "max_chars": 99999,
       "types": [], "recency_half_life_rounds": -3, "time_window_rounds": 0}, "edge"))
add(S("memory search k negative max_chars negative", "/memory/search",
      {"run_id": RUN, "agent_user_id": 6, "query_text": "comment", "k": -1, "max_chars": -1}, "edge"))
add(S("memory search missing query_text", "/memory/search", {"run_id": RUN, "agent_user_id": 1}, "edge"))
add(S("memory search blank query_text", "/memory/search", {"run_id": RUN, "agent_user_id": 1, "query_text": "  "}, "edge"))
add(S("memory search missing agent", "/memory/search", {"run_id": RUN, "query_text": "x"}, "edge"))
add(S("memory search missing run_id", "/memory/search", {"agent_user_id": 1, "query_text": "x"}, "edge"))

# get_context
# NOTE reference bug: with other_user_id the route calls `.all()` on a Select -> AttributeError -> HTTP 500.
# Only the agent-only form works; the 500 cases are recorded as characterisation ("BUG" in the name).
add(S("memory get_context thread card and digest", "/memory/get_context",
      {"run_id": RUN, "agent_user_id": 2, "thread_root_id": 1}))
add(S("memory get_context digest only", "/memory/get_context", {"run_id": RUN, "agent_user_id": 4}))
add(S("memory get_context unknown thread and run without digest", "/memory/get_context",
      {"run_id": "no-such-run", "agent_user_id": 1, "thread_root_id": 999}, "edge"))
add(S("memory get_context BUG other_user_id gives 500", "/memory/get_context",
      {"run_id": RUN, "agent_user_id": 2, "other_user_id": 1, "thread_root_id": 1, "pair_limit": 5}, "edge"))
add(S("memory get_context BUG pair_limit clamped 500", "/memory/get_context",
      {"run_id": RUN, "agent_user_id": 6, "other_user_id": 1, "pair_limit": 500}, "edge"))
add(S("memory get_context BUG unknown run with other 500", "/memory/get_context",
      {"run_id": "no-such-run", "agent_user_id": 1, "other_user_id": 2}, "edge"))
add(S("memory get_context missing agent", "/memory/get_context", {"run_id": RUN}, "edge"))
add(S("memory get_context missing run_id", "/memory/get_context", {"agent_user_id": 1}, "edge"))

# events_recent
add(S("memory events_recent default", "/memory/events_recent", {"run_id": RUN}))
add(S("memory events_recent limited", "/memory/events_recent", {"run_id": RUN, "limit": 3}))
add(S("memory events_recent limit zero defaults", "/memory/events_recent", {"run_id": RUN, "limit": 0}, "edge"))
add(S("memory events_recent limit invalid", "/memory/events_recent", {"run_id": RUN, "limit": "x"}, "edge"))
add(S("memory events_recent limit clamped", "/memory/events_recent", {"run_id": RUN2, "limit": 100000}, "edge"))
add(S("memory events_recent unknown run", "/memory/events_recent", {"run_id": "no-such-run"}, "edge"))
add(S("memory events_recent missing run_id", "/memory/events_recent", {}, "edge"))

# --------------------------------------------------------------------------------------------------
# Follow family.  NOTE the reference stores "A follows B" as Follow(user_id=A, follower_id=B).
# Suggestions for users 5/6 are asked first on the empty neighbourhood, again after the follows exist.
# --------------------------------------------------------------------------------------------------
FS = "/follow_suggestions"


def sug(mode, uid, n=5, lb=1, **kw):
    body = {"user_id": uid, "n_neighbors": n, "leaning_biased": lb}
    if mode is not None:
        body["mode"] = mode
    return body


add(S("suggest common_neighbors no follows", FS, sug("common_neighbors", 5)))
add(S("suggest jaccard no follows", FS, sug("jaccard", 5)))
add(S("suggest adamic_adar no follows", FS, sug("adamic_adar", 5)))
add(S("suggest random n=0 empty", FS, sug("random", 5, 0)))
add(S("suggest unknown mode no result", FS, sug("nonsense", 5), "edge"))
add(S("suggest random all users (n large, no bias)", FS, sug(None, 5, 1000, 1)))
add(S("suggest explicit random mode", FS, sug("random", 5, 1000, 1)))
add(S("suggest missing user_id", FS, {"n_neighbors": 3, "leaning_biased": 1}, "edge"))
add(S("suggest non-int n_neighbors", FS, {"user_id": 5, "n_neighbors": "many", "leaning_biased": 1}, "edge"))
add(S("suggest unknown user", FS, sug("jaccard", 999), "edge"))

add(S("follow 5->1", "/follow", {"user_id": 5, "target": 1, "action": "follow", "tid": 3}))
add(S("follow 5->2", "/follow", {"user_id": 5, "target": 2, "action": "follow", "tid": 3}))
add(S("follow 6->1", "/follow", {"user_id": 6, "target": 1, "action": "follow", "tid": 3}))
add(S("follow 6->3", "/follow", {"user_id": 6, "target": 3, "action": "follow", "tid": 4}))
add(S("follow 2->3", "/follow", {"user_id": 2, "target": 3, "action": "follow", "tid": 4}))
add(S("follow 3->4", "/follow", {"user_id": 3, "target": 4, "action": "follow", "tid": 4}))
add(S("follow 2->4", "/follow", {"user_id": 2, "target": 4, "action": "follow", "tid": 5}))
add(S("follow self ignored", "/follow", {"user_id": 5, "target": 5, "action": "follow", "tid": 5}, "edge"))
add(S("follow duplicate ignored", "/follow", {"user_id": 5, "target": 1, "action": "follow", "tid": 6}, "edge"))
add(S("unfollow without follow ignored", "/follow", {"user_id": 5, "target": 6, "action": "unfollow", "tid": 6}, "edge"))
add(S("unfollow 2->4", "/follow", {"user_id": 2, "target": 4, "action": "unfollow", "tid": 6}))
add(S("unfollow duplicate ignored", "/follow", {"user_id": 2, "target": 4, "action": "unfollow", "tid": 7}, "edge"))
add(S("refollow 2->4", "/follow", {"user_id": 2, "target": 4, "action": "follow", "tid": 8}))
add(S("follow odd action string stored", "/follow", {"user_id": 6, "target": 4, "action": "mute", "tid": 8}, "edge"))
add(S("follow tid as numeric string", "/follow", {"user_id": 6, "target": 2, "action": "follow", "tid": "9"}, "edge"))
add(S("follow unknown user", "/follow", {"user_id": 999, "target": 1, "action": "follow", "tid": 3}, "edge"))
add(S("follow unknown target", "/follow", {"user_id": 1, "target": 999, "action": "follow", "tid": 3}, "edge"))
add(S("follow missing action", "/follow", {"user_id": 1, "target": 2, "tid": 3}, "edge"))
add(S("follow non-int tid", "/follow", {"user_id": 1, "target": 2, "action": "follow", "tid": "soon"}, "edge"))

add(S("followers of 1 (GET, json body)", "/followers", {"user_id": 1}, method="GET"))
add(S("followers of 5", "/followers", {"user_id": 5}, method="GET"))
add(S("followers of 2 includes unfollow history", "/followers", {"user_id": 2}, method="GET"))
add(S("followers of user without rows", "/followers", {"user_id": 7}, "edge", method="GET"))
add(S("followers unknown user", "/followers", {"user_id": 999}, "edge", method="GET"))
add(S("followers missing user_id", "/followers", {}, "edge", method="GET"))

add(S("check follow 1->2 active", "/check_follow_relationship", {"user_id": 1, "follower_id": 2}))
add(S("check follow reverse is false", "/check_follow_relationship", {"user_id": 2, "follower_id": 1}))
add(S("check follow 2->4 after refollow", "/check_follow_relationship", {"user_id": 2, "follower_id": 4}))
add(S("check follow with mute action false", "/check_follow_relationship", {"user_id": 6, "follower_id": 4}, "edge"))
add(S("check follow unknown users false", "/check_follow_relationship", {"user_id": 998, "follower_id": 999}, "edge"))
add(S("check follow string ids", "/check_follow_relationship", {"user_id": "1", "follower_id": "2"}, "edge"))
add(S("check follow non-int", "/check_follow_relationship", {"user_id": "a", "follower_id": 2}, "edge"))
add(S("check follow missing field", "/check_follow_relationship", {"user_id": 1}, "edge"))

for mode in ["common_neighbors", "jaccard", "adamic_adar", "preferential_attachment", "random"]:
    add(S(f"suggest {mode} user 5 after follows", FS, sug(mode, 5, 1000 if mode == "random" else 5, 1)))
    add(S(f"suggest {mode} user 6 leaning bias 3", FS, sug(mode, 6, 1000 if mode == "random" else 5, 3), "edge"))
add(S("suggest common_neighbors user 1", FS, sug("common_neighbors", 1)))
add(S("suggest leaning bias zero", FS, sug("common_neighbors", 5, 5, 0), "edge"))

# --------------------------------------------------------------------------------------------------
# /reaction  (seed: u2 like post 1, u1 dislike post 3)
# --------------------------------------------------------------------------------------------------
add(S("reaction like post with topic sentiment", "/reaction", {"user_id": 3, "post_id": 1, "type": "like", "tid": 3}))
add(S("reaction dislike post with topic sentiment", "/reaction", {"user_id": 4, "post_id": 1, "type": "dislike", "tid": 3}))
add(S("reaction like post 3 (two topics path)", "/reaction", {"user_id": 5, "post_id": 3, "type": "like", "tid": 3}))
add(S("reaction dislike post without topics", "/reaction", {"user_id": 6, "post_id": 2, "type": "dislike", "tid": 4}))
add(S("reaction like comment", "/reaction", {"user_id": 4, "post_id": 5, "type": "like", "tid": 4}))
add(S("reaction repeated by same user", "/reaction", {"user_id": 3, "post_id": 1, "type": "like", "tid": 5}, "edge"))
add(S("reaction unknown type stored", "/reaction", {"user_id": 5, "post_id": 4, "type": "love", "tid": 5}, "edge"))
add(S("reaction on nonexistent post", "/reaction", {"user_id": 5, "post_id": 9999, "type": "like", "tid": 5}, "edge"))
add(S("reaction post_id as string", "/reaction", {"user_id": 6, "post_id": "1", "type": "like", "tid": 5}, "edge"))
add(S("reaction unknown user", "/reaction", {"user_id": 999, "post_id": 1, "type": "like", "tid": 5}, "edge"))
add(S("reaction missing type", "/reaction", {"user_id": 1, "post_id": 1, "tid": 5}, "edge"))
add(S("reaction non-int tid", "/reaction", {"user_id": 1, "post_id": 1, "type": "like", "tid": "x"}, "edge"))
add(S("reaction non-int post_id", "/reaction", {"user_id": 1, "post_id": "abc", "type": "like", "tid": 5}, "edge"))

# --------------------------------------------------------------------------------------------------
# /cast_preference (voting module)
# --------------------------------------------------------------------------------------------------
add(S("vote up post", "/cast_preference", {"user_id": 3, "vote": "up", "content_type": "post", "content_id": 1, "tid": 3}))
add(S("vote down comment", "/cast_preference", {"user_id": 4, "vote": "down", "content_type": "comment", "content_id": 5, "tid": 4}))
add(S("vote repeated same content", "/cast_preference", {"user_id": 3, "vote": "up", "content_type": "post", "content_id": 1, "tid": 5}, "edge"))
add(S("vote numeric strings", "/cast_preference", {"user_id": "5", "vote": "up", "content_type": "post", "content_id": "2", "tid": "5"}, "edge"))
add(S("vote nonexistent content", "/cast_preference", {"user_id": 5, "vote": "down", "content_type": "post", "content_id": 9999, "tid": 5}, "edge"))
add(S("vote unknown user", "/cast_preference", {"user_id": 999, "vote": "up", "content_type": "post", "content_id": 1, "tid": 5}, "edge"))
add(S("vote missing field", "/cast_preference", {"user_id": 5, "vote": "up", "content_type": "post", "tid": 5}, "edge"))
add(S("vote non-int content_id", "/cast_preference", {"user_id": 5, "vote": "up", "content_type": "post", "content_id": "x", "tid": 5}, "edge"))
add(S("vote null preference", "/cast_preference", {"user_id": 5, "vote": None, "content_type": "post", "content_id": 1, "tid": 5}, "edge"))

# --------------------------------------------------------------------------------------------------
# stress / reward.  The feature is OFF in the default config: both routes answer with the neutral
# payload and write nothing.  (Enabled mode needs a config override the runner cannot do: see exclusions.)
# --------------------------------------------------------------------------------------------------
add(S("set stress variations disabled", "/set_stress_reward_variations",
      {"user_id": 1, "tid": 3, "action": "post", "variations": [{"variable": "stress", "value": 0.2}, {"variable": "reward", "value": -0.1}]}))
add(S("set stress single variable disabled", "/set_stress_reward_variations",
      {"user_id": 1, "tid": 3, "variable": "stress", "value": 0.5}))
add(S("set stress out of range disabled", "/set_stress_reward_variations",
      {"user_id": 1, "tid": 3, "variations": [{"variable": "stress", "value": 5}, {"variable": "bogus", "value": 0.1}]}, "edge"))
add(S("set stress empty body disabled", "/set_stress_reward_variations", None, "edge"))
add(S("set stress missing ids disabled", "/set_stress_reward_variations", {"variations": []}, "edge"))
add(S("get stress reward disabled", "/get_stress_reward", {"user_id": 1, "tid": 4, "backward_rounds": 6}))
add(S("get stress reward via GET agent_id", "/get_stress_reward", {"agent_id": 2, "tid": 4}, method="GET"))
add(S("get stress reward zero backward window", "/get_stress_reward", {"user_id": 3, "tid": 0, "backward_rounds": 0}, "edge"))
add(S("get stress reward negative backward", "/get_stress_reward", {"user_id": 3, "tid": 2, "backward_rounds": -5}, "edge"))
add(S("get stress reward unknown user is neutral", "/get_stress_reward", {"user_id": 9999, "tid": 4}, "edge"))
add(S("get stress reward missing user", "/get_stress_reward", {"tid": 4}, "edge"))
add(S("get stress reward missing tid", "/get_stress_reward", {"user_id": 1}, "edge"))
add(S("get stress reward non-int tid", "/get_stress_reward", {"user_id": 1, "tid": "later"}, "edge"))
add(S("get stress reward empty body", "/get_stress_reward", None, "edge"))

# --------------------------------------------------------------------------------------------------
# Image routes.  Offline: they only store the given URL/description, no fetch, no vision model.
# --------------------------------------------------------------------------------------------------
IMG1 = "https://img.example.org/golden/cat.jpg"
IMG2 = "https://img.example.org/golden/park.jpg"
add(S("image_post create with hashtags topics mentions", "/image_post",
      {"user_id": 1, "tweet": '"A cat on a sofa #cats"', "image_url": IMG1, "image_description": "a grey cat on a sofa",
       "emotions": ["joy", ""], "hashtags": ["#cats", "#x", "cozy"], "mentions": ["@u2", "@nobody", ""], "topics": ["pets"], "tid": 3}))
add(S("image_post reuse url keeps description", "/image_post",
      {"user_id": 2, "tweet": "Same cat again", "image_url": IMG1, "image_description": "ignored when set", "tid": 4}, "edge"))
add(S("image_post second image no topics", "/image_post",
      {"user_id": 3, "tweet": "The new park downtown", "image_url": IMG2, "image_description": "", "tid": 4}))
add(S("image_post reuse url fills empty description", "/image_post",
      {"user_id": 4, "tweet": "Park picture, described", "image_url": IMG2, "image_description": "a park with trees", "tid": 5}, "edge"))
add(S("image_post text too short", "/image_post", {"user_id": 1, "tweet": "ab", "image_url": IMG1, "tid": 5}, "edge"))
add(S("image_post text only quotes", "/image_post", {"user_id": 1, "tweet": '""""', "image_url": IMG1, "tid": 5}, "edge"))
add(S("image_post unknown user", "/image_post", {"user_id": 999, "tweet": "Ghost post here", "image_url": IMG1, "tid": 5}, "edge"))
add(S("image_post missing image_url", "/image_post", {"user_id": 1, "tweet": "No picture here", "tid": 5}, "edge"))
add(S("image_post non-int tid", "/image_post", {"user_id": 1, "tweet": "Bad tid here", "image_url": IMG1, "tid": "x"}, "edge"))

add(S("get_image_post of first image post", "/get_image_post", {"post_id": 7}, late=lambda: {"json": {"post_id": _image_post_id(IMG1)}}))
add(S("get_image_post filled description", "/get_image_post", {"post_id": 9}, method="GET",
      late=lambda: {"json": {"post_id": _image_post_id(IMG2)}}))
add(S("get_image_post on plain post", "/get_image_post", {"post_id": 1}, "edge"))
add(S("get_image_post nonexistent post", "/get_image_post", {"post_id": 99999}, "edge"))
add(S("get_image_post missing post_id", "/get_image_post", {}, "edge"))

add(S("comment_image new image", "/comment_image",
      {"user_id": 5, "text": '"What a lovely view"', "emotions": ["joy"], "hashtags": ["#view", "#"], "tid": 4,
       "image_url": "https://img.example.org/golden/view.jpg", "image_description": "a mountain view", "article_id": 1}))
add(S("comment_image existing image and bad article id", "/comment_image",
      {"user_id": 6, "text": "Nice again", "emotions": [], "hashtags": [], "tid": 5,
       "image_url": "https://img.example.org/golden/view.jpg", "image_description": "ignored", "article_id": "none"}, "edge"))
add(S("comment_image scaffold text rejected", "/comment_image",
      {"user_id": 5, "text": "I am the handler of this caption", "emotions": [], "hashtags": [], "tid": 5,
       "image_url": "https://img.example.org/golden/view.jpg", "image_description": "x"}, "edge"))
add(S("comment_image empty text rejected", "/comment_image",
      {"user_id": 5, "text": '""', "emotions": [], "hashtags": [], "tid": 5,
       "image_url": "https://img.example.org/golden/view.jpg", "image_description": "x"}, "edge"))
add(S("comment_image missing article_id key", "/comment_image",
      {"user_id": 5, "text": "No article id given", "emotions": [], "hashtags": [], "tid": 5,
       "image_url": "https://img.example.org/golden/other.jpg", "image_description": "other"}, "edge"))
add(S("comment_image missing field", "/comment_image", {"user_id": 5, "text": "Missing parts"}, "edge"))
add(S("comment_image non-int user", "/comment_image",
      {"user_id": "x", "text": "bad user", "emotions": [], "hashtags": [], "tid": 5, "image_url": "u", "image_description": "d"}, "edge"))

STEPS = _Steps(steps)
