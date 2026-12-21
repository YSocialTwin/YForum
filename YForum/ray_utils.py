"""Ray runtime defaults shared by the server, client and gateway entry points."""

from YForum.ray_security import configure_ray_security_lenient


def configure_ray_environment() -> str:
    """Apply the Ray exposure policy (see ``YForum/ray_security.py``) and return the mode.

    By default every Ray port stays on 127.0.0.1 and token authentication is on, with the token in
    ``$YSOCIAL_HOME/ray/auth_token`` (``~/.ysocial/ray`` without YSocial, mode 0600). To run the cluster across
    machines set ``YSOCIAL_RAY_MODE=cluster`` and the same ``RAY_AUTH_TOKEN`` (or ``RAY_AUTH_TOKEN_PATH``) on every
    machine. Call it before the first ``import ray`` of the process: Ray reads ``RAY_AUTH_MODE`` when imported. If
    Ray was already imported (tests, embedding), the process keeps Ray's mode and the mismatch is logged.
    """
    return configure_ray_security_lenient()
