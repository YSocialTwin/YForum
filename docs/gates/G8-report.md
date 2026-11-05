# Rapporto del gate G8 (automatico)

Esito di G8: **aperto**. Controlli automatici: **PASS**. Fase F8: interessi, opinion dynamics, stress/reward, churn, voto. Commit `3701d35`, 2026-11-05 (UTC).

Generato da `scripts/run_gate_tests.sh G8`; non si modifica a mano. Regola: G8 è "superato" solo se ogni criterio è stato eseguito e soddisfatto e nessuna deviazione di F8 attende la persona; se una formula differisce l'esito è "non superato"; con deviazioni in attesa l'esito resta "aperto".

F8 è stata avviata su istruzione della persona (2026-11-05, "parti con G8") con G7 ancora aperto (stato di G7 nel suo rapporto: **aperto**; toxicity_model non eseguito; DV-8 e Q-39 in attesa): G8 non cambia lo stato di G7.

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Formule uguali al riferimento: hash AST di ogni metodo di StressRewardSystem, tabella degli eventi, bounded_confidence, shift_class; valori su una griglia di ingressi; sensibilità ai 3 valori per evento (Q-40) | PASS | `6 passed in 0.62s` |
| Traiettorie di opinioni e di stress/reward dell'agente uguali a quelle dell'agente del riferimento (stesse interazioni, server simulato) | PASS | `5 passed in 0.50s` |
| Test portati dal riferimento (test_opinion_dynamics client e server, test_stress_reward_pipeline, test_stress_reward_routes, test_forum_opinion_topic_fallback) | PASS | `25 passed in 0.98s` |
| Differenziale contro il server del riferimento: opinioni, caratteristiche personalizzate, stress/reward, interessi, churn, voto | PASS | `4 passed in 4.90s` |
| Replay delle tracce d'oro delle rotte di F5 e F8 | PASS | `12 passed in 2.48s` |
| Voto: generatore cast, router e client intero con cast acceso | PASS | `12 passed in 1.92s` |
| Test della CI, parte A (marker unit e integration) | PASS | `175 passed in 47.42s` |
| Test della CI, parte B | PASS | `649 passed, 42 skipped, 4 deselected in 30.75s` |
| Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis) | PASS | `17 passed, 46 deselected in 92.49s (0:01:32)` |
| Test della CI, parte C | PASS | `236 passed, 10 skipped, 6 deselected in 13.36s` |
| Provenienza (hash dei file copiati, tabella) e indipendenza | PASS | `139 passed in 3.30s` |
| G6 ancora vero: hash dei prompt resi uguali a quelli del riferimento (tests/golden/prompt_hashes.json) | PASS | `214 passed, 39 skipped in 0.65s` |
| Pilota YForum (stub): 100 agenti LLM x 3 giorni con stress/reward, churn e opinioni accesi, nessuna azione rifiutata | PASS | `segments: 3 rejected: 0` |
| Tabelle di F8 del pilota: opinioni, variazioni e aggregati validi, riferimenti esistenti, left_on è un round | PASS | `rows: opinions=599, variations=260, aggregates=522, left=3` |
| parity_status: nessuna rotta di una fase chiusa e rossa | PASS | `42 routes verde, 30 non ancora` |
| Test su Ray (marker ray, un cluster alla volta): G1-G7 | PASS | `9 passed, 1176 deselected in 92.58s (0:01:32)` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

## Criteri di G8, uno per uno

