#!/usr/bin/env python3
"""Writes tests/golden/annotation_corpus.json: the fixed corpus of ``scripts/annotation_parity.py``.

    python tools/gen_annotation_corpus.py [--check]

Deterministic (``random.Random(7)``): 240 texts (120 English, 120 Italian) of forum posts and comments with hashtags,
mentions, negations, intensifiers, emoji, accents, apostrophes and the edge cases that matter for the annotation functions;
80 model replies for the emotion parser; 60 topic-sampling cases. ``--check`` fails when the file differs from what
would be written.
"""

import argparse
import json
import random
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "tests" / "golden" / "annotation_corpus.json"

EMOTIONS = [
    "admiration",
    "amusement",
    "anger",
    "annoyance",
    "approval",
    "caring",
    "confusion",
    "curiosity",
    "desire",
    "disappointment",
    "disapproval",
    "disgust",
    "embarrassment",
    "excitement",
    "fear",
    "gratitude",
    "grief",
    "joy",
    "love",
    "nervousness",
    "optimism",
    "pride",
    "realization",
    "relief",
    "remorse",
    "sadness",
    "surprise",
    "trust",
]

EN_PARTS = [
    "I really love this, it is great work!",
    "This is terrible. I hate how it was handled.",
    "Not sure about it, maybe it is fine.",
    "What a wonderful day for the whole community",
    "Honestly the worst take I have seen this week...",
    "The meeting is scheduled for Tuesday at noon",
    "That is NOT good at all.",
    "I can't stand it, absolutely awful!!!",
    "Kind of bad, but I guess it could be worse",
    "so-so, nothing special",
    "Thanks a lot, this was very helpful :)",
    "Why would anyone vote for that? Disgusting.",
    "Great, another delay. Just what we needed.",
    "He's not bad, he isn't great either",
    "LOVE IT!!! Best thing ever",
    "This idiot has no clue what he is talking about",
    "I'm so happy for you, congratulations!",
    "We must protect our children from this nonsense",
    "The weather is nice, the prices are high",
    "Never again. I'm done with this.",
]
IT_PARTS = [
    "Mi piace molto questa idea, ottimo lavoro!",
    "Questa cosa è terribile, non mi piace per niente",
    "Non sono sicuro, forse va bene così",
    "Che bella notizia, sono felicissimo oggi",
    "Sinceramente la peggiore scelta di sempre...",
    "La riunione è fissata per martedì a mezzogiorno",
    "Non è affatto una buona idea.",
    "Che schifo, non lo sopporto proprio!!!",
    "Un po' male, ma poteva andare peggio",
    "Grazie mille, davvero utile :)",
    "Perché votare per questi? Vergognoso.",
    "Bene, un altro ritardo. Proprio quello che ci voleva.",
    "Ho paura di quello che succederà, c'è troppa incertezza",
    "L'Italia è bellissima, la gente è fantastica",
    "Questo è un disastro totale, un'umiliazione",
    "Che gioia vederti, sei un amico fantastico",
    "Dobbiamo proteggere i nostri figli da questa follia",
    "Il tempo è bello ma i prezzi sono alti",
    "Mai più. Ne ho abbastanza.",
    "Evviva, finalmente una buona notizia per tutti",
]
TAGS = [
    "climate",
    "Climate",
    "politica",
    "Sport_2",
    "c'e",
    "c’èdavvero",
    "musica",
    "ab",
    "AI",
    "élections",
    "città",
    "tech2024",
    "caffè",
    "a-b",
]
USERS = ["mario", "luisa_88", "Anna", "bob", "chiara.rossi", "x"]
TAILS = ["", "", " 😂", " 🙁", " ❤️", " (really)", " ?!", "\n\nsecond line", "   "]


