# Provenance: adapted from YSimulator YSimulator/YServer/action_processors/unfollow_processor.py (commit 2fc1721).
# Changes: same service call as FollowProcessor with the action word unfollow
"""Unfollow processor: an agent stops following another account."""

from YForum.YServer.action_processors.follow_processor import FollowProcessor


class UnfollowProcessor(FollowProcessor):
    action_type = "UNFOLLOW"
    follow_action = "unfollow"
