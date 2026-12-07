# scripts/evidence_compose.py
"""evidence:compose -- write an evidence record from recorded runs and declared queries (F.163).

THE RECORD A PROOF JUDGES IS COMPOSED, NEVER TYPED. tests/test_skeleton_run.py judges
evidence/skeleton-run.json. This composes it from the runs evidence:record saved under
evidence/runs and from the checks contracts/evidence-queries.toml declares, one per component
contracts/skeleton-acceptance.toml names.

DECIDE, THEN QUERY, THEN WRITE. runs.evidence_compose refuses a record the contract does not
declare, a run that is not recorded, too few runs, a commit that is not a full sha, and checks
that are not the skeleton's components. A query runs on a SQL warehouse through the Statement
Execution API (inline JSON_ARRAY), through the Databricks CLI boundary (D.454). A query that
does not succeed halts the task: a record is never composed from an empty answer.
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path
from string import Template
from typing import Literal, Protocol

from pydantic import ValidationError

from command_outcome import announce
from contract_base import Contract, Reading
from databricks_cli import Warehouses, cli
from evidence_record import JOB, RUNS, RecordedRun
from library_errors import ToolFailedError, ToolOutputUnreadableError
from prosumers_pipeline.bronze.manifest import MANIFEST
from prosumers_pipeline.gold.tables import FACT, PREDICTIONS, REPORT_PUBLISHED
from prosumers_pipeline.runtime import Names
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
# A count names one of tables()'s quoted names, never input: the identifier is allow-listed.
COUNT = Template("SELECT count(*) FROM ${table}")

Rows = tuple[tuple[str | None, ...], ...]


class Check(Reading):
    component: str
    kind: Literal["sql", "run", "model"]
    describe: str
    sql: str


class RecordQueries(Reading):
    name: str
    runs: int
    model: str
    counted: tuple[str, ...]
    unchanged: str
    checks: tuple[Check, ...]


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


class Workspace(Protocol):
    """The two readings composing needs, injected so no proof reaches a workspace."""

    def rows(self, statement: str) -> Rows | None: ...

    def model_versions(self, full_name: str) -> tuple[str, ...] | None: ...


class _StatementStatus(Reading):
    state: str


class _StatementResult(Reading):
    data_array: Rows = ()


class _Statement(Reading):
    status: _StatementStatus
    result: _StatementResult = _StatementResult()


class _ModelVersion(Reading):
    version: int


class _ModelVersions(Reading):
    model_versions: tuple[_ModelVersion, ...] = ()


class DatabricksWorkspace:
    """The workspace as the Databricks CLI boundary reads it, every answer validated."""

    def rows(self, statement: str) -> Rows | None:
        try:
            listing = cli(Warehouses, "warehouses", "list", "--output", "json")
            warehouse = next((item.id for item in listing.root if item.id), None)
            if warehouse is None:
                return None
            body = {
                "warehouse_id": warehouse,
                "statement": statement,
                "wait_timeout": "50s",
                "on_wait_timeout": "CANCEL",
                "disposition": "INLINE",
                "format": "JSON_ARRAY",
                "row_limit": ROW_LIMIT,
            }
            answer = cli(
                _Statement, "api", "post", "/api/2.0/sql/statements", "--json", json.dumps(body)
            )
        except (ToolFailedError, ToolOutputUnreadableError):
            return None
        return answer.result.data_array if answer.status.state == "SUCCEEDED" else None

    def model_versions(self, full_name: str) -> tuple[str, ...] | None:
        path = f"/api/2.1/unity-catalog/models/{full_name}/versions"
        try:
            listing = cli(_ModelVersions, "api", "get", path)
        except (ToolFailedError, ToolOutputUnreadableError):
            return None
        return tuple(str(one.version) for one in listing.model_versions)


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
    parser.add_argument("runs", nargs="+", type=int)
    try:
        return parser.parse_args(list(argv))
    except (argparse.ArgumentError, SystemExit):
        return None


def main(
    argv: Sequence[str] | None = None,
    *,
    workspace: Workspace | None = None,
    root: Path = ROOT,
) -> int:
    """evidence:compose <record> <commit> --catalog C --schema S <run_id>... -- one record."""
    known = _arguments(sys.argv[1:] if argv is None else argv)
    if known is None:
        usage = "usage: evidence:compose <record> <commit> --catalog C --schema S <run_id>..."
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, usage)
        return enforce(announce(COMMAND, stopped, "usage", usage, {}))
    declared = {one.name: one for one in load_queries().records}
    spec = declared.get(known.record)
    runs = {run_id: _recorded(root, run_id) for run_id in known.runs}
    request = ComposeRequest(
        record=known.record,
        declared=spec is not None,
        commit=known.commit,
        runs_needed=0 if spec is None else spec.runs,
        run_ids=tuple(known.runs),
        unrecorded=tuple(run_id for run_id, run in runs.items() if run is None),
        components=observe(ROOT).components,
        checked=() if spec is None else tuple(check.component for check in spec.checks),
    )
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    last = runs[known.runs[-1]]
    if decision.action != "proceed" or spec is None or last is None:
        code = refusal_code(decision, "compose_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    reader = workspace or DatabricksWorkspace()
    names = Names(known.catalog, known.schema)
    values = {
        **tables(names),
        "run": str(known.runs[-1]),
        "first_run": str(known.runs[0]),
        "model_versions": "''",
    }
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
                return _halt(f"the versions of {full} could not be read", observed)
            versions = listed
            values["model_versions"] = _quoted(versions)
        rows = reader.rows(Template(check.sql).substitute(values))
        if rows is None:
            return _halt(f"the {check.component} query did not succeed", observed)
        passed = not rows and (check.kind != "model" or bool(versions))
        evidence = f"{check.describe}: {len(rows)} defect row(s)"
        if check.kind == "model":
            evidence += f"; versions {list(versions)}"
        outcomes.append({"component": check.component, "passed": passed, "evidence": evidence})
    counts: dict[str, int] = {}
    for table in spec.counted:
        rows = reader.rows(COUNT.substitute(table=values[table]))
        if rows is None or len(rows) != 1 or rows[0][0] is None:
            return _halt(f"the {table} row count did not succeed", observed)
        counts[table] = int(rows[0][0])
    unchanged = next(one["passed"] for one in outcomes if one["component"] == spec.unchanged)
    record = {
        "run_id": last.run_id,
        "commit": known.commit,
        "state": {
            "life_cycle_state": last.state.life_cycle_state,
            "result_state": last.state.result_state or "",
        },
        "checks": outcomes,
        "table_counts": counts,
        "second_run_unchanged": unchanged,
    }
    target = root / EVIDENCE / f"{known.record}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    message = f"{known.record} composed from runs {list(known.runs)} at {EVIDENCE / target.name}"
    return enforce(announce(COMMAND, decision, "composed", message, {**observed, "record": record}))


def _halt(reason: str, observed: dict[str, object]) -> int:
    stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
    return enforce(announce(COMMAND, stopped, "query_failed", reason, observed))


if __name__ == "__main__":
    raise SystemExit(main())
