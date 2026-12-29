# scripts/evidence_compose.py
"""evidence:compose -- write an evidence record from recorded runs and declared queries.

THE RECORD A PROOF JUDGES IS COMPOSED, NEVER TYPED (F.163, F.164). Four records are declared in
contracts/evidence-queries.toml: skeleton-run (F.1), second-run (F.6), release-candidate (F.8)
and release (F.9). Each names the runs it is composed from, by role, and the queries it runs.
The runs are the ones evidence:record saved under evidence/runs.

DECIDE, THEN QUERY, THEN WRITE. runs.evidence_compose refuses a record the contract does not
declare, a run that is not recorded, the wrong number of runs, a commit that is not a full sha,
a missing argument the record needs, and skeleton checks that are not its components. Queries
run on a SQL warehouse through the Statement Execution API (inline JSON_ARRAY), through the
Databricks CLI boundary (D.454). A query that does not succeed halts the task: a record is
never composed from an empty answer.

A SNAPSHOT IS A VERSION, NEVER A TIME. Commit timestamps are not a reliable order, so a run's
snapshot of a table is the latest version its job wrote, read from DESCRIBE HISTORY's job
column, and diffs compare VERSION AS OF those versions.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from string import Template
from typing import Literal, Protocol

from pydantic import Field, TypeAdapter, ValidationError, model_validator

from command_outcome import announce
from contract_base import Contract, Reading
from databricks_cli import Warehouses, cli
from evidence_record import JOB, RUNS, RecordedRun
from library_errors import ToolFailedError, ToolOutputUnreadableError
from nix_remediation import ActionableError
from prosumers_pipeline.bronze.manifest import MANIFEST
from prosumers_pipeline.gold.tables import FACT, PREDICTIONS, REPORT_PUBLISHED
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.scoring.score import REJECTED_FORECASTS
from prosumers_pipeline.sources import TRAIN
from skeleton_gate import observe
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "evidence:compose"
SUBJECT = "evidence_compose"
POLICY = ROOT / "policies" / "runs" / "evidence_compose"
ENTRYPOINT = "data.runs.evidence_compose.deny"
QUERIES = ROOT / "contracts" / "evidence-queries.toml"
EVIDENCE = Path("evidence")
ROW_LIMIT = 1000
# Every statement below names one of tables()'s quoted names, never input: identifiers are
# allow-listed, so no query is built by string formatting (ruff S608).
COUNT = Template("SELECT count(*) FROM ${table}")
HISTORY = Template("DESCRIBE HISTORY ${table}")
DIFF = Template(
    "WITH before AS (SELECT * FROM ${table} VERSION AS OF ${before}),"
    " after AS (SELECT * FROM ${table} VERSION AS OF ${after}),"
    " added AS (SELECT * FROM after LEFT ANTI JOIN before USING (${key}))"
    " SELECT"
    " (SELECT count(*) FROM added),"
    " (SELECT count(*) FROM before LEFT ANTI JOIN after USING (${key})),"
    " (SELECT count(*) FROM before JOIN after USING (${key})"
    "  WHERE NOT (before.${value} <=> after.${value})),"
    " coalesce((SELECT sum(${value}) FROM after), 0)"
    " - coalesce((SELECT sum(${value}) FROM before), 0),"
    " (SELECT coalesce(array_join(array_sort(collect_set(CAST(${day} AS STRING))), ','), '')"
    "  FROM added)"
)
STAGE = Template("SELECT count(*), count(DISTINCT ${key}) FROM ${table} WHERE ${day} = '${on}'")
DUPLICATES = Template(
    "SELECT count(*) FROM (SELECT ${key} FROM ${table} GROUP BY ${key} HAVING count(*) > 1)"
)
# DESCRIBE HISTORY's columns, in the order Databricks documents; new ones are only appended.
VERSION, STAMP, OPERATION, JOB_COLUMN, METRICS = 0, 1, 4, 6, 12
DIFF_COLUMNS, STAGE_COLUMNS = 5, 2

Rows = tuple[tuple[str | None, ...], ...]
Snapshot = tuple[int, dict[str, int]]


class Check(Reading):
    component: str
    kind: Literal["sql", "run", "model"]
    describe: str
    sql: str


class Measured(Reading):
    """One table a record diffs, stages or checks for duplicates, and how its rows are keyed."""

    table: str
    key: str
    value: str = ""
    day: str = ""


class RecordQueries(Reading):
    name: str
    roles: tuple[str, ...]
    needs: tuple[str, ...] = ()
    model: str = ""
    counted: tuple[str, ...] = ()
    unchanged: str = ""
    checks: tuple[Check, ...] = ()
    diffed: tuple[Measured, ...] = ()
    staged: tuple[Measured, ...] = ()
    deduplicated: tuple[Measured, ...] = ()
    # D.67: the dashboard definition whose datasets the record runs, relative to the repository.
    dashboard: str = ""

    @model_validator(mode="after")
    def _predictions_by_the_accepting_run(self) -> RecordQueries:
        """F.241: a record whose last run changes nothing judges predictions by its first run.

        ML-007 accepts each forecast once, from the first batch to score its key, and logs a
        later batch's forecast for it to ops_rejected_forecasts; a rerun writes no prediction
        under its own batch_id, so a check of predictions by its run can never pass.
        F.245: run 1 may itself re-score keys an earlier run accepted, so every check of
        predictions also reads ${rejected}, the forecasts ML-007 logged instead.
        """
        if not self.unchanged:
            return self
        for check in self.checks:
            if "${predictions}" in check.sql and "'${run}'" in check.sql:
                said = f"{self.name}'s {check.component} check reads predictions by ${{run}}"
                raise ValueError(f"{said}: the rerun writes none (ML-007); name ${{first_run}}")
            if "${predictions}" in check.sql and "${rejected}" not in check.sql:
                said = f"{self.name}'s {check.component} check reads no ${{rejected}}"
                raise ValueError(f"{said}: run 1 may have every forecast rejected (ML-007)")
        return self


class EvidenceQueries(Reading):
    contract: Literal["evidence-queries/v1"]
    records: tuple[RecordQueries, ...]


class ComposeRequest(Contract):
    """What evidence:compose observed before deciding: the record, its runs and its checks."""

    record: str
    declared: bool
    commit: str
    runs_needed: int
    run_ids: tuple[int, ...]
    unrecorded: tuple[int, ...]
    components: tuple[str, ...]
    checked: tuple[str, ...]
    checks_required: bool = True
    missing: tuple[str, ...] = ()


class Workspace(Protocol):
    """The two readings composing needs, injected so no proof reaches a workspace."""

    def rows(self, statement: str) -> Rows | None: ...

    def model_versions(self, full_name: str) -> tuple[str, ...] | None: ...


class _StatementError(Reading):
    error_code: str = ""
    message: str = ""


class _StatementStatus(Reading):
    state: str
    error: _StatementError | None = None


class _StatementResult(Reading):
    data_array: Rows = ()


class _Column(Reading):
    name: str


class _Columns(Reading):
    columns: tuple[_Column, ...] = ()


class _Manifest(Reading):
    """F.248: the result's column names, which DESCRIBE HISTORY is read by."""

    shape: _Columns = Field(default_factory=_Columns, alias="schema")


