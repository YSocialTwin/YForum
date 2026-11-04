"""Follow recommender descriptors: the parameters of a ``/follow_suggestions`` request (see ``content.py``)."""

from typing import Any, Dict, Optional


class FollowRecSys:
    """Random suggestions."""

    name = "FollowRecSys"
    mode = "random"

    def __init__(self, n_neighbors: int = 10, leaning_bias: int = 1):
        self.n_neighbors = n_neighbors
        self.params: Dict[str, Any] = {
            "mode": self.mode,
            "n_neighbors": n_neighbors,
            "leaning_biased": leaning_bias,
        }

    def add_user_id(self, uid: Optional[str]) -> None:
        self.params["user_id"] = uid

    def request(self, user_id: Optional[str] = None) -> Dict[str, Any]:
        """Body of a ``/follow_suggestions`` request."""
        body = dict(self.params)
        if user_id is not None:
            body["user_id"] = user_id
        return body


class CommonNeighbors(FollowRecSys):
    name, mode = "CommonNeighbors", "common_neighbors"


class Jaccard(FollowRecSys):
    name, mode = "Jaccard", "jaccard"


class AdamicAdar(FollowRecSys):
    name, mode = "AdamicAdar", "adamic_adar"


class PreferentialAttachment(FollowRecSys):
    name, mode = "PreferentialAttachment", "preferential_attachment"


FOLLOW_RECSYS = {
    cls.name: cls
    for cls in (FollowRecSys, CommonNeighbors, Jaccard, AdamicAdar, PreferentialAttachment)
}
