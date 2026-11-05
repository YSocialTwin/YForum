# Rapporto del gate G6 (decide la persona)

Esito di G6: **in attesa della persona**. Controlli automatici: **PASS**. Fase F6: livello LLM e agenti a modello linguistico. Commit `506a3c9`, 2026-11-05 (UTC).

Generato da `scripts/run_gate_tests.sh G6`; non si modifica a mano. G6 non è automatico: lo script valuta i criteri misurabili e non dice mai "superato"; la lettura alla cieca è della persona (protocollo in `docs/pilot.md`).

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Hash SHA-256 dei prompt resi: 200 contesti fissi uguali a quelli del riferimento (tests/golden/prompt_hashes.json) | PASS | `214 passed, 39 skipped in 0.32s` |
| Test portati dal riferimento (test_forum_reply_quality, test_length_enforcement, test_prompt_render_equivalence, test_prompt_store, test_protocol_tokens, test_system_message_prompting, test_langchain_autogen_compat in tests/test_llm_direct.py) | PASS | `52 passed, 39 skipped in 0.49s` |
| Test dell'agente a modello linguistico e dei suoi generatori (stub deterministico) | PASS | `59 passed in 8.26s` |
| docs/parity/llm-calls.md aggiornata e con ogni punto di chiamata del riferimento | PASS | `` |
| Test della CI, parte A (marker unit e integration) | PASS | `165 passed, 2 skipped in 12.81s` |
| Test della CI, parte B | PASS | `576 passed, 41 skipped, 4 deselected in 21.31s` |
| Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis) | PASS | `17 passed, 46 deselected in 90.16s (0:01:30)` |
| Test della CI, parte C | PASS | `202 passed, 10 skipped, 6 deselected in 11.31s` |
| Provenienza (hash dei file copiati, tabella) e indipendenza | PASS | `117 passed in 3.05s` |
| Pilota YForum: 100 agenti LLM x 3 giorni, modello reale (qwen3:4b-instruct), nessuna azione rifiutata | PASS | `segments: 3 rejected: 0` |
| Pilota riferimento: 100 agenti LLM x 3 giorni (YServerReddit + YClientReddit), stesso modello | PASS | `[stub_model seed=1] wall=2265.0s posts=22 comments=75 reactions=100 follows=9 requests=9927 llm_calls=0 fp=3f2bc151d198` |
| Esportazione alla cieca: 20 thread YForum + 20 del riferimento, mescolati e anonimizzati, con file chiave | PASS | `40 threads, yforum: 20` |
| parity_status: nessuna rotta di una fase chiusa e rossa | PASS | `42 routes verde, 31 non ancora` |
| Test su Ray (marker ray, un cluster alla volta): G1-G5 | PASS | `9 passed, 1060 deselected in 125.64s (0:02:05)` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

## Criteri di G6, uno per uno

| Criterio | Stato | Evidenza |
|---|---|---|
| Gli hash dei prompt resi coincidono con il riferimento (200 contesti fissi) | soddisfatto | `tests/test_prompt_equivalence.py`; un prompt diverso anche di un carattere senza deviazione approvata è no-go |
| I test portati passano | soddisfatto | elenco nel controllo "Test portati" |
| Il pilota (100 agenti x 3 giorni) termina senza errori | soddisfatto | tipo di pilota: modello reale (qwen3:4b-instruct) |
| La lettura alla cieca (20 + 20 thread) non distingue sistematicamente | **in attesa della persona** | materiale: `blind/blind_threads.md` e chiave `blind/blind_key.json` nella cartella delle esecuzioni (`YF_G6_RUNS`, di norma `$YF_G6_STATE/runs`) (da aprire dopo la lettura); pilota con modello reale: sì |
| Nessuna deviazione approvata mancante | **in attesa della persona** | DV-6 DV-7 : `docs/parity/deviations.md` |

## Note

- Se il pilota è col stub, la lettura alla cieca non è significativa: va rifatta con un modello locale (`YF_G6_LLM_URL`, `YF_G6_LLM_MODEL`, vedi `docs/pilot.md`).
- Limiti dichiarati di F6 (memoria, affetto proattivo, stress, opinioni, immagini, notizie, servizio Ray/bilanciatore non collegati): `docs/parity/llm-calls.md` e `docs/parity/deviations.md`.

## Avanzamento per fase e per rotta (`scripts/parity_status.py`)

