"""F9: the scripted memory scenario (scripts/memory_scenario.py): its mechanics, with providers that stand in for the model.

The real criterion (recall in Italian >= 80% of English with ``embeddinggemma``) needs Ollama and is judged by the script
itself; here a provider that maps a memory and its paraphrase to the same vector (and one that only does it for English)
shows that the check passes and fails as it should.
"""

import importlib.util
import json

import pytest

from tests.conftest import REPO_ROOT
from tests.support.differential import reference_root

pytestmark = pytest.mark.integration


def load_script():
    spec = importlib.util.spec_from_file_location(
        "memory_scenario", REPO_ROOT / "scripts" / "memory_scenario.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TopicProvider:
    """A memory and the question about it share one direction; ``languages`` are the ones it understands."""

    available = True
    model_name = "topic-stand-in"

    def __init__(self, scenario, languages):
        self.size = len(scenario.TOPICS) + 1
        self.known = {}
        for index, topic in enumerate(scenario.TOPICS):
            for language in languages:
                self.known[topic[language]] = index
                self.known[topic[2 + language]] = index

    def embed_text(self, text):
        vector = [0.0] * self.size
        vector[self.known.get(text, self.size - 1)] = 1.0
        if (
            text not in self.known
        ):  # distractors and unknown texts: a direction of their own, slightly varied
            vector[-1] = 1.0
            vector[hash(text) % (self.size - 1)] += 0.01
        return vector

    def embed_texts(self, texts):
        return [self.embed_text(t) for t in texts]


def test_the_recall_check_passes_when_italian_is_understood_as_well_as_english():
    scenario = load_script()
    row = scenario.recall_check("stand_in", TopicProvider(scenario, (0, 1)), criterion=True)
    assert row["status"] == "pass" and row["ratio"] == pytest.approx(1.0)


def test_the_recall_check_fails_when_italian_is_not_understood():
    scenario = load_script()
    row = scenario.recall_check("stand_in", TopicProvider(scenario, (0,)), criterion=True)
    assert row["status"] == "fail" and row["ratio"] < scenario.RECALL_THRESHOLD


def test_lexical_and_fake_rows_are_information_and_the_real_row_is_skipped_without_ollama(tmp_path):
    scenario = load_script()
    out = tmp_path / "result.json"
    code = scenario.main(["--out", str(out), "--ollama-url", "http://127.0.0.1:9"])
    checks = {c["name"]: c for c in json.loads(out.read_text())["checks"]}
    assert code == 0
    assert checks["recall_it_vs_en_lexical"]["status"] == "info"
    assert checks["recall_it_vs_en_fake_embeddings"]["status"] == "info"
    assert checks["recall_it_vs_en_real_embeddings"]["status"] == "skipped"
    assert "does not answer" in checks["recall_it_vs_en_real_embeddings"]["detail"]


def test_the_reference_recalls_the_same_items_in_the_same_order():
    if not (reference_root() / "y_server").exists():
        pytest.skip("the reference server is not checked out")
    row = load_script().reference_check()
    assert row["status"] == "pass", row["detail"]
