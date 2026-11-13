"""A client and a server in this process with the federation adapter on the server (no coordinator: the adapter alone)."""

from tests.support import federation_sdk
from tests.support.client_stub import LocalRun, client_config


def run_with_adapter(
    folder, agents=5, crosspost_mode="coordinator_rule", client_section=None, **config
):
    """``(LocalRun already started, adapter)``: the client has the federation on (`client_section`), the server the adapter."""
    federation_sdk.require()
    from YForum.YServer.federation import visibility
    from YForum.YServer.federation.adapter import YForumAdapter

    section = dict(enabled=True, seed=3, crosspost_mode=crosspost_mode, **(client_section or {}))
    cfg = client_config(
        simulation={"starting_agents": agents, **config.pop("simulation", {})},
        federation=section,
        **config,
    )
    run = LocalRun(folder, cfg)
    adapter = YForumAdapter("forum", 1, host=run.server, accounts={}, crosspost_mode=crosspost_mode)
    run.server._federation_adapter = adapter
    run.server.services.config.extra["federation_adapter"] = adapter
    run.server.federation_service = visibility.FederationService(adapter)
    return run.start(), adapter
