# Eccezioni della copertura golden

Il registratore (`tools/record_golden.py`) pilota il riferimento con il client di test Flask in
un database pulito e con la configurazione di esempio. Rotte e comportamenti che quella
configurazione non raggiunge sono elencati qui; ognuno ha una fase che lo copre.

| Rotta o comportamento | Motivo | Chi lo copre |
|---|---|---|
| `/share` (caso normale) | `share_enabled` è impostato solo in `y_server_run.py` e `wsgi.py`, non nel bootstrap del registratore: risponde sempre 403 | F10, con configurazione dedicata |
| `/federation/inactive_users`, `/federation/destinations`, `/federation/provisioned`, `/federation/provisioned/adopted`, `/federation/attention` | registrate solo da `init_federation`, che richiede il pacchetto `ysocial_federation` e una sezione `federation` della configurazione | F11, con i test di federazione del riferimento (12 file) |
| Modalità stress/reward abilitata | disattivata nella configurazione di esempio: registrato solo il comportamento disabilitato | F8, con configurazione dedicata |
| Pulizia dei client "stale" | richiede attese reali | F1/F13 con orologio simulato |
| `/news` e `/get_article*` con successo | lo schema pulito del riferimento non ha le colonne `websites.fetch_images_from_url` e `fetch_images_timeout`: la rotta risponde 500 | domanda aperta Q-3 in `decisions.md` |

Il dettaglio per gruppo segue, così come lo hanno scritto gli autori degli scenari.

---

## Gruppo A

### Golden step exclusions (agent A: s10_time_users, s99_experiment)

All 29 assigned routes have at least one normal and one edge step. Limits of what the steps can show:

- `/shutdown`: the success path (stopping a Werkzeug server) cannot be recorded. Under the Flask test client
  `request.environ` lacks `werkzeug.server.shutdown`, so the handler always raises RuntimeError (HTTP 500).
  It does not kill the test process. Recorded: POST (500) and GET (405).
- Stale-client cleanup (`sync_timeout_seconds`, `_cleanup_stale_clients_locked` marking clients "stale", and the
  stale -> active revive in `/heartbeat`) is not covered: it needs wall-clock waiting or time patching.
- `/churn` with `n_users` is covered in s99 only (it mutates seed users; made tie-free with distinct post rounds).
  s10 only uses the `user_id` path and `n_users=0`. Negative `n_users` (SQLite LIMIT -1 = no limit) is not exercised.
- `/change_db` with a PostgreSQL URI is not covered (needs psycopg2/server).

---

## Gruppo B

### Golden exclusions, group B (s20_content)

| Route / case | Reason |
|---|---|
| /news (success path) | Every call that reaches the website lookup answers 500: `websites.fetch_images_from_url` / `fetch_images_timeout` are in the model but missing from `data_schema/database_clean_server.db` and no migration adds them. Only the 422 scaffold rejection and malformed-payload 500s are recorded. Steps are kept at the end of the group so they start working without shifting other ids. |
| /get_article success, /get_article_by_title success | Need an article row, i.e. a working /news. `get_article_by_title` would raise AttributeError (`Articles.news_id` does not exist) even then. |
| `read` with `articles: true` returning ids | Needs news posts by `is_page` users; recorded, but always `[]` today. |
| /share (success) | `share_enabled` is only set by `y_server_run.py` / `wsgi.py`, not by the runner bootstrap: always 403. |
| /get_active_system_messages with rows | No route creates `sys_messages` rows; always `[]`. |
| /get_sentiment with rows | Needs `sentiment_annotation` (vader), off in the runner config; always `[]`. |
| /read default mode, /search with several candidates | `ORDER BY random()`; only single-candidate or limit 0 cases recorded. |

---

## Gruppo C

### Golden exclusions and notes, group C (`tools/golden_steps/s30_misc.py`)

## Excluded: the five `/federation/*` routes (`y_server/federation/visibility.py`)

`GET /federation/inactive_users`, `GET /federation/destinations`, `GET /federation/provisioned`,
`POST /federation/provisioned/adopted`, `GET /federation/attention`.

