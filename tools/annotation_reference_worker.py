#!/usr/bin/env python3
"""Runs the annotation functions of the REFERENCE (read-only) on the parity corpus: the oracle of ``scripts/annotation_parity.py``.

    python tools/annotation_reference_worker.py REFERENCE_ROOT INPUT.json OUT.json

The reference functions are executed from their own source files, not re-implemented: the server module
``y_server/content_analysis/textual_data.py`` and the client modules ``y_client/hashtag_text.py`` and
``y_client/topic_sampling.py`` are loaded by path (the packages ``y_server`` and ``y_client`` are not imported: their
``__init__`` start the application), and the methods of ``Agent`` (``y_client/classes/base_agent.py``) and the helper
``_looks_like_emotion_payload`` of ``routes/content_management.py`` are cut out of the source with ``ast`` and executed.
Nothing under the reference folder is written. A part that cannot run here (a package missing) is reported as
``{"skipped": reason}``, never as an empty result.
"""

import ast
import importlib.util
import json
import re
import sys
import types
from pathlib import Path

CLIENT_METHODS = (
    "__extract_components",
    "__clean_emotion",
    "__clean_text",
    "_strip_trailing_emotion_fragment",
    "_strip_prompt_scaffold",
    "_is_prompt_scaffold",
    "_looks_like_emotion_payload",
)


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def cut_functions(path, names, class_name=None):
    """The source of the named functions (or methods of ``class_name``) of a file, as a list of text blocks."""
    source = Path(path).read_text(encoding="utf-8")
    lines = source.splitlines()
    tree = ast.parse(source)
    scope = tree.body
    if class_name:
        scope = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name).body
    blocks = {}
    for node in scope:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            start = (node.decorator_list[0].lineno if node.decorator_list else node.lineno) - 1
            blocks[node.name] = "\n".join(lines[start : node.end_lineno])
    missing = set(names) - set(blocks)
    if missing:
        raise RuntimeError(f"not found in {path}: {sorted(missing)}")
    return blocks


def cut_assignment(path, name):
    """The source of the module-level assignment of ``name`` in a file."""
    source = Path(path).read_text(encoding="utf-8")
    lines = source.splitlines()
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return "\n".join(lines[node.lineno - 1 : node.end_lineno])
    raise RuntimeError(f"{name} not found in {path}")


class FakeDb:
    """Stands for ``db``: ``session.add`` keeps what the reference would have written."""

    def __init__(self):
        self.added = []
        self.session = types.SimpleNamespace(add=self.added.append, commit=lambda: None)


def attempt(fn):
    try:
        return {"value": fn()}
    except Exception as exc:  # the reference's own failure is an answer too
        return {"error": type(exc).__name__}


