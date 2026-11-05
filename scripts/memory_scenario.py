#!/usr/bin/env python3
"""Scripted memory scenario of gate G9 (F9): the same memories and queries, the recalls compared.

    python scripts/memory_scenario.py [--out result.json] [--reference] [--ollama-url URL] [--model embeddinggemma]

Two comparisons, each a row of the JSON ``checks`` (status ``pass``, ``fail``, ``skipped`` with the reason, or ``info``
for a figure that is reported and not judged):

1. **Recall in Italian against English** (the criterion of G7 of YDating): 12 topics are written as memory items in
   English and in Italian, among distractors; each topic is asked back with a paraphrase of the same language; recall@3
   of Italian must be at least 80% of the English one. Run with the lexical fallback (no embeddings) and with the
   deterministic fake provider (a hashed bag of words): both are **not multilingual**, so they are ``info`` rows that
   show the mechanics and judge nothing about the model. The criterion is judged only with the real Ollama model
   (``embeddinggemma``), which runs when Ollama answers and the model is installed: otherwise that row is ``skipped``
   and the gate stays open.
2. **Equivalence with the reference server** (``--reference``): the same writes and searches go to YServerReddit and to
   YForum (lexical channel: the reference has no embeddings here); the recalled items of every query must be the
   same and in the same order, the scores equal within 1e-9 (the threshold of G9).

Exit status 1 only when a check ``fail``s; a ``skipped`` check is not a failure and is what keeps G9 ``aperto``.
"""

import argparse
import json
import logging
import os
import random
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

RUN = "scenario"
RECALL_THRESHOLD = 0.80
SCORE_TOLERANCE = 1e-9
TOP_K = 3

# (English memory, Italian memory, English question, Italian question): the question paraphrases the memory
TOPICS = [
    (
        "We argued about nuclear power and the safety of reactor waste",
        "Abbiamo discusso di energia nucleare e della sicurezza delle scorie dei reattori",
        "what did we say about atomic energy and radioactive leftovers",
        "cosa ci siamo detti sull'atomo e sui rifiuti radioattivi",
    ),
    (
        "They told me their football club lost the derby on penalties",
        "Mi ha raccontato che la sua squadra di calcio ha perso il derby ai rigori",
        "who lost the soccer match decided by shootout",
        "chi ha perso la partita di pallone decisa dagli undici metri",
    ),
    (
        "A long thread on rent prices and housing for students in the city",
        "Una lunga discussione sugli affitti e sugli alloggi per gli studenti in citta",
        "talk about flat costs for university kids",
        "discorso sul costo delle case per i ragazzi dell'universita",
    ),
    (
        "She recommended a slow cooked ragu recipe with fresh tagliatelle",
        "Mi ha consigliato una ricetta di ragu cotto lentamente con tagliatelle fresche",
        "dinner suggestion with pasta and meat sauce",
        "suggerimento per cena con pasta e sugo di carne",
    ),
    (
        "We disagreed on whether remote work makes teams less creative",
        "Non eravamo d'accordo sul fatto che il lavoro da casa renda i gruppi meno creativi",
        "opinion about working from home and team imagination",
        "parere sullo smart working e la fantasia dei gruppi",
    ),
    (
        "He shared a story about hiking alone in the mountains at dawn",
        "Ha condiviso un racconto su una camminata in solitaria in montagna all'alba",
        "anecdote of a solitary trek on the peaks at sunrise",
        "aneddoto di un'escursione solitaria sulle vette allo spuntar del sole",
    ),
    (
        "A debate about banning phones in classrooms for teenagers",
        "Un dibattito sul divieto dei telefoni in classe per gli adolescenti",
        "should mobile devices be forbidden at school for young people",
        "i cellulari vanno vietati a scuola per i giovani",
    ),
    (
        "I was teased for my bad guitar playing during the open mic night",
        "Mi hanno preso in giro per come suono male la chitarra alla serata di musica dal vivo",
        "mocked for poor musical skills at the evening show",
        "derisione per la scarsa abilita musicale alla serata dello spettacolo",
    ),
    (
        "They asked for advice on adopting a rescue dog from the shelter",
        "Mi ha chiesto consigli per adottare un cane salvato dal canile",
        "help choosing a stray puppy from the pound",
        "aiuto nella scelta di un cucciolo randagio del rifugio",
    ),
    (
        "We celebrated the election result of the local mayor with a toast",
        "Abbiamo festeggiato il risultato elettorale del sindaco locale con un brindisi",
        "cheers for the town leader who won the vote",
        "brindisi per il capo del comune che ha vinto le urne",
    ),
    (
        "A warning about a phishing email pretending to be the bank",
        "Un avviso su una email truffa che finge di essere la banca",
        "alert about a fake message from the credit institution",
        "allerta su un messaggio falso dell'istituto di credito",
    ),
    (
        "She cried when the old cinema on the square was finally demolished",
        "Ha pianto quando il vecchio cinema in piazza e stato finalmente demolito",
        "sadness as the former movie theatre downtown was torn down",
        "tristezza per l'abbattimento della vecchia sala del centro",
    ),
]
DISTRACTORS = [
    ("The weather will be sunny this weekend", "Il tempo sara soleggiato questo fine settimana"),
    ("My neighbour repainted the fence green", "Il mio vicino ha ridipinto il recinto di verde"),
    ("A new bakery opened near the station", "Ha aperto un nuovo forno vicino alla stazione"),
    ("The bus was late again this morning", "L'autobus era di nuovo in ritardo stamattina"),
    (
        "I finished reading a thick novel yesterday",
        "Ieri ho finito di leggere un romanzo molto lungo",
    ),
    ("They are painting the school gym blue", "Stanno dipingendo di blu la palestra della scuola"),
    ("Someone left an umbrella on the tram", "Qualcuno ha dimenticato un ombrello sul tram"),
    ("The library extends its opening hours", "La biblioteca allunga gli orari di apertura"),
    (
        "A street musician played near the fountain",
        "Un musicista di strada suonava vicino alla fontana",
    ),
    (
        "The market sells cheap tomatoes on Fridays",
        "Il mercato vende pomodori a poco prezzo il venerdi",
    ),
    ("An old friend moved to another city", "Un vecchio amico si e trasferito in un'altra citta"),
    ("The pharmacy is closed on Sunday afternoon", "La farmacia e chiusa la domenica pomeriggio"),
]


