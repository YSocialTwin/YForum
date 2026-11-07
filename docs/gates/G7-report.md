# Rapporto del gate G7 (automatico)

Esito di G7: **superato**. Controlli automatici: **PASS**. Confronto delle annotazioni (`annotation_parity`, codice 0): soddisfatto: eseguito con i pacchetti opzionali, 0 differenze. Fase F7: annotazioni. Commit `7f4883b`, 2026-11-07 (UTC).

Generato da `scripts/run_gate_tests.sh G7`; non si modifica a mano. Regola: G7 è "superato" solo se `annotation_parity` è stato ESEGUITO con detoxify e torch installati, con 0 differenze, e i test portati passano. Se un pacchetto opzionale manca, la parte tossicità è SALTATA e l'esito resta "aperto"; se il confronto non è stato eseguito l'esito è "non superato".

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Test portati dal riferimento (test_toxicity_runtime, test_hashtag_normalization, test_one_topic_per_post, test_weighted_topic_selection, test_image_annotation_regressions) | PASS | `45 passed in 1.36s` |
| Differenziale di /get_sentiment e delle righe di annotazione (riferimento e YForum, stessi input) | PASS | `7 passed, 1 skipped in 101.24s (0:01:41)` |
| Test della CI, parte A (marker unit e integration) | PASS | `272 passed, 3 skipped in 117.58s (0:01:57)` |
| Test della CI, parte B | PASS | `941 passed, 42 skipped, 4 deselected in 144.41s (0:02:24)` |
| Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis) | PASS | `17 passed, 46 deselected in 96.75s (0:01:36)` |
| Test della CI, parte C | PASS | `265 passed, 10 skipped, 6 deselected in 15.48s` |
| Provenienza (hash dei file copiati, tabella) e indipendenza | PASS | `200 passed in 22.88s` |
| annotation_parity: confronto sul corpus fisso (>= 200 testi EN/IT), 0 differenze nei controlli eseguiti | PASS | `result: 0 differences, all checks executed; 1901 comparisons` |
| Pilota YForum (stub): 100 agenti x 3 giorni con le annotazioni accese, nessuna azione rifiutata | PASS | `segments: 3 rejected: 0` |
| Pilota riferimento (stub, sentiment acceso): 100 agenti x 3 giorni | PASS | `[stub_model seed=1] wall=32.8s posts=48 comments=73 reactions=92 follows=10 requests=9364 llm_calls=1213 fp=cff93e7c008c` |
| Vincoli delle tabelle di annotazione uguali nei due pilota (12 vincoli, 0 violazioni in entrambi) | PASS | `result: every constraint holds in both` |
| parity_status: nessuna rotta di una fase chiusa e rossa (/get_sentiment inclusa) | PASS | `42 routes verde, 0 non ancora` |
| Test su Ray (marker ray, un cluster alla volta): G1-G6 | PASS | `9 passed, 1 skipped, 1596 deselected in 137.83s (0:02:17)` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

## Confronto con il riferimento (`scripts/annotation_parity.py`)

```
annotation_parity: 255 texts (135 en, 120 it), 80 emotion replies, 63 topic cases
  [EXECUTED] vader                      compared  255 differences 0
  [EXECUTED] toxicity_mapping           compared   44 differences 0
  [EXECUTED] toxicity_fallback          compared    2 differences 0
  [EXECUTED] toxicity_model             compared   40 differences 0
  [EXECUTED] should_annotate            compared    4 differences 0
  [EXECUTED] hashtag_extract            compared  255 differences 0
  [EXECUTED] hashtag_normalize          compared   13 differences 0
  [EXECUTED] hashtag_key                compared   13 differences 0
  [EXECUTED] extract_hashtags           compared  255 differences 0
  [EXECUTED] extract_mentions           compared  255 differences 0
  [EXECUTED] clean_emotion              compared   80 differences 0
  [EXECUTED] looks_like_emotion_client  compared   80 differences 0
  [EXECUTED] looks_like_emotion_server  compared   80 differences 0
  [EXECUTED] clean_text                 compared  335 differences 0
  [EXECUTED] topic_draws                compared   63 differences 0
  [EXECUTED] pool_fallback              compared    1 differences 0
  [EXECUTED] topic_distribution         compared  126 differences 0
result: 0 differences, all checks executed; 1901 comparisons
```

## Criteri di G7, uno per uno

| Criterio | Stato | Evidenza |
|---|---|---|
| annotation_parity: 0 differenze su un corpus fisso di almeno 200 testi EN/IT, eseguito con i pacchetti opzionali | soddisfatto: eseguito con i pacchetti opzionali, 0 differenze | `scripts/annotation_parity.py`, corpus `tests/golden/annotation_corpus.json` |
| I test portati passano | soddisfatto | elenco nel controllo "Test portati" |
| /get_sentiment: replay e differenziale | soddisfatto | `tests/test_annotation_differential.py`, `docs/parity/route_tests.csv` |
| Le tabelle di annotazione si riempiono con gli stessi vincoli del riferimento (pilota stub) | soddisfatto | `scripts/annotation_pilot_check.py` |
| Nessuna deviazione di F7 in attesa | nessuna in attesa | nessuna: `docs/parity/deviations.md` |

## Note

- Tossicità: nel riferimento, con il modello mancante o in errore, il testo non riceve righe e la richiesta non fallisce; YForum fa lo stesso (controllo `toxicity_fallback`).
- Servizio di annotazione: pool di thread con coda limitata, scritture in ordine di sottomissione, svuotato prima del barrier di round (decisione Q-38 in `docs/decisions.md`, deviazione dalla dicitura "attori").
- Rollback per funzione: ogni annotazione ha il suo flag (`sentiment_annotation`, `toxicity_annotation`, `emotion_annotation`, `annotation_workers`); mappa in `docs/parity/annotations.md`.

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
export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>
YF_G7_STATE=/tmp/g7state scripts/run_gate_tests.sh G7
```
