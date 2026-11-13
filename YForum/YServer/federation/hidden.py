"""The accounts left out of what the agents see while a request is served (federation, guide 4.10.1).

``hiding(ids)`` sets them for the duration of a block; the recommender queries read ``current_hidden()`` and leave the posts,
users and follows of those accounts out. Without a federation the set is never set, so nothing changes (INV-01).
"""

import contextlib
import contextvars

_hidden = contextvars.ContextVar("federation_hidden", default=())


def current_hidden():
    """The ids of the accounts to leave out (an empty tuple when nothing is hidden)."""
    return _hidden.get()


@contextlib.contextmanager
def hiding(hidden_ids):
    """Inside the block the recommender queries leave out the accounts in ``hidden_ids`` (computed once per request)."""
    token = _hidden.set(tuple(hidden_ids))
    try:
        yield
    finally:
        _hidden.reset(token)
