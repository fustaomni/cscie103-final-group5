# tests/test_evidence_queries.py
"""Every evidence query names only columns its table declares (F.237).

The Dashboard check named checked_at, which report_published never had, so it first failed in a
prod compose (UNRESOLVED_COLUMN, deploy.yml run 49733399788). These proofs read each declared
check against the columns the contracts and the package's own constants declare for the tables
it names, before anything reaches the warehouse.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from string import Template

import pytest
from pydantic import ValidationError

from evidence_compose import RecordQueries, load_queries, tables
from nonvacuous import nonempty
from prosumers_pipeline.bronze.manifest import COLUMNS as MANIFEST_COLUMNS
from prosumers_pipeline.gold.report import REPORT_COLUMNS
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import (
    LOADED_AT,
    SOURCE_FILE,
    SOURCE_FILE_MODIFIED_AT,
    SOURCE_FILE_SHA256,
)

ROOT = Path(__file__).resolve().parent.parent
# The values evidence:compose fills in beside the tables; none of them names a column.
VALUES = {"run": "2", "first_run": "1", "model_versions": "'1'"}
WORD = re.compile(r"[a-z_][a-z0-9_]*")
# A quoted string is one token, so a word inside it is never read as a column.
TOKEN = re.compile(r"'(?:[^']|'')*'|\w+|[^\s\w]")
TABLE = "table__"


def _physical(quoted: str) -> str:
    return [part for part in re.split(r"[.`]", quoted) if part][-1]


def _schemas(path: str) -> dict[str, frozenset[str]]:
    loaded = tomllib.loads((ROOT / path).read_text(encoding="utf-8"))["tables"]
    return {
        name: frozenset(column["name"] for column in table.get("columns", []))
        for name, table in loaded.items()
    }


def declared() -> dict[str, frozenset[str]]:
    """Each table placeholder's columns: the package's constants, else the table's contract."""
    shapes = (ROOT / "contracts" / "gold-shapes.toml").read_text(encoding="utf-8")
    fact = tomllib.loads(shapes)["fact"]
    contracted = {
        **_schemas("contracts/schemas/silver.toml"),
        **_schemas("contracts/schemas/predictions.toml"),
        fact["name"]: frozenset(
            entry["name"]
            for value in fact.values()
            if isinstance(value, list)
            for entry in value
            if isinstance(entry, dict) and "name" in entry
        ),
    }
    coded = {
        "bronze": frozenset((SOURCE_FILE, SOURCE_FILE_MODIFIED_AT, LOADED_AT, SOURCE_FILE_SHA256)),
        "report": frozenset(REPORT_COLUMNS),
        "manifest": frozenset(MANIFEST_COLUMNS),
    }
    return {
        placeholder: coded.get(placeholder) or contracted[_physical(quoted)]
        for placeholder, quoted in tables(Names("c", "s")).items()
    }


def undeclared(sql: str, columns: dict[str, frozenset[str]]) -> set[str]:
    """The names a query reads as columns that none of the tables it names declares.

    Keywords are written in capitals; a word before ( is a function, before . a qualifier, and
    after AS, ) or a table an alias. A quoted string is one token and never a name.
    """
    named = set(re.findall(r"\$\{(\w+)\}", sql)) & set(columns)
    text = Template(sql).safe_substitute({**VALUES, **{one: TABLE + one for one in named}})
    leaves = TOKEN.findall(text)
    aliases: set[str] = set()
    read: set[str] = set()
    for at, word in enumerate(leaves):
        if not WORD.fullmatch(word) or word.startswith(TABLE):
            continue
        before = leaves[at - 1] if at else ""
        after = leaves[at + 1] if at + 1 < len(leaves) else ""
        if after in ("(", "."):
            continue
        if before.upper() == "AS" or before == ")" or before.startswith(TABLE):
            aliases.add(word)
            continue
        read.add(word)
    allowed: set[str] = set()
    for one in named:
        allowed |= columns[one]
    return read - aliases - allowed


def _queries() -> list[tuple[str, str]]:
    return [
        (check.component, value)
        for record in load_queries().records
        for check in record.checks
        for value in check.model_dump().values()
        if isinstance(value, str) and "SELECT" in value
    ]


def test_every_evidence_query_names_only_declared_columns() -> None:
    """F.237: each declared check reads only columns its tables declare, checked before merge."""
    columns = declared()
    for component, sql in nonempty(_queries()):
        assert undeclared(sql, columns) == set(), (component, undeclared(sql, columns))


def test_a_query_naming_an_undeclared_column_is_refused() -> None:
    """F.237: the column report_published never had is named, as the warehouse named it."""
    sql = "SELECT 1 FROM ${report} WHERE published_at IS NOT NULL AND checked_at IS NOT NULL"
    assert undeclared(sql, declared()) == {"checked_at"}


def test_the_rerun_record_judges_predictions_by_its_first_run() -> None:
    """F.241: run 2 re-scores the keys run 1 accepted, so run 1's batch is the one judged."""
    record = next(one for one in load_queries().records if one.name == "skeleton-run")
    read = [check for check in record.checks if "${predictions}" in check.sql]
    assert {check.component for check in read} == {"MLflow", "Predictions"}, read
    for check in nonempty(read):
        sql = Template(check.sql).substitute({**VALUES, "predictions": "p", "rejected": "r"})
        assert "batch_id = '1'" in sql, (check.component, sql)
        assert "batch_id = '2'" not in sql, (check.component, sql)


def test_a_rerun_record_judging_predictions_by_its_last_run_is_refused() -> None:
    """F.241: the contract refuses a predictions check by ${run} where the last run writes none."""
    check = {
        "component": "Predictions",
        "kind": "sql",
        "describe": "predictions of the run",
        "sql": "SELECT 1 FROM ${predictions} WHERE batch_id = '${run}'",
    }
    record = {
        "name": "rerun",
        "roles": ["first", "second"],
        "unchanged": "Integration",
        "checks": [check],
    }
    with pytest.raises(ValidationError, match=r"reads predictions by \$\{run\}"):
        RecordQueries.model_validate(record)
