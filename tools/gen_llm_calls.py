#!/usr/bin/env python3
"""Writes tests/parity/llm-calls.md: every model call of the reference agent, with its prompt, parameters and reading.

    python tools/gen_llm_calls.py --reference-client ../YClientReddit [--check]

The call sites are found in ``y_client/classes/base_agent.py`` with ``ast`` (every ``AssistantAgent(...)`` and
``initiate_chat(...)``); the columns that need a reader (what the reply means, what YForum does) are in ``DETAIL`` below.
A call site of the reference that has no entry in ``DETAIL`` stops the tool, so the table cannot fall behind the code.
``--check`` fails when the file on disk differs from what would be written (used by the tests).
"""

import argparse
import ast
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "tests" / "parity" / "llm-calls.md"

IMPL = "implementata"
OUT_OF_PHASE = "fuori fase"

# function -> (prompts, parameters, how the reply is read, YForum status, YForum note)
DETAIL = {
    "select_action": (
        "sistema: `agent_roleplay_base`; handler: `handler_instructions_simple`; messaggio: `handler_action` con `actions` = candidati rimescolati e uniti da `,`",
        "`llm_config` dell'agente (temperatura base); handler senza risposta automatica; 1 turno",
        "`.replace('!','').upper()`; il primo token di protocollo (COMMENT, POST, READ, SEARCH, FOLLOW, NEWS, SHARE_LINK, SHARE_IMAGE, SHARE, CAST, IMAGE) sceglie il ramo; nessun token: niente",
        IMPL,
        "`LLMSelectActionGenerator`; metodo copiato alla lettera",
    ),
    "post": (
        "sistema: `agent_roleplay` (interessi); handler: `handler_instructions`; messaggio: `handler_post` (+ `base_agent__post__2` dal secondo post del turno, + `base_agent__post__3` e nota di novità ai tentativi successivi) + messaggi di sistema attivi + blocco di stress",
        "configurazione nuova per ogni tentativo: seme casuale, temperatura = base + 0,05 per azione di scrittura del turno (massimo 1,5), +0,2 per tentativo; fino a 3 tentativi; risposta automatica dell'handler se l'annotazione delle emozioni è accesa",
        "ultimo messaggio che non è il prompt né un'emozione; pulizia (`__clean_text`), controllo di utilizzabilità, `*` tolti, limiti di lunghezza, validazione e riparazione della struttura TITLE/body, anti-duplicato; le emozioni sono la risposta dell'handler",
        IMPL,
        "`LLMPostGenerator`; `get_sentiment` non c'è (F7): le opinioni sugli argomenti restano vuote, come nel riferimento senza sentiment",
    ),
    "_repair_structured_post_text": (
        "sistema: `agent_roleplay`; handler `PostRepair`: `handler_instructions`; messaggio: prompt di riparazione (`base_agent__repair_structured_post_text__*`)",
        "configurazione dell'agente; handler senza risposta automatica",
        "ultimo messaggio pulito; deve superare la validazione, altrimenti il post è scartato",
        IMPL,
        "metodo copiato alla lettera",
    ),
    "_rewrite_text_to_limits": (
        "sistema: `agent_roleplay_comments_share`; handler `LengthRewrite`: `handler_instructions`; messaggio: prompt di riscrittura con `mode`, `draft_text`, `max_chars`, `max_sentences`, contesto",
        "configurazione dell'agente; fino a `reply_rewrite_max_attempts` riscritture",
        "testo riscritto; se ancora fuori limite si taglia (`reply_trim_fallback_enabled`)",
        IMPL,
        "metodo copiato alla lettera",
    ),
    "comment": (
        "sistema: `agent_roleplay_comments_share`; handler: `handler_instructions`; messaggio: `handler_comment_<STILE>` (`handler_comment` se lo stile non ha prompt) con `conv` + messaggi di sistema + stress",
        "configurazione nuova (temperatura per azione di scrittura); risposta automatica dell'handler se annotazione emozioni",
        "pulizia, limiti di lunghezza, `SKIP` o testo < 3 caratteri = niente; doppioni nello stesso turno e nel thread = niente; menzione dell'autore del genitore aggiunta",
        IMPL,
        "`LLMCommentGenerator` (e il ramo COMMENT di `select_action`); recupero del contesto di memoria spento",
    ),
    "_select_comment_style": (
        "sistema: `agent_roleplay_simple`; handler `StyleSelector`: `base_agent__select_comment_style__1`; messaggio: `style_select_comment` con elenco stili rimescolato",
        "configurazione con temperatura e `max_tokens` propri dello scelta di stile; handler senza risposta automatica",
        "`_parse_choice_number`: numero 0..N; 0 = SKIP; fuori intervallo = stile di ripiego",
        IMPL,
        "metodo copiato alla lettera",
    ),
    "_select_comment_target_via_thread_browse": (
        "sistema: `agent_roleplay_comments_share`; handler: `handler_instructions_simple`; messaggio: `handler_thread_browse_decision` con finestra letta, interessi, opzioni numerate",
        "`decision_config`: temperatura bassa e `max_tokens` corto; fino a `thread_browse_max_llm_steps` passi",
        "numero: COMMENT = bersaglio (id, autore, testo, profondità, qualità), CONTINUE = altro passo, STOP o risposta non valida = nessun commento",
        IMPL,
        "metodo copiato alla lettera; la priorità per relazione (memoria) è spenta",
    ),
    "reaction": (
        "sistema: `agent_roleplay_simple`; handler: `handler_instructions_simple`; messaggio: `handler_reactions` con `post_text`",
        "`llm_config` dell'agente; handler senza risposta automatica",
        "`!` tolti, token YES (mi piace, poi valutazione di follow), NO (non mi piace, poi valutazione di unfollow), NEUTRAL o altro: niente",
        IMPL,
        "metodo copiato alla lettera; scrive `LIKE`/`DISLIKE`",
    ),
    "_decide_report_type": (
        "sistema: `agent_roleplay_simple`; handler `ModeratorHandler`: `base_agent__decide_report_type__1`; messaggio: `base_agent__decide_report_type__2` con `post_text`",
        "`llm_config` dell'agente",
        "`REPORT_TOXIC` = `toxic`, `REPORT_OFFENSIVE` = `offensive`, altro: nessuna segnalazione",
        IMPL,
        "metodo copiato alla lettera; scrive `REPORT`",
    ),
    "__evaluate_follow": (
        "sistema: `agent_roleplay_simple`; handler: `handler_instructions_simple`; messaggio: `handler_follow` con `post_text` e `action` (follow o unfollow)",
        "`llm_config` dell'agente",
        "token YES; per `follow` con probabilità 0,2 (`np.random.rand() < 0.2`), per `unfollow` sempre; poi segue o smette di seguire l'autore",
        IMPL,
        "metodo copiato alla lettera; scrive `FOLLOW`/`UNFOLLOW`",
    ),
    "_should_reciprocate_follow_event": (
        "sistema: `agent_roleplay_simple`; handler: `handler_instructions_simple`; messaggio: `base_agent__should_reciprocate_follow_event__1` con il riepilogo dell'altro agente",
        "`llm_config` dell'agente; solo se `probability_of_follow_back` > 0 e dopo il sorteggio",
        "token YES",
        IMPL,
        "metodo copiato alla lettera; `LLMClientAgent.handle_reciprocal_follow_event` applica le guardie e lo chiama",
    ),
    "cast": (
        "sistema: `agent_roleplay_simple`; handler: `handler_instructions_simple`; messaggio: `handler_cast` con `post_text`",
        "`llm_config` dell'agente",
        "`.upper()`; token RIGHT = `R`, LEFT = `D`, NONE = `U`; altro: niente",
        IMPL,
        "`LLMCastGenerator`; scrive `CAST`",
    ),
    "reply": (
        "sistema: `agent_roleplay_comments_share`; handler: `handler_instructions_simple`; messaggio: `handler_mention_action_decision` con opzioni rimescolate (REPLY solo se il turno, il raffreddamento e la profondità lo permettono)",
        "`decision_config`: temperatura 0,2, `max_tokens` 30",
        "primo intero della risposta = opzione; REPLY (commento via `comment`), UPVOTE, DOWNVOTE, IGNORE; altro = IGNORE",
        IMPL,
        "`LLMReplyGenerator`; metodo copiato alla lettera",
    ),
    "share_link": (
        "sistema: `agent_roleplay_comments_share`; handler: `handler_instructions`; messaggio: prompt di condivisione di un articolo",
        "configurazione nuova per ogni tentativo",
        "testo del post che accompagna l'articolo",
        OUT_OF_PHASE,
        "servono le notizie (F8): `select_link` risponde come il riferimento senza notizie (nessun articolo) e l'azione non fa niente",
    ),
    "_select_share_style": (
        "sistema: `agent_roleplay_simple`; handler `StyleSelector`: `base_agent__select_share_style__1`; messaggio: `style_select_share`",
        "configurazione dello stile",
        "numero di stile di condivisione",
        OUT_OF_PHASE,
        "parte della condivisione di articoli (F8)",
    ),
    "share": (
        "sistema: `agent_roleplay_comments_share`; handler: `handler_instructions`; messaggio: prompt di ripubblicazione",
        "configurazione nuova",
        "testo della ripubblicazione",
        OUT_OF_PHASE,
        "SHARE è spento nel forum (il riferimento lo filtra senza federazione)",
    ),
    "share_image": (
        "sistema: `agent_roleplay_comments_share`; handler: `handler_instructions`; messaggi: prompt immagine e di ripetizione",
        "configurazione nuova; modello visivo `llm_v`",
        "testo del post con l'immagine",
        OUT_OF_PHASE,
        "servono le immagini (F10); `llm_v_config` e `MultimodalConversableAgent`/`backend.vision` ci sono, il percorso no",
    ),
    "comment_image": (
        "sistema: `agent_roleplay_comments_share`; handler: `handler_instructions`; messaggio: prompt di commento a immagine",
        "configurazione nuova; modello visivo",
        "testo del commento",
        OUT_OF_PHASE,
        "immagini (F10)",
    ),
    "_crosspost_adapt": (
        "handler `CrosspostAdapter`: `handler_instructions_simple`",
        "`llm_config` dell'agente",
        "testo adattato alla piattaforma di destinazione",
        OUT_OF_PHASE,
        "federazione (fuori dal piano di F6): `federation.post_fields` risponde come senza federazione",
    ),
    "_crosspost_decide": (
        "handler `CrosspostDecider`: `handler_instructions_simple`",
        "`llm_config` dell'agente",
        "sì/no di pubblicazione incrociata",
        OUT_OF_PHASE,
        "federazione",
    ),
    "_annotate_stress_reward_text": (
        "sistema: prompt di annotazione stress/ricompensa",
        "`llm_config` dell'agente",
        "JSON con le variazioni di stress e ricompensa",
        OUT_OF_PHASE,
        "stress/ricompensa spento (rifiutato dalla configurazione); `_stress_prompt_block` è copiato e dà la stringa vuota senza stato",
    ),
    "_detect_dominant_view_pressure": (
        "agenti `classifier` e `driver` con prompt fissi in inglese",
        "configurazione ridotta",
        "JSON di pressione della vista dominante",
        OUT_OF_PHASE,
        "affetto proattivo spento (rifiutato dalla configurazione)",
    ),
}
MEMORY_NOTE = "memoria dell'agente (`y_memory_subsystem`): non è nello scopo di F6, spenta e rifiutata dalla configurazione; il riferimento la ha accesa di default (vedi deviazione DV-6)"
for _name in (
    "_memory_plan_reply_strategy",
    "_memory_llm_high_affect_classifier",
    "_memory_rewrite_reply_with_callback",
    "_memory_maybe_generate_reflections",
    "_memory_llm_interaction_note",
    "_memory_upsert_social_card",
    "_memory_maybe_update_thread_card",
    "_memory_maybe_update_community_digest",
):
    DETAIL[_name] = (
        "agente e handler con `handler_instructions_simple`; prompt `memory_*`/`base_agent__memory_*`",
        "configurazione ridotta (temperatura bassa)",
        "JSON o testo breve che alimenta la memoria o il prompt successivo",
        OUT_OF_PHASE,
        MEMORY_NOTE,
    )


