"""How a client talks to the server: one ``call`` for every route-named method and for the actor methods.

In a run the server is a Ray actor and a call is ``ray.get(actor.method.remote(...))``. In unit tests the server is
the plain ``ForumServerCore`` object and the call is direct, so the same client code runs in both without Ray.
"""

from typing import Any


class ServerLink:
    """A handle on the orchestrator: ``call("read", body)`` runs the method ``read`` of the server."""

    def __init__(self, server: Any, local: bool = False):
        self.server = server
        self.local = local

    def call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        target = getattr(self.server, method)
        if self.local:
            return target(*args, **kwargs)
        import ray

        return ray.get(target.remote(*args, **kwargs))
