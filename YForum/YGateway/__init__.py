"""Gateway between the web front end and the server for the people who play (arrives with F11).

F1 only reserves the package: ``run_offline_gateway.py`` answers 501 until the human-participant
phase defines the operations.
"""

from .offline import handle_offline

__all__ = ["handle_offline"]
