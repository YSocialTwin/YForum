#!/usr/bin/env python3
"""Annotation parity: the annotation functions of the reference and of YForum on a fixed corpus (F7, gate G7).

    python scripts/annotation_parity.py --reference-root ../YServerReddit [--json OUT.json] [--md OUT.md]

The corpus (``tests/golden/annotation_corpus.json``, written by ``tools/gen_annotation_corpus.py``) has 255 texts in English
and Italian, 80 model replies for the emotion parser and 63 topic-sampling cases. The reference functions run from their own
source in a separate process (``tools/annotation_reference_worker.py``); the YForum functions run here. Every check
compares the two outputs one by one.

Exit code: 0  every check was EXECUTED and found 0 differences (the gate criterion);
           1  a difference;
           2  no difference, but a check was SKIPPED (an optional package is missing: say which; the gate stays open);
           3  the comparison could not be executed (the reference or the corpus is missing).
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
CORPUS = REPO / "tests" / "golden" / "annotation_corpus.json"
WORKER = REPO / "tools" / "annotation_reference_worker.py"

TAGS = [
    "#Climate",
    "climate",
    "  #c'e ",
    "#c’èdavvero",
    "#'q'",
    "a-b",
    "a b",
    "",
    "#",
    "ab",
    "étude",
    "#Sport_2",
    "x'y'z",
]
FLAG_CONFIGS = [
    {},
    {"toxicity_annotation": True},
    {"sentiment_annotation": True, "emotion_annotation": True},
    None,
]


def toxicity_cases(texts):
    """Score dicts in the shapes the reference persists: Detoxify, Perspective, and the edge shapes."""
    cases = []
    for i, _ in enumerate(texts[:30]):
        v = round((i % 10) / 10, 3)
        cases.append(
            {
                "toxicity": v,
                "severe_toxicity": v / 2,
                "identity_attack": 0.01 * i,
                "insult": 0.02 * i,
                "obscene": 0.03 * i,
                "threat": 0.001 * i,
                "sexual_explicit": 0.0,
                "FLIRTATION": 0.0,
            }
        )
    for i in range(8):
        cases.append(
            {
                k: [0.1 * i]
                for k in (
                    "TOXICITY",
                    "SEVERE_TOXICITY",
                    "IDENTITY_ATTACK",
                    "INSULT",
                    "PROFANITY",
                    "THREAT",
                    "SEXUALLY_EXPLICIT",
                    "FLIRTATION",
                )
            }
        )
    cases += [
        {},
        {"toxicity": "0.5"},
        {"toxicity": None},
        {"TOXICITY": []},
        {"obscene": "x"},
        {"PROFANITY": 0.4, "obscene": 0.2},
    ]
    return cases


def run_reference(reference_root, payload):
    with tempfile.TemporaryDirectory() as tmp:
        source, target = Path(tmp) / "in.json", Path(tmp) / "out.json"
        source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        from YForum.YServer.annotation import textual_data

        try:
            lexicon = textual_data._ensure_vader_lexicon()
        except Exception:  # nltk or vaderSentiment missing: the worker reports it as a skip
            lexicon = None
        if lexicon:
            env["NLTK_DATA"] = lexicon
        done = subprocess.run(
            [sys.executable, str(WORKER), str(reference_root), str(source), str(target)],
            capture_output=True,
            text=True,
            env=env,
        )
        if done.returncode != 0:
            raise RuntimeError("the reference worker failed:\n" + done.stderr[-3000:])
        return json.loads(target.read_text(encoding="utf-8")), lexicon


def attempt(fn):
    try:
        return {"value": fn()}
    except Exception as exc:
        return {"error": type(exc).__name__}


def run_yforum(payload):
    import re

    from YForum.hashtag_text import extract_hashtags, hashtag_key, normalize_hashtag
    from YForum.YClient.llm_agent.reference_methods import Agent
    from YForum.YClient.topic_sampling import pick_topic_index
    from YForum.YServer.annotation import textual_data
    from YForum.YServer.annotation.pool import AnnotationService
    from YForum.YServer.services.text_guard import looks_like_emotion_payload

    texts = [item["text"] for item in payload["texts"]]
    out = {}
    if textual_data.vader_available():
        out["vader"] = [attempt(lambda t=t: textual_data.vader_sentiment(t)) for t in texts]
    else:
        out["vader"] = {"skipped": "nltk or its VADER lexicon is not available"}
    out["toxicity_mapping"] = [textual_data.toxicity_values(s) for s in payload["toxicity_scores"]]
    fallback = []
    saved = sys.modules.get("detoxify", "absent")
    sys.modules["detoxify"] = None
    textual_data._DETOXIFY_SCORER = None
    try:
        for enabled in (True, False):
            rows = []
            textual_data.toxicity("hello there", None, "p1", rows.append, enabled=enabled)
            fallback.append({"enabled": enabled, "rows": len(rows)})
        rows = []
        pool = AnnotationService(True, rows.append, workers=2)
        pool.submit_toxicity("p1", "hello there")
        pool.drain()
        pool.close()
        out["pool_fallback_rows"] = len(rows)
    finally:
        if saved == "absent":
            sys.modules.pop("detoxify", None)
        else:
            sys.modules["detoxify"] = saved
        textual_data._DETOXIFY_SCORER = None
    out["toxicity_fallback"] = fallback
    try:
        import detoxify  # noqa: F401

        try:
            out["toxicity_model"] = [textual_data._detoxify_scores(t) for t in texts[:40]]
        except Exception as exc:
            out["toxicity_model"] = {
                "skipped": f"the Detoxify model cannot be loaded ({type(exc).__name__}: {exc})"
            }
    except ImportError as exc:
        out["toxicity_model"] = {"skipped": f"detoxify is not installed ({exc})"}
    out["should_annotate"] = [
        [
            getattr(textual_data, name)(cfg)
            for name in (
                "should_annotate_toxicity",
                "should_annotate_sentiment",
                "should_annotate_emotions",
            )
        ]
        for cfg in payload["flag_configs"]
    ]
    out["hashtag_extract"] = [extract_hashtags(t) for t in texts]
    out["hashtag_normalize"] = [normalize_hashtag(t) for t in payload["tags"]]
    out["hashtag_key"] = [hashtag_key(t) for t in payload["tags"]]
    import numpy as np

    out["topic_draws"] = [
        [pick_topic_index(c["data"], np.random.RandomState(c["seed"] + k)) for k in range(5)]
        for c in payload["topic_cases"]
    ]
    agent = Agent.__new__(Agent)
    agent.emotions = payload["emotions"]
    agent.name = "forumuser"
    replies = payload["emotion_replies"]
    out["extract_hashtags"] = [
        agent._Agent__extract_components(t, c_type="hashtags") for t in texts
    ]
    out["extract_mentions"] = [
        agent._Agent__extract_components(t, c_type="mentions") for t in texts
    ]
    out["clean_emotion"] = [attempt(lambda r=r: agent._Agent__clean_emotion(r)) for r in replies]
    out["looks_like_emotion_client"] = [
        attempt(lambda r=r: agent._looks_like_emotion_payload(r)) for r in replies
    ]
    out["clean_text"] = [attempt(lambda t=t: agent._Agent__clean_text(t)) for t in texts + replies]
    out["looks_like_emotion_server"] = [looks_like_emotion_payload(r) for r in replies]
    del re
    return out


def topic_distribution(payload):
    """Both samplers of YForum against the rule: only topics with a positive weight, ``None`` when none has."""
    import random

    import numpy as np

    from YForum.YClient.topic_sampling import pick_topic_index as pick_numpy
    from YForum.YClient.topic_sampling_random import pick_topic_index as pick_random

    problems = []
    for number, case in enumerate(payload["topic_cases"]):
        data = case["data"]
        if not data:
            expected = None
        elif all("count" not in item for item in data):
            expected = set(range(len(data)))
        else:
            expected = {
                i for i, item in enumerate(data) if float(item.get("count") or 0) > 0
            } or None
        for name, draw in (
            ("numpy", lambda rng=np.random.RandomState(case["seed"]): pick_numpy(data, rng)),
            ("random", lambda rng=random.Random(case["seed"]): pick_random(data, rng)),
        ):
            seen = {draw() for _ in range(400)}
            want = {None} if expected is None else expected
            if expected is not None and len(expected) > 1 and not seen <= expected:
                problems.append(
                    f"case {number} {name}: drew {sorted(seen, key=str)} outside {sorted(expected)}"
                )
            elif expected is None and seen != want:
                problems.append(f"case {number} {name}: {seen} instead of None")
            elif expected is not None and len(expected) == 1 and seen != expected:
                problems.append(f"case {number} {name}: {seen} instead of {expected}")
    return problems


CHECKS = [
    ("vader", "Sentiment VADER (nltk) per text: pos, neg, neu, compound"),
    (
        "toxicity_mapping",
        "Toxicity row from Detoxify/Perspective score dicts (columns and conversion)",
    ),
    (
        "toxicity_fallback",
        "Toxicity without the model package: no row, no error; disabled: skipped",
    ),
    (
        "toxicity_model",
        "Toxicity scores of the Detoxify model per text (needs detoxify and its weights)",
    ),
    ("should_annotate", "Annotation flags of the configuration"),
    ("hashtag_extract", "Hashtags extracted by hashtag_text (normalized, no duplicates)"),
    ("hashtag_normalize", "normalize_hashtag of loose tags"),
    ("hashtag_key", "hashtag_key (case-folded identity)"),
    ("extract_hashtags", "Client extraction of hashtags (HASHTAG_PATTERN)"),
    ("extract_mentions", "Client extraction of mentions"),
    ("clean_emotion", "Emotion parsing of a model reply (28 labels, separators)"),
    ("looks_like_emotion_client", "Client test: is this reply an emotion payload"),
    ("looks_like_emotion_server", "Server test: is this text an emotion payload"),
    ("clean_text", "Client text cleaning (scaffold and trailing emotion fragment)"),
    ("topic_draws", "One topic per post: weighted draw with the same numpy generator state"),
]


def _bare_label_dump(text):
    """The shape YForum recognises on purpose and the reference does not (commit "A bare list of feeling words is an
    emotion annotation, never a comment"): three or more short comma-separated words, no sentence punctuation.
    """
    import re

    text = str(text or "").strip()
    if not text or "\n" in text or re.search(r"[.!?;:]", text):
        return False
    items = [i.strip() for i in text.split(",")]
    return (
        len(items) >= 3
        and all(i and len(i.split()) <= 2 and re.fullmatch(r"[A-Za-z' -]+", i) for i in items)
        and sum(len(i.split()) for i in items) <= 12
    )


def _intended(key, ref_value, yf_value, payload, index):
    """A difference that is a documented choice of YForum, not a divergence."""
    if key != "looks_like_emotion_client":
        return False
    replies = payload.get("emotion_replies") or []
    ref_value = ref_value.get("value") if isinstance(ref_value, dict) else ref_value
    yf_value = yf_value.get("value") if isinstance(yf_value, dict) else yf_value
    return (
        ref_value is False
        and yf_value is True
        and index < len(replies)
        and _bare_label_dump(replies[index])
    )


def compare(reference, yforum, payload):
    rows = []
    for key, title in CHECKS:
        ref, yf = reference.get(key), yforum.get(key)
        skipped = [
            side["skipped"] for side in (ref, yf) if isinstance(side, dict) and "skipped" in side
        ]
        if skipped:
            rows.append(
                {
                    "check": key,
                    "title": title,
                    "status": "SKIPPED",
                    "compared": 0,
                    "differences": 0,
                    "reason": skipped[0],
                }
            )
            continue
        n = len(ref) if isinstance(ref, list) else 1
        diffs = (
            [
                i
                for i in range(n)
                if (ref[i] if isinstance(ref, list) else ref)
                != (yf[i] if isinstance(yf, list) else yf)
            ]
            if isinstance(ref, list) and isinstance(yf, list) and len(ref) == len(yf)
            else list(range(n))
        )
        intended = [
            i
            for i in diffs
            if isinstance(ref, list)
            and isinstance(yf, list)
            and _intended(key, ref[i], yf[i], payload, i)
        ]
        diffs = [i for i in diffs if i not in intended]
        examples = []
        for i in diffs[:3]:
            examples.append(
                {
                    "index": i,
                    "reference": ref[i] if isinstance(ref, list) else ref,
                    "yforum": yf[i] if isinstance(yf, list) else yf,
                }
            )
        rows.append(
            {
                "check": key,
                "title": title,
                "status": "EXECUTED",
                "compared": n,
                "differences": len(diffs),
                "intended": len(intended),
                "examples": examples,
            }
        )
    # the fallback of the pool is a YForum-only behavior: it must write nothing, like the reference
    pool_rows = yforum.get("pool_fallback_rows")
    rows.append(
        {
            "check": "pool_fallback",
            "title": "Annotation pool without the model package: no row",
            "status": "EXECUTED",
            "compared": 1,
            "differences": 0 if pool_rows == 0 else 1,
            "examples": [] if pool_rows == 0 else [{"yforum_rows": pool_rows}],
        }
    )
    problems = topic_distribution(payload)
    rows.append(
        {
            "check": "topic_distribution",
            "title": "Samplers (numpy copy and random.Random variant) draw only topics with a positive weight, None when there is none",
            "status": "EXECUTED",
            "compared": len(payload["topic_cases"]) * 2,
            "differences": len(problems),
            "examples": problems[:3],
        }
    )
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--reference-root",
        default=str(REPO.parent / "YServerReddit"),
        help="the YServerReddit checkout (YClientReddit is its sibling)",
    )
    ap.add_argument("--json")
    ap.add_argument("--md")
    args = ap.parse_args(argv)
    reference_root = Path(args.reference_root).resolve()
    if (
        not CORPUS.exists()
        or not (reference_root / "y_server").exists()
        or not (reference_root.parent / "YClientReddit" / "y_client").exists()
    ):
        print("NOT EXECUTED: the corpus or the reference checkouts are missing", file=sys.stderr)
        return 3
    payload = json.loads(CORPUS.read_text(encoding="utf-8"))
    payload.update(
        toxicity_scores=toxicity_cases(payload["texts"]), tags=TAGS, flag_configs=FLAG_CONFIGS
    )
    try:
        reference, lexicon = run_reference(reference_root, payload)
    except Exception as exc:
        print(f"NOT EXECUTED: {exc}", file=sys.stderr)
        return 3
    yforum = run_yforum(payload)
    rows = compare(reference, yforum, payload)
    differences = sum(r["differences"] for r in rows)
    skipped = [r for r in rows if r["status"] == "SKIPPED"]
    compared = sum(r["compared"] for r in rows)
    texts = len(payload["texts"])
    lines = [
        f"annotation_parity: {texts} texts ({sum(1 for t in payload['texts'] if t['lang'] == 'en')} en, {sum(1 for t in payload['texts'] if t['lang'] == 'it')} it), {len(payload['emotion_replies'])} emotion replies, {len(payload['topic_cases'])} topic cases"
    ]
    for r in rows:
        extra = f" ({r['reason']})" if r["status"] == "SKIPPED" else ""
        lines.append(
            f"  [{r['status']:8}] {r['check']:26} compared {r['compared']:4} differences {r['differences']}{extra}"
        )
    verdict = "0 differences, all checks executed" if not differences and not skipped else ""
    if differences:
        verdict = f"{differences} DIFFERENCES"
    elif skipped:
        verdict = (
            "0 differences in the executed checks; SKIPPED: "
            + ", ".join(r["check"] for r in skipped)
            + " (the gate stays open)"
        )
    lines.append(f"result: {verdict}; {compared} comparisons")
    report = {
        "rows": rows,
        "differences": differences,
        "skipped": [r["check"] for r in skipped],
        "compared": compared,
        "texts": texts,
        "vader_lexicon_from_vaderSentiment": bool(lexicon),
        "verdict": verdict,
    }
    print("\n".join(lines))
    if args.json:
        Path(args.json).write_text(
            json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8"
        )
    if args.md:
        Path(args.md).write_text("```\n" + "\n".join(lines) + "\n```\n", encoding="utf-8")
    if differences:
        for r in rows:
            for example in r.get("examples", [])[:2]:
                print(f"  {r['check']}: {example}", file=sys.stderr)
        return 1
    return 2 if skipped else 0


if __name__ == "__main__":
    raise SystemExit(main())