def main(argv) -> int:
    reference, input_file, out_file = Path(argv[1]).resolve(), argv[2], argv[3]
    sys.dont_write_bytecode = True
    data = json.loads(Path(input_file).read_text(encoding="utf-8"))
    texts = [item["text"] for item in data["texts"]]
    out = {}

    # ---- server: textual_data (VADER, toxicity) --------------------------------------------------------------
    class PostToxicity:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    modals = types.ModuleType("y_server.modals")
    modals.Post_Toxicity = PostToxicity
    sys.modules.setdefault("y_server", types.ModuleType("y_server"))
    sys.modules["y_server.modals"] = modals
    try:
        textual = load_module(
            "ref_textual_data", reference / "y_server" / "content_analysis" / "textual_data.py"
        )
    except ImportError as exc:
        textual = None
        out["vader"] = out["toxicity_mapping"] = out["toxicity_fallback"] = {"skipped": f"import: {exc}"}
        out["toxicity_model"] = {"skipped": f"import: {exc}"}
    if textual is not None:
        out["vader"] = [attempt(lambda t=t: textual.vader_sentiment(t)) for t in texts]
        mapping = []
        for scores in data["toxicity_scores"]:
            db = FakeDb()
            textual._persist_toxicity_scores("p1", db, scores)
            mapping.append({k: v for k, v in db.added[0].kwargs.items() if k != "post_id"})
        out["toxicity_mapping"] = mapping
        # the fallback: the model package is missing -> printed, no row, no exception
        fallback = []
        saved = sys.modules.get("detoxify", "absent")
        sys.modules["detoxify"] = None
        textual._DETOXIFY_SCORER = None
        try:
            for enabled in (True, False):
                db = FakeDb()
                textual.toxicity("hello there", None, "p1", db, enabled=enabled)
                fallback.append({"enabled": enabled, "rows": len(db.added)})
        finally:
            if saved == "absent":
                sys.modules.pop("detoxify", None)
            else:
                sys.modules["detoxify"] = saved
            textual._DETOXIFY_SCORER = None
        out["toxicity_fallback"] = fallback
        out["toxicity_model"] = model_scores(textual, texts[:40])
    out["should_annotate"] = (
        [
            [
                getattr(textual, name)(cfg)
                for name in ("should_annotate_toxicity", "should_annotate_sentiment", "should_annotate_emotions")
            ]
            for cfg in data["flag_configs"]
        ]
        if textual is not None
        else {"skipped": "no textual_data"}
    )

    # ---- client: hashtag_text, topic_sampling, Agent methods ---------------------------------------------------
    hashtag = load_module("ref_hashtag_text", reference.parent / "YClientReddit" / "y_client" / "hashtag_text.py")
    out["hashtag_extract"] = [hashtag.extract_hashtags(t) for t in texts]
    out["hashtag_normalize"] = [hashtag.normalize_hashtag(t) for t in data["tags"]]
    out["hashtag_key"] = [hashtag.hashtag_key(t) for t in data["tags"]]
    try:
        sampling = load_module(
            "ref_topic_sampling", reference.parent / "YClientReddit" / "y_client" / "topic_sampling.py"
        )
        import numpy as np

        out["topic_draws"] = [
            [sampling.pick_topic_index(case["data"], np.random.RandomState(case["seed"] + k)) for k in range(5)]
            for case in data["topic_cases"]
        ]
    except ImportError as exc:
        out["topic_draws"] = {"skipped": f"import: {exc}"}

    client_file = reference.parent / "YClientReddit" / "y_client" / "classes" / "base_agent.py"
    blocks = cut_functions(client_file, CLIENT_METHODS, "Agent")
    namespace = {"re": re, "json": json, "HASHTAG_PATTERN": hashtag.HASHTAG_PATTERN}
    exec(cut_assignment(client_file, "_PROMPT_SCAFFOLD_PATTERNS"), namespace)  # noqa: S102
    exec("class Agent:\n" + "\n\n".join(blocks.values()), namespace)  # noqa: S102 - the reference's own code
    agent = namespace["Agent"]()
    agent.emotions = data["emotions"]
    agent.name = "forumuser"
    out["extract_hashtags"] = [agent._Agent__extract_components(t, c_type="hashtags") for t in texts]
    out["extract_mentions"] = [agent._Agent__extract_components(t, c_type="mentions") for t in texts]
    replies = data["emotion_replies"]
    out["clean_emotion"] = [attempt(lambda r=r: agent._Agent__clean_emotion(r)) for r in replies]
    out["looks_like_emotion_client"] = [attempt(lambda r=r: agent._looks_like_emotion_payload(r)) for r in replies]
    out["clean_text"] = [attempt(lambda t=t: agent._Agent__clean_text(t)) for t in texts + replies]

    server_file = reference / "y_server" / "routes" / "content_management.py"
    block = cut_functions(server_file, ("_looks_like_emotion_payload",))["_looks_like_emotion_payload"]
    server_ns = {"re": re}
    exec(block, server_ns)  # noqa: S102
    out["looks_like_emotion_server"] = [server_ns["_looks_like_emotion_payload"](r) for r in replies]

    Path(out_file).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return 0


def model_scores(textual, texts):
    try:
        import detoxify  # noqa: F401
    except ImportError as exc:
        return {"skipped": f"detoxify is not installed ({exc})"}
    try:
        return [textual._detoxify_scores(t) for t in texts]
    except Exception as exc:  # the weights are downloaded on first use: no network is a skip, not a difference
        return {"skipped": f"the Detoxify model cannot be loaded ({type(exc).__name__}: {exc})"}


if __name__ == "__main__":
    sys.exit(main(sys.argv))