class _Statement(Reading):
    status: _StatementStatus
    result: _StatementResult = _StatementResult()
    manifest: _Manifest = Field(default_factory=_Manifest)


class _ModelVersion(Reading):
    version: int


class _ModelVersions(Reading):
    model_versions: tuple[_ModelVersion, ...] = ()


# THE DECLARED WAREHOUSE, NEVER THE FIRST LISTED (F.233): the prod bundle reads warehouse_id from
# BUNDLE_VAR_warehouse_id, which deploy.yml sets from the WAREHOUSE_ID repository variable.
WAREHOUSE_ENV = "BUNDLE_VAR_warehouse_id"
WAREHOUSE_VARIABLE = "WAREHOUSE_ID"
NO_ERROR = "the warehouse gave no error text"
SHOWN = 120
GH_DEADLINE = 60.0


class DatabricksWorkspace:
    """The workspace as the Databricks CLI boundary reads it, every answer validated.

    Statements run on the declared warehouse, and one that does not succeed halts composing with
    its own state and the Statement Execution API's status.error, never a bare None (F.233).
    """

    def declared(self) -> str | None:
        """BUNDLE_VAR_warehouse_id as the bundle reads it, else the repository variable CI sets."""
        import os

        import bounded

        named = os.environ.get(WAREHOUSE_ENV, "").strip()
        if named:
            return named
        # BOUNDED (safe_exec ratchet): gh runs through bounded.run, with a deadline, never raw.
        asked = ["gh", "variable", "get", WAREHOUSE_VARIABLE]
        done = bounded.run(asked, deadline=GH_DEADLINE, cwd=ROOT)
        ended = done.termination
        if not isinstance(ended, bounded.Exited) or ended.code != 0:
            return None
        return done.stdout.strip() or None

    def listed(self) -> tuple[str, ...]:
        """The warehouses this identity can list."""
        listing = cli(Warehouses, "warehouses", "list", "--output", "json")
        return tuple(str(item.id) for item in listing.root if item.id)

    def posted(self, body: dict[str, object]) -> _Statement:
        """One statement posted to the Statement Execution API, its answer validated."""
        return cli(_Statement, "api", "post", "/api/2.0/sql/statements", "--json", json.dumps(body))

    def rows(self, statement: str) -> Rows | None:
        warehouse = self.declared()
        if warehouse is None:
            unset = f"no warehouse is declared: {WAREHOUSE_ENV} and {WAREHOUSE_VARIABLE} are unset"
            raise _failed(unset)
        shown = " ".join(statement.split())[:SHOWN]
        try:
            if warehouse not in self.listed():
                raise _failed(f"declared warehouse {warehouse} is not one this identity can list")
            answer = self.posted(
                {
                    "warehouse_id": warehouse,
                    "statement": statement,
                    "wait_timeout": "50s",
                    "on_wait_timeout": "CANCEL",
                    "disposition": "INLINE",
                    "format": "JSON_ARRAY",
                    "row_limit": ROW_LIMIT,
                }
            )
        except (ToolFailedError, ToolOutputUnreadableError) as unread:
            said = f"{shown!r} could not run on warehouse {warehouse}: {unread}"
            raise _failed(said) from unread
        if answer.status.state == "SUCCEEDED":
            return _named(statement, answer)
        error = answer.status.error or _StatementError()
        said = error.message or NO_ERROR
        ended = f"{shown!r} ended {answer.status.state} on warehouse {warehouse}"
        raise _failed(f"{ended}: {error.error_code or 'no error code'}: {said}")

    def model_versions(self, full_name: str) -> tuple[str, ...] | None:
        path = f"/api/2.1/unity-catalog/models/{full_name}/versions"
        try:
            listing = cli(_ModelVersions, "api", "get", path)
        except (ToolFailedError, ToolOutputUnreadableError):
            return None
        return tuple(str(one.version) for one in listing.model_versions)


