# tests/test_evidence_compose.py
"""evidence:compose: the skeleton record is composed from runs and declared queries (F.163).

These proofs replace the workspace with scripted answers and write into a temporary root, so
nothing here reaches Databricks or the committed evidence.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import spine
from evidence_compose import (
    ENTRYPOINT,
    POLICY,
    ComposeRequest,
    Rows,
    load_queries,
    main,
    tables,
)
from nonvacuous import nonempty
from prosumers_pipeline.runtime import Names
from skeleton_gate import observe

ROOT = Path(__file__).resolve().parent.parent
COMMIT = "b" * 40
FIRST, SECOND = 9101, 9102
ARGS = ["skeleton-run", COMMIT, "--catalog", "c", "--schema", "s", str(FIRST), str(SECOND)]


class FakeWorkspace:
    """Defect queries find nothing unless one is made defective; counts are 5; one can fail."""

    def __init__(self, failing: str | None = None, defective: str | None = None) -> None:
        self.failing = failing
        self.defective = defective
        self.statements: list[str] = []

    def rows(self, statement: str) -> Rows | None:
        self.statements.append(statement)
        if self.failing and self.failing in statement:
            return None
        if self.defective and self.defective in statement:
            return (("defect",),)
        return (("5",),) if statement.startswith("SELECT count(*)") else ()

    def model_versions(self, full_name: str) -> tuple[str, ...] | None:
        assert full_name == "c.s.prosumers_baseline", full_name
        return ("1",)


def _record_runs(root: Path, *run_ids: int) -> None:
    for run_id in run_ids:
        run = {
            "run_id": run_id,
            "job_id": 31,
            "run_name": "prosumers-daily_gh",
            "state": {"life_cycle_state": "TERMINATED", "result_state": "SUCCESS"},
            "run_page_url": f"https://example/run/{run_id}",
        }
        path = root / "evidence" / "runs" / f"{run_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(run), encoding="utf-8")


def _printed(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    printed: dict[str, object] = json.loads(capsys.readouterr().out)
    return printed


def test_the_skeleton_record_is_composed_from_its_runs_and_queries(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Two recorded runs and passing checks compose one record per declared component."""
    _record_runs(tmp_path, FIRST, SECOND)
    workspace = FakeWorkspace()
    assert main(ARGS, workspace=workspace, root=tmp_path) == 0
    assert _printed(capsys)["code"] == "composed"
    record = json.loads((tmp_path / "evidence" / "skeleton-run.json").read_text())
    assert record["run_id"] == SECOND and record["commit"] == COMMIT, record
    components = sorted(one["component"] for one in record["checks"])
    assert components == sorted(observe(ROOT).components), components
    assert all(one["passed"] and one["evidence"] for one in nonempty(record["checks"])), record
    assert set(record["table_counts"]) == {"bronze", "silver", "fact", "predictions", "report"}
    assert record["second_run_unchanged"] is True, record
    statements = workspace.statements
    assert all("${" not in statement for statement in nonempty(statements)), statements


