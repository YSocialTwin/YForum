#!/usr/bin/env python3
"""Inventory of the queries YWeb runs on the tables of the experiment database (F2).

    python tools/extract_yweb_queries.py [--root <YWeb checkout>] [--out tests/parity/yweb_queries.md] [--json]

YWeb is read, never imported or modified. The scan is static (Python ``ast``): every statement of ``y_web/routes`` and
``y_web/src`` that uses a model of ``y_web/src/models/experiment.py`` (the ``db_exp`` models: the forum tables and the
tables the forum shares with the other platforms) in a query, an insert, an update or a delete, and every SQL string
that names one of their tables, is one row of the inventory: file:line, function, kind, tables, columns, and whether it
assumes integer ids (and how). The tags of that last column:

    INT_CAST      ``int(...)`` applied to something that holds an id (``ValueError`` on a UUID)
    SENTINEL      comparison with -1 (the reference's "no parent" marker; YForum stores the string '-1')
    ORDER_BY_ID   ordering by an ``id`` column (the autoincrement order; UUIDs have none: use ``seq``)
    MAX_ID        ``max``/``min`` of an ``id`` column ("the latest row")
    SORT_ID       Python sort/max/min keyed on an id
    ID_RANGE      ``<``, ``<=``, ``>``, ``>=`` on an id column
    INSERT_AUTOID insert of a model without giving ``id`` (relies on the autoincrement)
    SQL_*         the same patterns inside a raw SQL string

A row without tags ``assumes integer ids: no``: it only compares ids for equality or joins on them.
The heuristic is conservative about what it reports (a tag can be a false positive: read the line) and is checked
against the curated queries of ``tests/yweb_queries_core.py``, which are run on both schemas.
"""

import argparse
import ast
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

REPO = Path(__file__).resolve().parent.parent

QUERY_METHODS = {
    "query",
    "filter",
    "filter_by",
    "join",
    "outerjoin",
    "order_by",
    "group_by",
    "all",
    "first",
    "one",
    "one_or_none",
    "scalar",
    "scalars",
    "count",
    "get",
    "execute",
    "add",
    "add_all",
    "delete",
    "update",
    "paginate",
    "subquery",
    "distinct",
    "limit",
    "offset",
    "in_",
    "bulk_insert_mappings",
    "bulk_save_objects",
    "merge",
    "get_or_404",
    "first_or_404",
    "having",
    "with_entities",
    "options",
    "exists",
    "cte",
}
QUERY_NAMES = {
    "select",
    "insert",
    "update",
    "delete",
    "func",
    "text",
    "and_",
    "or_",
    "case",
    "exists",
}
# names that hold an id of the experiment database (admin-database ids such as exp_id or idexp stay integers)
ID_NAME = re.compile(
    r"^(id|ids|pid|uid|tid|rid|round|cutoff|comment_to|shared_from|last_seen_reply_id|max_reply_id)$"
    r"|^(post|user|thread|round|reply|comment|parent|root|viewer|author|target|actor|topic|hashtag|emotion|"
    r"article|news|image|reaction|mention|follower|followee|source|logged|owner|session)_?(id|ids)$"
    r"|(^|_)(post|user|thread|reply)_ids?$",
    re.I,
)
SQL_TABLE = r"\b(?:from|join|into|update|table|exists)\s+\"?(?:{tables})\"?\b"


def experiment_models(root: Path) -> Dict[str, str]:
    """Class name -> table name of the ``db_exp`` models (explicit ``__tablename__`` or the lower-cased class name)."""
    source = (root / "y_web" / "src" / "models" / "experiment.py").read_text(encoding="utf-8")
    models: Dict[str, str] = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.ClassDef):
            table = node.name.lower()
            for item in node.body:
                if (
                    isinstance(item, ast.Assign)
                    and isinstance(item.targets[0], ast.Name)
                    and item.targets[0].id == "__tablename__"
                    and isinstance(item.value, ast.Constant)
                ):
                    table = item.value.value
            models[node.name] = table
    return models