class QueryFailedError(ActionableError):
    """A statement that did not succeed: the record is halted, never composed empty."""

    code = "ERR_EVIDENCE_COMPOSE_QUERY_FAILED"


QUERY_FIX = "read the statement's state in the SQL warehouse, then compose the record again"
METRICS_READ = TypeAdapter(dict[str, str | int])
JOB_READ = TypeAdapter[dict[str, object] | None](dict[str, object] | None)


def _failed(said: str) -> QueryFailedError:
    return QueryFailedError(said, remediation=QUERY_FIX)


# F.248: the history columns in the order the constants above index, and the ones composing reads.
HISTORY_COLUMNS = (
    "version",
    "timestamp",
    "userId",
    "userName",
    "operation",
    "operationParameters",
    "job",
    "notebook",
    "clusterId",
    "readVersion",
    "isolationLevel",
    "isBlindAppend",
    "operationMetrics",
)
HISTORY_READ = ("version", "operation", "job", "operationMetrics")


def _named(statement: str, answer: _Statement) -> Rows:
    """A statement's rows; DESCRIBE HISTORY's laid out by column name in the documented order.

    F.248: prod's history answered a boolean where operationMetrics was expected, so a column
    sits elsewhere than the documented order says. Each history column is found by the name the
    result's manifest gives it; one composing reads that the answer lacks halts composing.
    """
    rows = answer.result.data_array
    if not statement.lstrip().upper().startswith("DESCRIBE HISTORY"):
        return rows
    names = [one.name for one in answer.manifest.shape.columns]
    missing = [name for name in HISTORY_READ if name not in names]
    if missing:
        raise _failed(f"DESCRIBE HISTORY answered no {', '.join(missing)} column")
    at = [names.index(name) if name in names else None for name in HISTORY_COLUMNS]
    return tuple(tuple(None if i is None else row[i] for i in at) for row in rows)


def load_queries(path: Path = QUERIES) -> EvidenceQueries:
    """contracts/evidence-queries.toml, validated at the boundary."""
    return EvidenceQueries.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))