```
Phase Status     Routes  Covered  Gate / title
F0    fatta           0        0  G0 (persona): Baseline, congelamento del riferimento, inventario
F1    fatta           7        7  G1 (automatico): Scheletro del repository e ciclo vuoto
F2    fatta           2        2  G2 (persona): Modello dati, migrazioni, configurazione
F3    fatta          21       21  G3 (persona): Servizi server e processori di azione (nucleo)
F4    fatta           4        4  G4 (automatico): Recommender di contenuti e di follow
F5    fatta           8        8  G5 (automatico): Client, popolazione, scheduler, agenti rule-based
F6    in corso        0        0  G6 (persona): Livello LLM, prompt, agenti LLM
F7    da fare         1        0  G7 (automatico): Annotazioni
F8    da fare         7        0  G8 (automatico): Interessi, opinion dynamics, stress/reward, churn, voting
F9    da fare        11        0  G9 (automatico): Memoria degli agenti e log delle decisioni
F10   da fare         7        0  G10 (automatico): Notizie (RSS) e immagini
F11   da fare         5        0  G11 (persona): Federazione e partecipanti umani
F12   da fare         0        0  G12 (persona): Integrazione con YWeb e distribuzione
F13   da fare         0        0  G13 (persona): Campagna di equivalenza, prestazioni, documentazione, release candidate
Routes covered by finished phases: 42/73 (58%)

Route                             Phase Status      Tests
/comment                          F3    verde       test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_active_system_messages       F3    verde       test_system_messages.py, test_golden_replay.py
/get_post                         F3    verde       test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_post_topics                  F5    verde       test_interest_service.py
/get_post_topics_name             F5    verde       test_interest_service.py
/get_sentiment                    F7    non ancora  -
/get_thread_root                  F3    verde       test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_thread_tree                  F3    verde       test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_topics                       F5    verde       test_interest_service.py
/log/agent_decision               F9    non ancora  -
/memory/community/get             F9    non ancora  -
/memory/community/update          F9    non ancora  -
/memory/event                     F9    non ancora  -
/memory/events_recent             F9    non ancora  -
/memory/get_context               F9    non ancora  -
/memory/item/upsert               F9    non ancora  -
/memory/reset                     F9    non ancora  -
/memory/search                    F9    non ancora  -
/memory/social/upsert             F9    non ancora  -
/memory/thread/upsert             F9    non ancora  -
/post                             F3    verde       test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/post_thread                      F3    verde       test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/reaction                         F3    verde       test_reaction.py, test_golden_replay.py
/read                             F4    verde       test_recsys_read.py, test_recsys_followers.py, test_recsys_ranked.py, test_recsys_interests.py, test_recsys_similar.py, test_recsys_cache.py, test_recsys_differential.py, test_golden_replay.py
/read_mentions                    F4    verde       test_recsys_search_mentions.py, test_recsys_differential.py, test_golden_replay.py
/report                           F3    verde       test_report.py, test_golden_replay.py
/search                           F4    verde       test_recsys_search_mentions.py, test_recsys_differential.py, test_golden_replay.py
/change_db                        F2    verde       test_database_service.py, test_server_database.py
/reset                            F2    verde       test_database_service.py, test_server_database.py
/shutdown                         F3    verde       test_action_router.py, test_golden_replay.py
/comment_image                    F10   non ancora  -
/get_image_post                   F10   non ancora  -
/image_post                       F10   non ancora  -
/check_follow_relationship        F3    verde       test_follow.py, test_golden_replay.py
/follow                           F3    verde       test_follow.py, test_golden_replay.py
/follow_suggestions               F4    verde       test_recsys_follow.py, test_recsys_differential.py, test_golden_replay.py
/followers                        F3    verde       test_follow.py, test_golden_replay.py
/get_article                      F10   non ancora  -
/get_article_by_title             F10   non ancora  -
/news                             F10   non ancora  -
/share                            F10   non ancora  -
/get_stress_reward                F8    non ancora  -
/set_stress_reward_variations     F8    non ancora  -
/complete_client                  F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/current_time                     F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/deregister_client                F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/heartbeat                        F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/register_client                  F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/submit_round                     F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/update_time                      F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/churn                            F5    verde       test_interest_service.py
/get_user                         F3    verde       test_user_service.py, test_golden_replay.py
/get_user_custom_features         F8    non ancora  -
/get_user_from_post               F3    verde       test_user_service.py, test_golden_replay.py
/get_user_id                      F3    verde       test_user_service.py, test_golden_replay.py
/get_user_interests               F5    verde       test_interest_service.py
/get_user_opinions                F8    non ancora  -
/get_username_from_post           F3    verde       test_user_service.py, test_golden_replay.py
/get_users_opinions               F8    non ancora  -
/register                         F3    verde       test_user_service.py, test_golden_replay.py
/set_interests                    F5    verde       test_interest_service.py
/set_user_custom_features         F8    non ancora  -
/set_user_interests               F5    verde       test_interest_service.py
/set_user_opinions                F8    non ancora  -
/timeline                         F3    verde       test_user_service.py, test_golden_replay.py
/update_user                      F3    verde       test_user_service.py, test_golden_replay.py
/user_exists                      F3    verde       test_user_service.py, test_golden_replay.py
/federation/attention             F11   non ancora  -
/federation/destinations          F11   non ancora  -
/federation/inactive_users        F11   non ancora  -
/federation/provisioned           F11   non ancora  -
/federation/provisioned/adopted   F11   non ancora  -
/cast_preference                  F5    verde       test_interest_service.py
```

## Come rieseguirlo

```bash
export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>
YF_G6_STATE=/tmp/g6state scripts/run_gate_tests.sh G6
# con un modello locale:
YF_G6_LLM_URL=http://127.0.0.1:11434/v1 YF_G6_LLM_MODEL=<modello> YF_G6_TIMEOUT=3000 YF_G6_STATE=/tmp/g6real scripts/run_gate_tests.sh G6
```
