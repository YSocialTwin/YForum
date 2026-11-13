#!/usr/bin/env python3
"""Deterministic stub for an OpenAI-compatible chat-completions endpoint (no model, no network).

Used by tools/run_baseline.py (scenario ``stub_model``) so that the LLM-driven agents of the reference client can be
exercised offline. The reply is a PURE FUNCTION of the request (system + user prompt): the same prompt always gets the
same answer, whatever the arrival order, so a stub-model run is as reproducible as the client's own random stream.

Endpoints
    POST /v1/chat/completions   (also /chat/completions)   OpenAI chat-completions shape
    GET  /v1/models                                         minimal model list
    GET  /health                                            "ok"
    GET  /stats                                             {"calls": n, "by_kind": {...}}

How a reply is chosen
    1. The prompt is classified into a *kind* with a few regexes (action choice, yes/no, reaction, style number, ...,
       see ``classify``). The kinds were derived by recording the prompts the reference client really sends.
    2. For every kind the answer is picked from a fixed list with ``sha256(system + user)``; free-text kinds cycle
       through canned templates (some with #hashtags), the others return a protocol token the client can parse.

The stub never calls anything: stdlib only.

Usage
    python tools/stub_llm_server.py --port 0 --port-file stub.port [--calls-log calls.jsonl] [--dump-prompts p.jsonl]
"""
import argparse
import hashlib
import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ----------------------------------------------------------------------------------------------------------------------
# canned content
# ----------------------------------------------------------------------------------------------------------------------
POSTS = [
    "Anyone else think this whole topic is way more interesting than people admit? #discussion",
    "Hot take: the best part of this hobby is the people you meet along the way. #community",
    "Spent the weekend on this and I have some thoughts to share with you all. #weekend",
    "Does anybody have recommendations for getting started? I keep going back and forth.",
    "Unpopular opinion: it is overrated, but I still enjoy it every single time. #unpopularopinion",
    "Just finished a long session and honestly it was worth every minute. #worthit",
    "Why is nobody talking about the small details here? They matter more than the headline. #details",
    "Quick question for the veterans around here: what would you do differently if you started over?",
]
COMMENTS = [
    "Good point, I had not thought about it that way before.",
    "I partly disagree, but I see where you are coming from.",
    "This matches my experience pretty closely, thanks for sharing.",
    "Could you say more about that? I am not sure I follow the second part.",
    "Hard to say without more context, but it sounds reasonable to me. #fairpoint",
    "Honestly the same thing happened to me last month.",
    "I would push back a little here, the evidence is thinner than it looks.",
    "Funny, I was just thinking about this earlier today.",
]
YES_NO = ["YES", "NO", "YES", "NO", "YES"]
REACTIONS = ["LIKE", "LIKE", "DISLIKE", "LIKE", "LAUGH", "LOVE", "IGNORE", "LIKE"]
OPINIONS = ["AGREE", "DISAGREE", "NEUTRAL"]
EMOTIONS = ["joy", "curiosity", "annoyance", "amusement", "approval", "neutral"]
GENERIC = ["OK", "NONE"]

ACTION_TOKENS = ["POST", "COMMENT", "READ", "SEARCH", "FOLLOW", "SHARE", "IMAGE", "CAST", "NONE", "SHARE_LINK",
                 "SHARE_IMAGE", "NEWS"]

_stats_lock = threading.Lock()
STATS = {"calls": 0, "by_kind": {}}
SEEN = {}
ARGS = None


def h(*parts: str) -> int:
    return int(hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest(), 16)


def pick(seq, n):
    return seq[n % len(seq)]


_INPUT_RE = re.compile(r"##\s*INPUT START\s*##(.*?)##\s*INPUT END\s*##", re.S)


