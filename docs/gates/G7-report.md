# Rapporto del gate G7 (automatico)

Esito di G7: **aperto**. Controlli automatici: **PASS**. Confronto delle annotazioni (`annotation_parity`, codice 2): **NON soddisfatto: controlli SALTATI (toxicity_model)**; 0 differenze negli altri. Fase F7: annotazioni. Commit `9112ced`, 2026-11-05 (UTC).

Generato da `scripts/run_gate_tests.sh G7`; non si modifica a mano. Regola: G7 è "superato" solo se `annotation_parity` è stato ESEGUITO con detoxify e torch installati, con 0 differenze, e i test portati passano. Se un pacchetto opzionale manca, la parte tossicità è SALTATA e l'esito resta "aperto"; se il confronto non è stato eseguito l'esito è "non superato".

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Test portati dal riferimento (test_toxicity_runtime, test_hashtag_normalization, test_one_topic_per_post, test_weighted_topic_selection, test_image_annotation_regressions) | PASS | `45 passed in 1.95s` |
| Differenziale di /get_sentiment e delle righe di annotazione (riferimento e YForum, stessi input) | PASS | `8 passed in 32.23s` |
| Test della CI, parte A (marker unit e integration) | PASS | `175 passed in 54.01s` |
| Test della CI, parte B | PASS | `775 passed, 41 skipped, 4 deselected in 58.55s` |
| Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis) | PASS | `17 passed, 46 deselected in 102.85s (0:01:42)` |
| Test della CI, parte C | PASS | `236 passed, 10 skipped, 6 deselected in 15.40s` |
| Provenienza (hash dei file copiati, tabella) e indipendenza | PASS | `178 passed in 11.18s` |
| annotation_parity: confronto sul corpus fisso (>= 200 testi EN/IT), 0 differenze nei controlli eseguiti | PASS | `result: 0 differences in the executed checks; SKIPPED: toxicity_model (the gate stays open); 1861 comparisons` |
| Pilota YForum (stub): 100 agenti x 3 giorni con le annotazioni accese, nessuna azione rifiutata | PASS | `segments: 3 rejected: 0` |
| Pilota riferimento (stub, sentiment acceso): 100 agenti x 3 giorni | PASS | `` |
| Vincoli delle tabelle di annotazione uguali nei due pilota (12 vincoli, 0 violazioni in entrambi) | PASS | `result: every constraint holds in both` |
| parity_status: nessuna rotta di una fase chiusa e rossa (/get_sentiment inclusa) | PASS | `42 routes verde, 5 non ancora` |
| Test su Ray (marker ray, un cluster alla volta): G1-G6 | PASS | `9 passed, 1301 deselected in 97.79s (0:01:37)` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

## Confronto con il riferimento (`scripts/annotation_parity.py`)

```
annotation_parity: 255 texts (135 en, 120 it), 80 emotion replies, 63 topic cases
  [EXECUTED] vader                      compared  255 differences 0
  [EXECUTED] toxicity_mapping           compared   44 differences 0
  [EXECUTED] toxicity_fallback          compared    2 differences 0
  [SKIPPED ] toxicity_model             compared    0 differences 0 (detoxify is not installed (No module named 'detoxify'))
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
result: 0 differences in the executed checks; SKIPPED: toxicity_model (the gate stays open); 1861 comparisons
```

## Criteri di G7, uno per uno

| Criterio | Stato | Evidenza |
|---|---|---|
| annotation_parity: 0 differenze su un corpus fisso di almeno 200 testi EN/IT, eseguito con i pacchetti opzionali | **NON soddisfatto: controlli SALTATI (toxicity_model)**; 0 differenze negli altri | `scripts/annotation_parity.py`, corpus `tests/golden/annotation_corpus.json` |
| I test portati passano | soddisfatto | elenco nel controllo "Test portati" |
| /get_sentiment: replay e differenziale | soddisfatto | `tests/test_annotation_differential.py`, `docs/parity/route_tests.csv` |
| Le tabelle di annotazione si riempiono con gli stessi vincoli del riferimento (pilota stub) | soddisfatto | `scripts/annotation_pilot_check.py` |
| Nessuna deviazione di F7 in attesa | nessuna in attesa | nessuna: `docs/parity/deviations.md` |

## Cosa eseguire per chiudere G7

Mancano pacchetti opzionali (toxicity_model). Su una macchina che li ha (il Mac della persona), con l'ambiente Python del progetto:

```bash
python3 -m pip install -r requirements-annotation.txt   # detoxify (porta torch); una tantum, scarica il modello
export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>
PYTHON=<ambiente con detoxify> YF_G7_STATE=/tmp/g7state scripts/run_gate_tests.sh G7
```

Con detoxify e torch presenti il confronto `toxicity_model` viene ESEGUITO; se dà 0 differenze, G7 risulta "superato".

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

## Come rieseguirlo

```bash
export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>
YF_G7_STATE=/tmp/g7state scripts/run_gate_tests.sh G7
```
