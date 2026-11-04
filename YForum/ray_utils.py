"""Ray runtime defaults shared by the server and client entry points."""

import os


def configure_ray_environment() -> None:
    """Make a local experiment connect without a token.

    Recent Ray releases can run a cluster in token-authentication mode; the server and the clients of an
    experiment run on the same machine and exchange only the data of the simulation, so the default here is
    ``RAY_AUTH_MODE=disabled``. A researcher who runs the cluster across machines sets ``RAY_AUTH_MODE=token``
    and ``RAY_AUTH_TOKEN`` in the environment: an explicit value is never overridden.
    """
    os.environ.setdefault("RAY_AUTH_MODE", "disabled")