_INTERESTS_RE = re.compile(r"YOUR INTERESTS[^\n]*:\s*([^\n]+)")
TITLES = [
    "what is the deal with {t} lately",
    "finally gave {t} a proper try and here is what happened",
    "is {t} actually worth the hype or not",
    "my honest take on {t} after a long break",
    "can we talk about {t} for a second",
    "the one thing nobody tells you about {t}",
    "{t}: am I the only one who feels this way",
    "looking for opinions on {t} from people who know it well",
]
BODIES = [
    "I keep coming back to {t} and I cannot decide if it is brilliant or just weird. Curious what you all think. #{h}",
    "Spent most of the week on {t} and I have mixed feelings. Some parts were great, others not so much.",
    "Honestly {t} gets less credit than it deserves. Happy to be proven wrong if anyone has a good counterpoint. #{h}",
    "Short version: {t} surprised me. Long version: I will happily share details if people are interested.",
    "I do not get why {t} splits people so much. Both sides have fair points, in my view. #{h}",
    "Tried something new with {t} today and it went better than expected. Anyone else doing this?",
]


def _topic(user: str, n: int) -> str:
    m = _INTERESTS_RE.search(user)
    items = [x.strip() for x in (m.group(1).split(",") if m else []) if x.strip()]
    return pick(items, n) if items else "this topic"


