# Rapporto del gate G4 (automatico)

Esito di G4: **non superato**.

Motivi: tempo di /read a 10.000 utenti peggiore del riferimento nella configurazione predefinita (peggiore in 10 modi: rchrono_popularity, rchrono_followers, rchrono_followers_popularity, top, hot, most_commented, rchrono_comments, common_interests, common_user_interests, similar_users_posts); deviazioni di F4 in attesa della persona (DV-1 DV-2 DV-3 DV-4 DV-5 );

Controlli automatici: **PASS**. Fase F4: recommender di contenuti e di follow. Commit `c5332a7`, 2026-11-04 (UTC).

Generato da `scripts/run_gate_tests.sh G4`; non si modifica a mano. G4 è automatico: è "superato" solo se ogni criterio è soddisfatto e nessuna deviazione di F4 è aperta; una differenza che non si può eliminare è una deviazione che attende la persona (`docs/parity/deviations.md`), non un'eccezione.

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Test della CI, parte A (marker unit e integration: differenziale a 100 e 1.000 utenti e sul dataset reale ridotto) | PASS | `295 passed, 2 skipped, 4 deselected in 17.21s` |
| Test della CI, parte B1 (differenziale a 100 utenti e variante Redis) | PASS | `17 passed, 46 deselected in 94.06s (0:01:34)` |
| Test della CI, parte B1 (differenziale a 1.000 utenti e sul dataset reale ridotto) | PASS | `16 passed, 47 deselected in 83.34s (0:01:23)` |
| Test della CI, parte B2 | PASS | `162 passed, 2 skipped, 2 deselected in 6.79s` |
| Test della CI, parte C | PASS | `37 passed, 8 skipped in 4.42s` |
| Replay delle tracce d'oro delle rotte di F3 e F4 (/read, /search, /read_mentions, /follow_suggestions) | PASS | `18 passed in 2.91s` |
| Test dei recommender, della variante Redis e dei descrittori del client | PASS | `98 passed, 1 skipped in 4.27s` |
| parity_status: nessuna rotta di una fase chiusa e rossa | PASS | `Routes covered by finished phases: 9/73 (12%)` |
| Provenienza (hash dei file copiati, tabella) e indipendenza | PASS | `75 passed in 1.93s` |
| docs/parity/recsys-tiebreak.md documenta la regola di ordinamento (anche a parità) di ogni modo e rotta | PASS | `16 voci presenti: passed` |
| Differenziale a 10.000 utenti: nessuna differenza in nessun modo e rotta | PASS | `differences: 0; missing: []` |
| Regressione G1/G2/G3 su Ray (marker ray) | PASS | `5 passed, 570 deselected in 30.95s` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

## Criteri di G4, uno per uno

| Criterio | Stato | Evidenza |
|---|---|---|
| 13 modi di /read, /search, /read_mentions, /follow_suggestions: liste ordinate uguali al riferimento (anche a parità) su dataset sintetici da 100, 1.000 e 10.000 utenti e su uno reale ridotto | soddisfatto | 0 differenze nei confronti a 10.000 utenti (letto da G4-differential-10000.jsonl (non rieseguito)), confronti a 100/1.000 utenti e sul dataset reale nei test marcati integration (riga "Test della CI"); tabella sotto |
| Parti casuali (default, random, /search, /read_mentions) | soddisfatto se i controlli sono PASS | confrontate per dimensione e appartenenza all'insieme dei candidati (SQL scritto a mano), mai per ordine; generatore iniettabile e con seed |
| Replay delle tracce d'oro delle rotte di F4 | soddisfatto | 372 passi riprodotti (F3 e F4), 372 uguali al riferimento, 0 con deviazione dichiarata, 0 non spiegati |
| Tempo di una richiesta /read a 10.000 utenti non peggiore del riferimento (D-7: margine di misura 10 %) | NON soddisfatto nella configurazione predefinita | predefinita: peggiore in 10 modi: rchrono_popularity, rchrono_followers, rchrono_followers_popularity, top, hot, most_commented, rchrono_comments, common_interests, common_user_interests, similar_users_posts. Con gli indici opzionali (Q-28): ok. Misure nella tabella sotto |
| Regola di ordinamento a parità documentata per ogni modo | verificato dal codice | `docs/parity/recsys-tiebreak.md`, riga "tiebreak" sopra |
| FollowRecommender (4 metodi + random) con leaning_bias e n_neighbors | verificato dal codice | righe "follow_suggestions" e "Test dei recommender" |
| Variante Redis opzionale, spenta di default, coperta dagli stessi test (saltata se Redis manca) | parziale | provata con un client in memoria (`tests/test_recsys_cache.py`, differenziale a 100 utenti); il test con un Redis vero è saltato se `YF_REDIS_URL` non risponde, qui non c'era (Q-27) |
| Classi del client ridotte a descrittori; set_recsys per agente e per esperimento | verificato dal codice | `tests/test_client_recsys.py` (confronto con le classi del riferimento) |
| Provenienza: codice copiato con intestazione, riga in `docs/provenance.md` e test dell'hash | verificato dal codice | riga "Provenienza" sopra (`hot_rank.py`) |
| Nessuna deviazione di F4 aperta | **APERTO, tocca alla persona** | in attesa: DV-1 DV-2 DV-3 DV-4 DV-5 ; decisioni Q-24..Q-28 in `docs/decisions.md` |

