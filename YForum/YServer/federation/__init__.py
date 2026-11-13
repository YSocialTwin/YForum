# Provenance: adapted from YServerReddit y_server/federation/__init__.py (commit efc237a); the hook of the server of YDating (YDating/YServer/federation/__init__.py, commit 7279981).
# Changes: init_federation(config) -> build_gate(server, config) over the ForumServerCore; the adapter reaches the database through the server; the adapter is also handed to the services (``services.config.extra["federation_adapter"]``), which is where /post and /share look for it; no Flask application
"""Federation hooks of YForum (opt-in, guide 4.8).

With the `federation` section of the server configuration absent or `enabled: false` nothing here is imported beyond
this file, the server's `_federation_gate` stays None and it behaves exactly as without federation (INV-01). With it
enabled the SDK `ysocial_federation` (repository YFederation) must be importable on the server: it is an optional
dependency, as in the reference."""

import logging
import os

log = logging.getLogger("YForum.federation")


def sdk_available() -> bool:
    """True when the SDK `ysocial_federation` can be imported."""
    try:
        import ysocial_federation  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def build_adapter(server, section):
    """The adapter of `server` for the `federation` section: it records the cross-posts, joins nothing.

    The offline gateway (a person plays while the server is stopped) uses only this: the cross-post is written to
    `federation_crosspost` and leaves at the first barrier after the server starts again."""
    from . import visibility
    from .adapter import YForumAdapter
    from .tables import ensure_tables

    section = dict(section)
    section.setdefault("exp_id", os.path.basename(str(server.config_path)) or None)
    ensure_tables(server.engine)
    adapter = YForumAdapter(
        section["member"],
        int(section.get("federation_id", 1)),
        host=server,
        accounts=section.get("accounts"),
        export_policy=section.get("export_policy", "marked"),
        emit_exposures=bool(section.get("exposures", False)),
        crosspost_mode=section.get("crosspost_mode", "coordinator_rule"),
        topic_migration=bool(section.get("topic_migration", False)),
        bindings_file=section.get("bindings_file"),
        crosspost_content=(section.get("crosspost_content") or None),
    )
    server._federation_adapter = adapter
    server.services.config.extra["federation_adapter"] = adapter
    server.federation_service = visibility.FederationService(adapter)
    visibility.install()
    return section, adapter


def build_gate(server, config):
    """Create the gate from config["federation"] for `server`, or None when the federation is off.

    With `config["offline"]` (the short-lived server of the offline gateway) only the adapter is built and no gate.
    """
    section = (config or {}).get("federation") or {}
    if not section.get("enabled"):
        return None
    if (config or {}).get("offline"):
        if (
            not sdk_available()
        ):  # no SDK: the cross-posts of a person stay local, as without a federation
            return None
        build_adapter(server, section)
        return None
    from ysocial_federation.gate import FederationGate

    from .gate import SafeGate

    section, adapter = build_adapter(server, section)
    gate = SafeGate(FederationGate(adapter, section))
    gate.start(adapter.local_round())
    return gate


def reset_federation(server) -> None:
    """Switch the federation off again (used by tests)."""
    from . import visibility

    server._federation_gate = None
    server._federation_adapter = None
    server.services.config.extra.pop("federation_adapter", None)
    server.federation_service = visibility.NoFederationService()
    visibility.uninstall()
