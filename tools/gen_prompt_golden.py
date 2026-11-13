#!/usr/bin/env python3
"""Writes tests/golden/prompt_hashes.json: the SHA-256 of 200 prompts rendered by the REFERENCE (YClientReddit).

    python tools/gen_prompt_golden.py --reference-client ../YClientReddit [--out tests/golden/prompt_hashes.json]

The reference module ``y_client/prompt_store.py`` is loaded from its file (the reference tree is never written to) and
asked to render each context of ``tools/prompt_contexts.py``: a template of ``config_files/prompts.json`` with
``render``, a template of the internal pack with ``get`` (language fallback included) and ``render``. The test
``tests/test_prompt_equivalence.py`` renders the same contexts with YForum and compares the hashes.
"""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prompt_contexts as pc  # noqa: E402


def load_reference(client: Path):
    path = client / "y_client" / "prompt_store.py"
    spec = importlib.util.spec_from_file_location("reference_prompt_store", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference-client", required=True)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "tests" / "golden" / "prompt_hashes.json"))
    args = ap.parse_args(argv)
    client = Path(args.reference_client)
    ps = load_reference(client)
    entries = []
    for source, key, language, variant in pc.contexts(client / "config_files" / "prompts.json", client / "y_client"):
        if source == "config":
            template = json.loads((client / "config_files" / "prompts.json").read_text(encoding="utf-8"))
            for part in key.strip("/").split("/"):
                template = template[part]
        else:
            template = ps.get(key, language)
        digest = pc.render_hash(template, variant, ps.fields_of, ps.render)
        entries.append({"source": source, "key": key, "language": language, "variant": variant, "sha256": digest})
    Path(args.out).write_text(
        json.dumps({"reference": "YClientReddit y_client/prompt_store.py", "count": len(entries), "contexts": entries}, indent=1) + "\n",
        encoding="utf-8",
    )
    print(f"{len(entries)} contexts written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