def tables(names: Names) -> dict[str, str]:
    """The quoted names the placeholders stand for, from the package's own constants."""
    return {
        "bronze": names.table(TRAIN.bronze),
        "silver": names.table(TRAIN.silver),
        "fact": names.table(FACT),
        "predictions": names.table(PREDICTIONS),
        "report": names.table(REPORT_PUBLISHED),
        "manifest": names.table(MANIFEST),
        "rejected": names.table(REJECTED_FORECASTS),
    }


def _recorded(root: Path, run_id: int) -> RecordedRun | None:
    try:
        text = (root / RUNS / f"{run_id}.json").read_text(encoding="utf-8")
        return RecordedRun.model_validate_json(text)
    except (OSError, ValidationError):
        return None


def _quoted(values: Sequence[str]) -> str:
    return ", ".join(f"'{one}'" for one in values) if values else "''"


def _arguments(argv: Sequence[str]) -> argparse.Namespace | None:
    parser = argparse.ArgumentParser(prog=COMMAND, add_help=False, exit_on_error=False)
    parser.add_argument("record")
    parser.add_argument("commit")
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--schema", required=True)
    parser.add_argument("--day", default="")
    parser.add_argument("--next-day", dest="next_day", default="")
    parser.add_argument("--tag", default="")
    parser.add_argument("--previous-tag", dest="previous_tag", default="")
    parser.add_argument("--previous-commit", dest="previous_commit", default="")
    parser.add_argument("runs", nargs="+", type=int)
    try:
        return parser.parse_args(list(argv))
    except (argparse.ArgumentError, SystemExit):
        return None


def _state(run: RecordedRun) -> dict[str, str]:
    return {
        "life_cycle_state": run.state.life_cycle_state,
        "result_state": run.state.result_state or "",
    }


def _ask(reader: Workspace, statement: str, what: str) -> Rows:
    rows = reader.rows(statement)
    if rows is None:
        raise _failed(f"the {what} query did not succeed")
    return rows


def _number(rows: Rows, what: str) -> int:
    if len(rows) != 1 or not rows[0] or rows[0][0] is None:
        raise _failed(f"the {what} query answered no number")
    return int(float(rows[0][0]))


def _at_ms(stamp: str | None) -> int | None:
    """A history timestamp as epoch milliseconds, or None when it is absent or unreadable."""
    if not stamp:
        return None
    try:
        when = datetime.fromisoformat(stamp.strip().replace(" ", "T"))
    except ValueError:
        return None
    return int((when if when.tzinfo else when.replace(tzinfo=UTC)).timestamp() * 1000)


def _versions(
    reader: Workspace, table: str, runs: Sequence[int], ended: Sequence[int] = ()
) -> list[Snapshot]:
    """Each run's snapshot of the table: the latest version its job wrote, and what it wrote.

    A run that wrote nothing keeps the snapshot before it. F.249: a first run that wrote nothing
    sees the table as the latest version committed before it ended (its end time, from ended),
    since a rerun over data already landed writes no version; with no end time it must have
    written.
    """
    rows = _ask(reader, HISTORY.substitute(table=table), f"{table} history")
    commits: list[tuple[int, str, dict[str, str | int], str, int | None]] = []
    for row in rows:
        version = int(str(row[VERSION]))
        metrics = METRICS_READ.validate_json(row[METRICS] or "{}") if len(row) > METRICS else {}
        job = JOB_READ.validate_json(row[JOB_COLUMN] or "null") if len(row) > JOB_COLUMN else None
        runs_of = " ".join(str(one) for one in job.values()) if isinstance(job, dict) else ""
        at = _at_ms(row[STAMP]) if len(row) > STAMP else None
        commits.append((version, str(row[OPERATION] or ""), metrics, runs_of, at))
    commits.sort(key=lambda one: one[0])
    snapshots: list[Snapshot] = []
    previous: int | None = None
    for index, run_id in enumerate(runs):
        mine = [one for one in commits if str(run_id) in one[3].split()]
        written = {"inserted": 0, "updated": 0, "deleted": 0}
        for _, operation, metrics, _, _ in mine:
            written["inserted"] += int(metrics.get("numTargetRowsInserted", 0))
            if operation in {"WRITE", "STREAMING UPDATE", "CREATE TABLE AS SELECT"}:
                written["inserted"] += int(metrics.get("numOutputRows", 0))
            written["updated"] += int(metrics.get("numTargetRowsUpdated", 0))
            written["deleted"] += int(metrics.get("numTargetRowsDeleted", 0))
            written["deleted"] += int(metrics.get("numDeletedRows", 0))
        latest = max((one[0] for one in mine), default=previous)
        run_ended = ended[index] if index < len(ended) else 0
        if latest is None and run_ended:
            seen = [one[0] for one in commits if one[4] is not None and one[4] <= run_ended]
            latest = max(seen, default=None)
        if latest is None:
            raise _failed(f"run {run_id} wrote no version of {table} to start from")
        snapshots.append((latest, written))
        previous = latest
    return snapshots


