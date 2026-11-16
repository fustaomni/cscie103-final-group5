# tests/test_plan_report.py
"""plan:report renders the newest recorded plan:status observation, never a fresh look (D.350).

PORTED FROM cs1090a-recsys's plan:report (RS.14). A report that observed again would describe a
different moment each time it ran; reading the record shows exactly what was seen, and every
earlier record stays beside it. ONE MOMENT, NOT A MIXTURE: the plan is read at the commit the
record was observed at. ONE RENDERER: the report is plan:status's own rendering, so the two
cannot drift apart, which is how recsys's two views diverged the first time.

ADAPTED. The moment lives on the record, plan-observation/v1, so plan-status/v1 and every caller
of it are untouched. A record that cannot name its moment, every one written before this step,
is refused rather than read against whatever the plan is now.

The proofs pass the plan in and use a scratch records folder: no repository, no GitHub.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

import plan_report
import plan_status
from command_outcome import CommandOutcome
from contract_base import from_document
from plan_models import PlanObservation, PlanStatus, ProjectPlan
from plan_render import render

COMMIT = "a" * 40
WHEN = datetime(2026, 11, 2, 14, 0, tzinfo=UTC)
PLAN = from_document(
    ProjectPlan,
    {
        "contract": "project-plan/v1",
        "threads": [{"id": "G", "title": "Planning"}],
        "steps": [
            {
                "id": "G.1",
                "title": "contracts",
                "thread": "G",
                "done_when": [{"kind": "task", "name": "a"}],
            },
            {
                "id": "G.2",
                "title": "status",
                "thread": "G",
                "depends_on": ["G.1"],
                "done_when": [{"kind": "task", "name": "b"}],
            },
        ],
        "decisions": [{"id": "X.1", "title": "no loops", "state": "declined", "reason": "r"}],
    },
)


def _status(first: str, *, steps: tuple[str, ...] = ("G.1", "G.2")) -> PlanStatus:
    states = {"G.1": {"state": first}, "G.2": {"state": "ready"}}
    return from_document(PlanStatus, {"ref": COMMIT, "steps": {key: states[key] for key in steps}})


def _record(records: Path, stamp: str, status: PlanStatus) -> None:
    observed = PlanObservation(ref="origin/develop", commit=COMMIT, observed_at=WHEN, status=status)
    records.mkdir(parents=True, exist_ok=True)
    (records / f"{stamp}.json").write_text(observed.model_dump_json(indent=2), encoding="utf-8")


def _report(records: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, CommandOutcome, str]:
    code = plan_report.main(records=records, plan_at=lambda _commit: PLAN)
    captured = capsys.readouterr()
    return code, CommandOutcome.model_validate_json(captured.out), captured.err


def test_the_newest_record_is_the_one_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Of two records, the newer is read, and the count of those kept is given."""
    _record(tmp_path, "20261101T000000000000Z", _status("ready"))
    _record(tmp_path, "20261102T000000000000Z", _status("done"))
    code, outcome, _ = _report(tmp_path, capsys)
    assert code == 0, outcome
    assert outcome.data["record"] == "20261102T000000000000Z.json", outcome
    assert outcome.data["kept"] == 2, outcome


def test_the_report_is_plan_status_s_own_rendering(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exactly the renderer plan:status prints with, for the plan at the record's commit."""
    status = _status("done")
    _record(tmp_path, "20261102T000000000000Z", status)
    code, outcome, err = _report(tmp_path, capsys)
    assert code == 0, outcome
    assert err == render(PLAN, status) + "\n"


def test_no_record_is_refused_naming_plan_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nothing to read is a refusal that says how to make a record."""
    code, outcome, _ = _report(tmp_path / "plan-status", capsys)
    assert code == 2, outcome
    assert "ERR_PLAN_REPORT_NO_RECORD" in outcome.message, outcome
    assert "plan:status" in outcome.message, outcome


def test_a_record_without_its_moment_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A plan-status/v1 record names no commit, so it is never read against today's plan."""
    (tmp_path / "20261102T000000000000Z.json").write_text(
        _status("done").model_dump_json(), encoding="utf-8"
    )
    code, outcome, _ = _report(tmp_path, capsys)
    assert code == 2, outcome
    assert "ERR_PLAN_REPORT_RECORD_UNREADABLE" in outcome.message, outcome


def test_a_record_observed_against_another_plan_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A record whose steps are not the plan's at its commit is refused, never half-rendered."""
    _record(tmp_path, "20261102T000000000000Z", _status("done", steps=("G.1",)))
    code, outcome, _ = _report(tmp_path, capsys)
    assert code == 2, outcome
    assert "ERR_PLAN_REPORT_PLAN_DIFFERS" in outcome.message, outcome


def test_a_plan_status_record_is_what_plan_report_reads(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """What plan:status writes, plan:report reports: the two agree on the record by proof."""
    written = plan_status.record(tmp_path, "origin/develop", COMMIT, _status("done"), WHEN)
    code, outcome, _ = _report(tmp_path, capsys)
    assert code == 0, outcome
    assert outcome.data["record"] == written.name, outcome
    assert outcome.data["commit"] == COMMIT, outcome