# methods that reach the model through a helper (``_crosspost_*``, stress annotation) instead of a literal ``initiate_chat``
INDIRECT = {"_annotate_stress_reward_text", "_crosspost_adapt", "_crosspost_decide"}


def scan(reference: Path):
    """``{function: (line, number of AssistantAgent, number of initiate_chat)}`` of the reference agent."""
    path = reference / "y_client" / "classes" / "base_agent.py"
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Agent")
    found = {}
    for fn in cls.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        if fn.name in INDIRECT:
            found[fn.name] = (fn.lineno, 0, 0)
            continue
        agents = chats = 0
        for node in ast.walk(fn):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", getattr(node.func, "attr", ""))
                agents += name == "AssistantAgent"
                chats += name == "initiate_chat"
        if chats:
            found[fn.name] = (fn.lineno, agents, chats)
    return found


def render(reference: Path) -> str:
    sites = scan(reference)
    missing = sorted(set(sites) - set(DETAIL))
    stale = sorted(set(DETAIL) - set(sites))
    if missing or stale:
        raise SystemExit(
            f"call sites without an entry: {missing}; entries without a call site: {stale}"
        )
    done = sum(1 for f in sites if DETAIL[f][3] == IMPL)
    lines = [
        "# Chiamate al modello del riferimento e come YForum le fa",
        "",
        "Generato da `tools/gen_llm_calls.py` (non modificare a mano). Ogni riga è un punto del riferimento "
        "(`y_client/classes/base_agent.py`, commit congelato in `reference.md`) in cui l'agente fa una conversazione a due "
        "(`AssistantAgent` + `initiate_chat(..., max_turns=1)`). In YForum la conversazione è una chiamata diretta "
        "(`YForum/YClient/llm/direct.py`): messaggio di sistema dell'agente che risponde, messaggio dell'utente, parametri di "
        "campionamento di quell'agente, e una seconda chiamata se l'handler ha `max_consecutive_auto_reply` > 0 (stessa "
        "sequenza del riferimento, controllata da `tests/test_llm_direct.py`).",
        "",
        f"Punti di chiamata: {len(sites)}; implementati in F6: {done}; fuori fase o spenti: {len(sites) - done}. "
        "I metodi implementati sono copiati dal riferimento (`llm_agent/reference_methods.py`, `tools/extract_llm_agent.py`) "
        "e chiamano il server con `post`/`get` (`llm_agent/http_shim.py`): le letture vanno alla rotta omonima del server, le "
        "scritture diventano azioni del lotto.",
        "",
        "| Funzione (riga) | Prompt | Parametri | Come si legge la risposta | Stato in YForum | Nota |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name in sorted(sites, key=lambda f: (DETAIL[f][3] != IMPL, sites[f][0])):
        line, agents, chats = sites[name]
        prompt, params, reading, status, note = DETAIL[name]
        lines.append(
            f"| `{name}` ({line}; {agents} agenti, {chats} chat) | {prompt} | {params} | {reading} | {status} | {note} |"
        )
    lines += [
        "",
        "## Rendering dei segnaposto",
        "",
        "`__effify` del riferimento è copiato: l'agente si localizza (`prompt_store.localize`), `interest`/`interests` valgono lo "
        "stesso, la clausola delle caratteristiche personalizzate è un campo chiuso (`custom_features_clause`) e ogni prompt "
        "reso finisce con la regola contro i trattini (`base_agent__module__1`). Il rendering è `prompt_store.render`, con "
        "l'elenco chiuso di campi (uguale a YSimulator). `tests/test_prompt_equivalence.py` confronta gli SHA-256 di 200 "
        "contesti fissati con quelli del riferimento (`tests/golden/prompt_hashes.json`, generato da `tools/gen_prompt_golden.py`).",
        "",
        "## Parti del riferimento che YForum non ha in F6",
        "",
        "* memoria dell'agente, affetto proattivo, stress/ricompensa, dinamica delle opinioni, registro delle decisioni: gli "
        "interruttori sono spenti e la configurazione rifiuta di accenderli (`LLMClientAgent`); i ganci che i metodi copiati "
        "chiamano sono vuoti (`_decision_log`, `refresh_stress_reward_state`, `_memory_after_*`). Il riferimento ha la memoria "
        "accesa di default: la deviazione è `DV-6` in `deviations.md`.",
        "* rotte del server che arrivano in F7/F8 (`get_sentiment`, notizie): la shim risponde 404 con una lista vuota, che il "
        'codice del riferimento legge come "niente".',
        "* modello visivo (`llm_v`) e immagini: `llm_v_config` è nell'agente e `MultimodalConversableAgent`/`backend.vision` "
        "sono in `llm/`, ma i punti di chiamata di immagini aspettano F10.",
        "* moduli di servizio copiati da YSimulator (`LLM_interactions`, `llm_utils`: servizio Ray, vLLM, batch remoto, "
        "bilanciatore, tentativi, costi): sono nell'albero con la provenienza ma il client di F6 non li usa. Le chiamate sono "
        "sequenziali per client e vanno al trasporto OpenAI-compatibile/Ollama del riferimento (`llm/compat.py`); un server "
        "vLLM o un servizio compatibile funzionano come `servers.llm`. Il lavoro a lotti per slot è un limite dichiarato.",
        "",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference-client", required=True)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    text = render(Path(args.reference_client))
    if args.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("tests/parity/llm-calls.md is out of date", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8")
    print(f"{OUT} written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
