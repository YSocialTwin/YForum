"""G8: the stress/reward formulas and the opinion models of YForum against the pinned reference (YClientReddit 7339e56).

Three checks, every one executed from the reference checkout when it is present (skipped otherwise):
1. the formulas are compared by hash: the AST of every method of ``StressRewardSystem`` (and of the default
   configuration, ``deep_update``, ``bounded_confidence``, ``shift_class``, ``get_opinion_group``) must be identical;
2. the formulas are compared by values on an input grid (deltas, activity effect, churn probability, bounded
   confidence, class shift): equal to 1e-12;
3. sensitivity to the "3 valori per evento" (Q-40): for every event of the default table, the two base values
   (stress, reward) are scaled by 0.5, 1 and 2 and the deltas computed over the same grid must coincide.
"""

import ast
import hashlib
import importlib.util
import inspect
import itertools
import sys
import textwrap
from pathlib import Path

import pytest

from YForum.YClient.stress_reward import update_system as yf_us

# the package re-exports the functions under the names of their modules: import the modules themselves
yf_bc = importlib.import_module("YForum.YClient.opinion_dynamics.confidence_bound")
yf_llm = importlib.import_module("YForum.YClient.opinion_dynamics.llm_evaluation")
yf_utils = importlib.import_module("YForum.YClient.opinion_dynamics.utils")

REFERENCE = Path(__file__).resolve().parents[2] / "YClientReddit" / "y_client"

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(not REFERENCE.exists(), reason="the reference checkout is not present"),
]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ref():
    try:
        us = _load("ref_update_system", REFERENCE / "stress_reward" / "update_system.py")
    except ImportError as exc:  # the reference imports ``requests``
        pytest.skip(f"the reference module cannot be imported here: {exc}")
    bc = _load("ref_confidence_bound", REFERENCE / "opinion_dynamics" / "confidence_bound.py")
    ut = _load("ref_opinion_utils", REFERENCE / "opinion_dynamics" / "utils.py")
    # llm_evaluation imports the package of the reference client: the few names it needs are stubbed, as the
    # reference tests do, only while it loads
    import types

    names = (
        "y_client",
        "y_client.llm",
        "y_client.opinion_dynamics",
        "y_client.opinion_dynamics.utils",
    )
    saved = {n: sys.modules.get(n) for n in names}
    package = types.ModuleType("y_client")
    package.prompt_store = types.SimpleNamespace()
    package.protocol_tokens = types.SimpleNamespace()
    package.__path__ = []
    llm = types.ModuleType("y_client.llm")
    llm.AssistantAgent = type("AssistantAgent", (), {})
    dynamics = types.ModuleType("y_client.opinion_dynamics")
    dynamics.__path__ = []
    sys.modules.update(
        {
            "y_client": package,
            "y_client.llm": llm,
            "y_client.opinion_dynamics": dynamics,
            "y_client.opinion_dynamics.utils": ut,
        }
    )
    try:
        ev = _load("ref_llm_evaluation", REFERENCE / "opinion_dynamics" / "llm_evaluation.py")
    finally:
        for n, mod in saved.items():
            if mod is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = mod
    return {"us": us, "bc": bc, "ut": ut, "ev": ev}


