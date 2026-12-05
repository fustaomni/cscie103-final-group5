# src/prosumers_pipeline/quality/gates.py
"""Bad rows are quarantined and a direct invalid insert fails (B.7).

Both mechanisms read their rules from the committed silver schema, never from code alone. The
pipeline routes each row through its table's rules: a row that breaks one goes to
silver_quarantine with the rule it broke, the original record and an alert, while good rows keep
moving. The table itself holds NOT NULL and CHECK at write time, so an insert that bypasses the
pipeline is rejected rather than landed.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

Row = Mapping[str, Any]


def _flags_are_0_or_1(row: Row) -> bool:
    return row.get("is_business") in (0, 1) and row.get("is_consumption") in (0, 1)


def _target_is_not_negative(row: Row) -> bool:
    target = row.get("target")
    return target is None or target >= 0


CHECKS: Mapping[str, Callable[[Row], bool]] = {
    "flags_are_0_or_1": _flags_are_0_or_1,
    "target_is_not_negative": _target_is_not_negative,
}


class ConstraintViolationError(ValueError):
    """A write that breaks a NOT NULL or CHECK rule is rejected, never landed."""


@dataclass(frozen=True)
class Rules:
    """One table's write rules, as its committed schema declares them."""

    table: str
    business_key: tuple[str, ...]
    required: tuple[str, ...]
    checks: tuple[str, ...]


@dataclass(frozen=True)
class Routed:
    """Where each row went: silver, or quarantine with an alert naming the rule."""

    silver: tuple[Row, ...]
    quarantine: tuple[dict[str, Any], ...]
    alerts: tuple[str, ...]


def rules_for(schema: Path, table: str) -> Rules:
    """The table's rules; a declared check with no predicate here is refused, never skipped."""
    declared = tomllib.loads(schema.read_text(encoding="utf-8"))["tables"][table]
    required = tuple(column["name"] for column in declared["columns"] if not column["nullable"])
    checks = tuple(check["name"] for check in declared.get("checks", []))
    unknown = sorted(set(checks) - set(CHECKS))
    if unknown:
        raise ValueError(f"{table} declares checks with no predicate: {', '.join(unknown)}")
    return Rules(table, tuple(declared["business_key"]), required, checks)


def broken(rules: Rules, row: Row) -> tuple[str, ...]:
    """The rules this row breaks: its NOT NULL columns first, then its CHECK rules, by name."""
    missing = tuple(f"{name}_is_not_null" for name in rules.required if row.get(name) is None)
    failed = tuple(name for name in rules.checks if not CHECKS[name](row))
    return missing + failed


def _held(
    rules: Rules, row: Row, why: tuple[str, ...], source: str, when: datetime
) -> dict[str, Any]:
    key = {name: row.get(name) for name in rules.business_key}
    return {
        "source": source,
        "rule": ",".join(why),
        "business_key": json.dumps(key, default=str, sort_keys=True),
        "data_block_id": row.get("data_block_id"),
        "record": json.dumps(dict(row), default=str, sort_keys=True),
        "quarantined_at": when,
    }


def route(rules: Rules, rows: Sequence[Row], *, source: str, when: datetime) -> Routed:
    """Good rows move on to silver; each bad row is quarantined with an alert naming its rule."""
    kept: list[Row] = []
    held: list[dict[str, Any]] = []
    alerts: list[str] = []
    for row in rows:
        why = broken(rules, row)
        if not why:
            kept.append(row)
            continue
        held.append(_held(rules, row, why, source, when))
        alerts.append(f"{rules.table}: row quarantined for {', '.join(why)}")
    return Routed(tuple(kept), tuple(held), tuple(alerts))


def insert(rules: Rules, table: list[Row], row: Row) -> None:
    """A direct write, as the table enforces it: a row breaking any rule is rejected."""
    refused = broken(rules, row)
    if refused:
        raise ConstraintViolationError(f"{rules.table} rejects the insert: {', '.join(refused)}")
    table.append(row)
