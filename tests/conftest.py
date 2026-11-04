"""Shared fixtures of the YForum test suite."""

import os
import shutil
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def reference_root() -> Path:
    """Folder that holds the frozen reference checkouts (``YSimulator/``, ``YDating/``).

    ``YFORUM_REF_ROOT`` overrides it; by default the folder next to this repository, which is
    ``external/`` when YForum is checked out inside YSocial.
    """
    return Path(os.environ.get("YFORUM_REF_ROOT") or REPO_ROOT.parent)


@pytest.fixture
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture
def experiment(tmp_path):
    """Copy an example experiment folder into a temporary directory and return its path."""

    def _copy(name: str) -> Path:
        destination = tmp_path / name
        shutil.copytree(REPO_ROOT / "example" / name, destination)
        return destination

    return _copy


@pytest.fixture
def sqlite_engine(tmp_path):
    from YForum.utils.init_db import create_database_engine
    from YForum.YServer.classes.models import Base

    engine = create_database_engine({"type": "sqlite", "sqlite": {"filename": "test.db"}}, tmp_path)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()
