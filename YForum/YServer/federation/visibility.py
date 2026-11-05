# Provenance: adapted from YServerReddit y_server/federation/visibility.py (commit efc237a).
# Changes: no Flask: the five routes /federation/* are methods of FederationService; the posts, users and follows of the accounts that are not active are left out by the recommender queries (they run on SQLAlchemy Core, where the reference's ORM listener has no hold), which read a context variable that the server sets around /read, /search, /read_mentions and /follow_suggestions; ids are UUID strings (D-1); destinations answers 422 for a missing user_id (the reference for a non-integer)
"""Invisibility of the accounts that are not active on this platform (guide 4.10.1) and the client-facing list.

Active only when the federation is on (install() is called by build_gate): for the requests that build
recommendations, search results, mention lists and follow suggestions, posts, users and follows of dormant or left
accounts are left out of every query. Nothing changes without the federation (INV-01)."""

from YForum.YServer.federation.hidden import current_hidden, hiding  # noqa: F401  (re-exported)
from YForum.YServer.services.errors import InvalidRequest

HIDING_ROUTES = ("read", "search", "read_mentions", "follow_suggestions")


def install():
    """Kept for symmetry with the reference (``visibility.install(app)``): the recommender queries read ``current_hidden()``."""


def uninstall():
    """Kept for symmetry with the reference."""


class FederationService:
    """The five routes of the reference (``y_server/federation/visibility.py``) as methods; they exist only with the federation on."""

    def __init__(self, adapter):
        self.adapter = adapter

    def inactive_users(self, data=None):
        """``GET /federation/inactive_users``: ``{"inactive": [user ids of the dormant or left accounts]}``."""
        return {"inactive": self.adapter.inactive_user_ids()}

    def destinations(self, data=None):
        """``GET /federation/destinations?user_id=``: the members where the agent can post now, and their platform and name."""
        raw = (data or {}).get("user_id")
        if raw in (None, "") or isinstance(raw, bool):
            raise InvalidRequest("user_id is required", 422, {"error": "user_id is required"})
        uid = str(raw)
        return {
            "destinations": self.adapter.destination_members(uid),
            "members": self.adapter.destination_info(uid),
        }

    def provisioned(self, data=None):
        """``GET /federation/provisioned[?all=1]``: the accounts created on request, the ones not adopted by a client yet or all of them."""
        everything = str((data or {}).get("all", "")) in ("1", "true", "True")
        return {"accounts": self.adapter.provisioned_accounts(include_adopted=everything)}

    def provisioned_adopted(self, data=None):
        """``POST /federation/provisioned/adopted``: the client took these accounts."""
        ids = (data or {}).get("user_ids", [])
        self.adapter.mark_adopted(ids if isinstance(ids, list) else [])
        return {"ok": True}

    def attention(self, data=None):
        """``GET /federation/attention``: ``{"multipliers": {user id: multiplier}}`` of the day (accounts not listed: 1)."""
        return {"multipliers": {str(k): v for k, v in self.adapter.attention_multipliers().items()}}


class NoFederationService(FederationService):
    """What the routes answer while the federation is off in the reference: they do not exist. Here they answer the empty lists."""

    def __init__(self):
        super().__init__(None)

    def inactive_users(self, data=None):
        return {"inactive": []}

    def destinations(self, data=None):
        return {"destinations": [], "members": []}

    def provisioned(self, data=None):
        return {"accounts": []}

    def provisioned_adopted(self, data=None):
        return {"ok": True}

    def attention(self, data=None):
        return {"multipliers": {}}
