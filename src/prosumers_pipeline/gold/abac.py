# src/prosumers_pipeline/gold/abac.py
"""The catalog-level ABAC row filter policy over the county_scoped tables (D.12).

D.11 tags every gold, predictions and report_published table with county_scoped. One policy on
the catalog applies county_reader_filter, the function secure_gold already binds, to every table
tagged county_scoped = true, for the two reader groups, with the run-as identity exempt. A table
created later with that tag is filtered without a row filter of its own.

The policy applies the same function as the table-level binding, so the two never resolve to two
distinct filters for one reader. It finds its column through a column tag, and only the county
column carries it: a second tagged column would give the table a second filter.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from prosumers_pipeline.gold.secure import FILTER_COLUMN, FILTER_FUNCTION
from prosumers_pipeline.runtime import Groups, Names

CONTRACT = "abac-policies/v1"
SCOPED_KEY = "county_scoped"
SCOPED = "true"


class AbacError(Exception):
    """A county_scoped table is left without a policy, or the declaration cannot be read."""


@dataclass(frozen=True)
class Policy:
    """One declared row filter policy."""

    name: str
    function: str
    when: tuple[tuple[str, str], ...]
    column: str

    def covers(self, tags: Mapping[str, str]) -> bool:
        """True when a table carrying these tags matches the policy's table condition."""
        return all(tags.get(key) == value for key, value in self.when)


def _text(entry: Mapping[str, object], key: str) -> str:
    """One text field of a declared policy, refused unless it is text."""
    value = entry.get(key)
    if not isinstance(value, str):
        raise AbacError(f"the policy declaration cannot be read: {key} is not text")
    return value


def policies(document: Mapping[str, object]) -> tuple[Policy, ...]:
    """The declared policies, refused unless each applies the one filter on the one column."""
    if document.get("contract") != CONTRACT:
        named = document.get("contract")
        raise AbacError(f"the policy declaration is not {CONTRACT}: {named!r}")
    declared = document.get("policies")
    if not isinstance(declared, list):
        raise AbacError("the policy declaration cannot be read: policies is not a list")
    collected: list[Policy] = []
    for entry in declared:
        when = entry.get("when") if isinstance(entry, dict) else None
        if not isinstance(entry, dict) or not isinstance(when, dict):
            raise AbacError("the policy declaration cannot be read: a policy has no when table")
        pairs = tuple(sorted((str(key), str(value)) for key, value in when.items()))
        name, function = _text(entry, "name"), _text(entry, "function")
        collected.append(Policy(name, function, pairs, _text(entry, "column")))
    found = tuple(collected)
    for one in found:
        if one.function != FILTER_FUNCTION or one.column != FILTER_COLUMN:
            raise AbacError(
                f"{one.name} applies {one.function} on {one.column}; only {FILTER_FUNCTION} "
                f"on {FILTER_COLUMN} keeps one filter per table"
            )
    return found


def uncovered(
    tables: Mapping[str, Mapping[str, str]], declared: Iterable[Policy]
) -> tuple[str, ...]:
    """The county_scoped tables no declared policy covers."""
    held = tuple(declared)
    return tuple(
        sorted(
            table
            for table, tags in tables.items()
            if tags.get(SCOPED_KEY) == SCOPED and not any(one.covers(tags) for one in held)
        )
    )


def require_covered(tables: Mapping[str, Mapping[str, str]], declared: Iterable[Policy]) -> None:
    """Stop when a county_scoped table is left to a row filter of its own."""
    left = uncovered(tables, declared)
    if left:
        raise AbacError(f"county_scoped tables no policy covers: {', '.join(left)}")


def _identifier(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _condition(pairs: Iterable[tuple[str, str]]) -> str:
    return " AND ".join(f"has_tag_value({_literal(k)}, {_literal(v)})" for k, v in pairs)


def policy_sql(names: Names, groups: Groups, run_as: str, policy: Policy) -> str:
    """The statement that creates or replaces the policy on the run's catalog."""
    if names.catalog is None:
        raise AbacError("a catalog-level policy needs a catalog; a local run has none")
    readers = ", ".join(_identifier(one) for one in groups.readers)
    when = f"WHEN {_condition(policy.when)} " if policy.when else ""
    return (
        f"CREATE OR REPLACE POLICY {_identifier(policy.name)} "
        f"ON CATALOG {_identifier(names.catalog)} "
        f"ROW FILTER {names.table(policy.function)} "
        f"TO {readers} EXCEPT {_identifier(run_as)} "
        f"FOR TABLES {when}"
        f"MATCH COLUMNS {_condition(((SCOPED_KEY, SCOPED),))} AS {policy.column} "
        f"USING COLUMNS ({policy.column})"
    )


def column_tag_sql(names: Names, tables: Mapping[str, Mapping[str, str]]) -> tuple[str, ...]:
    """The statements that tag the county column, and it alone, of each county_scoped table."""
    return tuple(
        f"ALTER TABLE {names.table(table)} ALTER COLUMN {FILTER_COLUMN} "
        f"SET TAGS ({_literal(SCOPED_KEY)} = {_literal(SCOPED)})"
        for table in sorted(tables)
        if tables[table].get(SCOPED_KEY) == SCOPED
    )
