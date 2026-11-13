#!/usr/bin/env python3
"""Generate tests/parity/{schema,config-keys,prompt-keys}.md from the reference (F0).

Usage: python tools/gen_inventories.py <YServerReddit> <YClientReddit> [out_dir]

Standard library only; deterministic output (sorted, no timestamps).
"""
import ast
import hashlib
import json
import re
import sys
from pathlib import Path


def default_table(name: str) -> str:
    """Flask-SQLAlchemy 3 default: camel_to_snake_case of the class name."""
    return re.sub(r"((?<=[a-z0-9])[A-Z]|(?!^)[A-Z](?=[a-z]))", r"_\1", name).lower()


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def schema_md(server: Path) -> str:
    tree = ast.parse((server / "y_server" / "modals.py").read_text(encoding="utf-8"))
    out = ["# Schema del riferimento (YServerReddit `y_server/modals.py`)", "",
           "Generato da `tools/gen_inventories.py`. Una sezione per modello; \"nome derivato\" = nessun `__tablename__`, vale la convenzione di Flask-SQLAlchemy.", ""]
    n = 0
    for cls in [c for c in tree.body if isinstance(c, ast.ClassDef)]:
        table, cols = None, []
        for st in cls.body:
            if isinstance(st, ast.Assign) and isinstance(st.targets[0], ast.Name):
                name = st.targets[0].id
                if name == "__tablename__" and isinstance(st.value, ast.Constant):
                    table = st.value.value
                elif isinstance(st.value, ast.Call) and getattr(st.value.func, "attr", "") == "Column":
                    cols.append((name, ast.unparse(st.value)))
        derived = table is None
        if derived:
            table = default_table(cls.name)
        n += 1
        out += [f"## {cls.name} (`{table}`{', nome derivato' if derived else ''})", ""]
        out += [f"- `{c}`: `{d}`" for c, d in cols] or ["- (nessuna colonna dichiarata)"]
        out.append("")
    out.insert(2, f"Modelli con tabella: **{n}**.")
    return "\n".join(out) + "\n"


def flatten(obj, prefix=""):
    if isinstance(obj, dict):
        for k in sorted(obj):
            yield from flatten(obj[k], f"{prefix}{k}.")
    else:
        yield prefix[:-1], obj


def config_md(server: Path, client: Path) -> str:
    out = ["# Chiavi di configurazione del riferimento", "",
           "Generato da `tools/gen_inventories.py` con i default dei file di esempio.", ""]
    for title, path in (("YServerReddit `config_files/exp_config.json`", server / "config_files" / "exp_config.json"),
                        ("YClientReddit `config_files/config.json`", client / "config_files" / "config.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        out += [f"## {title}", "", "| Chiave | Default |", "|---|---|"]
        for k, v in flatten(data):
            out.append(f"| `{k}` | `{json.dumps(v, ensure_ascii=False)[:80]}` |")
        out.append("")
    return "\n".join(out) + "\n"


def prompts_md(client: Path) -> str:
    out = ["# Chiavi dei prompt del riferimento", "",
           "Hash = primi 16 caratteri di SHA-256 del testo (o del JSON canonico per valori non stringa).", ""]
    files = [client / "config_files" / "prompts.json",
             client / "y_client" / "prompts_internal.json",
             client / "y_client" / "prompts_internal.it.json"]
    for f in files:
        data = json.loads(f.read_text(encoding="utf-8"))
        out += [f"## `{f.relative_to(client).as_posix()}` ({len(data)} chiavi)", "", "| Chiave | Hash |", "|---|---|"]
        for k in sorted(data):
            v = data[k]
            txt = v if isinstance(v, str) else json.dumps(v, sort_keys=True, ensure_ascii=False)
            out.append(f"| `{k}` | `{sha(txt)}` |")
        out.append("")
    return "\n".join(out) + "\n"


def main():
    server, client = Path(sys.argv[1]), Path(sys.argv[2])
    out = Path(sys.argv[3]) if len(sys.argv) > 3 else Path("tests/parity")
    out.mkdir(parents=True, exist_ok=True)
    (out / "schema.md").write_text(schema_md(server), encoding="utf-8")
    (out / "config-keys.md").write_text(config_md(server, client), encoding="utf-8")
    (out / "prompt-keys.md").write_text(prompts_md(client), encoding="utf-8")
    print("written schema.md, config-keys.md, prompt-keys.md ->", out)


if __name__ == "__main__":
    main()
