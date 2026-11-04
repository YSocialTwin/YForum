# Changelog

## Unreleased

- chore: repository skeleton, license and metadata (GPL-3.0-only, `meta/info.json` with group HPC, README, `pyproject.toml`, requirements files, pytest markers)
- feat(vendor): coordination layer (`archetype_manager`, `barrier_handler`, `client_manager`, `round_manager`), `prompt_store.py`, `protocol_tokens.py`, `common_utils.py` copied from YSimulator and `ray_utils.py` from YDating (provenance and hashes in `docs/provenance.md`; identical files checked by hash)
- test: provenance table and hashes, independence from YSimulator, YSocial and the Flask reference stack
- feat(db): `rounds` table, `schema_migrations` registry, `init_db` (SQLAlchemy engine, SQLite in WAL mode or PostgreSQL), coordination database adapter and seed-derived UUID identifiers (`ids.py`)
- feat(config): `server_config` and `client_config` JSON Schemas with defaults (`schemas/config/`), `config_validation`, offline validator `python -m YForum.cli.validate` (schemas, consistency of slots per day), `example/empty_cycle`
- feat(server): Ray orchestrator actor (`ForumServer`) with the clock, a dynamic barrier, client lifecycle (register, heartbeat, complete, deregister, stale detection), JSON actor and request logs, and resume from the persisted round; no domain actions yet
- feat(client): slot loop with no actions, heartbeats, progress records and completion (`SimulationClient`); entry points `run_server.py` and `run_client.py`; `run_offline_gateway.py` and `YForum/YGateway` as a stub that answers 501 until F11
- feat(server): clients that finished their planned days count for `min_to_start`, so a run with `min_to_start` equal to the number of clients no longer stalls when one client completes first (deviation from the reference, Q-11 in `docs/decisions.md`)
- feat(scripts): `scripts/run_local.sh` (server and N clients, then stop)
- test(ray): empty cycle through the real entry points on a local Ray cluster with 1 and 3 clients, resume, `run_local.sh`; same rounds, no late client, clean shutdown, no orphan Ray process (marker `ray`, excluded from the default run and from the CI)
- ci: GitHub workflow (Python 3.10-3.12): flake8, black, isort and the tests marked `unit` or `integration`; no Ray cluster; every test must declare its kind, and the CI selection is checked never to collect a `ray` test; sources are checked to parse as Python 3.10
- test(server): `tests/test_sync_barrier.py`, the six tests of the Flask reference (`test_sync_barrier.py`) on the Ray orchestrator, with the mapping of the seven time routes to Ray calls; stale clients are dropped before every barrier check, so the clients that already submitted are released when the missing one times out (Q-10, Q-12)
- feat(scripts): `scripts/parity_status.py` (routes per phase from `docs/parity/routes.csv`, status from `docs/phases.md`) and `scripts/run_gate_tests.sh G1` (CI-equivalent lint and tests, provenance and independence tests, validation of the example, empty cycle on Ray with 1 and 3 clients, orphan check; writes `docs/gates/G1-report.md`)
- docs: report of gate G1 (`docs/gates/G1-report.md`): go
- feat(db): the 33 reference models with UUID string ids and a server-assigned `seq` where order matters (Q-2), the 11 federation tables, additive migrations (`stress_reward.action`, moderation, dedupe) run at start-up, reset and database change, SQLite and PostgreSQL, optional Redis; `reset_experiment` and `change_database` on the server core (Q-13)
- feat(tools): `scripts/schema_diff.py` and `docs/parity/schema_allowlist.md` (18 numbered entries, zero non-allowed differences), `tools/gen_ref_schema.py`, `YForum/utils/legacy_convert.py` (reference database with integer ids to the YForum schema, reversible, idempotent)
- feat(config): schemas renamed to `server_config.schema.json` / `client_config.schema.json` with the forum keys (`modules`, `perspective_api`, `reset_db`, `redis`, `servers`, `simulation`, `agents`, `posts`); `tools/translate_config.py` and `docs/parity/config-translation.md`; the validator names the path of an unknown key
- feat(scripts): `scripts/run_gate_tests.sh G2` (`scripts/gate_g2.sh`): lint, CI tests with the reference and PostgreSQL, schema diff, migration, configuration and YWeb compatibility checks, ray regression; writes `docs/gates/G2-report.md` as evidence for the person and never decides
- docs: decisions Q-14 to Q-21 (F2); phase F2 marked `in corso` until the person answers G2
