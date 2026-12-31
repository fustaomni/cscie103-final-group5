# tests/test_dashboard_check.py
"""Every dashboard dataset runs with its declared defaults against the deployed target (D.67).

These proofs drive evidence:compose with a scripted workspace over the committed dashboard, so
the record's verdict is shown to come from what each dataset's own query answered, and nothing
here reaches Databricks or the committed evidence.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from contract_base import Reading
from evidence_compose import Rows, _literal, main
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "src" / "prosumers_pipeline" / "dashboard" / "prosumers_dashboard.lvdash.json"
COMMIT = "d" * 40
RUN = 9201
RECORD = "dashboard-datasets"
ARGS = [RECORD, COMMIT, "--catalog", "c", "--schema", "s", str(RUN)]


class Answering:
    """Each statement answers one row, except the one asked to answer nothing or to fail."""

    def __init__(self, empty_at: int | None = None, failing_at: int | None = None) -> None:
        self.empty_at = empty_at
        self.failing_at = failing_at
        self.statements: list[str] = []

    def rows(self, statement: str) -> Rows | None:
        at = len(self.statements)
        self.statements.append(statement)
        if at == self.failing_at:
            return None
        if at == self.empty_at:
            return ()
        return (("row",),)

    def model_versions(self, full_name: str) -> tuple[str, ...] | None:
        assert full_name, full_name
        return ()


class _Ran(Reading):
    name: str
    rows: int
    passed: bool


class _Record(Reading):
    run_id: int
    commit: str
    passed: bool
    datasets: tuple[_Ran, ...]


def _record_run(root: Path) -> None:
    run = {
        "run_id": RUN,
        "job_id": 31,
        "run_name": "prosumers-daily_gh",
        "state": {"life_cycle_state": "TERMINATED", "result_state": "SUCCESS"},
        "run_page_url": f"https://example/run/{RUN}",
    }
    path = root / "evidence" / "runs" / f"{RUN}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(run), encoding="utf-8")


def _datasets() -> list[str]:
    declared = json.loads(DASHBOARD.read_text(encoding="utf-8"))["datasets"]
    return [str(one["name"]) for one in declared]


def _composed(root: Path) -> _Record:
    return _Record.model_validate_json((root / "evidence" / f"{RECORD}.json").read_text())


def test_every_dataset_runs_with_its_declared_defaults(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """D.67: each dataset runs once, its defaults substituted, against the full report name."""
    _record_run(tmp_path)
    workspace = Answering()
    assert main(ARGS, workspace=workspace, root=tmp_path) == 0
    assert json.loads(capsys.readouterr().out)["code"] == "composed"
    record = _composed(tmp_path)
    assert record.passed is True, record
    assert record.commit == COMMIT and record.run_id == RUN, record
    datasets = nonempty(_datasets())
    assert tuple(one.name for one in record.datasets) == datasets, record
    statements = nonempty(workspace.statements)
    assert len(statements) == len(datasets), statements
    for statement in nonempty(statements):
        assert ":date" not in statement and ":county" not in statement, statement
        assert "FROM report_published" not in statement, statement
    first = statements[0]
    assert "local_date <= current_date()" in first, first
    assert "(county_name = 'All' OR 'All' = 'All')" in first, first
    # F.288 forbids an empty default, so no committed dataset reaches this branch; an empty
    # selection that slips past it still renders as NULL, never as empty text.
    assert _literal(()) == "NULL", _literal(())


def test_a_dataset_that_errors_or_returns_nothing_is_refused(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """D.67: an empty dataset fails the record; one that errors halts composing, nothing written."""
    datasets = nonempty(_datasets())
    empty = tmp_path / "empty"
    _record_run(empty)
    assert main(ARGS, workspace=Answering(empty_at=0), root=empty) == 0
    capsys.readouterr()
    record = _composed(empty)
    assert record.passed is False, record
    failed = [one for one in record.datasets if not one.passed]
    assert [(one.name, one.rows) for one in failed] == [(datasets[0], 0)], failed
    erring = tmp_path / "erring"
    _record_run(erring)
    assert main(ARGS, workspace=Answering(failing_at=1), root=erring) == 1
    printed = json.loads(capsys.readouterr().out)
    assert printed["code"] == "query_failed", printed
    assert datasets[1] in str(printed["message"]), printed
    assert not (erring / "evidence" / f"{RECORD}.json").exists()