def check(name, status, detail):
    return {"name": name, "status": status, "detail": detail}


# ---- the YForum service on a private database -------------------------------------------------------------------


def build_world(workdir: Path, provider):
    from sqlalchemy.orm import (
        Session,
    )  # noqa: F401  (kept for readers: the MiniForum writes through it)

    from tests.support.mini_forum import MiniForum
    from YForum.utils.init_db import create_database_engine
    from YForum.YServer.classes.models import Base
    from YForum.YServer.service_factory import ServiceConfig, build_services

    engine = create_database_engine(
        {"type": "sqlite", "sqlite": {"filename": "scenario.db"}}, workdir
    )
    Base.metadata.create_all(engine)
    forum = MiniForum(engine)
    agent = forum.user("scenario_agent")
    services = build_services(
        engine, ServiceConfig(memory_indexer=False), logging.getLogger("memory_scenario")
    )
    service = services.memory_service
    service.set_embedder(provider)
    return engine, service, agent


def index_all(service) -> None:
    for _ in range(200):
        if service.indexer.run_once(limit=500) == 0:
            break


def write_language(service, agent, language: int, round_id: int = 1) -> dict:
    """Items of one language (0 English, 1 Italian) -> the topic each one stands for (``None``: distractor)."""
    owner = {}
    for index, topic in enumerate(TOPICS):
        text = topic[language]
        out = service.item_upsert(
            {
                "run_id": f"{RUN}-{language}",
                "agent_user_id": agent,
                "item_type": "summary",
                "text": text,
                "round_id": round_id,
                "importance": 0.5,
            }
        )
        owner[out["id"] if "id" in out else out.get("item_id")] = index
    for pair in DISTRACTORS:
        service.item_upsert(
            {
                "run_id": f"{RUN}-{language}",
                "agent_user_id": agent,
                "item_type": "summary",
                "text": pair[language],
                "round_id": round_id,
                "importance": 0.5,
            }
        )
    index_all(service)
    return owner


