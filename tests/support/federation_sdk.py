"""The optional federation SDK (``ysocial_federation``, repository YFederation) for the tests.

The SDK is an optional dependency, as in the reference: when it is not importable the federation tests are SKIPPED and
the runtime works without it. ``require()`` looks for it in the installed packages, then in the reference checkouts
(``YFORUM_REF_ROOT/YFederation``, the folder next to the repository by default) and skips the module when it is not there.
"""

import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def sdk_folder():
    root = Path(os.environ.get("YFORUM_REF_ROOT") or REPO.parent)
    folder = root / "YFederation"
    return folder if (folder / "ysocial_federation").is_dir() else None


def available() -> bool:
    try:
        import ysocial_federation  # noqa: F401

        return True
    except ImportError:
        pass
    folder = sdk_folder()
    if folder is None:
        return False
    # the SDK repository has a ``tools`` package of its own that would shadow ours: the folder is on the path only while the
    # package is imported (its submodules are found through the package's own ``__path__``)
    sys.path.insert(0, str(folder))
    try:
        import ysocial_federation  # noqa: F401,F811

        return True
    except ImportError:
        return False
    finally:
        sys.path.remove(str(folder))


def require():
    """Skip the calling test module when the SDK is not available."""
    if not available():
        pytest.skip(
            "the federation SDK (ysocial_federation, repository YFederation) is not installed",
            allow_module_level=True,
        )