| Criterio | Stato | Evidenza |
|---|---|---|
| Formule uguali al riferimento per hash (AST di ogni metodo) e per valori su una griglia di ingressi | soddisfatto | `tests/test_stress_opinion_parity.py` |
| Sensibilità ai "3 valori per evento" uguale al riferimento (1e-12; lettura letterale, Q-40) | soddisfatto | `docs/decisions.md` Q-40, `tests/test_stress_opinion_parity.py` |
| Traiettorie di opinioni e di stress/ricompensa equivalenti al riferimento (stub, livello 6) | soddisfatto | `tests/test_opinion_trajectory_parity.py` |
| Test portati passano | soddisfatto | elenco nel controllo "Test portati" |
| Rotte di F8: replay d'oro, differenziale contro il server del riferimento, righe in route_tests.csv | soddisfatto e replay soddisfatto | `docs/parity/route_tests.csv` |
| Voto: cast attivo da un capo all'altro | soddisfatto | `tests/test_llm_gen_cast.py` |
| Tutto spento per impostazione predefinita; hash dei prompt di G6 ancora uguali | soddisfatto | `tests/test_prompt_equivalence.py` |
| Pilota con i moduli accesi: nessuna azione rifiutata, tabelle valide | soddisfatto e soddisfatto | `scripts/affect_pilot_check.py` |
| Nessuna deviazione di F8 in attesa | **in attesa della persona** | DV-9 DV-11 : `docs/parity/deviations.md` |

## Note

- DV-6 (approvata): le parti stress/ricompensa e opinioni sono chiuse da F8 (il rifiuto in configurazione è tolto); memoria e registro delle decisioni restano per F9.
- Rollback per modulo: `stress_reward.enabled`, `stress_reward.system.churn.enabled`, `opinion_dynamics.enabled`, il peso di `cast` in `actions_likelihood`; tutti spenti per impostazione predefinita.
- Il pilota del riferimento con stress/opinioni non è rieseguito: l'equivalenza delle traiettorie è verificata con lo stesso agente del riferimento caricato in test (`tests/test_opinion_trajectory_parity.py`).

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
/get_post_topics                  F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/get_post_topics_name             F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/get_sentiment                    F7    in corso    test_annotation_differential.py
/get_thread_root                  F3    verde       test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_thread_tree                  F3    verde       test_post_service.py, test_forum_content_contracts.py, test_thread_properties.py, test_concurrent_writers.py, test_golden_replay.py
/get_topics                       F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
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
/get_stress_reward                F8    non ancora  test_opinion_differential.py, test_golden_replay.py, test_stress_reward_routes.py
/set_stress_reward_variations     F8    non ancora  test_opinion_differential.py, test_golden_replay.py, test_stress_reward_routes.py
/complete_client                  F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/current_time                     F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/deregister_client                F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/heartbeat                        F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/register_client                  F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/submit_round                     F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/update_time                      F1    verde       test_sync_barrier.py, test_server.py, test_coordination.py
/churn                            F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/get_user                         F3    verde       test_user_service.py, test_golden_replay.py
/get_user_custom_features         F8    non ancora  test_opinion_differential.py, test_golden_replay.py, test_opinion_dynamics.py
/get_user_from_post               F3    verde       test_user_service.py, test_golden_replay.py
/get_user_id                      F3    verde       test_user_service.py, test_golden_replay.py
/get_user_interests               F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/get_user_opinions                F8    non ancora  test_opinion_differential.py, test_golden_replay.py, test_opinion_dynamics.py
/get_username_from_post           F3    verde       test_user_service.py, test_golden_replay.py
/get_users_opinions               F8    non ancora  test_opinion_differential.py, test_golden_replay.py, test_opinion_dynamics.py
/register                         F3    verde       test_user_service.py, test_golden_replay.py
/set_interests                    F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/set_user_custom_features         F8    non ancora  test_opinion_differential.py, test_golden_replay.py, test_opinion_dynamics.py
/set_user_interests               F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
/set_user_opinions                F8    non ancora  test_opinion_differential.py, test_golden_replay.py, test_opinion_dynamics.py
/timeline                         F3    verde       test_user_service.py, test_golden_replay.py
/update_user                      F3    verde       test_user_service.py, test_golden_replay.py
/user_exists                      F3    verde       test_user_service.py, test_golden_replay.py
/federation/attention             F11   non ancora  -
/federation/destinations          F11   non ancora  -
/federation/inactive_users        F11   non ancora  -
/federation/provisioned           F11   non ancora  -
/federation/provisioned/adopted   F11   non ancora  -
/cast_preference                  F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
```

## Come rieseguirlo

```bash
export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>
YF_G8_STATE=/tmp/g8state scripts/run_gate_tests.sh G8
```