YWEB_TYPES = {
    "Integer": "integer",
    "BigInteger": "integer",
    "SmallInteger": "integer",
    "String": "string",
    "Text": "string",
    "Float": "real",
    "REAL": "real",
    "Numeric": "real",
    "DateTime": "datetime",
    "Boolean": "boolean",
}


def model_columns(root: Path) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """Table -> column -> ``{"type": logical type, "primary_key": bool}`` of the ``db_exp`` models of YWeb."""
    source = (root / "y_web" / "src" / "models" / "experiment.py").read_text(encoding="utf-8")
    models = experiment_models(root)
    result: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for node in ast.parse(source).body:
        if not isinstance(node, ast.ClassDef):
            continue
        columns: Dict[str, Dict[str, Any]] = {}
        for item in node.body:
            if not (isinstance(item, ast.Assign) and isinstance(item.value, ast.Call)):
                continue
            call = item.value
            if not (isinstance(call.func, ast.Attribute) and call.func.attr == "Column"):
                continue
            kind = "unknown"
            for arg in call.args:
                target = arg.func if isinstance(arg, ast.Call) else arg
                if isinstance(target, ast.Attribute) and target.attr in YWEB_TYPES:
                    kind = YWEB_TYPES[target.attr]
                    break
            primary = any(
                k.arg == "primary_key" and getattr(k.value, "value", False) for k in call.keywords
            )
            columns[item.targets[0].id] = {"type": kind, "primary_key": primary}
        if columns:
            result[models[node.name]] = columns
    return result


def _units(tree: ast.AST):
    """(statement-level expression nodes, line, enclosing function): simple statements and the heads of compound ones."""
    stack: List[tuple] = [(tree, "<module>")]
    while stack:
        node, func = stack.pop()
        for child in ast.iter_child_nodes(node):
            name = (
                child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else func
            )
            if isinstance(child, ast.stmt):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    pass
                elif isinstance(child, (ast.If, ast.While)):
                    yield child.test, child.lineno, func
                elif isinstance(child, (ast.For, ast.AsyncFor)):
                    yield child.iter, child.lineno, func
                elif isinstance(child, (ast.With, ast.AsyncWith)):
                    for item in child.items:
                        yield item.context_expr, child.lineno, func
                elif isinstance(child, ast.Try):
                    pass
                else:
                    yield child, child.lineno, func
            stack.append((child, name))


def _identifiers(node: ast.AST) -> Set[str]:
    found: Set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            found.add(sub.id)
        elif isinstance(sub, ast.Attribute):
            found.add(sub.attr)
        elif isinstance(sub, ast.arg):
            found.add(sub.arg)
    return found


def _is_minus_one(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.USub)
        and isinstance(node.operand, ast.Constant)
        and node.operand.value == 1
    ) or (isinstance(node, ast.Constant) and node.value == -1)


def _touches_id(node: ast.AST) -> bool:
    return any(ID_NAME.search(name) for name in _identifiers(node))


def python_tags(unit: ast.AST) -> Set[str]:
    """Tags that need no table: ``int()`` on an id, comparison with -1, ranges on an id, sorting by an id."""
    tags: Set[str] = set()
    for node in ast.walk(unit):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "int"
            and node.args
        ):
            if _touches_id(node.args[0]):
                tags.add("INT_CAST")
        if isinstance(node, ast.Compare):
            sides = [node.left] + list(node.comparators)
            sentinel_in_tuple = any(
                isinstance(c, (ast.Tuple, ast.List, ast.Set))
                and any(_is_minus_one(e) for e in c.elts)
                for c in node.comparators
            )
            if any(_is_minus_one(side) for side in sides) or sentinel_in_tuple:
                tags.add("SENTINEL")
            if any(isinstance(op, (ast.Gt, ast.GtE, ast.Lt, ast.LtE)) for op in node.ops):
                if any(isinstance(side, ast.Attribute) and side.attr == "id" for side in sides):
                    tags.add("ID_RANGE")
        if isinstance(node, ast.Call):
            func = node.func
            fname = (
                func.attr
                if isinstance(func, ast.Attribute)
                else func.id if isinstance(func, ast.Name) else ""
            )
            if fname in ("sort", "sorted", "max", "min") and not (
                isinstance(func, ast.Attribute) and getattr(func.value, "id", "") == "func"
            ):
                keyed = [k.value for k in node.keywords if k.arg == "key"]
                if any(
                    isinstance(n, ast.Attribute) and n.attr == "id"
                    for k in keyed
                    for n in ast.walk(k)
                ):
                    tags.add("SORT_ID")
    return tags


