"""tests/parity/llm-calls.md is generated from the reference agent: it must be current and cover every call site."""

from pathlib import Path

import pytest

from tools import gen_llm_calls

REFERENCE = Path(__file__).resolve().parents[2] / "YClientReddit"

pytestmark = pytest.mark.unit


@pytest.mark.skipif(not REFERENCE.exists(), reason="reference client not checked out")
def test_llm_calls_doc_is_current():
    assert gen_llm_calls.OUT.read_text(encoding="utf-8") == gen_llm_calls.render(REFERENCE)