def recall_for(service, agent, language: int, k: int = TOP_K) -> dict:
    """Recall@1 and @k of the paraphrased questions against the memories of the same language."""
    owner = write_language(service, agent, language)
    hit1 = hitk = 0
    for index, topic in enumerate(TOPICS):
        answer = service.search(
            {
                "run_id": f"{RUN}-{language}",
                "agent_user_id": agent,
                "query_text": topic[2 + language],
                "k": k,
                "round_id": 1,
            }
        )
        ids = [item["item_id"] for item in answer["items"]]
        hit1 += bool(ids) and owner.get(ids[0]) == index
        hitk += any(owner.get(i) == index for i in ids)
    n = len(TOPICS)
    return {"recall_at_1": hit1 / n, f"recall_at_{k}": hitk / n}


def recall_check(label: str, provider, skipped_reason: str = "", criterion: bool = False) -> dict:
    if skipped_reason:
        return check(f"recall_it_vs_en_{label}", "skipped", skipped_reason)
    with tempfile.TemporaryDirectory(prefix="memscenario") as tmp:
        engine, service, agent = build_world(Path(tmp), provider)
        try:
            en = recall_for(service, agent, 0)
            it = recall_for(service, agent, 1)
        finally:
            engine.dispose()
    key = f"recall_at_{TOP_K}"
    ratio = (it[key] / en[key]) if en[key] > 0 else 0.0
    detail = (
        f"recall@{TOP_K} en {en[key]:.2f} it {it[key]:.2f} (it/en {ratio:.2f}, need >= {RECALL_THRESHOLD}); "
        f"recall@1 en {en['recall_at_1']:.2f} it {it['recall_at_1']:.2f}"
    )
    status = "pass" if en[key] > 0 and ratio >= RECALL_THRESHOLD else "fail"
    if not criterion:  # lexical and fake embeddings are not multilingual: reported, not judged
        status = "info"
    return {
        **check(f"recall_it_vs_en_{label}", status, detail),
        "en": en,
        "it": it,
        "ratio": ratio,
    }


def ollama_provider(url: str, model: str):
    """``(provider, reason)``: the real embedding model, or why it cannot be used."""
    from YForum.YServer.memory_embedding import MemoryEmbeddingProvider

    provider = MemoryEmbeddingProvider(model, url)
    if not provider.available:
        return (
            None,
            f"Ollama at {url} does not answer or the model {model} cannot embed: {provider.last_error}",
        )
    if not provider.model_name.lower().startswith(model.lower().split(":")[0]):
        return None, f"the model {model} is not installed (resolved to {provider.model_name})"
    return provider, ""


# ---- the reference server on the same writes and searches ---------------------------------------------------------


