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
