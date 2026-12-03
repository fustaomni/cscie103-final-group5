# tests/test_secure_gold.py
"""Check the statements of the secure_gold entry point and its comparison of the grants.

Row filters and grants exist only in Unity Catalog, so these tests check what the task would
issue, in which order, and how it judges the grants it reads back; no statement reaches a
catalog. The group names are parameters: the same statements are checked for the plan's
groups and for stand-in groups.
"""

from __future__ import annotations

from typing import cast

import lakehouse
import pytest
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.gold import secure
from prosumers_pipeline.gold.secure import (
    FILTER_FUNCTION,
    SecureGoldError,
    binding_sql,
    compare_grants,
    filter_function_sql,
    grant_sql,
    statements,
)
from prosumers_pipeline.gold.tables import (
    DIM_COUNTY,
    EXTENSION,
    FACT,
    READER_TABLES,
    REPORT_PUBLISHED,
    create_gold,
)
from prosumers_pipeline.runtime import Groups, Names, settings

# These tests start a local Spark session and write Delta tables, which takes minutes. The
# default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark
pytestmark = pytest.mark.spark

NAMES = Names("cscie103_final_group5", "prosumers")
PLAN_GROUPS = Groups()
STAND_INS = Groups("zz_standin_harju", "zz_standin_other", "zz_standin_operators")


def test_the_statements_filter_each_reader_table_before_granting_it() -> None:
    """Check the order: the function, then the two bindings, then the four grants."""
    for groups in nonempty((PLAN_GROUPS, STAND_INS)):
        issued = statements(NAMES, groups, 0)
        kinds = [one.split()[0] for one in nonempty(issued)]
        assert kinds == ["CREATE", "ALTER", "ALTER", "GRANT", "GRANT", "GRANT", "GRANT"], kinds
        assert issued[0] == filter_function_sql(NAMES, groups, 0)
        assert issued[1:3] == binding_sql(NAMES)
        assert issued[3:] == grant_sql(NAMES, groups)
        function = NAMES.table(FILTER_FUNCTION)
        for table, binding in nonempty(tuple(zip(READER_TABLES, issued[1:3], strict=True))):
            assert (
                binding == f"ALTER TABLE {NAMES.table(table)} SET ROW FILTER {function} ON (county)"
            )
        granted = {
            (table, group)
            for table in READER_TABLES
            for group in groups.readers
            if f"GRANT SELECT ON TABLE {NAMES.table(table)} TO `{group}`" in issued
        }
        assert len(granted) == 4, granted
        # Nothing is revoked, nothing is dropped, and no table but the two is named.
        assert not [one for one in issued if "REVOKE" in one or "DROP" in one], issued
        assert not [one for one in issued if NAMES.table(FACT) in one], issued


def test_the_filter_shows_harju_to_one_group_and_the_rest_to_the_other() -> None:
    """Check the three cases of the function and that Harju's ID is written as a number."""
    function = filter_function_sql(NAMES, STAND_INS, 7)
    assert function.startswith(
        f"CREATE OR REPLACE FUNCTION {NAMES.table(FILTER_FUNCTION)}(county INT)"
    )
    cases = function.split(" RETURN ", 1)[1].split(" OR ")
    assert nonempty(cases) == (
        "is_account_group_member('zz_standin_operators')",
        "(is_account_group_member('zz_standin_harju') AND NOT "
        "is_account_group_member('zz_standin_other') AND county = 7)",
        "(is_account_group_member('zz_standin_other') AND NOT "
        "is_account_group_member('zz_standin_harju') AND county <> 7)",
    ), cases
    # No lookup inside the function: a nested query would keep MERGE off the filtered table.
    assert "SELECT" not in function.upper(), function


def test_the_grant_check_finds_a_missing_grant_and_a_grant_anywhere_else() -> None:
    """Check the comparison of the grants: clean, missing, on the fact, on a view, inherited."""
    expected = [
        (group, table, "SELECT") for group in PLAN_GROUPS.readers for table in READER_TABLES
    ]
    assert compare_grants(nonempty(expected), PLAN_GROUPS).clean
    assert compare_grants([], PLAN_GROUPS).missing == tuple(sorted(expected))
    one_missing = compare_grants(expected[1:], PLAN_GROUPS)
    assert (one_missing.missing, one_missing.extra) == ((expected[0],), ()), one_missing
    for elsewhere in nonempty((FACT, "prediction_vs_actual", "silver_train")):
        extra = (PLAN_GROUPS.harju, elsewhere, "SELECT")
        found = compare_grants([*expected, extra], PLAN_GROUPS)
        assert (found.missing, found.extra, found.clean) == ((), (extra,), False), found
    # MODIFY on a reader table is a grant a reader is not meant to hold.
    modify = (PLAN_GROUPS.other, REPORT_PUBLISHED, "MODIFY")
    assert compare_grants([*expected, modify], PLAN_GROUPS).extra == (modify,)
    assert EXTENSION in READER_TABLES and REPORT_PUBLISHED in READER_TABLES


