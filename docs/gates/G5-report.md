# Rapporto del gate G5 (automatico)

Esito di G5: **superato**.

Controlli automatici: **PASS**. Fase F5: client, popolazione, scheduler, agenti rule-based. Commit `7d882fd` (working tree with uncommitted changes), 2026-11-05 (UTC).

Generato da `scripts/run_gate_tests.sh G5`; non si modifica a mano. G5 è automatico: è "superato" solo se ogni criterio è soddisfatto e nessuna deviazione di F5 è aperta. Le soglie di `docs/parity/thresholds.md` non vengono cambiate.

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Test della CI, parte A (marker unit e integration) | PASS | `166 passed in 16.01s` |
| Test della CI, parte B | PASS | `229 passed, 2 skipped, 4 deselected in 12.25s` |
| Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis) | PASS | `17 passed, 46 deselected in 93.34s (0:01:33)` |
| Test della CI, parte B3 (differenziale a 1.000 utenti) | PASS | `16 passed, 47 deselected in 74.75s (0:01:14)` |
| Test della CI, parte B4 (differenziale sul dataset reale ridotto) | PASS | `14 passed, 49 deselected in 10.13s` |
| Test della CI, parte C | PASS | `199 passed, 10 skipped, 6 deselected in 11.88s` |
| Test portati dal riferimento (test_agent_follow_defaults, test_content_recsys, test_content_store, test_follow_back_pipeline) | PASS | `45 passed in 0.80s` |
| Test del client: popolazione, generatori, scheduler, simulatore (riavvio e riproducibilità in-process), client | PASS | `50 passed in 8.52s` |
| Provenienza (hash dei file copiati, tabella) e indipendenza | PASS | `79 passed in 2.11s` |
| 1.000 agenti x 7 giorni, 1 client, in 3 segmenti (3+3+1 giorni: riavvio e ripresa dal roster), nessuna azione rifiutata | PASS | `segments: 3 rejected: 0` |
| 1.000 agenti x 7 giorni, 2 client, nessuna azione rifiutata | PASS | `segments: 1 rejected: 0` |
| 1.000 agenti x 7 giorni, 4 client, nessuna azione rifiutata | PASS | `segments: 1 rejected: 0` |
| Riproducibilità, prima esecuzione (seed fisso, 1 client, 100 agenti x 3 giorni) | PASS | `segments: 1 rejected: 0` |
| Riproducibilità, seconda esecuzione (stesso seed) | PASS | `segments: 1 rejected: 0` |
| Esecuzione non baseline con follow giornaliero e follow back (300 agenti x 3 giorni, 2 client): le righe di follow esistono | PASS | `follow rows: 347` |
| Mini-campagna, YForum: seed 1-10 (100 agenti x 3 giorni, 1 client, Ray) | PASS | `seed 10 done` |
| Mini-campagna, YForum: seed 11-20 | PASS | `seed 20 done` |
| Mini-campagna, riferimento: seed 1-8 (YServerReddit + YClientReddit, un processo ciascuno) | PASS | `reference seeds 1-8 present: passed` |
| Mini-campagna, riferimento: seed 9-16 | PASS | `reference seeds 9-16 present: passed` |
| Mini-campagna, riferimento: seed 17-20 | PASS | `reference seeds 17-20 present: passed` |
| Equivalenza statistica a 20 seed per stack (criteri (a) e (b) di thresholds.md, Admin del riferimento escluso) | PASS | `(b) Mann-Whitney / KS, Holm, alpha 0.05: met (smallest possible p with 20 v 20 seeds: 0.0041)` |
| Prestazioni (D-7), scalabilità 1-2-4 client e riproducibilità | PASS | `throughput_ok: True` |
| parity_status: nessuna rotta di una fase chiusa e rossa | PASS | `42 routes verde, 31 non ancora` |
| Test su Ray (marker ray, un cluster alla volta): G1-G5 | PASS | `9 passed, 670 deselected in 86.39s (0:01:26)` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

## Criteri di G5, uno per uno

| Criterio | Stato | Evidenza |
|---|---|---|
| 1.000 agenti x 7 giorni a 1, 2 e 4 client completano senza errori | soddisfatto | 1 client: 3.14 round/s, 2 client: 3.802, 4 client: 4.331; azioni rifiutate 0, server uscito con 0; il run a 1 client è in 3 segmenti con riavvio |
| Seed fisso e un client: due run, stesso contenuto del database | soddisfatto | impronta del database (senza orari) uguale fra `rep_a` e `rep_b`, e test `test_rule_based_cycle.py` |
| Mini-campagna di equivalenza: metriche entro le soglie di G0 | soddisfatto | 20 seed per stack (soglie definite a 20 seed in `thresholds.md`): metrics compared: 84 (scalar and per-day), 6 per-slot profiles (a) |mean_YF - mean_ref| <= 1 sigma_ref: met (0 of 47 outside), seeds per stack: 20 . Il confronto letterale a 3 seed: metrics compared: 84 (scalar and per-day), 6 per-slot profiles (a) |mean_YF - mean_ref| <= 1 sigma_ref: NOT met (8 of 47 outside), seeds per stack: 3  |
| Prestazioni (D-7): a 1 client non peggio del riferimento (2,1 round/s, margine 10 %), crescita monotona con 1, 2, 4 client | soddisfatto | 100x3 a 1 client: 23.3 round/s; scalabilità 1000x7: monotona = True |
| Nessuna deviazione di F5 aperta | soddisfatto | in attesa: nessuna; decisioni Q-29..Q-31 in `docs/decisions.md` |

