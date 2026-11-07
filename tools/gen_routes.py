#!/usr/bin/env python3
"""Generate tests/parity/routes.csv from the YServerReddit source (F0).

Usage: python tools/gen_routes.py <path-to-YServerReddit> [out.csv]

Standard library only. Reads the reference, never imports it. The output is
deterministic (sorted by module, then path) so two runs give the same file.
Counts only the ``y_server/routes`` modules and ``y_server/federation/visibility.py``;
the human gateway (``y_server/gateway``) is a separate HTTP app and is inventoried
by tools/gen_gateway_routes.py output appended as a second block in routes.csv.
"""
import ast
import csv
import sys
from pathlib import Path

PHASE_BY_PATH = {
    # time / sync
    "/current_time": "F1", "/update_time": "F1", "/register_client": "F1", "/heartbeat": "F1",
    "/submit_round": "F1", "/complete_client": "F1", "/deregister_client": "F1",
    # experiment management
    "/change_db": "F2", "/reset": "F2", "/shutdown": "F3",
    # feeds
    "/read": "F4", "/search": "F4", "/read_mentions": "F4", "/follow_suggestions": "F4",
    # annotations
    "/get_post_topics": "F7", "/get_post_topics_name": "F7", "/get_topics": "F7", "/get_sentiment": "F7",
    # opinion, interests, stress/reward, churn, voting
    "/get_user_opinions": "F8", "/get_users_opinions": "F8", "/set_user_opinions": "F8",
    "/set_interests": "F8", "/set_user_interests": "F8", "/get_user_interests": "F8",
    "/set_user_custom_features": "F8", "/get_user_custom_features": "F8",
    "/get_stress_reward": "F8", "/set_stress_reward_variations": "F8", "/churn": "F8",
    "/cast_preference": "F8",
    # memory and decision log
    "/log/agent_decision": "F9",
    # news and images
    "/news": "F10", "/get_article_by_title": "F10", "/image_post": "F10", "/get_image_post": "F10",
    "/comment_image": "F10",
}
OPTIONAL_BY_MODULE = {
    "news_management": "news", "voting_management": "voting",
    "image_management": "image", "image_post_management": "image_post",
}


def phase_for(path, module):
    if path in PHASE_BY_PATH:
        return PHASE_BY_PATH[path]
    if path.startswith("/memory/"):
        return "F9"
    if path.startswith("/federation/"):
        return "F11"
    if module in ("news_management", "image_management", "image_post_management"):
        return "F10"
    return "F3"


def model_names(modals: Path):
    tree = ast.parse(modals.read_text(encoding="utf-8"))
    return {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}


def route_decorator(dec):
    """Return (path, methods, endpoint) if dec is app.route(...), else None."""
    if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr == "route"):
        return None
    if not dec.args or not isinstance(dec.args[0], ast.Constant):
        return None
    methods, endpoint = ["GET"], ""
    for kw in dec.keywords:
        if kw.arg == "methods":
            methods = [e.value for e in kw.value.elts if isinstance(e, ast.Constant)]
        elif kw.arg == "endpoint" and isinstance(kw.value, ast.Constant):
            endpoint = kw.value.value
    return dec.args[0].value, methods, endpoint


def body_facts(fn, models):
    keys, tables = set(), set()
    for n in ast.walk(fn):
        if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
            keys.add(n.slice.value)
        elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get"
              and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)):
            keys.add(n.args[0].value)
        elif isinstance(n, ast.Name) and n.id in models:
            tables.add(n.id)
    return sorted(keys), sorted(tables)


def collect(root: Path):
    models = model_names(root / "y_server" / "modals.py")
    files = sorted((root / "y_server" / "routes").glob("*.py")) + [root / "y_server" / "federation" / "visibility.py"]
    rows = []
    for f in files:
        if f.name == "__init__.py":
            continue
        module = f.stem
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in fn.decorator_list:
                r = route_decorator(dec)
                if r is None:
                    continue
                path, methods, endpoint = r
                keys, tables = body_facts(fn, models)
                rows.append({
                    "method": "|".join(methods), "path": path, "module": module,
                    "function": fn.name, "endpoint": endpoint or fn.name,
                    "request_fields": " ".join(keys), "tables": " ".join(tables),
                    "optional_module": OPTIONAL_BY_MODULE.get(module, ""),
                    "phase": phase_for(path, module),
                    "source": f"{f.relative_to(root).as_posix()}:{fn.lineno}",
                })
    rows.sort(key=lambda r: (r["module"], r["path"], r["method"]))
    return rows


def main():
    root = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("tests/parity/routes.csv")
    rows = collect(root)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} routes -> {out}")


if __name__ == "__main__":
    main()