def analyse(
    unit: ast.AST, models: Dict[str, str], sql_tables: re.Pattern
) -> Optional[Dict[str, Any]]:
    """Description of a unit that queries the experiment tables, or None."""
    tables: Set[str] = set()
    columns: Set[str] = set()
    tags: Set[str] = set()
    has_query = False
    model_names = set(models)
    for node in ast.walk(unit):
        if isinstance(node, ast.Name) and node.id in model_names:
            tables.add(models[node.id])
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in model_names
        ):
            if node.attr not in QUERY_METHODS and node.attr not in (
                "query",
                "metadata",
                "__table__",
            ):
                columns.add(f"{models[node.value.id]}.{node.attr}")
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr in QUERY_METHODS:
                has_query = True
            if isinstance(func, ast.Name) and func.id in QUERY_NAMES:
                has_query = True
            if isinstance(func, ast.Name) and func.id in model_names:  # Model(...): an insert
                has_query = True
                if "id" not in {k.arg for k in node.keywords}:
                    tags.add("INSERT_AUTOID")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) > 12:
            text = node.value
            if sql_tables.search(text) or re.search(r"\binsert\s+into\b", text, re.I):
                found = {m.group(0).split()[-1].strip('"') for m in sql_tables.finditer(text)}
                if found:
                    tables |= found
                    has_query = True
                    if re.search(r"order\s+by\s+[\w\.]*\bid\b", text, re.I):
                        tags.add("SQL_ORDER_ID")
                    if re.search(r"\b(max|min)\s*\(\s*[\w\.]*\bid\b", text, re.I):
                        tags.add("SQL_MAX_ID")
                    if re.search(r"cast\s*\(.*as\s+(int|integer)\b", text, re.I):
                        tags.add("SQL_CAST_INT")
                    if re.search(r"(<>|!=|=)\s*-1\b", text):
                        tags.add("SQL_SENTINEL")
                    if re.search(r"insert\s+into", text, re.I) and not re.search(
                        r"insert\s+into[^(]*\([^)]*\bid\b", text, re.I
                    ):
                        tags.add("SQL_INSERT_AUTOID")
        # --- integer-id assumptions that need the query
        if isinstance(node, ast.Call):
            func = node.func
            fname = (
                func.attr
                if isinstance(func, ast.Attribute)
                else func.id if isinstance(func, ast.Name) else ""
            )
            if fname == "order_by":
                if any(
                    isinstance(n, ast.Attribute) and n.attr == "id"
                    for a in node.args
                    for n in ast.walk(a)
                ):
                    tags.add("ORDER_BY_ID")
            if (
                fname in ("max", "min")
                and isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == "func"
            ):
                if any(
                    isinstance(n, ast.Attribute) and n.attr == "id"
                    for a in node.args
                    for n in ast.walk(a)
                ):
                    tags.add("MAX_ID")
    tags |= python_tags(unit)
    # a unit counts only if it uses a model in a query/insert, or names a table in SQL
    if not tables or not has_query:
        return None
    for tag in list(tags):
        pass
    return {"tables": sorted(tables), "columns": sorted(columns), "tags": sorted(tags)}