## Mini-campagna (20 seed per stack)

```
metrics compared: 84 (scalar and per-day), 6 per-slot profiles
(a) |mean_YF - mean_ref| <= 1 sigma_ref: met (0 of 47 outside), seeds per stack: 20
(b) Mann-Whitney / KS, Holm, alpha 0.05: met (smallest possible p with 20 v 20 seeds: 0.0041)
```

Confronto letterale a 3 seed (la deviazione standard del riferimento su 3 valori è essa stessa rumorosa; il confronto è solo informativo):

```
metrics compared: 84 (scalar and per-day), 6 per-slot profiles
(a) |mean_YF - mean_ref| <= 1 sigma_ref: NOT met (8 of 47 outside), seeds per stack: 3
(b) Mann-Whitney / KS, Holm, alpha 0.05: met (smallest possible p with 3 v 3 seeds: 0.1)
  outside: agents_active_any  ref 72 (sd 2.65)  YF 69  z=-1.13
  outside: comments_per_user.max  ref 6.333 (sd 1.15)  YF 4.667  z=-1.44
  outside: comments_per_user.p90  ref 3 (sd 0)  YF 2.667  z=inf
  outside: comments_per_user.std  ref 1.212 (sd 0.0529)  YF 1.108  z=-1.97
  outside: items_per_user.p90  ref 3.667 (sd 0.577)  YF 3  z=-1.15
  outside: per_day.posts[0]  ref 11 (sd 1.73)  YF 13  z=1.15
  outside: per_day.reactions[2]  ref 44 (sd 4)  YF 49.33  z=1.33
  outside: reactions_by_type.dislike  ref 71.67 (sd 1.53)  YF 69  z=-1.75
```

## Note

- Test CI: `A: 166 passed in 16.01s; B: 229 passed, 2 skipped, 4 deselected in 12.25s; B2-B4: 17 passed, 46 deselected in 93.34s (0:01:33) / 16 passed, 47 deselected in 74.75s (0:01:14) / 14 passed, 49 deselected in 10.13s; C: 199 passed, 10 skipped, 6 deselected in 11.88s`. Test Ray: `9 passed, 670 deselected in 86.39s (0:01:26)`.
- Il riferimento contiene nel database pulito la riga `Admin`; il suo strumento di metriche filtra `username != 'admin'` (distingue le maiuscole) e quindi la conta. Il confronto la esclude dal riferimento (Q-31).
- Lettura del criterio sulle soglie: `thresholds.md` (sezione 2) definisce la deviazione standard del riferimento su 20 seed e rimanda a F13 la ripetizione della baseline a 20 seed perché con 3 sono pochi. Qui il riferimento è stato rieseguito per 20 seed (seed 1-3 identici alla baseline: stesse metriche), nello stesso ambiente. Il confronto a 3 seed è riportato lo stesso: ha 8 metriche su 47 oltre 1 sigma, con |z| fino a 1,97 (più il p90 dei commenti per utente, la cui σ di riferimento è 0), e non regge a 20 seed (sono rumore: σ del riferimento da 3 valori). L'unica differenza sistematica emersa a 20 seed era la riga `Admin` (Q-31).
- I test marcati `ray` e `differential` restano fuori dalla CI.

## Avanzamento per fase e per rotta (`scripts/parity_status.py`)

```
Phase Status     Routes  Covered  Gate / title
F0    fatta           0        0  G0 (persona): Baseline, congelamento del riferimento, inventario
F1    fatta           7        7  G1 (automatico): Scheletro del repository e ciclo vuoto
F2    fatta           2        2  G2 (persona): Modello dati, migrazioni, configurazione
F3    fatta          21       21  G3 (persona): Servizi server e processori di azione (nucleo)
F4    fatta           4        4  G4 (automatico): Recommender di contenuti e di follow
F5    fatta           8        8  G5 (automatico): Client, popolazione, scheduler, agenti rule-based
F6    da fare         0        0  G6 (persona): Livello LLM, prompt, agenti LLM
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
pip install -r requirements-dev.txt
export YFORUM_REF_ROOT=<cartella con YServerReddit e YClientReddit>
YF_G5_STATE=/tmp/g5state scripts/run_gate_tests.sh G5      # riprendibile: ogni passo è salvato in $YF_G5_STATE
```