def reference_check() -> dict:
    from tests.support.differential import ReferenceBackend, YForumBackend, reference_root
    from tests.support.synth_forum import generate
    from tests.test_memory_differential import Normalizer, call_yforum
    from YForum.YServer.service_factory import ServiceConfig, build_services

    if not (reference_root() / "y_server").exists():
        return check(
            "equivalence_with_reference", "skipped", "the reference server is not checked out"
        )
    dataset = generate(40, seed=3, n_rounds=24)
    users = [u["id"] for u in dataset.rows("user_mgmt") if not u["is_page"]]
    agent = users[0]
    requests = []

    def add(path, body):
        requests.append({"method": "POST", "path": path, "json": body, "tag": path})

    add("/memory/reset", {"run_id": RUN})
    for index, topic in enumerate(TOPICS):
        add(
            "/memory/event",
            {
                "run_id": RUN,
                "round_id": 1 + index,
                "actor_user_id": agent,
                "event_type": "comment",
                "event_text": topic[0],
                "target_user_id": users[1 + index % 5],
                "cold_start_window": 4,
            },
        )
        add(
            "/memory/item/upsert",
            {
                "run_id": RUN,
                "agent_user_id": agent,
                "item_type": "reflection",
                "text": topic[1],
                "round_id": 1 + index,
                "importance": 0.4 + (index % 4) / 10,
            },
        )
    for pair in DISTRACTORS:
        add(
            "/memory/item/upsert",
            {
                "run_id": RUN,
                "agent_user_id": agent,
                "item_type": "summary",
                "text": pair[0],
                "round_id": 2,
            },
        )
    searches = []
    for topic in TOPICS:
        for query in (topic[2], topic[3], topic[0].split()[2] + " " + topic[0].split()[-1]):
            body = {
                "run_id": RUN,
                "agent_user_id": agent,
                "query_text": query,
                "k": 5,
                "round_id": 14,
            }
            searches.append(len(requests))
            add("/memory/search", body)
    with tempfile.TemporaryDirectory(prefix="memref") as tmp:
        work = Path(tmp)
        reference = ReferenceBackend(dataset, work)
        (work / "y").mkdir()
        yforum = YForumBackend(dataset, reference.database, work / "y")
        yforum.services = build_services(
            yforum.engine,
            ServiceConfig(memory_indexer=False, extra={"memory_reference_get_context_500": True}),
        )
        answers = reference.run(requests)
        ref_norm, yf_norm = Normalizer(yforum, dataset, False), Normalizer(yforum, dataset, True)
        same = total = worst = 0
        problems = []
        for position, (request, ref) in enumerate(zip(requests, answers)):
            status, body = call_yforum(yforum, request)
            if position not in searches:
                if (ref["status"] >= 500) != (status >= 500) or (
                    ref["status"] < 500 and ref["status"] != status
                ):
                    problems.append(f"{request['path']}: status {ref['status']} vs {status}")
                continue
            total += 1
            a = ref_norm.walk(ref["body"])["items"]
            b = yf_norm.walk(body)["items"]
            texts_a, texts_b = [i["text"] for i in a], [i["text"] for i in b]
            gap = max([abs(x["score"] - y["score"]) for x, y in zip(a, b)] or [0.0])
            worst = max(worst, gap)
            if texts_a == texts_b and gap <= SCORE_TOLERANCE:
                same += 1
            else:
                problems.append(
                    f"query {request['json']['query_text']!r}: {texts_a[:2]} vs {texts_b[:2]}"
                )
        yforum.close()
    detail = f"{same}/{total} searches recall the same items in the same order, largest score gap {worst:.1e}"
    if problems:
        detail += "; " + "; ".join(problems[:3])
    return check(
        "equivalence_with_reference", "pass" if same == total and not problems else "fail", detail
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--out", help="write the JSON result here")
    ap.add_argument(
        "--reference", action="store_true", help="also compare with the reference server"
    )
    ap.add_argument(
        "--ollama-url", default=os.environ.get("YF_G9_LLM_URL", "http://127.0.0.1:11434")
    )
    ap.add_argument("--model", default=os.environ.get("YF_G9_EMBED_MODEL", "embeddinggemma"))
    args = ap.parse_args(argv)

    from YForum.YServer.memory_embedding import FakeEmbeddingProvider, NoEmbeddingProvider

    checks = [
        recall_check("lexical", NoEmbeddingProvider()),
        recall_check("fake_embeddings", FakeEmbeddingProvider()),
    ]
    provider, reason = ollama_provider(args.ollama_url, args.model)
    checks.append(
        recall_check("real_embeddings", provider, "" if provider else reason, criterion=True)
    )
    if args.reference:
        checks.append(reference_check())
    else:
        checks.append(check("equivalence_with_reference", "skipped", "run with --reference"))
    result = {"checks": checks}
    text = json.dumps(result, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    for c in checks:
        print(f"{c['status'].upper():8} {c['name']}: {c['detail']}")
    return 1 if any(c["status"] == "fail" for c in checks) else 0


if __name__ == "__main__":
    random.seed(0)
    raise SystemExit(main())
