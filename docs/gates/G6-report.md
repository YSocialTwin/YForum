# Rapporto del gate G6 (decide la persona)

Esito di G6: **non superato**. Controlli automatici: **FAIL**. Fase F6: livello LLM e agenti a modello linguistico. Commit `818c605` (working tree with uncommitted changes), 2026-11-05 (UTC).

Generato da `scripts/run_gate_tests.sh G6`; non si modifica a mano. G6 non è automatico: lo script valuta i criteri misurabili e non dice mai "superato"; la lettura alla cieca è della persona (protocollo in `docs/pilot.md`).

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Hash SHA-256 dei prompt resi: 200 contesti fissi uguali a quelli del riferimento (tests/golden/prompt_hashes.json) | FAIL | `/opt/miniconda3/bin/python3: No module named pytest` |
| Test portati dal riferimento (test_forum_reply_quality, test_length_enforcement, test_prompt_render_equivalence, test_prompt_store, test_protocol_tokens, test_system_message_prompting, test_langchain_autogen_compat in tests/test_llm_direct.py) | FAIL | `/opt/miniconda3/bin/python3: No module named pytest` |
| Test dell'agente a modello linguistico e dei suoi generatori (stub deterministico) | FAIL | `/opt/miniconda3/bin/python3: No module named pytest` |
| docs/parity/llm-calls.md aggiornata e con ogni punto di chiamata del riferimento | PASS | `` |
| Test della CI, parte A (marker unit e integration) | FAIL | `/opt/miniconda3/bin/python3: No module named pytest` |
| Test della CI, parte B | FAIL | `/opt/miniconda3/bin/python3: No module named pytest` |
| Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis) | FAIL | `/opt/miniconda3/bin/python3: No module named pytest` |
| Test della CI, parte C | FAIL | `/opt/miniconda3/bin/python3: No module named pytest` |
| Provenienza (hash dei file copiati, tabella) e indipendenza | FAIL | `/opt/miniconda3/bin/python3: No module named pytest` |
| Pilota YForum: 100 agenti LLM x 3 giorni, modello reale (qwen3:4b-instruct), nessuna azione rifiutata | FAIL | `RuntimeError: the server exited before it was ready` |
| Pilota riferimento: 100 agenti LLM x 3 giorni (YServerReddit + YClientReddit), stesso modello | FAIL | `ModuleNotFoundError: No module named 'vaderSentiment'` |
| Esportazione alla cieca: 20 thread YForum + 20 del riferimento, mescolati e anonimizzati, con file chiave | FAIL | `sqlite3.OperationalError: no such table: user_mgmt` |
| parity_status: nessuna rotta di una fase chiusa e rossa | FAIL | `0 routes verde, 0 non ancora` |
| Test su Ray (marker ray, un cluster alla volta): G1-G5 | FAIL | `/opt/miniconda3/bin/python3: No module named pytest` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

## Criteri di G6, uno per uno

| Criterio | Stato | Evidenza |
|---|---|---|
| Gli hash dei prompt resi coincidono con il riferimento (200 contesti fissi) | NON soddisfatto | `tests/test_prompt_equivalence.py`; un prompt diverso anche di un carattere senza deviazione approvata è no-go |
| I test portati passano | NON soddisfatto | elenco nel controllo "Test portati" |
| Il pilota (100 agenti x 3 giorni) termina senza errori | NON soddisfatto | tipo di pilota: modello reale (qwen3:4b-instruct) |
| La lettura alla cieca (20 + 20 thread) non distingue sistematicamente | **in attesa della persona** | materiale: `/tmp/g6real/runs/blind/blind_threads.md` e chiave `blind_key.json` (da aprire dopo la lettura); pilota con modello reale: sì |
| Nessuna deviazione approvata mancante | **in attesa della persona** | DV-6 DV-7 : `docs/parity/deviations.md` |

## Note