## Differenziale a 10.000 utenti e tempi (letto da G4-differential-10000.jsonl (non rieseguito))

Dataset sintetico di 10.000 utenti (thread profondi, voti, follow, post di pagine), campione fisso di 30 utenti più gli utenti limite (senza follower, senza post, senza interessi, pagina, primo e ultimo), 4 varianti di parametri per modo. Il riferimento (YServerReddit) risponde attraverso il client di test di Flask in un sottoprocesso, YForum in-process: i tempi sono la mediana per richiesta.

| Rotta o modo | Confronti | Differenze | Riferimento (ms, mediana) | YForum (ms) | YForum con indici opzionali (ms) |
|---|---|---|---|---|---|
| read:default | 280 | 0 | 16.2 | 6.2 | 6.2 |
| read:rchrono | 140 | 0 | 5.5 | 0.9 | 1.0 |
| read:rchrono_popularity | 140 | 0 | 14.3 | 22.5 | 1.0 |
| read:rchrono_followers | 140 | 0 | 14.6 | 20.1 | 1.5 |
| read:rchrono_followers_popularity | 140 | 0 | 26.7 | 42.2 | 1.5 |
| read:top | 140 | 0 | 22.3 | 34.6 | 4.8 |
| read:hot | 140 | 0 | 21.4 | 35.4 | 5.5 |
| read:most_commented | 140 | 0 | 18.0 | 25.7 | 4.3 |
| read:rchrono_comments | 140 | 0 | 24.3 | 41.1 | 4.5 |
| read:common_interests | 140 | 0 | 22.4 | 53.0 | 21.4 |
| read:common_user_interests | 140 | 0 | 81.3 | 146.4 | 83.9 |
| read:similar_users_react | 140 | 0 | 16.0 | 10.6 | 1.7 |
| read:similar_users_posts | 140 | 0 | 12.2 | 20.9 | 1.0 |
| search | 83 | 0 | n/d | n/d | n/d |
| read_mentions | 150 | 0 | n/d | n/d | n/d |
| follow_suggestions | 720 | 0 | 42.1 | 74.4 | 5.0 |

Confronto dei tempi (D-7): configurazione predefinita: peggiore in 10 modi: rchrono_popularity, rchrono_followers, rchrono_followers_popularity, top, hot, most_commented, rchrono_comments, common_interests, common_user_interests, similar_users_posts; con indici opzionali: ok.

## Note

- Test CI: `A: 295 passed, 2 skipped, 4 deselected in 17.21s; B1: 17 passed, 46 deselected in 94.06s (0:01:34) / 16 passed, 47 deselected in 83.34s (0:01:23); B2: 162 passed, 2 skipped, 2 deselected in 6.79s; C: 37 passed, 8 skipped in 4.42s`. Test Ray: `5 passed, 570 deselected in 30.95s`.
- Se la riga di lint è SALTATO, black, isort e flake8 non erano installati dove il gate è stato eseguito.
- I test marcati `ray` e `differential` restano fuori dalla CI.

## Avanzamento per fase e per rotta (`scripts/parity_status.py`)

```
Phase Status     Routes  Covered  Gate / title
F0    fatta           0        0  G0 (persona): Baseline, congelamento del riferimento, inventario
F1    fatta           7        7  G1 (automatico): Scheletro del repository e ciclo vuoto
F2    fatta           2        2  G2 (persona): Modello dati, migrazioni, configurazione
F3    in corso       21        0  G3 (persona): Servizi server e processori di azione (nucleo)
F4    in corso        4        0  G4 (automatico): Recommender di contenuti e di follow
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
/read                             F4    in corso    test_recsys_read.py, test_recsys_followers.py, test_recsys_ranked.py, test_recsys_interests.py, test_recsys_similar.py, test_recsys_cache.py, test_recsys_differential.py, test_golden_replay.py
/read_mentions                    F4    in corso    test_recsys_search_mentions.py, test_recsys_differential.py, test_golden_replay.py
/report                           F3    in corso    test_report.py, test_golden_replay.py
/search                           F4    in corso    test_recsys_search_mentions.py, test_recsys_differential.py, test_golden_replay.py
/change_db                        F2    verde       test_database_service.py, test_server_database.py
/reset                            F2    verde       test_database_service.py, test_server_database.py
/shutdown                         F3    in corso    test_action_router.py, test_golden_replay.py
/comment_image                    F10   non ancora  -
/get_image_post                   F10   non ancora  -
/image_post                       F10   non ancora  -
/check_follow_relationship        F3    in corso    test_follow.py, test_golden_replay.py
/follow                           F3    in corso    test_follow.py, test_golden_replay.py
/follow_suggestions               F4    in corso    test_recsys_follow.py, test_recsys_differential.py, test_golden_replay.py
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
export YFORUM_REF_ROOT=<cartella con i checkout di riferimento>
scripts/run_gate_tests.sh G4                       # esegue anche il differenziale a 10.000 utenti
YF_G4_DIFF_REPORT=<file.jsonl> scripts/run_gate_tests.sh G4   # legge un differenziale già eseguito
```