def _diff(
    reader: Workspace, measured: Measured, table: str, before: Snapshot, after: Snapshot
) -> dict[str, object]:
    """The keys, values, total and days that moved between two snapshots of one table."""
    written = after[1]
    statement = DIFF.substitute(
        table=table,
        before=before[0],
        after=after[0],
        key=measured.key,
        value=measured.value,
        day=measured.day,
    )
    rows = _ask(reader, statement, f"{measured.table} diff")
    if len(rows) != 1 or len(rows[0]) != DIFF_COLUMNS:
        raise _failed(f"the {measured.table} diff answered no single row")
    added, removed, changed, delta, days = rows[0]
    return {
        "table": measured.table,
        "keys_added": int(added or 0),
        "keys_removed": int(removed or 0),
        "values_changed": int(changed or 0),
        "total_delta": float(delta or 0),
        "rows_inserted": written["inserted"],
        "rows_updated": written["updated"],
        "rows_deleted": written["deleted"],
        "days_added": [one for one in (days or "").split(",") if one],
    }


Builder = Callable[
    [RecordQueries, argparse.Namespace, dict[str, RecordedRun], dict[str, str], Workspace],
    dict[str, object],
]


def _skeleton(
    spec: RecordQueries,
    known: argparse.Namespace,
    runs: dict[str, RecordedRun],
    values: dict[str, str],
    reader: Workspace,
) -> dict[str, object]:
    first, last = runs[spec.roles[0]], runs[spec.roles[-1]]
    values = {**values, "run": str(last.run_id), "first_run": str(first.run_id)}
    values["model_versions"] = "''"
    outcomes: list[dict[str, object]] = []
    for check in spec.checks:
        if check.kind == "run":
            ended = (last.state.life_cycle_state, last.state.result_state)
            passed = ended == ("TERMINATED", "SUCCESS") and last.run_name == JOB
            state = f"{ended[0]}/{ended[1]}"
            evidence = f"{check.describe}: run {last.run_id} {state} {last.run_page_url}"
            outcomes.append({"component": check.component, "passed": passed, "evidence": evidence})
            continue
        versions: tuple[str, ...] = ()
        if check.kind == "model":
            full = f"{known.catalog}.{known.schema}.{spec.model}"
            listed = reader.model_versions(full)
            if listed is None:
                raise _failed(f"the versions of {full} could not be read")
            versions = listed
            values["model_versions"] = _quoted(versions)
        rows = reader.rows(Template(check.sql).substitute(values))
        if rows is None:
            raise _failed(f"the {check.component} query did not succeed")
        passed = not rows and (check.kind != "model" or bool(versions))
        evidence = f"{check.describe}: {len(rows)} defect row(s)"
        if check.kind == "model":
            evidence += f"; versions {list(versions)}"
        outcomes.append({"component": check.component, "passed": passed, "evidence": evidence})
    counts = {
        table: _number(_ask(reader, COUNT.substitute(table=values[table]), table), table)
        for table in spec.counted
    }
    unchanged = next(one["passed"] for one in outcomes if one["component"] == spec.unchanged)
    return {
        "run_id": last.run_id,
        "commit": known.commit,
        "state": _state(last),
        "checks": outcomes,
        "table_counts": counts,
        "second_run_unchanged": unchanged,
    }


