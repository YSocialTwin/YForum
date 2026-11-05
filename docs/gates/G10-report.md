# Rapporto del gate G10 (automatico)

Esito di G10: **non superato**. Controlli automatici: **FAIL**. Fase F10: notizie (RSS) e immagini. Commit `ab7a731`, 2026-11-05 (UTC).

Generato da `scripts/run_gate_tests.sh G10`; non si modifica a mano. Regola: G10 è "superato" solo se ogni criterio è stato eseguito e soddisfatto e nessuna deviazione di F10 attende la persona; se la deduplica produce post doppi o ne perde l'esito è "non superato"; con deviazioni in attesa l'esito resta "aperto".

F10 è stata avviata su istruzione della persona (2026-11-05) con G7, G8 e G9 ancora aperti (G7: **non superato**, G8: **aperto**, G9: **aperto**): G10 non cambia il loro stato.

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Test portati dal riferimento (test_feed_reader_json, test_image_annotation_regressions) | PASS | `8 passed in 0.71s` |
| Lettore dei feed su dati registrati (nessuna rete): numero e contenuto di siti e articoli, deduplica dei link, notizie solo-Reddit saltate, immagini; uguale al lettore del riferimento | PASS | `5 passed in 7.26s` |
| Servizi di notizie e immagini, azioni NEWS/IMAGE_POST/COMMENT_IMAGE/SHARE, deduplica nello stesso round (nessun post doppio, nessuno perso), generatori | PASS | `39 passed in 1.83s` |
| Differenziale contro il server del riferimento: /news, /get_article, /get_article_by_title, /share, /image_post, /get_image_post, /comment_image (risposte e righe scritte) | PASS | `14 passed in 1.92s` |
| Replay delle tracce d'oro delle rotte di F3, F4, F5, F8, F9 e F10 (notizie e immagini comprese) | PASS | `12 passed in 3.16s` |
| G6 ancora vero: hash dei prompt resi uguali a quelli del riferimento (tests/golden/prompt_hashes.json) | PASS | `214 passed, 39 skipped in 0.72s` |
| Test della CI, parte A (marker unit e integration) | PASS | `175 passed in 53.44s` |
| Test della CI, parte B | PASS | `775 passed, 41 skipped, 4 deselected in 58.73s` |
| Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis) | PASS | `17 passed, 46 deselected in 103.55s (0:01:43)` |
| Test della CI, parte C | FAIL | `1 failed, 235 passed, 10 skipped, 6 deselected in 15.14s` |
| Provenienza (hash dei file copiati, tabella) e indipendenza | PASS | `178 passed in 11.23s` |
| G6 ancora vero: hash dei prompt resi uguali a quelli del riferimento (tests/golden/prompt_hashes.json) | PASS | `214 passed, 39 skipped in 0.72s` |
| Provenienza (hash dei file copiati, tabella) e indipendenza | PASS | `178 passed in 11.23s` |
| parity_status: nessuna rotta di una fase chiusa e rossa | PASS | `42 routes verde, 5 non ancora` |
| Test su Ray (marker ray, un cluster alla volta): G1-G10 | PASS | `9 passed, 1301 deselected in 96.64s (0:01:36)` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

## Criteri di G10, uno per uno

| Criterio | Stato | Evidenza |
|---|---|---|
| Test portati passano (test_feed_reader_json, test_image_annotation_regressions) | soddisfatto | `tests/test_feed_reader_json.py`, `tests/test_image_annotation_regressions.py` |
| Prove con dati registrati: lettore dei feed uguale a quello del riferimento (siti e articoli), nessuna rete | soddisfatto | `tests/fixtures/feeds`, `tests/test_news_feeds_differential.py` |
| Le sette rotte di notizie e immagini: replay d'oro, differenziale, righe in route_tests.csv | soddisfatto e soddisfatto | `docs/parity/route_tests.csv` |
| La deduplica dei link nello stesso round non produce post doppi né ne perde | soddisfatto | `tests/test_news_actions.py`, `tests/test_news_differential.py` |
| G6 ancora vero: hash dei prompt uguali a quelli del riferimento | soddisfatto | `tests/test_prompt_equivalence.py` |
| Nessuna deviazione di F10 in attesa | **in attesa della persona** | DV-15 DV-16 DV-17 : `docs/parity/deviations.md` |

