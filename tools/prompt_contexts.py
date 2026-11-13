"""The 200 fixed rendering contexts of the prompt-equivalence golden file (shared by the generator and the test).

A context is (source, key, language, variant): the template of ``prompts.json`` (``config``) or of the internal pack
(``internal``) rendered in a language with a deterministic scope. The scope gives every root field a probe whose text
depends on the root, the path walked from it and the variant, so a wrong lookup, a missing field or a changed
placeholder changes the text. Nothing here imports a reference or a YForum module: ``render`` is passed in.
"""

import hashlib
import json
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Tuple

VARIANTS = (0, 1)
SERVICE_PREFIXES = ("llm_service__", "vllm_service__")
TOTAL = 200


class Probe:
    """Any attribute or index is another probe; the text says how it was reached."""

    def __init__(self, path: str, variant: int):
        self._path = path
        self._variant = variant

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return Probe(f"{self._path}.{name}", self._variant)

    def __getitem__(self, index):
        return Probe(f"{self._path}[{index}]", self._variant)

    def __iter__(self):
        return iter([Probe(f"{self._path}[0]", self._variant), Probe(f"{self._path}[1]", self._variant)])

    def __str__(self):
        return f"<{self._path}|v{self._variant}>"

    def __format__(self, spec):
        number = (len(self._path) + 7 * self._variant) / 3
        return format(number, spec) if spec else str(self)


def scope_for(roots, variant: int) -> Dict[str, object]:
    """Every root is a probe (iterable, so a ``join`` works too)."""
    scope: Dict[str, object] = {}
    for root in sorted(roots):
        scope[root] = Probe(root, variant)
    return scope


def templates(config_file: Path, internal_dir: Path) -> Iterator[Tuple[str, str, Dict[str, str]]]:
    """(source, key, {language: template}) for every template of both files, in file order."""

    def walk(node, where):
        if isinstance(node, str):
            yield where, node
        elif isinstance(node, dict):
            for k, v in node.items():
                yield from walk(v, f"{where}/{k}")

    for key, text in walk(json.loads(config_file.read_text(encoding="utf-8")), ""):
        yield "config", key, {"en": text}
    english = json.loads((internal_dir / "prompts_internal.json").read_text(encoding="utf-8"))
    italian_path = internal_dir / "prompts_internal.it.json"
    italian = json.loads(italian_path.read_text(encoding="utf-8")) if italian_path.exists() else {}
    for key, text in english.items():
        if key.startswith(SERVICE_PREFIXES):  # keys of the YSimulator LLM service, not of the reference (Q-33)
            continue
        langs = {"en": text}
        if key in italian:
            langs["it"] = italian[key]
        yield "internal", key, langs


def contexts(config_file: Path, internal_dir: Path) -> List[Tuple[str, str, str, int]]:
    items = list(templates(config_file, internal_dir))
    out: List[Tuple[str, str, str, int]] = [(s, k, "en", 0) for s, k, _ in items]
    out += [(s, k, "it", 1) for s, k, langs in items if "it" in langs]
    out += [(s, k, "en", 1) for s, k, _ in items]
    return out[:TOTAL]


def render_hash(
    template: str,
    variant: int,
    fields_of: Callable[[str], set],
    render: Callable[..., str],
) -> str:
    roots = fields_of(template)
    scope = scope_for(roots, variant)
    return hashlib.sha256(render(template, **scope).encode("utf-8")).hexdigest()