def _second_run(
    spec: RecordQueries,
    known: argparse.Namespace,
    runs: dict[str, RecordedRun],
    values: dict[str, str],
    reader: Workspace,
) -> dict[str, object]:
    ordered = [runs[role] for role in spec.roles]
    days = (known.day, known.day, known.next_day)
    rerun: list[dict[str, object]] = []
    later: list[dict[str, object]] = []
    for measured in spec.diffed:
        table = values[measured.table]
        snaps = _versions(
            reader, table, [run.run_id for run in ordered], [run.end_time for run in ordered]
        )
        rerun.append(_diff(reader, measured, table, snaps[0], snaps[1]))
        later.append(_diff(reader, measured, table, snaps[1], snaps[2]))
    return {
        "commit": known.commit,
        "day": known.day,
        "next_day": known.next_day,
        "runs": [
            {"run_id": run.run_id, "day": day, **_state(run)}
            for run, day in zip(ordered, days, strict=True)
        ],
        "rerun": rerun,
        "next": later,
    }


def _release_candidate(
    spec: RecordQueries,
    known: argparse.Namespace,
    runs: dict[str, RecordedRun],
    values: dict[str, str],
    reader: Workspace,
) -> dict[str, object]:
    clean, repaired = runs[spec.roles[0]], runs[spec.roles[1]]
    original = next((one for one in repaired.repair_history if one.type == "ORIGINAL"), None)
    if original is None or original.state is None:
        raise _failed(f"run {repaired.run_id} records no original attempt to repair")
    stages = []
    for measured in spec.staged:
        statement = STAGE.substitute(
            table=values[measured.table], key=measured.key, day=measured.day, on=known.day
        )
        rows = _ask(reader, statement, f"{measured.table} stage")
        if len(rows) != 1 or len(rows[0]) != STAGE_COLUMNS:
            raise _failed(f"the {measured.table} stage answered no single row")
        stages.append(
            {"table": measured.table, "rows": int(rows[0][0] or 0), "keys": int(rows[0][1] or 0)}
        )
    differing = []
    for measured in spec.diffed:
        table = values[measured.table]
        snaps = _versions(
            reader, table, [clean.run_id, repaired.run_id], [clean.end_time, repaired.end_time]
        )
        moved = _diff(reader, measured, table, snaps[0], snaps[1])
        if moved["keys_added"] or moved["keys_removed"] or moved["values_changed"]:
            differing.append(measured.table)
    failed = {
        "run_id": repaired.run_id,
        "life_cycle_state": original.state.life_cycle_state,
        "result_state": original.state.result_state or "",
    }
    return {
        "commit": known.commit,
        "day": known.day,
        "run": {"run_id": clean.run_id, **_state(clean)},
        "stages": stages,
        "retry": {
            "failed": failed,
            "repaired": {"run_id": repaired.run_id, **_state(repaired)},
            "tables_differing": differing,
        },
    }


def _release(
    spec: RecordQueries,
    known: argparse.Namespace,
    runs: dict[str, RecordedRun],
    values: dict[str, str],
    reader: Workspace,
) -> dict[str, object]:
    day, later, back, again = (runs[role] for role in spec.roles)
    duplicates = {}
    for measured in spec.deduplicated:
        statement = DUPLICATES.substitute(table=values[measured.table], key=measured.key)
        duplicates[measured.table] = _number(
            _ask(reader, statement, measured.table), measured.table
        )

    def prod(run: RecordedRun, on: str) -> dict[str, object]:
        return {"run_id": run.run_id, "day": on, **_state(run)}

    return {
        "tag": known.tag,
        "commit": known.commit,
        "previous_tag": known.previous_tag,
        "previous_commit": known.previous_commit,
        "day": known.day,
        "next_day": known.next_day,
        "runs": [prod(day, known.day), prod(later, known.next_day)],
        "duplicate_keys": duplicates,
        "rollback": {
            "tag": known.previous_tag,
            "commit": known.previous_commit,
            "run": prod(back, known.next_day),
        },
        "restored": {"tag": known.tag, "commit": known.commit, "run": prod(again, known.next_day)},
    }


class _Selected(Reading):
    value: str


class _Selection(Reading):
    values: tuple[_Selected, ...] = ()


class _Default(Reading):
    values: _Selection = Field(default_factory=_Selection)


class _Parameter(Reading):
    keyword: str
    selection: _Default = Field(default_factory=_Default, alias="defaultSelection")


class _Dataset(Reading):
    name: str
    lines: tuple[str, ...] = Field(alias="queryLines")
    parameters: tuple[_Parameter, ...] = ()


class _Dashboard(Reading):
    datasets: tuple[_Dataset, ...]


# D.67: the dashboard's relative "today" default, and the one table every dataset reads (D.3).
TODAY = "now/d"
PUBLISHED = re.compile(r"\bFROM\s+report_published\b")