def texts(rnd):
    out = []
    for lang, parts in (("en", EN_PARTS), ("it", IT_PARTS)):
        for i in range(120):
            text = rnd.choice(parts)
            if i % 7 == 0:
                text = text.upper()
            elif i % 11 == 0:
                text = text.lower()
            for _ in range(rnd.choice([0, 0, 1, 2, 3])):
                text += " #" + rnd.choice(TAGS)
            if rnd.random() < 0.4:
                text = "@" + rnd.choice(USERS) + " " + text
            if rnd.random() < 0.2:
                text += " cc @" + rnd.choice(USERS) + ","
            text += rnd.choice(TAILS)
            out.append({"id": f"{lang}{i:03d}", "lang": lang, "text": text})
    edge = [
        "",
        " ",
        "#",
        "@",
        "##double #tag",
        "email me at a@b.com",
        "#c'è #c’è #c'",
        "#'quoted' and #a-b and #a b",
        "@user's post and @user.",
        "tab\tseparated #tag\tx",
        "x" * 600,
        "Ottimo!" * 40,
        "😂😂😂",
        "#étude",
        "100% sure!!! #100",
    ]
    for i, text in enumerate(edge):
        out.append({"id": f"edge{i:02d}", "lang": "en", "text": text})
    return out


def emotion_replies(rnd):
    out = []
    for _ in range(60):
        labels = rnd.sample(EMOTIONS, rnd.randint(1, 4))
        style = rnd.choice(["plain", "quoted", "bracket", "colon", "star", "mixed"])
        if style == "plain":
            out.append(", ".join(labels))
        elif style == "quoted":
            out.append(", ".join(f"'{label}'" for label in labels))
        elif style == "bracket":
            out.append("[" + ", ".join(labels) + "]")
        elif style == "colon":
            out.append("Emotions: " + ", ".join(labels))
        elif style == "star":
            out.append("**" + "**, **".join(labels) + "**")
        else:
            out.append(
                f'Here are the emotions: "{labels[0]}", {", ".join(labels[1:])}, plus desperation and outrage'
            )
    out += [
        "No emotions were found in this annotated sentence.",
        "I cannot annotate emotions with this text.",
        "anger, disgust",
        "(desperation, fear)\n(amusement, concern)",
        "Admiration, disappointment, disgust, grief, irritation, outrage, sadness, sorrow",
        "",
        "joy",
        "JOY, Sadness",
        "found this gem at a congressional hearing yesterday, (fear, anger",
        "a normal comment about the budget and the schools",
        "neutral",
        "gioia, tristezza",
        "fear anger joy",
        "love;trust",
        "joy,sadness,anger,love,trust,fear",
        "'joy' \"anger\" *fear* [love]",
        "ho scritto un commento normale sul bilancio",
        "optimism and pride and relief, then remorse",
        "surprise.",
        "trust\nlove\nanger",
    ]
    return out


def topic_cases(rnd):
    cases = []
    for i in range(60):
        n = rnd.randint(0, 6)
        data = [{"topic": f"t{k}", "count": rnd.choice([0, 1, 1, 2, 3, 5, 8])} for k in range(n)]
        if i % 9 == 4:
            data = [{"topic": f"t{k}"} for k in range(n)]  # no counts: uniform
        if i % 13 == 6 and data:
            data[0]["count"] = None
        cases.append({"data": data, "seed": rnd.randint(0, 10**6)})
    cases.append({"data": [], "seed": 1})
    cases.append({"data": [{"topic": "a", "count": 0}], "seed": 2})
    cases.append({"data": [{"topic": "a", "count": 4}], "seed": 3})
    return cases


def build():
    rnd = random.Random(7)
    return {
        "version": 1,
        "emotions": EMOTIONS,
        "texts": texts(rnd),
        "emotion_replies": emotion_replies(rnd),
        "topic_cases": topic_cases(rnd),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    text = json.dumps(build(), indent=1, ensure_ascii=False) + "\n"
    if args.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("tests/golden/annotation_corpus.json is out of date", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8")
    data = json.loads(text)
    print(
        f"{OUT}: {len(data['texts'])} texts, {len(data['emotion_replies'])} replies, {len(data['topic_cases'])} topic cases"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
