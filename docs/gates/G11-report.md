# Rapporto del gate G11 (della persona)

Esito di G11: **in attesa della persona**. Controlli automatici: **PASS**. Fase F11: federazione e partecipanti umani. Commit `918d182`, 2026-11-05 (UTC).

Generato da `scripts/run_gate_tests.sh G11`; non si modifica a mano. G11 è il gate della persona: lo script valuta i criteri automatici e non dice mai "superato", che è la parola della persona dopo aver rivisto il gateway (superficie di sicurezza, `docs/gates/G11-security-review.md`). Se un umano può impostare un campo riservato agli agenti, o un controllo automatico fallisce, l'esito è "non superato".

F11 è stata avviata su istruzione della persona (2026-11-05) con G7, G8, G9 e G10 ancora aperti (G7: **aperto**, G8: **aperto**, G9: **aperto**, G10: **aperto**): G11 non cambia il loro stato.

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| SDK ysocial_federation (opzionale) | PASS | `presente` |
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Test di federazione portati (12 file: server, client, gateway; si saltano senza SDK) | PASS | `176 passed in 7.21s` |
| Differenziale contro il server del riferimento: le cinque rotte /federation/* (risposte e stato) | PASS | `1 passed in 1.41s` |
| Accettazione di docs/human-gateway.md: ciò che il documento promette è ciò che il gateway fa (HTTP e modalità offline) | PASS | `7 passed in 8.10s` |
| Un umano e un agente eseguono la stessa azione e ottengono lo stesso effetto sul database | PASS | `4 passed in 1.14s` |
| Matrice di sicurezza del gateway: nessun campo riservato agli agenti può essere impostato da un umano (gateway e server, con hypothesis) | PASS | `47 passed in 64.18s (0:01:04)` |
| G6 ancora vero: hash dei prompt resi uguali a quelli del riferimento (tests/golden/prompt_hashes.json) | PASS | `214 passed, 39 skipped in 0.65s` |
| Replay delle tracce d'oro delle rotte delle fasi precedenti (federazione spenta: nessun cambiamento, INV-01) | PASS | `12 passed in 2.88s` |
| World Simulation di due piattaforme (YForum + YSimulator, 100 agenti, 3 giorni, stub): conclude, cross-post nelle due direzioni, nessuna violazione INV-02/04/05 | PASS | `world run passed: forum->hpc 34, hpc->forum 6 cross-posts carried; materialised forum 6, hpc 34` |
| Test della CI, parte A (marker unit e integration) | PASS | `269 passed in 51.98s` |
| Test della CI, parte B | PASS | `938 passed, 41 skipped, 4 deselected in 137.71s (0:02:17)` |
| Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis) | PASS | `17 passed, 46 deselected in 90.79s (0:01:30)` |
| Test della CI, parte C | PASS | `236 passed, 10 skipped, 6 deselected in 17.94s` |
| Provenienza (hash dei file copiati, tabella) e indipendenza (l'SDK resta opzionale) | PASS | `200 passed in 13.65s` |
| parity_status: nessuna rotta di una fase chiusa e rossa | PASS | `42 routes verde, 0 non ancora` |
| Test su Ray (marker ray, un cluster alla volta): G1-G11 | PASS | `9 passed, 1558 deselected in 95.33s (0:01:35)` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

## Criteri di G11, uno per uno

| Criterio | Stato | Evidenza |
|---|---|---|
| I test portati passano (12 file di federazione) | soddisfatto | `tests/test_federation_*.py`, `tests/test_client_federation*.py`, `tests/test_client_web_federation.py` |
| Le cinque rotte /federation/* rispondono come il riferimento | soddisfatto | `tests/test_federation_differential.py`, `docs/parity/golden-exclusions.md` |
| Un umano e un agente ottengono lo stesso effetto sul database | soddisfatto | `tests/test_human_agent_parity.py` |
| A server fermo il gateway offline applica le stesse regole | soddisfatto | `tests/test_human_gateway_acceptance.py`, `run_offline_gateway.py` |
| Nessun umano può impostare un campo riservato agli agenti (No-go altrimenti) | soddisfatto | `tests/test_human_gateway_security.py`, `docs/gates/G11-security-review.md` |
| La corsa in World Simulation conclude (forum + YSimulator, 100 agenti, 3 giorni, cross-post nelle due direzioni) | soddisfatto | `scripts/federation_world_run.py`; cartella delle esecuzioni (`YF_G11_RUNS`, di norma `$YF_G11_STATE/runs`) |
| G6 ancora vero: hash dei prompt uguali a quelli del riferimento | soddisfatto | `tests/test_prompt_equivalence.py` |
| Federazione spenta: nessun cambiamento (INV-01) | soddisfatto | `tests/test_golden_replay.py`, `tests/test_independence.py` |
| La persona ha rivisto il gateway (superficie di sicurezza) | **in attesa della persona** | `docs/gates/G11-security-review.md`: azioni, campi ammessi e riservati, limiti, identità, matrice di prova, domande aperte |
| Nessuna deviazione di F11 in attesa | **in attesa della persona** | DV-18 DV-19 DV-20 DV-21 : `docs/parity/deviations.md` |

## Che cosa è stato eseguito e che cosa no

- SDK `ysocial_federation`: **yes**; checkout di YSimulator: **yes**. Senza l'SDK il runtime funziona e i test di federazione si saltano (come nel riferimento): il gate lo segnala e i criteri che ne dipendono restano "NON eseguito".
- La corsa di World Simulation usa agenti a regole (nessun modello, nessuna rete), lo SDK nel suo commit congelato e YSimulator al commit congelato; dura circa 25 secondi, quindi non ha segmenti e una corsa interrotta non si riprende (`scripts/federation_world_run.py`).
- Non è eseguito: un pilota con modello linguistico reale in federazione, né con YDating come seconda piattaforma.

## Note

- Federazione e partecipazione umana sono dietro configurazione (`server.federation.enabled`, `server.human.enabled`), spente di default: spente, YForum è un forum singolo (nessuna chiamata, nessun sorteggio).
- Il gateway umano ha due trasporti (HTTP su loopback con token; offline con il server fermo) e un solo insieme di regole: i campi ammessi per azione, 4.000 caratteri, 20 azioni per richiesta, token bucket; il server li verifica di nuovo.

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

## Come rieseguirlo

```bash
git pull
export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit, YSimulator e YFederation>
pip install redis   # richiesto da YSimulator per la corsa di World Simulation
scripts/run_gate_tests.sh G11
```
