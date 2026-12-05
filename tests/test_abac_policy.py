# tests/test_abac_policy.py
"""The catalog-level ABAC row filter policy covers every county_scoped table (D.12).

contracts/governed-tags.toml says which tables are county_scoped; contracts/abac-policies.toml
declares the policies. Each proof reads both committed declarations, so a county_scoped table no
policy covers, a policy with a second filter function, or a policy that stops exempting the
run-as identity is refused before merge. No statement reaches a catalog.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from nonvacuous import nonempty
from prosumers_pipeline.gold.abac import (
    AbacError,
    Policy,
    column_tag_sql,
    policies,
    policy_sql,
    require_covered,
    uncovered,
)
from prosumers_pipeline.gold.secure import FILTER_FUNCTION
from prosumers_pipeline.runtime import Groups, Names

ROOT = Path(__file__).resolve().parent.parent
NAMES = Names("cscie103_final_group5", "prosumers")
STAND_INS = Groups("zz_standin_harju", "zz_standin_other", "zz_standin_operators")
RUN_AS = "zz-standin-run-as"


WHEN = 'when = { county_scoped = "true" }'
FUNCTION = 'function = "county_reader_filter"'


def _declared(name: str, old: str = "", new: str = "") -> str:
    """A committed contract's text, with one declared line changed when one is named."""
    text = (ROOT / "contracts" / name).read_text(encoding="utf-8")
    if old:
        assert text.count(old) == 1, (name, old)
        text = text.replace(old, new)
    return text


def _policies(old: str = "", new: str = "") -> tuple[Policy, ...]:
    return policies(tomllib.loads(_declared("abac-policies.toml", old, new)))


def _tables() -> dict[str, dict[str, str]]:
    declared = tomllib.loads(_declared("governed-tags.toml"))
    return {
        str(one["table"]): {str(key): str(value) for key, value in one["tags"].items()}
        for one in declared["tables"]
    }


def _scoped(tables: dict[str, dict[str, str]]) -> list[str]:
    return sorted(table for table, tags in tables.items() if tags["county_scoped"] == "true")


def test_a_county_scoped_table_no_policy_covers_is_refused() -> None:
    """D.12: every county_scoped table is covered, a later one too; a bare one is refused."""
    tables = _tables()
    declared = _policies()
    assert uncovered(tables, declared) == ()
    require_covered(tables, declared)
    later = {**tables, "gold_new_table": {"sensitivity": "confidential", "county_scoped": "true"}}
    assert uncovered(later, declared) == ()
    narrowed = _policies(WHEN, 'when = { sensitivity = "restricted" }')
    with pytest.raises(AbacError, match="no policy covers") as refused:
        require_covered(tables, narrowed)
    for table in nonempty(_scoped(tables)):
        assert table in str(refused.value), (table, refused.value)
    with pytest.raises(AbacError, match="no policy covers"):
        require_covered(tables, ())


def test_the_policy_filters_the_readers_on_county_with_the_run_as_identity_exempt() -> None:
    """D.12: the statement names the catalog, the one function, the readers and the exemption."""
    (policy,) = _policies()
    sql = policy_sql(NAMES, STAND_INS, RUN_AS, policy)
    assert sql == (
        "CREATE OR REPLACE POLICY `county_readers` ON CATALOG `cscie103_final_group5` "
        f"ROW FILTER {NAMES.table(FILTER_FUNCTION)} "
        "TO `zz_standin_harju`, `zz_standin_other` EXCEPT `zz-standin-run-as` "
        "FOR TABLES WHEN has_tag_value('county_scoped', 'true') "
        "MATCH COLUMNS has_tag_value('county_scoped', 'true') AS county "
        "USING COLUMNS (county)"
    ), sql
    with pytest.raises(AbacError, match="catalog"):
        policy_sql(Names(None, "local"), STAND_INS, RUN_AS, policy)


def test_a_second_filter_or_an_unreadable_declaration_is_refused() -> None:
    """D.12: a policy with another function would give a table two filters; it is refused."""
    with pytest.raises(AbacError, match="one filter per table"):
        _policies(FUNCTION, 'function = "another_filter"')
    with pytest.raises(AbacError, match="abac-policies/v1"):
        policies({"contract": "abac-policies/v0"})
    with pytest.raises(AbacError, match="cannot be read"):
        policies({"contract": "abac-policies/v1", "policies": [{}]})


def test_only_the_county_column_of_a_county_scoped_table_is_tagged() -> None:
    """D.12: one tagged column per table, so the policy resolves one filter per table."""
    tables = _tables()
    expected = tuple(
        f"ALTER TABLE {NAMES.table(table)} ALTER COLUMN county SET TAGS ('county_scoped' = 'true')"
        for table in nonempty(_scoped(tables))
    )
    assert column_tag_sql(NAMES, tables) == expected