Reasons they cannot be recorded with `tools/record_golden.py`:

1. They are registered by `visibility._boot()`, which runs on import of `y_server.federation.visibility`.
   That module is imported only by `init_federation(config)`, which is called only from `y_server_run.py`
   (not on `from y_server import app`, which is all the runner does) and only when `config["federation"]["enabled"]`.
   The runner bootstrap uses `config_files/exp_config.json`, which has no `federation` section, and offers no way
   to add one.
2. `init_federation` imports the SDK `ysocial_federation` (`FederationGate`), which is not installed in this
   container and is not part of the reference repo.
3. Importing `visibility` by hand from a steps file would register the routes with `adapter=None`. That would not
   be the enabled behaviour (destinations, provisioned and attention would only ever return empty lists) and
   would create the `federation_*` tables, changing the DB snapshot for every group.

Behaviour for the Ray port, read from the code (not recorded): `inactive_users` returns `{"inactive": [ids of
FederationMembership rows whose state != "active"]}`; `destinations` needs an integer `user_id` query arg (else
422 `{"error": "user_id must be an integer"}`) and returns `{"destinations": [...], "members": [...]}`; `provisioned`
returns `{"accounts": [...]}` (`?all=1|true` includes adopted); `provisioned/adopted` takes `{"user_ids": [...]}`
and returns `{"ok": true}`; `attention` returns `{"multipliers": {"<uid>": value}}`.
Also while federation is on, `/read`, `/search`, `/read_mentions`, `/follow_suggestions` hide dormant/left accounts.

## Partially covered: stress/reward

`_stress_reward_enabled()` is False under the default config, so `/get_stress_reward` and
`/set_stress_reward_variations` are recorded in the disabled mode only (neutral payload, `written: 0`, no rows).
The enabled mode (aggregate/variation arithmetic, clamping, out-of-range filtering) needs a config override
(`stress_reward.enabled` in the server config, or `app.config["stress_reward_enabled"]`), which the runner has no hook for.

## Determinism measures inside s30_misc.py

* Memory indexer thread: the first `/memory/*` call starts a daemon thread that flips `embedding_status`
  pending -> failed when no embedding backend exists. That races the recorder, so the group sets
  `content_management._MEMORY_INDEXER_STARTED = True` before the run. All event items stay `pending`;
  items given an explicit `embedding` list are `ready`. The Ray port has to return `pending` synchronously.
* Offline memory: `MemoryEmbeddingService()` is unconfigured, `available` is False, `embed_text` returns nothing, so
  `/memory/search` always takes the lexical path (`embedding_degraded: true`, `fallback_channel_used: "lexical"`).
  `force_sync_embedding` silently falls back to `pending`.
* `/image_post` ids cannot be chained by the runner, so `STEPS` is a `list` subclass and two `get_image_post` steps
  carry a `late` callable resolved at send time (the post id is looked up from the DB). The recorded request
  holds the literal id. Static readers see a placeholder id in `json`.
* `/follow_suggestions` `random` mode uses `ORDER BY random()`; it is only recorded with `n_neighbors` larger than the
  user count and `leaning_biased` = 1 (all users, equal weights) or 0 results, so the output is deterministic.
  The `random` step with `leaning_biased=3` is also deterministic for the same reason but depends on the total user count
  (other groups adding users change it).
* Image routes are offline by construction: they only store the given URL and description. No fetch, no vision model.


How F11 covers them (no golden trace): `tests/test_federation_differential.py` runs one scenario (membership changes, inactive users,
destinations, provisioned with and without `all`, adoption, attention) on the reference server (`tools/ref_federation_worker.py`: the
application of the reference federation tests, the adapter with accounts g1..g3, no gate) and on the `federation_*` methods of YForum
and compares status and body with the ids as `u<n>`; `tests/test_federation_bus.py` and `tests/test_client_federation.py` are the ported
tests that use the routes. Declared difference (DV-19): a missing `user_id` answers 422 on both sides; ids are UUIDs, so the case of a
`user_id` that is not an integer is not sent.