- Se il pilota è col stub, la lettura alla cieca non è significativa: va rifatta con un modello locale (`YF_G6_LLM_URL`, `YF_G6_LLM_MODEL`, vedi `docs/pilot.md`).
- Limiti dichiarati di F6 (memoria, affetto proattivo, stress, opinioni, immagini, notizie, servizio Ray/bilanciatore non collegati): `docs/parity/llm-calls.md` e `docs/parity/deviations.md`.

## Avanzamento per fase e per rotta (`scripts/parity_status.py`)

```
F6: unknown status 'in corso: codice e controlli automatici pronti, G6 in attesa della persona' (use one of da fare, in corso, fatta)
```

## Dettaglio dei fallimenti

### hashes
```
/opt/miniconda3/bin/python3: No module named pytest
```
### ported
```
/opt/miniconda3/bin/python3: No module named pytest
```
### llm_tests
```
/opt/miniconda3/bin/python3: No module named pytest
```
### ci_a
```
/opt/miniconda3/bin/python3: No module named pytest
```
### ci_b
```
/opt/miniconda3/bin/python3: No module named pytest
```
### ci_b2
```
/opt/miniconda3/bin/python3: No module named pytest
```
### ci_c
```
/opt/miniconda3/bin/python3: No module named pytest
```
### provenance
```
/opt/miniconda3/bin/python3: No module named pytest
```
### pilot_yf
```
Traceback (most recent call last):
  File "/Users/rossetti/PycharmProjects/YSocial/external/YForum/scripts/f5_run.py", line 289, in <module>
    sys.exit(main())
             ~~~~^^
  File "/Users/rossetti/PycharmProjects/YSocial/external/YForum/scripts/f5_run.py", line 272, in main
    segment = run_segment(out, state, days, args.timeout)
  File "/Users/rossetti/PycharmProjects/YSocial/external/YForum/scripts/f5_run.py", line 147, in run_segment
    wait_ready(out, server)
    ~~~~~~~~~~^^^^^^^^^^^^^
  File "/Users/rossetti/PycharmProjects/YSocial/external/YForum/scripts/f5_run.py", line 127, in wait_ready
    raise RuntimeError("the server exited before it was ready")
RuntimeError: the server exited before it was ready
```
### pilot_ref
```
  File "/Users/rossetti/PycharmProjects/YSocial/external/YForum/tools/run_baseline.py", line 83, in ensure_vader_nltk_data
    import vaderSentiment
ModuleNotFoundError: No module named 'vaderSentiment'
```
### pilot_export
```
Traceback (most recent call last):
  File "/Users/rossetti/PycharmProjects/YSocial/external/YForum/tools/pilot_export.py", line 94, in <module>
    raise SystemExit(main())
                     ~~~~^^
  File "/Users/rossetti/PycharmProjects/YSocial/external/YForum/tools/pilot_export.py", line 76, in main
    chosen = [("yforum", t) for t in pick(load_threads(Path(args.yforum_db)), args.n, rng)] + [
                                          ~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^
  File "/Users/rossetti/PycharmProjects/YSocial/external/YForum/tools/pilot_export.py", line 24, in load_threads
    names = dict(con.execute("select id, username from user_mgmt"))
                 ~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
sqlite3.OperationalError: no such table: user_mgmt
```
### parity
```
F6: unknown status 'in corso: codice e controlli automatici pronti, G6 in attesa della persona' (use one of da fare, in corso, fatta)
0 routes verde, 0 non ancora
```
### ray
```
/opt/miniconda3/bin/python3: No module named pytest
```

## Come rieseguirlo

```bash
export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>
YF_G6_STATE=/tmp/g6state scripts/run_gate_tests.sh G6
# con un modello locale:
YF_G6_LLM_URL=http://127.0.0.1:11434/v1 YF_G6_LLM_MODEL=<modello> YF_G6_TIMEOUT=3000 YF_G6_STATE=/tmp/g6real scripts/run_gate_tests.sh G6
```
