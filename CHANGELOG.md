# Changelog

## Unreleased

- chore: repository skeleton, license and metadata (GPL-3.0-only, `meta/info.json` with group HPC, README, `pyproject.toml`, requirements files, pytest markers)
- feat(vendor): coordination layer (`archetype_manager`, `barrier_handler`, `client_manager`, `round_manager`), `prompt_store.py`, `protocol_tokens.py`, `common_utils.py` copied from YSimulator and `ray_utils.py` from YDating (provenance and hashes in `docs/provenance.md`; identical files checked by hash)
- test: provenance table and hashes, independence from YSimulator, YSocial and the Flask reference stack
- feat(db): `rounds` table, `schema_migrations` registry, `init_db` (SQLAlchemy engine, SQLite in WAL mode or PostgreSQL), coordination database adapter and seed-derived UUID identifiers (`ids.py`)
- feat(config): `server_config` and `client_config` JSON Schemas with defaults (`schemas/config/`), `config_validation`, offline validator `python -m YForum.cli.validate` (schemas, consistency of slots per day), `example/empty_cycle`
- feat(server): Ray orchestrator actor (`ForumServer`) with the clock, a dynamic barrier, client lifecycle (register, heartbeat, complete, deregister, stale detection), JSON actor and request logs, and resume from the persisted round; no domain actions yet
- feat(client): slot loop with no actions, heartbeats, progress records and completion (`SimulationClient`); entry points `run_server.py` and `run_client.py`; `run_offline_gateway.py` and `YForum/YGateway` as a stub that answers 501 until F11
