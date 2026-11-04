"""User service: registration, lookup, existence, recommender update, timeline, author of a post.

Behavior of ``routes/user_managment.py`` of YServerReddit for the routes assigned to F3 (``/register``, ``/get_user``,
``/get_user_id``, ``/user_exists``, ``/update_user``, ``/get_user_from_post``, ``/get_username_from_post``,
``/timeline``). Every method takes the payload of the route and returns the body of the reference answer (plus ``id``
where the reference answer hides the id it created); a request the reference answers with an error status raises
``InvalidRequest`` with that status. Interests, custom features, opinions and churn are F8.
"""

from typing import Any, Dict, List

from YForum.YServer.services.common import is_id, require_id, require_key
from YForum.YServer.services.errors import InvalidRequest


def _int(value: Any, field: str) -> int:
    """``int(value)`` as the reference writes it: a value that is not an integer is an invalid request (500)."""
    try:
        return int(value)
    except (TypeError, ValueError):
        raise InvalidRequest(f"{field} must be an integer", 500)


class UserService:
    def __init__(self, services):
        self.repo = services.user_repo
        self.logger = services.logger

    def register(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/register``: create the user unless one with the same name and email exists.

        A name or email already used by another user answers ``{"status": 404}`` (the reference answers HTTP 200).
        """
        username = require_key(data, "name")
        email = require_key(data, "email")
        password = require_key(data, "password")
        leaning = require_key(data, "leaning")
        age = _int(require_key(data, "age"), "age")
        user_type = require_key(data, "user_type")
        oe, co, ex, ag, ne = (require_key(data, key) for key in ("oe", "co", "ex", "ag", "ne"))
        language = require_key(data, "language")
        education_level = require_key(data, "education_level")
        joined_on = require_id(require_key(data, "joined_on"), "joined_on", allow_sentinel=True)
        round_actions = _int(require_key(data, "round_actions"), "round_actions")
        owner = require_key(data, "owner")
        gender = require_key(data, "gender")
        nationality = require_key(data, "nationality")
        toxicity = require_key(data, "toxicity")
        daily_activity_level = data["daily_activity_level"] if "daily_activity_level" in data else 1
        # quirk of the reference, kept: the profession is read only when daily_activity_level is present
        profession = (
            require_key(data, "profession") if "daily_activity_level" in data else "unknown"
        )
        is_page = data["is_page"] if "is_page" in data else 0

        existing = self.repo.find_user(username=username, email=email)
        if existing is not None:
            return {"status": 200, "id": existing["id"]}
        user_id = self.repo.add_user(
            dict(
                username=username,
                email=email,
                password=password,
                leaning=leaning,
                age=age,
                user_type=user_type,
                oe=oe,
                co=co,
                ex=ex,
                ag=ag,
                ne=ne,
                recsys_type="default",
                language=language,
                education_level=education_level,
                joined_on=joined_on,
                round_actions=round_actions,
                owner=owner,
                gender=gender,
                nationality=nationality,
                toxicity=toxicity,
                is_page=is_page,
                daily_activity_level=daily_activity_level,
                profession=profession,
            )
        )
        if user_id is None:
            return {"status": 404}
        return {"status": 200, "id": user_id}

    def get_user(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/get_user``: the stored user as a dict, ``InvalidRequest(404)`` when there is none."""
        username = require_key(data, "username")
        email = require_key(data, "email")
        user = self.repo.find_user(username=username, email=email)
        if user is None:
            raise InvalidRequest("User not found", 404)
        return {
            "id": user["id"],
            "username": user["username"],
            "email": user["email"],
            "leaning": user["leaning"],
            "age": int(user["age"]),
            "user_type": user["user_type"],
            "password": user["password"],
            "ag": user["ag"],
            "ne": user["ne"],
            "ex": user["ex"],
            "co": user["co"],
            "oe": user["oe"],
            "rec_sys": user["recsys_type"],
            "language": user["language"],
            "education_level": user["education_level"],
            "joined_on": user["joined_on"],
            "owner": user["owner"],
            "round_actions": user["round_actions"],
            "frec_sys": user["frecsys_type"],
            "gender": user["gender"],
            "nationality": user["nationality"],
            "toxicity": user["toxicity"],
            "is_page": user["is_page"],
            "daily_activity_level": (
                user["daily_activity_level"] if user["daily_activity_level"] is not None else 1
            ),
            "profession": user["profession"],
        }

    def get_user_id(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/get_user_id``: ``{"id": id}``, ``{"id": None}`` for an unknown name."""
        user = self.repo.find_user(username=require_key(data, "username"))
        return {"id": user["id"] if user is not None else None}

    def user_exists(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/user_exists``: ``{"status": 200, "id": ...}`` or ``{"status": 404}``."""
        user = self.repo.find_user(
            username=require_key(data, "name"), email=require_key(data, "email")
        )
        if user is None:
            return {"status": 404}
        return {"status": 200, "id": user["id"]}

    def update_user(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/update_user``: set the content and follow recommender of a user; unknown users are ignored."""
        username = require_key(data, "username")
        email = require_key(data, "email")
        user = self.repo.find_user(username=username, email=email)
        if user is not None:
            values = {}
            if "recsys_type" in data:
                values["recsys_type"] = data["recsys_type"]
            if "frecsys_type" in data:
                values["frecsys_type"] = data["frecsys_type"]
            if values:
                self.repo.update_user(user["id"], values)
        return {"status": 200}

    def get_user_from_post(self, data: Dict[str, Any]):
        """``/get_user_from_post``: the username of the author, or an error body with ``status`` 404."""
        post_id = require_key(data, "post_id")
        if not is_id(post_id):
            return {"error": "Post not found", "status": 404}
        author = self.repo.get_post_author(post_id)
        if author is None:
            missing = "User not found" if self.repo.post_exists(post_id) else "Post not found"
            return {"error": missing, "status": 404}
        return author["username"]

    def get_username_from_post(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """``/get_username_from_post``: ``{"status": 200, "user_id", "username"}`` or an error body."""
        post_id = data.get("post_id") if isinstance(data, dict) else None
        if not is_id(post_id):
            return {"error": "Invalid post_id", "status": 400}
        author = self.repo.get_post_author(post_id)
        if author is None:
            missing = "User not found" if self.repo.post_exists(post_id) else "Post not found"
            return {"error": missing, "status": 404}
        return {"status": 200, "user_id": author["id"], "username": author["username"]}

    def timeline(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """``/timeline``: the posts of a user, newest first; an unknown user is ``InvalidRequest(500)``."""
        user_id = require_key(data, "user_id")
        if not is_id(user_id) or self.repo.get_user(user_id) is None:
            raise InvalidRequest("user not found", 500)
        return self.repo.get_timeline(user_id)