def kind_of(unit: ast.AST, models: Dict[str, str]) -> str:
    """select, insert, update or delete: the SQL verb of a raw string, else the ORM call that is used."""
    for node in ast.walk(unit):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            verb = re.match(r"\s*(select|insert|update|delete)\b", node.value, re.I)
            if verb:
                return verb.group(1).lower()
    for node in ast.walk(unit):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = (
            func.id
            if isinstance(func, ast.Name)
            else func.attr if isinstance(func, ast.Attribute) else ""
        )
        if name in (
            "insert",
            "add",
            "add_all",
            "bulk_insert_mappings",
            "bulk_save_objects",
            "merge",
        ) or (isinstance(func, ast.Name) and func.id in models):
            return "insert"
        if name == "delete":
            return "delete"
        if name == "update" and (
            isinstance(func, ast.Name)
            or any(
                isinstance(n, ast.Attribute) and n.attr in ("filter", "filter_by", "query")
                for n in ast.walk(func)
            )
        ):
            return "update"
    return "select"


def scan(root: Path) -> List[Dict[str, Any]]:
    models = experiment_models(root)
    tables_alt = "|".join(sorted(set(models.values()), key=len, reverse=True))
    sql_tables = re.compile(SQL_TABLE.format(tables=tables_alt), re.I)
    rows: List[Dict[str, Any]] = []
    for path in sorted((root / "y_web").rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        if rel.startswith("y_web/migrations/") or rel.startswith("y_web/src/models/"):
            continue
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        lines = source.splitlines()
        loose: Dict[str, List[tuple]] = {}
        function_tables: Dict[str, Set[str]] = {}
        for unit, line, func in _units(tree):
            info = analyse(unit, models, sql_tables)
            if info is None:
                found = python_tags(unit)
                if found:
                    loose.setdefault(func, []).append((line, found))
                continue
            function_tables.setdefault(func, set()).update(info["tables"])
            first = lines[line - 1].strip()
            rows.append(
                {
                    "file": rel,
                    "line": line,
                    "function": func,
                    "kind": kind_of(unit, models),
                    "tables": info["tables"],
                    "columns": info["columns"],
                    "tags": info["tags"],
                    "assumes_integer_ids": bool(info["tags"]),
                    "code": first[:100],
                }
            )
        # statements of a function that queries the tables and handles its ids in Python (int(), -1, sorting)
        for func, items in loose.items():
            for line, found in items:
                if func in function_tables:
                    rows.append(
                        {
                            "file": rel,
                            "line": line,
                            "function": func,
                            "kind": "python",
                            "tables": sorted(function_tables[func]),
                            "columns": [],
                            "tags": sorted(found),
                            "assumes_integer_ids": True,
                            "code": lines[line - 1].strip()[:100],
                        }
                    )
    return rows


FORUM_FILES = (
    "y_web/src/forum/",
    "y_web/src/data_access/",
    "y_web/routes/social/forum.py",
    "y_web/routes/interactions/forum.py",
)


def markdown(rows: List[Dict[str, Any]], models: Dict[str, str]) -> str:
    tag_count: Dict[str, int] = {}
    for row in rows:
        for tag in row["tags"]:
            tag_count[tag] = tag_count.get(tag, 0) + 1
    per_file: Dict[str, int] = {}
    for row in rows:
        per_file[row["file"]] = per_file.get(row["file"], 0) + 1
    lines = [
        "# YWeb queries on the experiment tables (F2)",
        "",
        "Generated by `tools/extract_yweb_queries.py` from a checkout of YWeb (read only; `YFORUM_REF_ROOT/yweb`).",
        "One row per statement that queries, inserts, updates or deletes rows of a table of the experiment database,",
        "with the tags of `tools/extract_yweb_queries.py` for what assumes integer ids. A tag is a place to read, not a",
        "verdict: the verdicts are in `tests/test_yweb_compat.py`, which runs a curated set of these queries on a",
        "reference-schema database and on a YForum database with the same data.",
        "",
        f"* statements found: **{len(rows)}** in {len(per_file)} files; with at least one tag: "
        f"**{sum(1 for r in rows if r['tags'])}**",
        f"* tables covered: {', '.join(f'`{t}`' for t in sorted(set(models.values())))}",
        "",
        "## Tags",
        "",
        "| Tag | Statements | Meaning under UUID |",
        "| --- | --- | --- |",
    ]
    meaning = {
        "INT_CAST": "`int(<uuid>)` raises `ValueError`",
        "SENTINEL": "`== -1` / `!= -1` compares with an integer; the column holds the string `'-1'` (works on SQLite by affinity, fails on PostgreSQL)",
        "ORDER_BY_ID": "no insertion order in the UUID: the order of equal sort keys changes (use `seq`)",
        "MAX_ID": "`max(id)` is the largest UUID, not the latest row (use `max(seq)`)",
        "SORT_ID": "Python ordering by id: arbitrary order of equal keys",
        "ID_RANGE": "`id > x` no longer means 'after x'",
        "INSERT_AUTOID": "the model is built without `id`: no autoincrement; `id` and `seq` must be supplied",
        "SQL_ORDER_ID": "as ORDER_BY_ID, in SQL",
        "SQL_MAX_ID": "as MAX_ID, in SQL",
        "SQL_CAST_INT": "`CAST(... AS INTEGER)` of an id fails or gives 0 on a UUID",
        "SQL_SENTINEL": "as SENTINEL, in SQL",
        "SQL_INSERT_AUTOID": "as INSERT_AUTOID, in SQL",
    }
    for tag in sorted(tag_count):
        lines.append(f"| `{tag}` | {tag_count[tag]} | {meaning.get(tag, '')} |")
    lines += [
        "",
        "## Statements per file",
        "",
        "| File | Statements | With tags |",
        "| --- | --- | --- |",
    ]
    for file in sorted(per_file):
        mark = " (forum)" if file.startswith(FORUM_FILES) else ""
        tagged = sum(1 for r in rows if r["file"] == file and r["tags"])
        lines.append(f"| `{file}`{mark} | {per_file[file]} | {tagged} |")
    lines += ["", "## Inventory", ""]
    current = None
    for row in sorted(rows, key=lambda r: (r["file"], r["line"])):
        if row["file"] != current:
            current = row["file"]
            lines += [
                "",
                f"### `{current}`",
                "",
                "| Line | Function | Kind | Tables | Columns | Integer ids? | Code |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ]
        columns = ", ".join(c.split(".", 1)[1] for c in row["columns"][:8]) + (
            " ..." if len(row["columns"]) > 8 else ""
        )
        verdict = "yes: " + ", ".join(row["tags"]) if row["tags"] else "no"
        code = row["code"].replace("|", "\\|")
        lines.append(
            f"| {row['line']} | `{row['function']}` | {row['kind']} | {', '.join(row['tables'])} | {columns} | {verdict} | `{code}` |"
        )
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    default_root = (
        Path(os.environ.get("YFORUM_REF_ROOT", "")) / "yweb"
        if os.environ.get("YFORUM_REF_ROOT")
        else None
    )
    parser.add_argument(
        "--root", type=Path, default=default_root, help="YWeb checkout (folder that contains y_web)"
    )
    parser.add_argument("--out", type=Path, help="write the Markdown inventory here")
    parser.add_argument("--json", action="store_true", help="print the rows as JSON")
    args = parser.parse_args(argv)
    if args.root is None or not (args.root / "y_web").is_dir():
        print("YWeb checkout not found: give --root or set YFORUM_REF_ROOT", file=sys.stderr)
        return 2
    rows = scan(args.root)
    if args.json:
        print(json.dumps(rows, indent=1))
    if args.out:
        args.out.write_text(markdown(rows, experiment_models(args.root)), encoding="utf-8")
        print(f"wrote {args.out}: {len(rows)} statements")
    elif not args.json:
        tagged = sum(1 for r in rows if r["tags"])
        print(f"{len(rows)} statements, {tagged} with integer-id tags")
    return 0


if __name__ == "__main__":
    sys.exit(main())
