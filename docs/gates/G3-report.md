# Rapporto del gate G3 (persona)

Esito di G3: **in attesa della persona**.

Controlli automatici: **PASS**. Fase F3: servizi server e processori di azione (nucleo). Commit `a99118e`, 2026-11-04 (UTC).

Generato da `scripts/run_gate_tests.sh G3`; non si modifica a mano. G3 è un gate **della persona**: lo script raccoglie le evidenze e non decide. Un esito PASS dei controlli automatici non è un'approvazione.

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| Lint come nella CI (flake8, black, isort) | SALTATO | `strumenti di lint non installati in questo ambiente` |
| Test della CI (marker unit e integration) | PASS | `392 passed, 11 skipped, 6 deselected in 32.64s` |
| Replay delle tracce d'oro di tutte le rotte di F3 (id mappati, corpo esatto, database finale) | PASS | `18 passed in 2.15s` |
| Test portati dal riferimento (report, moderazione, messaggi di sistema, contratti dei contenuti) | PASS | `53 passed in 2.28s` |
| Test di proprieta e scrittori concorrenti (Hypothesis derandomizzato, thread in parallelo) | PASS | `8 passed in 2.52s` |
| parity_status: nessuna rotta di una fase chiusa e rossa | PASS | `Routes covered by finished phases: 9/73 (12%)` |
| Provenienza e indipendenza | PASS | `73 passed in 1.84s` |
| Scrittori su due attori Ray e regressione G1/G2 (marker ray) | PASS | `5 passed, 404 deselected in 30.87s` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

## Criteri di G3, uno per uno

| Criterio | Stato | Evidenza |
|---|---|---|
| Tutte le rotte di F3 passano il replay delle tracce d'oro | verificato dal codice | 273 passi riprodotti, 273 uguali al riferimento, 0 con deviazione dichiarata, 0 non spiegati (`scripts/golden_replay_summary.py`, `tests/test_golden_replay.py`) |
| Tutte le rotte di F3 hanno test portati o scritti | verificato dal codice | (rotte di F3, con almeno un test): 21 21, tabella per rotta in fondo; mappa in `docs/parity/route_tests.csv` |
| I test portati dal riferimento passano | verificato dal codice | riga "Test portati" sopra |
| Le deviazioni sono elencate e riviste | **APERTO, tocca alla persona** | 2 voci in `docs/parity/deviations.md`, 2 in attesa della persona |
| `parity_status` mostra "non ancora" solo per le fasi successive | verificato dal codice | rotte di fasi "da fare" non marcate "non ancora": 0 |
| Proprietà e scrittori concorrenti | verificato dal codice | riga "Test di proprieta" sopra |
| Decisioni aperte | **APERTO, tocca alla persona** | Q-22 (ultimo arco per `seq`, provvisoria A) e Q-23 (follow invertito e `username` di `/followers`, raccomandazione A) in `docs/decisions.md` |
| Approvazione di G3 | **in attesa della persona** | nessuna approvazione registrata; F4 non è iniziata |

## Note

- Test CI: `392 passed, 11 skipped, 6 deselected in 32.64s`. Test Ray: `5 passed, 404 deselected in 30.87s`.
- Se la riga di lint è SALTATO, black, isort e flake8 non erano installati dove il gate è stato eseguito.
- I test marcati `ray` restano fuori dalla CI.

## Avanzamento per fase e per rotta (`scripts/parity_status.py`)