def test_a_defect_row_fails_its_check_in_the_composed_record(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A defect query that returns a row is recorded as a failed check, never as passed."""
    _record_runs(tmp_path, FIRST, SECOND)
    workspace = FakeWorkspace(defective="sum(energy_kwh)")
    assert main(ARGS, workspace=workspace, root=tmp_path) == 0
    assert _printed(capsys)["code"] == "composed"
    record = json.loads((tmp_path / "evidence" / "skeleton-run.json").read_text())
    (gold,) = [one for one in record["checks"] if one["component"] == "Gold"]
    assert gold["passed"] is False, gold
    assert "1 defect row(s)" in gold["evidence"], gold


def test_a_run_that_is_not_recorded_is_refused(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A run evidence:record never saved is refused, and nothing is written or queried."""
    _record_runs(tmp_path, FIRST)
    workspace = FakeWorkspace()
    assert main(ARGS, workspace=workspace, root=tmp_path) == 2
    assert "ERR_EVIDENCE_COMPOSE_UNRECORDED" in str(_printed(capsys)["message"])
    assert not (tmp_path / "evidence" / "skeleton-run.json").exists()
    assert workspace.statements == []


def test_a_query_that_fails_is_refused_not_composed_empty(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A query that does not succeed halts the task; no record is written from its silence."""
    _record_runs(tmp_path, FIRST, SECOND)
    assert main(ARGS, workspace=FakeWorkspace(failing="sum(energy_kwh)"), root=tmp_path) == 1
    printed = _printed(capsys)
    assert printed["code"] == "query_failed", printed
    assert "Gold" in str(printed["message"]), printed
    assert not (tmp_path / "evidence" / "skeleton-run.json").exists()


def test_the_declared_checks_are_the_skeletons_components() -> None:
    """contracts/evidence-queries.toml checks exactly the components the skeleton declares."""
    (skeleton,) = [one for one in load_queries().records if one.name == "skeleton-run"]
    checked = sorted(check.component for check in skeleton.checks)
    assert checked == sorted(observe(ROOT).components), checked
    assert skeleton.unchanged in checked, skeleton.unchanged


def test_every_placeholder_names_a_known_value() -> None:
    """A query names only the tables, runs and versions evidence:compose supplies."""
    known = {*tables(Names("c", "s")), "run", "first_run", "model_versions"}
    records = load_queries().records
    for record in nonempty(records):
        assert set(record.counted) <= known, record.counted
    checks = [check for record in records for check in record.checks]
    for check in nonempty(checks):
        named = set(re.findall(r"\$\{(\w+)\}", check.sql))
        assert named <= known, (check.component, named - known)


def test_an_absent_request_is_refused_by_the_policy() -> None:
    """Sent under any other key, the request is absent, and absence never passes."""
    request = ComposeRequest(
        record="skeleton-run",
        declared=True,
        commit=COMMIT,
        runs_needed=2,
        run_ids=(FIRST, SECOND),
        unrecorded=(),
        components=("Data",),
        checked=("Data",),
    )
    found = spine.evaluate(request, "not_evidence_compose", POLICY, ENTRYPOINT)
    codes = [rule.code for rule in found.rules if rule.outcome == "fail"]
    assert "ERR_EVIDENCE_COMPOSE_INPUT_MISSING" in codes, found


# F.164: the second-run, release-candidate and release records.
HISTORY_COLUMNS = 13


def _history(*commits: tuple[int, int, str, dict[str, str]]) -> Rows:
    """DESCRIBE HISTORY rows: version, operation, the job's run id and the metrics, in place."""
    rows = []
    for version, run_id, operation, metrics in commits:
        row: list[str | None] = [None] * HISTORY_COLUMNS
        row[0], row[4] = str(version), operation
        row[6] = json.dumps({"jobId": "31", "jobRunId": str(run_id)})
        row[12] = json.dumps(metrics)
        rows.append(tuple(row))
    return tuple(rows)


class ScriptedWorkspace:
    """History, diffs, stages and duplicate counts answered from scripts keyed by statement."""

    def __init__(self, history: Rows, diffs: dict[tuple[int, int], tuple[str, ...]]) -> None:
        self.history = history
        self.diffs = diffs
        self.statements: list[str] = []

    def rows(self, statement: str) -> Rows | None:
        self.statements.append(statement)
        if statement.startswith("DESCRIBE HISTORY"):
            return self.history
        if statement.startswith("WITH before"):
            versions = re.findall(r"VERSION AS OF (\d+)", statement)
            return (self.diffs[(int(versions[0]), int(versions[1]))],)
        if statement.startswith("SELECT count(*), count(DISTINCT"):
            return (("48", "24"),)
        return (("0",),)

    def model_versions(self, full_name: str) -> tuple[str, ...] | None:
        return ("1",)


def _record(root: Path, run_id: int, history: list[dict[str, object]] | None = None) -> None:
    run: dict[str, object] = {
        "run_id": run_id,
        "job_id": 31,
        "run_name": "prosumers-daily_gh",
        "state": {"life_cycle_state": "TERMINATED", "result_state": "SUCCESS"},
    }
    if history is not None:
        run["repair_history"] = history
    path = root / "evidence" / "runs" / f"{run_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(run), encoding="utf-8")


BASE = ["--catalog", "c", "--schema", "s"]
UNCHANGED = ("0", "0", "0", "0", "")


def test_the_second_run_record_is_composed_from_three_runs(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Day N twice then N+1: the rerun diff is empty and N+1 adds only its own day."""
    for run_id in (9201, 9202, 9203):
        _record(tmp_path, run_id)
    history = _history(
        (1, 9201, "MERGE", {"numTargetRowsInserted": "24"}),
        (2, 9202, "MERGE", {"numTargetRowsInserted": "0"}),
        (3, 9203, "MERGE", {"numTargetRowsInserted": "24"}),
    )
    grew = ("24", "0", "0", "24.0", "2016-06-02")
    workspace = ScriptedWorkspace(history, {(1, 2): UNCHANGED, (2, 3): grew})
    args = ["second-run", COMMIT, *BASE, "--day", "2016-06-01", "--next-day", "2016-06-02"]
    assert main([*args, "9201", "9202", "9203"], workspace=workspace, root=tmp_path) == 0
    assert _printed(capsys)["code"] == "composed"
    record = json.loads((tmp_path / "evidence" / "second-run.json").read_text())
    assert [run["day"] for run in record["runs"]] == ["2016-06-01", "2016-06-01", "2016-06-02"]
    rerun = record["rerun"]
    assert all(not diff["keys_added"] and not diff["rows_inserted"] for diff in nonempty(rerun)), (
        rerun
    )
    assert {diff["table"] for diff in record["rerun"]} == {diff["table"] for diff in record["next"]}
    following = record["next"]
    assert all(diff["days_added"] == ["2016-06-02"] for diff in nonempty(following)), following


def test_the_release_candidate_record_is_composed_from_a_failed_and_repaired_run(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """The clean run, then the same day failed once and repaired, equal to the clean run."""
    _record(tmp_path, 9301)
    failed = {"life_cycle_state": "TERMINATED", "result_state": "FAILED"}
    passed = {"life_cycle_state": "TERMINATED", "result_state": "SUCCESS"}
    attempts: list[dict[str, object]] = [
        {"type": "ORIGINAL", "state": failed},
        {"type": "REPAIR", "state": passed},
    ]
    _record(tmp_path, 9302, attempts)
    history = _history((1, 9301, "MERGE", {}), (2, 9302, "MERGE", {}))
    workspace = ScriptedWorkspace(history, {(1, 2): UNCHANGED})
    args = ["release-candidate", COMMIT, *BASE, "--day", "2016-06-01", "9301", "9302"]
    assert main(args, workspace=workspace, root=tmp_path) == 0
    assert _printed(capsys)["code"] == "composed"
    record = json.loads((tmp_path / "evidence" / "release-candidate.json").read_text())
    assert record["retry"]["failed"]["result_state"] == "FAILED", record["retry"]
    assert record["retry"]["repaired"]["result_state"] == "SUCCESS", record["retry"]
    assert record["retry"]["tables_differing"] == [], record["retry"]
    assert len({stage["keys"] for stage in record["stages"]}) == 1, record["stages"]


def test_the_release_record_is_composed_from_its_reruns_and_rollback(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Reruns of N and N+1, the previous release redeployed, then the release restored."""
    for run_id in (9401, 9402, 9403, 9404):
        _record(tmp_path, run_id)
    previous = "a" * 40
    days = ["--day", "2016-06-01", "--next-day", "2016-06-02"]
    tags = ["--tag", "v2", "--previous-tag", "v1", "--previous-commit", previous]
    args = ["release", COMMIT, *BASE, *days, *tags, "9401", "9402", "9403", "9404"]
    assert main(args, workspace=ScriptedWorkspace((), {}), root=tmp_path) == 0
    assert _printed(capsys)["code"] == "composed"
    record = json.loads((tmp_path / "evidence" / "release.json").read_text())
    assert (record["rollback"]["tag"], record["rollback"]["commit"]) == ("v1", previous)
    assert (record["restored"]["tag"], record["restored"]["commit"]) == ("v2", COMMIT)
    assert record["duplicate_keys"] == {"silver": 0, "fact": 0}, record["duplicate_keys"]


def test_a_record_missing_its_arguments_is_refused(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A second-run record with no days is refused before anything is queried."""
    for run_id in (9201, 9202, 9203):
        _record(tmp_path, run_id)
    workspace = ScriptedWorkspace((), {})
    args = ["second-run", COMMIT, *BASE, "9201", "9202", "9203"]
    assert main(args, workspace=workspace, root=tmp_path) == 2
    assert "ERR_EVIDENCE_COMPOSE_ARGUMENTS" in str(_printed(capsys)["message"])
    assert workspace.statements == []


def test_a_failed_statement_is_named_by_its_own_error() -> None:
    """F.230: a statement the warehouse ends FAILED halts with its state and status.error."""
    import evidence_compose as composing

    failed = {
        "status": {
            "state": "FAILED",
            "error": {"error_code": "BAD_REQUEST", "message": "[INSUFFICIENT_PERMISSIONS] no"},
        }
    }

    class Refusing(composing.DatabricksWorkspace):
        def declared(self) -> str | None:
            return "declared-warehouse"

        def listed(self) -> tuple[str, ...]:
            return ("declared-warehouse",)

        def posted(self, body: dict[str, object]) -> composing._Statement:
            return composing._Statement.model_validate(failed)

    try:
        Refusing().rows("SELECT 1")
    except composing.QueryFailedError as stopped:
        said = str(stopped)
    else:
        raise AssertionError("a FAILED statement was answered as rows")
    assert "FAILED" in said, said
    assert "BAD_REQUEST" in said, said
    assert "[INSUFFICIENT_PERMISSIONS] no" in said, said


def test_statements_run_on_the_declared_warehouse() -> None:
    """F.230: statements go to the declared warehouse even when another is listed first."""
    import evidence_compose as composing

    posted: list[dict[str, object]] = []
    answered = {"status": {"state": "SUCCEEDED"}, "result": {"data_array": [["1"]]}}

    class Declared(composing.DatabricksWorkspace):
        def declared(self) -> str | None:
            return "declared-warehouse"

        def listed(self) -> tuple[str, ...]:
            return ("first-listed", "declared-warehouse")

        def posted(self, body: dict[str, object]) -> composing._Statement:
            posted.append(body)
            return composing._Statement.model_validate(answered)

    rows = Declared().rows("SELECT 1")
    assert rows is not None, rows
    assert len(rows) == 1, rows
    assert [one["warehouse_id"] for one in posted] == ["declared-warehouse"], posted


def test_every_measured_table_is_a_known_table() -> None:
    """Diffed, staged and deduplicated tables name only tables evidence:compose supplies."""
    known = set(tables(Names("c", "s")))
    for record in nonempty(load_queries().records):
        measured = (*record.diffed, *record.staged, *record.deduplicated)
        assert {one.table for one in measured} <= known, record.name
