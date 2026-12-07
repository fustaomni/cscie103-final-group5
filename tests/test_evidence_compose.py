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
from prosumers_pipeline.runtime import Names
from skeleton_gate import observe

ROOT = Path(__file__).resolve().parent.parent
COMMIT = "b" * 40
FIRST, SECOND = 9101, 9102
ARGS = ["skeleton-run", COMMIT, "--catalog", "c", "--schema", "s", str(FIRST), str(SECOND)]


class FakeWorkspace:
    """Every defect query finds nothing; counts are 5; one statement can be made to fail."""

    def __init__(self, failing: str | None = None) -> None:
        self.failing = failing
        self.statements: list[str] = []

    def rows(self, statement: str) -> Rows | None:
        self.statements.append(statement)
        if self.failing and self.failing in statement:
            return None
        return (("5",),) if statement.startswith("SELECT count(*)") else ()

    def model_versions(self, full_name: str) -> tuple[str, ...] | None:
        assert full_name == "c.s.prosumers_baseline", full_name
        return ("1",)


def _record_runs(root: Path, *run_ids: int) -> None:
    for run_id in run_ids:
        run = {
            "run_id": run_id,
            "job_id": 31,
            "run_name": "prosumers-daily",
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
    assert all(one["passed"] and one["evidence"] for one in record["checks"]), record
    assert set(record["table_counts"]) == {"bronze", "silver", "fact", "predictions", "report"}
    assert record["second_run_unchanged"] is True, record
    assert all("${" not in statement for statement in workspace.statements), workspace.statements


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
    for record in load_queries().records:
        assert set(record.counted) <= known, record.counted
        for check in record.checks:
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