```
Phase Status     Routes  Covered  Gate / title
F0    fatta           0        0  G0 (persona): Baseline, congelamento del riferimento, inventario
F1    fatta           7        7  G1 (automatico): Scheletro del repository e ciclo vuoto
F2    fatta           2        2  G2 (persona): Modello dati, migrazioni, configurazione
F3    in corso       21        0  G3 (persona): Servizi server e processori di azione (nucleo)
F4    da fare         4        0  G4 (automatico): Recommender di contenuti e di follow
F5    da fare         0        0  G5 (automatico): Client, popolazione, scheduler, agenti rule-based
F6    da fare         0        0  G6 (persona): Livello LLM, prompt, agenti LLM
F7    da fare         4        0  G7 (automatico): Annotazioni
F8    da fare        12        0  G8 (automatico): Interessi, opinion dynamics, stress/reward, churn, voting
F9    da fare        11        0  G9 (automatico): Memoria degli agenti e log delle decisioni
F10   da fare         7        0  G10 (automatico): Notizie (RSS) e immagini
F11   da fare         5        0  G11 (persona): Federazione e partecipanti umani
F12   da fare         0        0  G12 (persona): Integrazione con YWeb e distribuzione
F13   da fare         0        0  G13 (persona): Campagna di equivalenza, prestazioni, documentazione, release candidate
Routes covered by finished phases: 9/73 (12%)

Route                             Phase Status      Tests
/comment                          F3    in corso    test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_active_system_messages       F3    in corso    test_system_messages.py, test_golden_replay.py
/get_post                         F3    in corso    test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_post_topics                  F7    non ancora  -
/get_post_topics_name             F7    non ancora  -
/get_sentiment                    F7    non ancora  -
/get_thread_root                  F3    in corso    test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_thread_tree                  F3    in corso    test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_topics                       F7    non ancora  -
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
/post                             F3    in corso    test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/post_thread                      F3    in corso    test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/reaction                         F3    in corso    test_reaction.py, test_golden_replay.py
/read                             F4    non ancora  -
/read_mentions                    F4    non ancora  -
/report                           F3    in corso    test_report.py, test_golden_replay.py
/search                           F4    non ancora  -
/change_db                        F2    verde       test_database_service.py, test_server_database.py
/reset                            F2    verde       test_database_service.py, test_server_database.py
/shutdown                         F3    in corso    test_action_router.py, test_golden_replay.py
/comment_image                    F10   non ancora  -
/get_image_post                   F10   non ancora  -
/image_post                       F10   non ancora  -
/check_follow_relationship        F3    in corso    test_follow.py, test_golden_replay.py
/follow                           F3    in corso    test_follow.py, test_golden_replay.py
/follow_suggestions               F4    non ancora  -
/followers                        F3    in corso    test_follow.py, test_golden_replay.py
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
/churn                            F8    non ancora  -
/get_user                         F3    in corso    test_user_service.py, test_golden_replay.py
/get_user_custom_features         F8    non ancora  -
/get_user_from_post               F3    in corso    test_user_service.py, test_golden_replay.py
/get_user_id                      F3    in corso    test_user_service.py, test_golden_replay.py
/get_user_interests               F8    non ancora  -
/get_user_opinions                F8    non ancora  -
/get_username_from_post           F3    in corso    test_user_service.py, test_golden_replay.py
/get_users_opinions               F8    non ancora  -
/register                         F3    in corso    test_user_service.py, test_golden_replay.py
/set_interests                    F8    non ancora  -
/set_user_custom_features         F8    non ancora  -
/set_user_interests               F8    non ancora  -
/set_user_opinions                F8    non ancora  -
/timeline                         F3    in corso    test_user_service.py, test_golden_replay.py
/update_user                      F3    in corso    test_user_service.py, test_golden_replay.py
/user_exists                      F3    in corso    test_user_service.py, test_golden_replay.py
/federation/attention             F11   non ancora  -
/federation/destinations          F11   non ancora  -
/federation/inactive_users        F11   non ancora  -
/federation/provisioned           F11   non ancora  -
/federation/provisioned/adopted   F11   non ancora  -
/cast_preference                  F8    non ancora  -
```

## Come rieseguirlo

```bash
pip install -r requirements-dev.txt
export YFORUM_REF_ROOT=<cartella con i checkout di riferimento>   # opzionale
scripts/run_gate_tests.sh G3
```
