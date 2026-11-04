"""Errors of the services.

The reference answers an invalid request with an HTTP status that the route decides (500 for most missing keys and
unknown entities, 400 or 404 for a few). ``InvalidRequest.status`` carries that status so that the adapter of the
golden traces (``tests/support/route_client.py``) and a future HTTP gateway can answer with the same class; the
services themselves know nothing of HTTP (Q-4: same observable behavior for valid inputs, same status class for
invalid ones).
"""


class InvalidRequest(ValueError):
    """The request cannot be served; ``status`` is the HTTP status class the reference answers with."""

    def __init__(self, message: str, status: int = 500, body=None):
        super().__init__(message)
        self.status = int(status)
        # body of the answer when the reference sends one with the error (else the adapter writes {"error": message})
        self.body = body
