# Rapporto del gate G9 (automatico)

Esito di G9: **aperto**. Controlli automatici: **PASS**. Fase F9: memoria degli agenti e registro delle decisioni. Commit `7f4883b`, 2026-11-07 (UTC).

Generato da `scripts/run_gate_tests.sh G9`; non si modifica a mano. Regola: G9 è "superato" solo se ogni criterio è stato eseguito e soddisfatto e nessuna deviazione di F9 attende la persona; se una politica di scrittura cambia l'esito è "non superato"; con confronti non eseguiti o deviazioni in attesa l'esito resta "aperto".

F9 è stata avviata su istruzione della persona (2026-11-05, "passa a F9") con G7 e G8 ancora aperti (G7: **superato**, G8: **aperto**): G9 non cambia il loro stato.

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Test portati dal riferimento (test_forum_memory_prompt_mode, test_high_affect_memory_callback, test_memory_language): modalità subtle_forum, high-affect (soglie e callback), solo segnale di voto, lingua | PASS | `13 passed, 1 skipped in 0.32s` |
| Servizio di memoria e registro delle decisioni: politiche di scrittura (soglia di partenza a freddo, filtro dei testi da impalcatura, 422), recupero semantico con ripiego lessicale, decadimento, stati pending/ready/failed, agente LLM con memoria | PASS | `34 passed in 4.18s` |
| Differenziale contro il server del riferimento: le 10 rotte /memory/* e /log/agent_decision (stati, corpi, righe scritte) | PASS | `3 passed in 2.62s` |
| Replay delle tracce d'oro delle rotte di F3, F4, F5, F8 e F9 (memoria e registro delle decisioni compresi) | PASS | `12 passed in 2.52s` |
| Scenario di memoria scriptato (scripts/memory_scenario.py): richiami uguali a quelli del riferimento (stessi elementi, stesso ordine, punteggi entro 1e-9); recall italiano/inglese misurato | PASS | `PASS     equivalence_with_reference: 36/36 searches recall the same items in the same order, largest score gap 0.0e+00` |
| Test dello scenario (logica del criterio italiano >= 80% inglese con un fornitore che stia al posto del modello) | PASS | `4 passed in 2.89s` |
| G6 ancora vero: hash dei prompt resi uguali a quelli del riferimento (tests/golden/prompt_hashes.json) | PASS | `214 passed, 39 skipped in 0.31s` |
| Test della CI, parte A (marker unit e integration) | PASS | `272 passed, 3 skipped in 117.19s (0:01:57)` |
| Test della CI, parte B | PASS | `941 passed, 42 skipped, 4 deselected in 144.51s (0:02:24)` |
| Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis) | PASS | `17 passed, 46 deselected in 97.55s (0:01:37)` |
| Test della CI, parte C | PASS | `265 passed, 10 skipped, 6 deselected in 13.58s` |
| Provenienza (hash dei file copiati, tabella) e indipendenza | PASS | `200 passed in 21.42s` |
| G6 ancora vero: hash dei prompt resi uguali a quelli del riferimento (tests/golden/prompt_hashes.json) | PASS | `214 passed, 39 skipped in 0.31s` |
| Provenienza (hash dei file copiati, tabella) e indipendenza | PASS | `200 passed in 21.42s` |
| Pilota YForum (stub): 100 agenti LLM x 3 giorni con memoria, affetto proattivo e registro delle decisioni accesi (come nel riferimento), nessuna azione rifiutata | PASS | `segments: 3 rejected: 0` |
| Tabelle di memoria del pilota: eventi, elementi e schede validi, riferimenti esistenti, round interi, soglia di partenza a freddo | PASS | `ok     embedding status is pending, ready or failed: 0 other` |
| parity_status: nessuna rotta di una fase chiusa e rossa | PASS | `42 routes verde, 0 non ancora` |
| Test su Ray (marker ray, un cluster alla volta): G1-G9 | PASS | `9 passed, 1 skipped, 1596 deselected in 131.36s (0:02:11)` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

## Criteri di G9, uno per uno

| Criterio | Stato | Evidenza |
|---|---|---|
| Test portati passano (subtle_forum, high-affect con soglie e callback, solo segnale di voto, lingua) | soddisfatto | `tests/test_forum_memory_prompt_mode.py`, `tests/test_high_affect_memory_callback.py`, `tests/test_memory_language.py` |
| Politiche di scrittura conservate (soglia a freddo, filtro impalcature con 422, importanza) e di recupero (semantico con ripiego lessicale, decadimento per round, memory_brief) | soddisfatto e soddisfatto | `tests/test_memory_service.py`, `tests/test_memory_differential.py` |
| Le 10 rotte /memory/* e /log/agent_decision: replay d'oro, differenziale, righe in route_tests.csv | soddisfatto e soddisfatto | `docs/parity/route_tests.csv` |
| Scenario scriptato: richiami equivalenti al riferimento entro soglia (stessi elementi e ordine, punteggi 1e-9) | non eseguito | non eseguito |
| Recall in italiano almeno l'80% di quello in inglese **con il modello reale** | non eseguito | non eseguito |
| Recall italiano/inglese con il solo ripiego lessicale e col fornitore finto (informativi: non multilingui) | informativo | lessicale: non eseguito; finto: non eseguito |
| Pilota con memoria accesa: nessuna azione rifiutata, tabelle valide | soddisfatto e soddisfatto | `scripts/memory_pilot_check.py` |
| G6 ancora vero: hash dei prompt uguali a quelli del riferimento | soddisfatto | `tests/test_prompt_equivalence.py` |
| Nessuna deviazione di F9 in attesa | **in attesa della persona** | DV-12 DV-13 DV-14 : `docs/parity/deviations.md` |

## Che cosa è stato eseguito e che cosa no

- Eseguito qui: tutto ciò che è nella tabella dei controlli con esito PASS.
- Non eseguito o saltato: recall con il modello reale (Ollama + embeddinggemma): non eseguito; equivalenza con il riferimento: non eseguito; test di yclient_memory saltati (pacchetto assente);
- Il fornitore finto (`FakeEmbeddingProvider`, parole raggruppate con una funzione hash) serve ai test e non è multilingue: con esso gira solo il confronto di ripiego lessicale (informativo); il criterio italiano >= 80% inglese si giudica soltanto con `embeddinggemma` reale.
- `yclient_memory` (dipendenza dichiarata, `requirements-memory.txt`) è usato, non copiato; senza di esso i test che lo richiedono sono SALTATI.

## Note

- DV-6 (approvata) è chiusa da F9: la configurazione non rifiuta più memoria, affetto proattivo e registro delle decisioni; l'agente usa i metodi del riferimento con i suoi valori predefiniti (tutti e tre accesi; `memory_prompt_mode` subtle_forum nel file di esempio del riferimento). Con tutto acceso l'agente di YForum si comporta come quello del riferimento anche nella simulazione di baseline e nel pilota.
- Scritture della memoria e registro delle decisioni sono azioni del batch (`MEMORY_WRITE`, `DECISION_LOG`); le letture (`/memory/search`, `get_context`, `community/get`, `events_recent`) vanno sul collegamento. Una lettura nello stesso passo non vede le scritture dello stesso passo (DV-14).
- Rollback per rotta: `agents.memory_enabled`, `agents.decision_logging_enabled`, `agents.proactive_affect_enabled` (client); lato server `memory_reference_get_context_500` (comportamento del riferimento di get_context) e `memory_indexer`.

## Avanzamento per fase e per rotta (`scripts/parity_status.py`)

```
Phase Status     Routes  Covered  Gate / title
F0    fatta           0        0  G0 (persona): Baseline, congelamento del riferimento, inventario
F1    fatta           7        7  G1 (automatico): Scheletro del repository e ciclo vuoto
F2    fatta           2        2  G2 (persona): Modello dati, migrazioni, configurazione
F3    fatta          21       21  G3 (persona): Servizi server e processori di azione (nucleo)
F4    fatta           4        4  G4 (automatico): Recommender di contenuti e di follow
F5    fatta           8        8  G5 (automatico): Client, popolazione, scheduler, agenti rule-based
F6    fatta           0        0  G6 (persona): Livello LLM, prompt, agenti LLM
F7    in corso        1        0  G7 (automatico): Annotazioni
F8    in corso        7        0  G8 (automatico): Interessi, opinion dynamics, stress/reward, churn, voting
F9    in corso       11        0  G9 (automatico): Memoria degli agenti e log delle decisioni
F10   in corso        7        0  G10 (automatico): Notizie (RSS) e immagini
F11   in corso        5        0  G11 (persona): Federazione e partecipanti umani
F12   da fare         0        0  G12 (persona): Integrazione con YWeb e distribuzione
F13   da fare         0        0  G13 (persona): Campagna di equivalenza, prestazioni, documentazione, release candidate
Routes covered by finished phases: 42/73 (58%)

Route                             Phase Status      Tests
/comment                          F3    verde       test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_active_system_messages       F3    verde       test_system_messages.py, test_golden_replay.py
/get_post                         F3    verde       test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_post_topics                  F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/get_post_topics_name             F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/get_sentiment                    F7    in corso    test_annotation_differential.py
/get_thread_root                  F3    verde       test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_thread_tree                  F3    verde       test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_topics                       F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/log/agent_decision               F9    in corso    test_memory_service.py, test_memory_differential.py, test_golden_replay.py
/memory/community/get             F9    in corso    test_memory_service.py, test_memory_differential.py, test_golden_replay.py
/memory/community/update          F9    in corso    test_memory_service.py, test_memory_differential.py, test_golden_replay.py
/memory/event                     F9    in corso    test_memory_service.py, test_memory_differential.py, test_golden_replay.py
/memory/events_recent             F9    in corso    test_memory_service.py, test_memory_differential.py, test_golden_replay.py
/memory/get_context               F9    in corso    test_memory_service.py, test_memory_differential.py, test_golden_replay.py
/memory/item/upsert               F9    in corso    test_memory_service.py, test_memory_differential.py, test_golden_replay.py
/memory/reset                     F9    in corso    test_memory_service.py, test_memory_differential.py, test_golden_replay.py
/memory/search                    F9    in corso    test_memory_service.py, test_memory_differential.py, test_golden_replay.py
/memory/social/upsert             F9    in corso    test_memory_service.py, test_memory_differential.py, test_golden_replay.py
/memory/thread/upsert             F9    in corso    test_memory_service.py, test_memory_differential.py, test_golden_replay.py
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
/comment_image                    F10   in corso    test_news_service.py, test_news_differential.py, test_golden_replay.py
/get_image_post                   F10   in corso    test_news_service.py, test_news_differential.py, test_golden_replay.py
/image_post                       F10   in corso    test_news_service.py, test_news_differential.py, test_golden_replay.py
/check_follow_relationship        F3    verde       test_follow.py, test_golden_replay.py
/follow                           F3    verde       test_follow.py, test_golden_replay.py
/follow_suggestions               F4    verde       test_recsys_follow.py, test_recsys_differential.py, test_golden_replay.py
/followers                        F3    verde       test_follow.py, test_golden_replay.py
/get_article                      F10   in corso    test_news_service.py, test_news_differential.py, test_golden_replay.py
/get_article_by_title             F10   in corso    test_news_service.py, test_news_differential.py, test_golden_replay.py
/news                             F10   in corso    test_news_service.py, test_news_differential.py, test_golden_replay.py
/share                            F10   in corso    test_news_service.py, test_news_differential.py, test_golden_replay.py
/get_stress_reward                F8    in corso    test_opinion_differential.py, test_golden_replay.py, test_stress_reward_routes.py
/set_stress_reward_variations     F8    in corso    test_opinion_differential.py, test_golden_replay.py, test_stress_reward_routes.py
/complete_client                  F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/current_time                     F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/deregister_client                F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/heartbeat                        F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/register_client                  F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/submit_round                     F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/update_time                      F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/churn                            F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/get_user                         F3    verde       test_user_service.py, test_golden_replay.py
/get_user_custom_features         F8    in corso    test_opinion_differential.py, test_golden_replay.py, test_opinion_dynamics.py
/get_user_from_post               F3    verde       test_user_service.py, test_golden_replay.py
/get_user_id                      F3    verde       test_user_service.py, test_golden_replay.py
/get_user_interests               F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/get_user_opinions                F8    in corso    test_opinion_differential.py, test_golden_replay.py, test_opinion_dynamics.py
/get_username_from_post           F3    verde       test_user_service.py, test_golden_replay.py
/get_users_opinions               F8    in corso    test_opinion_differential.py, test_golden_replay.py, test_opinion_dynamics.py
/register                         F3    verde       test_user_service.py, test_golden_replay.py
/set_interests                    F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/set_user_custom_features         F8    in corso    test_opinion_differential.py, test_golden_replay.py, test_opinion_dynamics.py
/set_user_interests               F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/set_user_opinions                F8    in corso    test_opinion_differential.py, test_golden_replay.py, test_opinion_dynamics.py
/timeline                         F3    verde       test_user_service.py, test_golden_replay.py
/update_user                      F3    verde       test_user_service.py, test_golden_replay.py
/user_exists                      F3    verde       test_user_service.py, test_golden_replay.py
/federation/attention             F11   in corso    test_federation_bus.py, test_federation_differential.py, test_client_federation.py
/federation/destinations          F11   in corso    test_federation_bus.py, test_federation_differential.py, test_client_federation.py
/federation/inactive_users        F11   in corso    test_federation_bus.py, test_federation_differential.py, test_client_federation.py
/federation/provisioned           F11   in corso    test_federation_bus.py, test_federation_differential.py, test_client_federation.py
/federation/provisioned/adopted   F11   in corso    test_federation_bus.py, test_federation_differential.py, test_client_federation.py
/cast_preference                  F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
```

## Come rieseguirlo (sul Mac della persona, con yclient_memory e Ollama)

```bash
git pull
pip install -r requirements-memory.txt ollama   # yclient-memory e il client di Ollama
ollama pull embeddinggemma                       # il modello degli embedding
export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>
rm -rf /tmp/g9state
YF_G9_LLM_URL=http://127.0.0.1:11434 YF_G9_STATE=/tmp/g9state scripts/run_gate_tests.sh G9
```
