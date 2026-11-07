"""Machine-readable description of the schema of a database (tables, columns, keys, indexes, checks).

One function, ``snapshot``, used for both sides of a schema comparison: a YForum database and the reference
databases (``tools/gen_ref_schema.py`` freezes the reference schemas as JSON files under
``tests/parity/ref_schema/``; ``scripts/schema_diff.py`` compares a snapshot of a YForum database with them).

Types are reduced to a *logical type* (integer, real, string, boolean, datetime) so that ``VARCHAR(20)``, ``TEXT``
and a hand-written ``text`` column compare equal; the declared length is kept apart, as information.
"""

import re
from typing import Any, Dict, List

from sqlalchemy import inspect

LOGICAL_TYPES = ("integer", "real", "string", "boolean", "datetime", "blob", "unknown")

# names of the internal tables that are not part of the data model
IGNORED_TABLES = {"sqlite_sequence", "alembic_version"}


def logical_type(type_name: str) -> str:
    """Logical type of a declared SQL type name (case insensitive)."""
    name = (type_name or "").strip().lower()
    if not name or name == "nulltype":
        return "unknown"
    if "bool" in name:
        return "boolean"
    if "int" in name or name in ("serial", "bigserial"):
        return "integer"
    if any(word in name for word in ("real", "float", "double", "numeric", "decimal")):
        return "real"
    if any(word in name for word in ("char", "text", "clob", "string", "uuid")):
        return "string"
    if any(word in name for word in ("date", "time")):
        return "datetime"
    if "blob" in name or "binary" in name:
        return "blob"
    return name


def _length(column_type) -> Any:
    length = getattr(column_type, "length", None)
    return int(length) if isinstance(length, int) else None


def _type_name(column_type) -> str:
    text = str(column_type)
    # "VARCHAR(20)" -> "VARCHAR"; keep the name only, the length is stored separately
    return re.sub(r"\(.*\)", "", text).strip().upper()


def snapshot(engine) -> Dict[str, Any]:
    """Describe every table of the database behind ``engine``."""
    inspector = inspect(engine)
    tables: Dict[str, Any] = {}
    for table in sorted(inspector.get_table_names()):
        if table in IGNORED_TABLES:
            continue
        pk = inspector.get_pk_constraint(table) or {}
        pk_columns: List[str] = list(pk.get("constrained_columns") or [])
        columns: Dict[str, Any] = {}
        for column in inspector.get_columns(table):
            name = column["name"]
            declared = _type_name(column["type"])
            columns[name] = {
                "type": declared,
                "logical": logical_type(declared),
                "length": _length(column["type"]),
                # a primary key column can never hold NULL, whatever the DDL says
                "nullable": bool(column.get("nullable", True)) and name not in pk_columns,
            }
        foreign_keys = sorted(
            (
                {
                    "columns": list(fk["constrained_columns"]),
                    "ref_table": fk["referred_table"],
                    "ref_columns": list(fk["referred_columns"]),
                }
                for fk in inspector.get_foreign_keys(table)
            ),
            key=lambda fk: (fk["columns"], fk["ref_table"]),
        )
        unique = sorted(
            (
                {"name": uc.get("name"), "columns": list(uc["column_names"])}
                for uc in inspector.get_unique_constraints(table)
            ),
            key=lambda uc: uc["columns"],
        )
        indexes = []
        for index in inspector.get_indexes(table):
            options = index.get("dialect_options") or {}
            where = options.get("sqlite_where")
            if where is None:
                where = options.get("postgresql_where")
            indexes.append(
                {
                    "name": index["name"],
                    "columns": [c for c in index["column_names"] if c is not None],
                    "unique": bool(index.get("unique")),
                    "where": _normalise_sql(str(where)) if where is not None else None,
                }
            )
        indexes.sort(key=lambda ix: (ix["columns"], ix["name"] or ""))
        checks = sorted(
            (
                {"name": ck.get("name"), "sqltext": _normalise_sql(ck["sqltext"])}
                for ck in inspector.get_check_constraints(table)
            ),
            key=lambda ck: (ck["name"] or "", ck["sqltext"]),
        )
        tables[table] = {
            "columns": columns,
            "primary_key": pk_columns,
            "foreign_keys": foreign_keys,
            "unique": unique,
            "indexes": indexes,
            "checks": checks,
        }
    return {"tables": tables}


def _normalise_sql(text_value: str) -> str:
    """Collapse whitespace and redundant outer parentheses so that equal expressions compare equal."""
    value = " ".join(str(text_value).split())
    while value.startswith("(") and value.endswith(")") and _balanced(value[1:-1]):
        value = value[1:-1].strip()
    return value


def _balanced(value: str) -> bool:
    depth = 0
    for char in value:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0