## Che cosa è stato eseguito e che cosa no

- Eseguito qui: tutto ciò che è nella tabella dei controlli con esito PASS.
- Le fixture dei feed sono costruite a mano sulle forme che il lettore del riferimento incontra (non registrate da siti reali; `tests/fixtures/feeds/README.md`): nessuna rete in CI. Una registrazione reale è una decisione della persona.
- Non è eseguito un pilota con notizie accese su più client: l'uguaglianza di numero e contenuto dei post è provata dal differenziale delle rotte e da quello del lettore dei feed a parità di scelte.

## Note

- Le scritture di notizie e immagini sono azioni del batch (`NEWS`, `IMAGE_POST`, `COMMENT_IMAGE`, `SHARE`); l'id dell'articolo è calcolato dal client (DV-17). `/share` resta spento senza federazione.
- Rollback per servizio: moduli del server `news`, `image`, `image_post`; lato client la sezione `news`; `news_reference_schema_500` e `news_reference_title_500` riproducono i due 500 del riferimento.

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
/federation/attention             F11   non ancora  -
/federation/destinations          F11   non ancora  -
/federation/inactive_users        F11   non ancora  -
/federation/provisioned           F11   non ancora  -
/federation/provisioned/adopted   F11   non ancora  -
/cast_preference                  F5    verde       test_interest_service.py, test_interest_differential.py, test_golden_replay.py
```

## Dettaglio dei fallimenti

### ci_c
Assertion lines:
```
E           AssertionError: /share
E           assert {'edge', 'normal'} <= {'edge'}
E             
E             Extra items in the left set:
E             'normal'
```
Last lines of the output:
```
..................s..................................................... [ 87%]
.................ss.....ssssss                                           [100%]
=================================== FAILURES ===================================
__________ test_every_f3_route_has_a_normal_and_an_edge_step_replayed __________

    def test_every_f3_route_has_a_normal_and_an_edge_step_replayed():
        seen = {}
        for group in GROUPS:
            with tempfile.TemporaryDirectory(prefix=group) as folder:
                c = RouteClient(folder)
                try:
                    for o in replay_group(group, c):
                        if o.outcome != "skipped" and not o.seed:
                            seen.setdefault(o.path, set()).add(o.kind)
                finally:
                    c.close()
        for path in f3_paths():
>           assert {"normal", "edge"} <= seen.get(path, set()), path
E           AssertionError: /share
E           assert {'edge', 'normal'} <= {'edge'}
E             
E             Extra items in the left set:
E             'normal'

tests/test_route_client.py:115: AssertionError
------------------------------ Captured log call -------------------------------
INFO     YForum.Server.replay:server.py:127 Orchestrator server initialized
INFO     YForum.Server.replay:server.py:127 Orchestrator server initialized
INFO     YForum.Server.replay:post_service.py:277 comment_deduped
INFO     YForum.Server.replay:post_service.py:277 comment_deduped
INFO     YForum.Server.replay:server.py:127 Orchestrator server initialized
INFO     YForum.Server.replay:server.py:127 Orchestrator server initialized
INFO     YForum.Server.replay:database_service.py:117 Experiment reset
INFO     YForum.Server.replay:database_service.py:117 Experiment reset
=========================== short test summary info ============================
SKIPPED [1] tests/test_recsys_cache.py:41: no Redis answers at YF_REDIS_URL
SKIPPED [1] tests/test_server_database.py:176: PostgreSQL not tested: the psycopg2 package is not installed
SKIPPED [2] tests/test_yweb_compat.py:110: PostgreSQL not tested: the psycopg2 package is not installed
SKIPPED [6] tests/test_yweb_compat.py:41: YWeb is not checked out (set YFORUM_REF_ROOT)
1 failed, 235 passed, 10 skipped, 6 deselected in 15.14s
```

## Come rieseguirlo

```bash
git pull
export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>
scripts/run_gate_tests.sh G10
```