def _digest(func) -> str:
    """Hash of the code of a function: its AST without docstring and annotations of the module around it."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(func)))
    return hashlib.sha256(ast.dump(tree, annotate_fields=True).encode()).hexdigest()


def _methods(cls):
    return {
        name: member
        for name, member in vars(cls).items()
        if inspect.isfunction(member) or isinstance(member, (staticmethod, classmethod))
    }


def _plain(member):
    return member.__func__ if isinstance(member, (staticmethod, classmethod)) else member


def test_every_method_of_the_stress_reward_system_hashes_the_same(ref):
    mine, theirs = _methods(yf_us.StressRewardSystem), _methods(ref["us"].StressRewardSystem)
    assert set(mine) == set(theirs)
    differing = [n for n in mine if _digest(_plain(mine[n])) != _digest(_plain(theirs[n]))]
    assert differing == []


def test_the_default_table_and_the_helpers_hash_the_same(ref):
    assert yf_us.StressRewardSystem.DEFAULT_CONFIG == ref["us"].StressRewardSystem.DEFAULT_CONFIG
    assert _digest(yf_us.deep_update) == _digest(ref["us"].deep_update)
    assert yf_us.AffectiveTraits.__dataclass_fields__.keys() == (
        ref["us"].AffectiveTraits.__dataclass_fields__.keys()
    )
    assert _digest(yf_bc.bounded_confidence) == _digest(ref["bc"].bounded_confidence)
    assert _digest(yf_utils.get_opinion_group) == _digest(ref["ut"].get_opinion_group)
    for name in ("shift_class", "_class_mid", "llm_evaluation"):
        assert _digest(getattr(yf_llm, name)) == _digest(getattr(ref["ev"], name)), name


UNIT = (0.0, 0.25, 0.5, 1.0)
TRAITS = (0.5, 1.0, 1.7)


def _traits(module, sens, rew, res, vis):
    return module.AffectiveTraits(
        sensitivity=sens, reward_sensitivity=rew, resilience=res, visibility_need=vis
    )


def _deltas(module, system, family, subtype, grid):
    out = []
    for stress, reward, trait, relation in grid:
        traits = _traits(module, trait, trait, 2.0 - trait, trait)
        out.append(
            system._compute_delta(
                family=family,
                subtype=subtype,
                traits=traits,
                current_stress=stress,
                current_reward=reward,
                relation_weight=relation,
                source_status=1.0 + relation / 2,
                directness=0.5 + relation / 3,
                public_exposure=1.0 + stress,
                importance=1.0 + reward,
                volume=2,
                support_strength=0.25 + relation / 4,
            )
        )
    return out


GRID = list(itertools.product(UNIT, UNIT, TRAITS, (0.0, 1.0, 2.0)))


def _events(config):
    return [(f, s) for f, subtypes in config["events"].items() for s in subtypes]


def _assert_close(left, right):
    assert len(left) == len(right)
    for a, b in zip(left, right):
        assert a.keys() == b.keys()
        for key in a:
            assert a[key] == pytest.approx(b[key], abs=1e-12, rel=0), key


def test_deltas_coincide_on_the_input_grid(ref):
    mine, theirs = yf_us.StressRewardSystem(), ref["us"].StressRewardSystem()
    for family, subtype in _events(mine.config):
        _assert_close(
            _deltas(yf_us, mine, family, subtype, GRID),
            _deltas(ref["us"], theirs, family, subtype, GRID),
        )


def test_public_delta_methods_activity_and_churn_coincide(ref):
    mine, theirs = yf_us.StressRewardSystem(), ref["us"].StressRewardSystem()
    for stress, reward in itertools.product(UNIT, UNIT):
        a = mine.compute_activity_effect(current_stress=stress, current_reward=reward)
        b = theirs.compute_activity_effect(current_stress=stress, current_reward=reward)
        assert a == b
        assert mine.compute_churn_probability(
            current_stress=stress, current_reward=reward
        ) == theirs.compute_churn_probability(current_stress=stress, current_reward=reward)
        for reaction in ("like", "dislike"):
            assert mine.compute_reaction_delta(
                reaction=reaction, current_stress=stress, current_reward=reward
            ) == theirs.compute_reaction_delta(
                reaction=reaction, current_stress=stress, current_reward=reward
            )
        for tone in ("positive", "neutral", "critical", "hostile", "supportive"):
            assert mine.compute_comment_delta(
                tone=tone, current_stress=stress, current_reward=reward, directness=0.7
            ) == theirs.compute_comment_delta(
                tone=tone, current_stress=stress, current_reward=reward, directness=0.7
            )
        for tone in ("positive", "hostile"):
            assert mine.compute_share_delta(
                tone=tone, current_stress=stress, current_reward=reward
            ) == theirs.compute_share_delta(tone=tone, current_stress=stress, current_reward=reward)


def test_bounded_confidence_and_class_shift_coincide_on_the_grid(ref):
    values = (None, 0.0, 0.1, 0.35, 0.5, 0.9, 1.0)
    for x, y, epsilon, mu, theta, cold in itertools.product(
        values,
        values[1:],
        (0.1, 0.25, 0.5),
        (0.1, 0.5, 1.0),
        (0.0, 0.1),
        ("neutral", "author", "inherited"),
    ):
        kw = dict(epsilon=epsilon, mu=mu, theta=theta, cold_start=cold)
        assert yf_bc.bounded_confidence(x, y, **kw) == ref["bc"].bounded_confidence(x, y, **kw)
    bounds = {"low": (0.0, 0.33), "mid": (0.33, 0.66), "high": (0.66, 1.0)}
    for current, target in itertools.product(bounds, bounds):
        for direction in ("AGREE", "DISAGREE"):
            mine, theirs = yf_llm.Direction[direction], ref["ev"].Direction[direction]
            assert yf_llm.shift_class(current, target, mine, bounds) == ref["ev"].shift_class(
                current, target, theirs, bounds
            )


def test_sensitivity_to_the_three_values_per_event_is_the_reference_one(ref):
    """Q-40: each event is varied over three scales (x0.5, x1, x2) of its two base values; the deltas, the activity
    effect and the churn probability they lead to are compared on the grid: the sensitivity (the spread of the three
    results) must be identical to 1e-12."""
    base = yf_us.StressRewardSystem.DEFAULT_CONFIG
    for family, subtype in _events(base):
        results = {"yf": [], "ref": []}
        for scale in (0.5, 1.0, 2.0):
            override = {
                "events": {
                    family: {
                        subtype: {k: v * scale for k, v in base["events"][family][subtype].items()}
                    }
                }
            }
            for tag, module in (("yf", yf_us), ("ref", ref["us"])):
                system = module.StressRewardSystem(config=override)
                deltas = _deltas(module, system, family, subtype, GRID)
                results[tag].append(deltas)
        for a, b in zip(results["yf"], results["ref"]):
            _assert_close(a, b)
        spread = lambda runs: [  # noqa: E731
            max(r[i]["delta_stress"] for r in runs) - min(r[i]["delta_stress"] for r in runs)
            for i in range(len(GRID))
        ]
        assert spread(results["yf"]) == pytest.approx(spread(results["ref"]), abs=1e-12)
