# Rapporto del gate G6 (decide la persona)

Esito di G6: **in attesa della persona**. Controlli automatici: **PASS**. Fase F6: livello LLM e agenti a modello linguistico. Commit `898a6f3`, 2026-11-05 (UTC).

Generato da `scripts/run_gate_tests.sh G6`; non si modifica a mano. G6 non è automatico: lo script valuta i criteri misurabili e non dice mai "superato"; la lettura alla cieca è della persona (protocollo in `docs/pilot.md`).

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Hash SHA-256 dei prompt resi: 200 contesti fissi uguali a quelli del riferimento (tests/golden/prompt_hashes.json) | PASS | `214 passed, 39 skipped in 0.76s` |
| Test portati dal riferimento (test_forum_reply_quality, test_length_enforcement, test_prompt_render_equivalence, test_prompt_store, test_protocol_tokens, test_system_message_prompting, test_langchain_autogen_compat in tests/test_llm_direct.py) | PASS | `52 passed, 39 skipped in 1.08s` |
| Test dell'agente a modello linguistico e dei suoi generatori (stub deterministico) | PASS | `59 passed in 11.96s` |
| docs/parity/llm-calls.md aggiornata e con ogni punto di chiamata del riferimento | PASS | `` |
| Test della CI, parte A (marker unit e integration) | PASS | `167 passed in 20.53s` |
| Test della CI, parte B | PASS | `569 passed, 41 skipped, 4 deselected in 24.21s` |
| Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis) | PASS | `17 passed, 46 deselected in 93.97s (0:01:33)` |
| Test della CI, parte C | PASS | `202 passed, 10 skipped, 6 deselected in 12.34s` |
| Provenienza (hash dei file copiati, tabella) e indipendenza | PASS | `117 passed in 3.26s` |
| Pilota YForum: 100 agenti LLM x 3 giorni, stub deterministico (non adatto alla lettura alla cieca), nessuna azione rifiutata | PASS | `segments: 3 rejected: 0` |
| Pilota riferimento: 100 agenti LLM x 3 giorni (YServerReddit + YClientReddit), stesso modello | PASS | `[stub_model seed=1] wall=37.1s posts=39 comments=91 reactions=114 follows=17 requests=10187 llm_calls=1387 fp=32377c9dc947` |
| Esportazione alla cieca: 20 thread YForum + 20 del riferimento, mescolati e anonimizzati, con file chiave | PASS | `40 threads, yforum: 20` |
| parity_status: nessuna rotta di una fase chiusa e rossa | PASS | `42 routes verde, 31 non ancora` |
| Test su Ray (marker ray, un cluster alla volta): G1-G5 | PASS | `9 passed, 1053 deselected in 92.09s (0:01:32)` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

## Criteri di G6, uno per uno

| Criterio | Stato | Evidenza |
|---|---|---|
| Gli hash dei prompt resi coincidono con il riferimento (200 contesti fissi) | soddisfatto | `tests/test_prompt_equivalence.py`; un prompt diverso anche di un carattere senza deviazione approvata è no-go |
| I test portati passano | soddisfatto | elenco nel controllo "Test portati" |
| Il pilota (100 agenti x 3 giorni) termina senza errori | soddisfatto | tipo di pilota: stub deterministico (non adatto alla lettura alla cieca) |
| La lettura alla cieca (20 + 20 thread) non distingue sistematicamente | **in attesa della persona** | materiale: `/tmp/g6state/runs/blind/blind_threads.md` e chiave `blind_key.json` (da aprire dopo la lettura); pilota con modello reale: no |
| Nessuna deviazione approvata mancante | **in attesa della persona** | DV-6 DV-7 : `docs/parity/deviations.md` |

## Note

- Se il pilota è col stub, la lettura alla cieca non è significativa: va rifatta con un modello locale (`YF_G6_LLM_URL`, `YF_G6_LLM_MODEL`, vedi `docs/pilot.md`).
- Limiti dichiarati di F6 (memoria, affetto proattivo, stress, opinioni, immagini, notizie, servizio Ray/bilanciatore non collegati): `docs/parity/llm-calls.md` e `docs/parity/deviations.md`.

## Avanzamento per fase e per rotta (`scripts/parity_status.py`)

```
F6: unknown status 'in corso: codice e controlli automatici pronti, G6 in attesa della persona' (use one of da fare, in corso, fatta)
```

## Come rieseguirlo

```bash
export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>
YF_G6_STATE=/tmp/g6state scripts/run_gate_tests.sh G6
# con un modello locale:
YF_G6_LLM_URL=http://127.0.0.1:11434/v1 YF_G6_LLM_MODEL=<modello> YF_G6_TIMEOUT=3000 YF_G6_STATE=/tmp/g6real scripts/run_gate_tests.sh G6
```