def _submission(user: str, n: int) -> str:
    t = _topic(user, n // 7)
    hashtag = re.sub(r"[^a-z]", "", t.lower())[:14] or "forum"
    title = pick(TITLES, n // 11).format(t=t)
    body = pick(BODIES, n // 13).format(t=t, h=hashtag)
    return f"TITLE: {title}\n\n{body}"


_REPLY_TO_RE = re.compile(r"YOU ARE REPLYING TO:\s*\**\s*@?([A-Za-z0-9_]+)")
AGREE = ["This.", "Exactly.", "Well said.", "Facts.", "Fair enough.", "Nailed it.", "Underrated comment.", "100%"]
DISMISS = ["Nope.", "Hard pass.", "Not buying it.", "Meh.", "Cringe.", "Sure, buddy."]
QUESTIONS = ["What is your source for that claim?", "Why are you so sure about this?",
             "Where is the evidence for that, exactly?", "Have you actually tried it yourself?",
             "And how does that hold up in practice?", "Is that really the whole story?"]
ANECDOTES = ["went through the same thing last year and it took me months to see what was going on.",
             "my cousin tried exactly this once and it fell apart in a week, so I am skeptical.",
             "saw something like it at a meetup and honestly it changed how I think about it.",
             "had a long argument about this with a friend and we never did settle it."]
REPLIES = ["I mean honestly this is a weird hill to die on, but I get it.",
           "look, I tried it once and it was fine, nothing more than that.",
           "okay but have you considered that it depends on the situation?",
           "genuinely do not understand the hype, though your take is interesting.",
           "honestly that is not how it went for me, but fair enough."]
FOLLOW_YN = ["NO", "NO", "YES", "NO", "YES", "NO", "NO"]
UNFOLLOW_YN = ["NO", "NO", "NO", "YES", "NO", "NO", "NO", "NO"]
CRITIC = ["YES", "NO", "YES", "NEUTRAL", "YES", "NO", "NEUTRAL"]
STYLE_NUM = ["1", "4", "2", "4", "3", "5", "0", "4", "1", "2"]
_DRAFT_RE = re.compile(r"DRAFT:(?:\\n|\n)+(.*?)(?:\\n|\n)+Rules:", re.S)
PROACTIVE = ["none", "none", "challenge", "probe", "none", "troll"]
MENTION_NUM = ["1", "2", "4", "4", "2", "1", "3", "4"]  # 1 REPLY, 2 UPVOTE, 3 DOWNVOTE, 4 IGNORE
MODERATION = ["NONE"] * 18 + ["REPORT_OFFENSIVE", "REPORT_TOXIC"]


def classify(system: str, user: str) -> str:
    """Return the kind of request (see module docstring). The order of the tests matters."""
    if "Write a short Reddit submission" in user or "Repair the Reddit submission" in user:
        return "post"
    if "Select one among the following comma-separated words" in user and _INPUT_RE.search(user):
        return "choose_word"
    if "select ONE response style, or 0 to SKIP" in user:
        return "style_number"
    if user.startswith("Write a 1-5 word agreement"):
        return "comment_agree"
    if user.startswith("Write a 1-5 word dismissal"):
        return "comment_dismiss"
    if user.startswith("Write a brief challenging question"):
        return "comment_question"
    if user.startswith("Write 1-2 sentences sharing a personal experience"):
        return "comment_anecdote"
    if user.startswith("Write a casual Reddit reply"):
        return "comment_reply"
    if user.startswith("Read the following text critically"):
        return "critic_yes_no_neutral"
    if "write YES if you are interested in follow" in user:
        return "follow_yes_no"
    if "write YES if you are interested in unfollow" in user:
        return "unfollow_yes_no"
    if user.startswith("Classify the following content for moderation"):
        return "moderation"
    if user.startswith("You are updating a short community style guide"):
        return "json_style_guide"
    if user.startswith("You are writing a memory note"):
        return "json_memory_note"
    if user.startswith("You are updating a short memory of a Reddit thread"):
        return "json_thread_memory"
    if user.startswith("You are generating long-term memory reflections"):
        return "json_reflections"
    if user.startswith("You have a Reddit notification"):
        return "mention_action"
    if user.startswith("Classify whether the current thread presents a proactive engagement"):
        return "json_proactive"
    if user.startswith("Rewrite the draft for Reddit style"):
        return "rewrite_draft"
    return "generic"


def _comment(kind: str, user: str, n: int) -> str:
    m = _REPLY_TO_RE.search(user)
    author = m.group(1) if m else None
    if kind == "comment_agree":
        return pick(AGREE, n)
    if kind == "comment_dismiss":
        return pick(DISMISS, n)
    if kind == "comment_question":
        return pick(QUESTIONS, n)
    if kind == "comment_anecdote":
        return pick(ANECDOTES, n)
    text = pick(REPLIES, n)
    if author and n % 8 == 0:  # an occasional @mention of the person replied to, so the mention path is exercised
        text = f"@{author} {text}"
    if n % 5 == 0:
        text += " #fairpoint"
    return text


def answer(kind: str, system: str, user: str, occ: int = 0) -> str:
    n = h(system, user, str(occ))
    if kind == "post":
        return _submission(user, n)
    if kind == "choose_word":
        words = [w.strip() for w in _INPUT_RE.search(user).group(1).split(",") if w.strip()]
        return pick(words, n) if words else "NONE"
    if kind == "style_number":
        return pick(STYLE_NUM, n)
    if kind.startswith("comment_"):
        return _comment(kind, user, n)
    if kind == "critic_yes_no_neutral":
        return pick(CRITIC, n)
    if kind == "follow_yes_no":
        return pick(FOLLOW_YN, n)
    if kind == "unfollow_yes_no":
        return pick(UNFOLLOW_YN, n)
    if kind == "moderation":
        return pick(MODERATION, n)
    if kind == "json_style_guide":
        return json.dumps({"digest_text": "short casual openers, questions and hot takes", "top_topics": ["hobbies", "media"],
                           "norms": ["casual", "lowercase"], "memes": ["hot take", "question post"],
                           "polarizing_issues": ["taste vs quality"]})
    if kind == "json_memory_note":
        return json.dumps({"relation_label": pick(["agree", "disagree", "neutral", "funny"], n), "tone_label": "neutral",
                           "affinity_delta": 0.0, "conflict_delta": 0.0, "humor_delta": 0.0, "trust_delta": 0.0,
                           "salient_claim": "stub", "topics": ["general"], "detected_disagreement": n % 3 == 0,
                           "dominant_view_alignment": "neutral"})
    if kind == "json_thread_memory":
        return json.dumps({"gist_text": "a casual discussion thread", "my_role": pick(["neutral", "skeptic", "lurker"], n),
                           "participants_top": [], "entry_points": []})
    if kind == "json_reflections":
        return json.dumps({"reflections": [
            {"text": "keeps the discussion casual and on topic", "importance": 0.4, "supporting_event_ids": [],
             "topic_tags": ["general"], "link_kind": "community"},
            {"text": "tends to answer politely but with some pushback", "importance": 0.3, "supporting_event_ids": [],
             "topic_tags": ["style"], "link_kind": "core"}]})
    if kind == "json_proactive":
        return json.dumps({"dominant_view_detected": n % 2 == 0, "dominant_view_summary": "casual agreement",
                           "proactive_opportunity": pick(PROACTIVE, n // 3), "confidence": 0.5})
    if kind == "rewrite_draft":
        m = _DRAFT_RE.search(user)
        return (m.group(1).strip() if m else "") or pick(REPLIES, n)
    if kind == "mention_action":
        num = pick(MENTION_NUM, n)
        if num == "1" and "REPLY ALLOWED: False" in user:
            num = "4"
        return num
    return "NONE"


def _extract_prompts(messages):
    system, user = [], []
    for m in messages or []:
        c = m.get("content", "")
        if isinstance(c, list):
            c = "\n".join(str(x.get("text", "")) for x in c if isinstance(x, dict))
        (system if m.get("role") == "system" else user).append(str(c))
    return "\n".join(system), "\n".join(user)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):  # silence
        pass

    def _send(self, code, obj, ctype="application/json"):
        body = (obj if isinstance(obj, str) else json.dumps(obj)).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/health"):
            return self._send(200, "ok", "text/plain")
        if self.path.startswith("/stats"):
            with _stats_lock:
                return self._send(200, STATS)
        if self.path.rstrip("/").endswith("/models"):
            return self._send(200, {"object": "list", "data": [{"id": "stub-llm", "object": "model"}]})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            req = json.loads(raw.decode("utf-8"))
        except ValueError:
            return self._send(400, {"error": "bad json"})
        if not self.path.rstrip("/").endswith("/chat/completions"):
            return self._send(404, {"error": "not found"})
        system, user = _extract_prompts(req.get("messages"))
        kind = classify(system, user)
        with _stats_lock:
            key = hashlib.sha256((system + "\x1f" + user).encode()).hexdigest()
            occ = SEEN.get(key, 0)  # k-th time this exact prompt arrives: identical prompts must not all get one answer
            SEEN[key] = occ + 1
        text = answer(kind, system, user, occ)
        with _stats_lock:
            STATS["calls"] += 1
            STATS["by_kind"][kind] = STATS["by_kind"].get(kind, 0) + 1
        if ARGS and ARGS.dump_prompts:
            with _stats_lock, open(ARGS.dump_prompts, "a", encoding="utf-8") as f:
                f.write(json.dumps({"kind": kind, "system": system, "user": user, "reply": text}) + "\n")
        if ARGS and ARGS.calls_log:
            with _stats_lock, open(ARGS.calls_log, "a", encoding="utf-8") as f:
                rec = {"kind": kind, "h": hashlib.sha256((system + "\x1f" + user).encode()).hexdigest()[:16]}
                if kind == "generic":
                    rec["head"] = user[:120]  # unclassified prompts are visible in the log
                f.write(json.dumps(rec) + "\n")
        ntok = max(1, len(text.split()))
        return self._send(200, {
            "id": "chatcmpl-stub", "object": "chat.completion", "created": 0, "model": req.get("model") or "stub-llm",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": len(user.split()), "completion_tokens": ntok,
                      "total_tokens": len(user.split()) + ntok},
        })


def main():
    global ARGS
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=0, help="0 = pick a free port")
    ap.add_argument("--port-file", help="write the bound port here once listening")
    ap.add_argument("--calls-log", help="append one JSON line per call (kind + prompt hash)")
    ap.add_argument("--dump-prompts", help="debug: append the full prompts and replies (JSON lines)")
    ARGS = ap.parse_args()
    srv = ThreadingHTTPServer((ARGS.host, ARGS.port), Handler)
    srv.daemon_threads = True
    if ARGS.port_file:
        with open(ARGS.port_file, "w") as f:
            f.write(str(srv.server_address[1]))
    print(f"stub llm listening on {srv.server_address[0]}:{srv.server_address[1]}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