def test_a_task_reads_its_names_and_groups_from_its_keyword_arguments() -> None:
    """Check runtime.settings: the names, the default paths and groups, and a stand-in run."""
    plain = settings(["--catalog=cscie103_final_group5", "--schema=prosumers", "--unknown=1"])
    assert (
        plain.names.table("fact_energy_hourly")
        == "`cscie103_final_group5`.`prosumers`.`fact_energy_hourly`"
    )
    assert plain.landing == "/Volumes/cscie103_final_group5/prosumers/raw/landing"
    assert plain.checkpoints == "/Volumes/cscie103_final_group5/prosumers/checkpoints"
    assert plain.groups == PLAN_GROUPS and plain.auto_loader and plain.run_id == "manual"
    stand_in = settings(
        [
            "--catalog=workspace",
            "--schema=zz_demo",
            "--harju_group=zz_standin_harju",
            "--other_group=zz_standin_other",
            "--operators_group=zz_standin_operators",
            "--manifest=/a.toml,/b.toml",
            "--manifest=/c.toml",
            "--file_stream=plain",
            "--run_id=42",
        ]
    )
    assert stand_in.groups == STAND_INS, stand_in.groups
    assert stand_in.manifests == ("/a.toml", "/b.toml", "/c.toml") and not stand_in.auto_loader
    assert Names(None, "local").table("t") == "`local`.`t`"


class _Result:
    """What a recorded statement returns: one row holding the membership answer."""

    def __init__(self, member: bool) -> None:
        self._member = member

    def first(self) -> tuple[bool]:
        return (self._member,)


class _Recorder:
    """A stand-in for the session: it keeps every statement and answers the membership test."""

    def __init__(self, member: bool) -> None:
        self.member = member
        self.issued: list[str] = []

    def sql(self, statement: str) -> _Result:
        self.issued.append(statement)
        return _Result(self.member)


def test_the_task_checks_its_own_membership_first_and_its_grants_last(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Check the order of the task and each way it stops, on a session that only records."""
    held = [(group, table, "SELECT") for group in STAND_INS.readers for table in READER_TABLES]
    monkeypatch.setattr(secure, "harju_county", lambda spark, names: 0)
    monkeypatch.setattr(secure, "held_grants", lambda spark, names, groups: held)

    outsider = _Recorder(member=False)
    with pytest.raises(SecureGoldError, match="zz_standin_operators"):
        secure.secure_gold(cast(SparkSession, outsider), NAMES, STAND_INS)
    # Only the membership question was asked: no function, no binding, no grant.
    assert outsider.issued == ["SELECT is_account_group_member('zz_standin_operators')"]

    operator = _Recorder(member=True)
    assert secure.secure_gold(cast(SparkSession, operator), NAMES, STAND_INS).clean
    assert tuple(nonempty(operator.issued)[1:]) == statements(NAMES, STAND_INS, 0)

    # A grant on the fact is found after the statements, and the task stops.
    held.append((STAND_INS.harju, FACT, "SELECT"))
    again = _Recorder(member=True)
    with pytest.raises(SecureGoldError, match="extra"):
        secure.secure_gold(cast(SparkSession, again), NAMES, STAND_INS)
    assert len(again.issued) == 1 + len(statements(NAMES, STAND_INS, 0))


def test_harju_is_read_from_the_county_dimension_or_the_task_stops() -> None:
    """Check that exactly one county must be flagged, and that it must be named HARJUMAA."""
    spark = lakehouse.session()
    cases = (
        ([(0, "HARJUMAA", True), (1, "OTHER", False)], 0),
        ([(0, "HARJUMAA", False), (1, "OTHER", False)], None),
        ([(0, "HARJUMAA", True), (1, "OTHER", True)], None),
        ([(0, "HARJUMAA", False), (1, "OTHER", True)], None),
    )
    for rows, expected in nonempty(cases):
        with lakehouse.schema(spark) as names:
            create_gold(spark, names, keys=False)
            lakehouse.insert(
                spark,
                names.table(DIM_COUNTY),
                [{"county": c, "county_name": n, "is_harju": f} for c, n, f in rows],
            )
            if expected is None:
                with pytest.raises(SecureGoldError, match="must flag exactly one county"):
                    secure.harju_county(spark, names)
            else:
                assert secure.harju_county(spark, names) == expected


def test_a_task_refuses_a_path_it_could_not_open_as_a_file() -> None:
    """Check runtime.settings: a path with a scheme, and defaults that need a catalog."""
    base = ["--catalog=c", "--schema=s"]
    refused = (
        "--landing=file:/tmp/landing",
        "--checkpoints=dbfs:/Volumes/c/s/checkpoints",
        "--county_map=s3://bucket/map.json",
        "--landing=DBFS:/Volumes/c/s/raw/landing",
        "--manifest=/a/one.toml,file:/b/two.toml",
    )
    for argument in nonempty(refused):
        with pytest.raises(SystemExit):
            settings([*base, argument])
    # A plain path may hold a colon in a name.
    assert settings([*base, "--landing=/data/run:1/landing"]).landing == "/data/run:1/landing"
    # Without a catalog there is no volume to build the three default paths from.
    with pytest.raises(SystemExit):
        settings(["--catalog=", "--schema=s"])
    local = settings(
        ["--catalog=", "--schema=s", "--landing=/l", "--checkpoints=/c", "--county_map=/m.json"]
    )
    assert local.names == Names(None, "s"), local.names