def _literal(chosen: Sequence[str]) -> str:
    """A parameter's declared default as SQL: no selection is NULL ("All"), now/d is today."""
    if not chosen:
        return "NULL"
    if list(chosen) == [TODAY]:
        return "current_date()"
    return "'" + chosen[0].replace("'", "''") + "'"


def _defaulted(dataset: _Dataset, report: str) -> str:
    """D.67: the dataset's own SQL with each declared default and the report's full name."""
    sql = "".join(dataset.lines)
    if not PUBLISHED.search(sql):
        raise _failed(f"the {dataset.name} dataset does not read report_published")
    sql = PUBLISHED.sub(f"FROM {report}", sql)
    for parameter in dataset.parameters:
        chosen = [one.value for one in parameter.selection.values.values]
        sql = re.sub(rf":{parameter.keyword}\b", _literal(chosen), sql)
    return sql


def _dashboard_datasets(
    spec: RecordQueries,
    known: argparse.Namespace,
    runs: dict[str, RecordedRun],
    values: dict[str, str],
    reader: Workspace,
) -> dict[str, object]:
    """D.67: each dashboard dataset run with its defaults; the record passes when all answer."""
    (refreshed,) = (runs[role] for role in spec.roles)
    if not spec.dashboard:
        raise _failed(f"{spec.name} names no dashboard definition")
    text = (ROOT / spec.dashboard).read_text(encoding="utf-8")
    dashboard = _Dashboard.model_validate_json(text)
    datasets: list[dict[str, object]] = []
    for dataset in dashboard.datasets:
        rows = _ask(reader, _defaulted(dataset, values["report"]), dataset.name)
        datasets.append({"name": dataset.name, "rows": len(rows), "passed": bool(rows)})
    return {
        "run_id": refreshed.run_id,
        "commit": known.commit,
        "state": _state(refreshed),
        "dashboard": spec.dashboard,
        "datasets": datasets,
        "passed": bool(datasets) and all(one["passed"] for one in datasets),
    }


BUILDERS: dict[str, Builder] = {
    "skeleton-run": _skeleton,
    "second-run": _second_run,
    "release-candidate": _release_candidate,
    "release": _release,
    "dashboard-datasets": _dashboard_datasets,
}


def main(
    argv: Sequence[str] | None = None,
    *,
    workspace: Workspace | None = None,
    root: Path = ROOT,
) -> int:
    """evidence:compose <record> <commit> --catalog C --schema S [--day ...] <run_id>..."""
    known = _arguments(sys.argv[1:] if argv is None else argv)
    if known is None:
        usage = "usage: evidence:compose <record> <commit> --catalog C --schema S <run_id>..."
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, usage)
        return enforce(announce(COMMAND, stopped, "usage", usage, {}))
    declared = {one.name: one for one in load_queries().records}
    spec = declared.get(known.record)
    recorded = {run_id: _recorded(root, run_id) for run_id in known.runs}
    request = ComposeRequest(
        record=known.record,
        declared=spec is not None and known.record in BUILDERS,
        commit=known.commit,
        runs_needed=0 if spec is None else len(spec.roles),
        run_ids=tuple(known.runs),
        unrecorded=tuple(run_id for run_id, run in recorded.items() if run is None),
        components=observe(ROOT).components,
        checked=() if spec is None else tuple(check.component for check in spec.checks),
        checks_required=spec is not None and bool(spec.checks),
        missing=()
        if spec is None
        else tuple(need for need in spec.needs if not getattr(known, need)),
    )
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    present = [recorded[run_id] for run_id in known.runs]
    if decision.action != "proceed" or spec is None or None in present:
        code = refusal_code(decision, "compose_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    runs = {role: run for role, run in zip(spec.roles, present, strict=True) if run is not None}
    reader = workspace or DatabricksWorkspace()
    values = tables(Names(known.catalog, known.schema))
    try:
        record = BUILDERS[known.record](spec, known, runs, values, reader)
    except QueryFailedError as failed:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, str(failed))
        return enforce(announce(COMMAND, stopped, "query_failed", str(failed), observed))
    target = root / EVIDENCE / f"{known.record}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    message = f"{known.record} composed from runs {list(known.runs)} at {EVIDENCE / target.name}"
    return enforce(announce(COMMAND, decision, "composed", message, {**observed, "record": record}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
