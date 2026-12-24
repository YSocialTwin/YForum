"""Settings the package uses but ``MemoryConfig.from_mapping`` does not read."""

from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit
pytest.importorskip("yclient_memory")

from YForum.YClient import memory_runtime  # noqa: E402


def _engine(explicit=(), **settings):
    agent = SimpleNamespace(
        memory_enabled=True,
        memory_backend="simple_recent",
        name="a",
        user_id=1,
        memory_explicit_keys=frozenset(explicit),
        **settings,
    )
    return memory_runtime.build_agent_memory_engine(agent)[1]


def test_configured_settings_reach_the_package():
    settings = {f"memory_{name}": 7 for name in memory_runtime._UNMAPPED_SETTINGS}
    engine = _engine(explicit=settings, **settings)
    for name in memory_runtime._UNMAPPED_SETTINGS:
        assert getattr(engine.config, name) == 7


def test_settings_left_out_keep_the_package_defaults():
    reference = _engine().config
    engine = _engine(memory_nuance_cues_max_chars=320, memory_reflection_min_events=99)
    for name in memory_runtime._UNMAPPED_SETTINGS:
        assert getattr(engine.config, name) == getattr(reference, name)
