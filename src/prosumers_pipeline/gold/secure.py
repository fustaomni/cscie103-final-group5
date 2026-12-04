# src/prosumers_pipeline/gold/secure.py
"""Reader access: the row filter, its binding and the per-table grants, in one entry point.

No task of the daily job runs secure_gold yet: contracts/job-dag.toml declares thirteen tasks
and this is not one of them. It is written to run right after gold_merge has created the
tables and filled dim_county, and before any row is written to the two reader tables. Until
it has run in a schema, verify stops there, because no row filter is bound to
report_published. Its statements, in this order:

1. CREATE OR REPLACE the filter function.
2. Bind it to report_published and to gold_energy_price_hourly on the column county.
3. GRANT SELECT on each of the two tables to each of the two reader groups.

Then it reads every privilege the two reader groups hold on the tables and views of the
schema, granted on the object or inherited, and stops on a grant that is missing from the two
reader tables or present anywhere else.

Every statement can be repeated, so it can run every day. It never revokes and never drops
the function. It stops at its first refused statement: Spark raises, and the run ends there.

The three group names are parameters (runtime.Groups). With the defaults they are the plan's
account groups. A stand-in run passes other names and issues the same statements for them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from pyspark.sql import SparkSession

from prosumers_pipeline.gold.fact import HARJU_NAME
from prosumers_pipeline.gold.tables import DIM_COUNTY, READER_TABLES
from prosumers_pipeline.runtime import Groups, Names, log, session, settings

FILTER_FUNCTION = "county_reader_filter"
FILTER_COLUMN = "county"


class SecureGoldError(Exception):
    """secure_gold cannot leave the reader groups with SELECT on the two reader tables only."""


@dataclass(frozen=True)
class GrantFindings:
    """The grants of the reader groups, compared with the two reader tables."""

    missing: tuple[tuple[str, str, str], ...]
    extra: tuple[tuple[str, str, str], ...]

    @property
    def clean(self) -> bool:
        """True when each reader group holds SELECT on the two reader tables and nothing else."""
        return not self.missing and not self.extra


def _group(name: str) -> str:
    """A group name as a SQL string literal."""
    return "'" + name.replace("'", "''") + "'"


def _principal(name: str) -> str:
    """A group name as a quoted SQL identifier."""
    return "`" + name.replace("`", "``") + "`"


def filter_function_sql(names: Names, groups: Groups, harju_county: int) -> str:
    """The statement that creates or replaces the row filter.

    The function returns true in three cases: the caller is an operator; the caller is in the
    Harju group, is not in the other group, and the county is Harju's; the caller is in the
    other group, is not in the Harju group, and the county is not Harju's. A caller in both
    reader groups therefore sees no row unless also an operator (PDF p.12, test l).

    Harju's county ID is written into the function as a number. A lookup in dim_county would
    be a nested query, and Databricks does not support MERGE on a table whose filter has one.
    """
    harju, other, operators = (
        _group(one) for one in (groups.harju, groups.other, groups.operators)
    )
    return (
        f"CREATE OR REPLACE FUNCTION {names.table(FILTER_FUNCTION)}(county INT) "
        "RETURNS BOOLEAN "
        f"RETURN is_account_group_member({operators}) "
        f"OR (is_account_group_member({harju}) AND NOT is_account_group_member({other}) "
        f"AND county = {int(harju_county)}) "
        f"OR (is_account_group_member({other}) AND NOT is_account_group_member({harju}) "
        f"AND county <> {int(harju_county)})"
    )


def binding_sql(names: Names) -> tuple[str, ...]:
    """The statements that bind the filter to the two reader tables, on county."""
    function = names.table(FILTER_FUNCTION)
    return tuple(
        f"ALTER TABLE {names.table(table)} SET ROW FILTER {function} ON ({FILTER_COLUMN})"
        for table in READER_TABLES
    )


def grant_sql(names: Names, groups: Groups) -> tuple[str, ...]:
    """The statements that grant SELECT on each reader table to each reader group."""
    return tuple(
        f"GRANT SELECT ON TABLE {names.table(table)} TO {_principal(group)}"
        for table in READER_TABLES
        for group in groups.readers
    )


def statements(names: Names, groups: Groups, harju_county: int) -> tuple[str, ...]:
    """Every statement of the task, in the order it issues them.

    The function comes first, the bindings second and the grants last: a table must be
    filtered before anyone is granted it.
    """
    return (
        filter_function_sql(names, groups, harju_county),
        *binding_sql(names),
        *grant_sql(names, groups),
    )


def compare_grants(held: Iterable[tuple[str, str, str]], groups: Groups) -> GrantFindings:
    """Compare the privileges the reader groups hold with the intended grants.

    held lists (group, table or view, privilege) for every privilege a reader group holds in
    the schema. Each group must hold SELECT on the two reader tables and nothing else.
    """
    found = set(held)
    expected = {(group, table, "SELECT") for group in groups.readers for table in READER_TABLES}
    return GrantFindings(
        missing=tuple(sorted(expected - found)), extra=tuple(sorted(found - expected))
    )


def harju_county(spark: SparkSession, names: Names) -> int:
    """Harju's county ID, read from dim_county: exactly one county is flagged, and it is Harju."""
    counties = spark.table(names.table(DIM_COUNTY))
    flagged = counties.filter(counties["is_harju"]).select("county", "county_name").collect()
    if len(flagged) != 1 or flagged[0]["county_name"] != HARJU_NAME:
        raise SecureGoldError(
            f"{DIM_COUNTY} must flag exactly one county, named {HARJU_NAME}; it flags {flagged}"
        )
    return int(flagged[0]["county"])


def held_grants(spark: SparkSession, names: Names, groups: Groups) -> list[tuple[str, str, str]]:
    """Every privilege the reader groups hold on a table or view of the schema.

    The information schema lists a privilege granted on the object and one inherited from the
    schema or the catalog alike. It does not list grants on volumes.
    """
    privileges = spark.table(f"`{names.catalog}`.information_schema.table_privileges")
    rows = privileges.filter(
        (privileges["table_schema"] == names.schema) & privileges["grantee"].isin(*groups.readers)
    ).select("grantee", "table_name", "privilege_type")
    return [(row["grantee"], row["table_name"], row["privilege_type"]) for row in rows.collect()]


def secure_gold(spark: SparkSession, names: Names, groups: Groups) -> GrantFindings:
    """Issue the task's statements, then check the reader groups' grants against the intended ones.

    The run's own identity must be an operator from the first run: a MERGE into a filtered
    table acts only on the rows its writer can see, so a writer outside the operators group
    would see no row of gold_energy_price_hourly. The task stops before its first statement
    if it is not.
    """
    member = spark.sql(f"SELECT is_account_group_member({_group(groups.operators)})").first()
    if member is None or not member[0]:
        raise SecureGoldError(f"the identity of this run is not in the group {groups.operators}")
    for statement in statements(names, groups, harju_county(spark, names)):
        spark.sql(statement)
    findings = compare_grants(held_grants(spark, names, groups), groups)
    if not findings.clean:
        raise SecureGoldError(
            f"reader grants differ from the intended ones: missing {findings.missing}, "
            f"extra {findings.extra}"
        )
    return findings


def main() -> None:
    """The secure_gold entry point. No task of the daily job runs it yet."""
    spark, known = session(), settings()
    secure_gold(spark, known.names, known.groups)
    log(f"reader access is as intended for {known.groups.readers}: the two reader tables only")
