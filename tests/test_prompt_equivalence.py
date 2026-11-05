"""G6: the prompts rendered by YForum are, to the character, the ones of the reference on 200 fixed contexts.

``tests/golden/prompt_hashes.json`` is written by ``tools/gen_prompt_golden.py`` from the reference's own renderer.
"""

import json
import sys

import pytest

from tests.conftest import REPO_ROOT
from YForum import prompt_store as ps

sys.path.insert(0, str(REPO_ROOT / "tools"))
import prompt_contexts as pc  # noqa: E402

pytestmark = pytest.mark.unit
GOLDEN = json.loads(
    (REPO_ROOT / "tests" / "golden" / "prompt_hashes.json").read_text(encoding="utf-8")
)
DATA = REPO_ROOT / "YForum" / "YClient" / "data" / "prompts.json"


def template_of(entry):
    if entry["source"] == "config":
        node = json.loads(DATA.read_text(encoding="utf-8"))
        for part in entry["key"].strip("/").split("/"):
            node = node[part]
        return node
    return ps.get(entry["key"], entry["language"])


def test_the_golden_file_has_200_contexts_that_cover_every_template():
    assert GOLDEN["count"] == len(GOLDEN["contexts"]) == 200
    config_keys = {e["key"] for e in GOLDEN["contexts"] if e["source"] == "config"}
    assert len(config_keys) == 51
    assert {e["language"] for e in GOLDEN["contexts"]} == {"en", "it"}
    assert (
        len({(e["source"], e["key"], e["language"], e["variant"]) for e in GOLDEN["contexts"]})
        == 200
    )


@pytest.mark.parametrize(
    "entry",
    GOLDEN["contexts"],
    ids=lambda e: f"{e['source']}{e['key']}-{e['language']}-v{e['variant']}",
)
def test_prompt_hash_equals_the_reference(entry):
    digest = pc.render_hash(template_of(entry), entry["variant"], ps.fields_of, ps.render)
    assert digest == entry["sha256"]


def test_the_contexts_are_the_ones_the_tool_would_choose():
    ours = pc.contexts(DATA, REPO_ROOT / "YForum")
    assert [
        (e["source"], e["key"], e["language"], e["variant"]) for e in GOLDEN["contexts"]
    ] == ours
