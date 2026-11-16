# tests/test_ci_report.py
"""ci:report reads the gate report a pull request's CI run kept (D.366).

gh is injected, never patched: each proof hands observe a fake that answers each call with an
exit code and its output, and writes the artifact where gh run download -D would. The policy is
the real one, evaluated by opa.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import pytest

import spine
from check_all import GateReport, GateRun
from ci_report import ENTRYPOINT, POLICY, SUBJECT, CiReport

SHA = "a" * 40
RUN = 4242
RUNS = ({"databaseId": RUN, "url": "https://github.com/o/r/actions/runs/4242"},)
Answer = tuple[int, str]
Gh = Callable[[Sequence[str]], Answer]


def _step(name: str, number: int, start: int, end: int) -> dict[str, object]:
    """One job step from minute offsets, as GitHub's list jobs endpoint reports it."""
    at = "2026-11-01T00:{:02d}:00Z"
    return {
        "name": name,
        "number": number,
        "started_at": at.format(start),
        "completed_at": at.format(end),
    }


GATE_STEPS = (
    _step("Set up job", 1, 0, 1),
    _step("install the toolchain", 2, 1, 7),
    _step("mise run check", 3, 7, 12),
)
JOBS = ({"name": "quality gate", "steps": list(GATE_STEPS)},)


def _gate(name: str, seconds: float) -> GateRun:
    return GateRun(name=name, state="executed_passed", duration_seconds=seconds, output="")


def _report() -> str:
    gates = (_gate("lint", 0.3), _gate("test (integration)", 241.3), _gate("test", 188.1))
    return GateReport(gates=gates).model_dump_json()


def _gh(
    *,
    runs: Sequence[dict[str, object]] = RUNS,
    artifacts: Sequence[str] = ("check-report",),
    jobs: Sequence[Mapping[str, object]] = JOBS,
    report: str | None = None,
    failing: tuple[str, int] | None = None,
) -> Gh:
    kept = _report() if report is None else report

    def gh(args: Sequence[str]) -> Answer:
        verb = "api" if args[0] == "api" else " ".join(args[:2])
        if failing is not None and verb == failing[0]:
            return failing[1], ""
        if verb == "pr view":
            return 0, json.dumps({"headRefOid": SHA})
        if verb == "run list":
            return 0, json.dumps(list(runs))
        if verb == "api" and args[1].endswith("/jobs"):
            return 0, json.dumps({"total_count": len(jobs), "jobs": list(jobs)})
        if verb == "api":
            listed = [{"name": name, "expired": False} for name in artifacts]
            return 0, json.dumps({"total_count": len(listed), "artifacts": listed})
        if verb == "run download":
            folder = Path(args[list(args).index("-D") + 1])
            (folder / "check-report.json").write_text(kept, encoding="utf-8")
            return 0, ""
        raise AssertionError(f"unexpected gh call: {list(args)}")

    return gh


def _codes(observed: CiReport, subject: str | None = None) -> set[str]:
    found = spine.evaluate(observed, subject or SUBJECT, POLICY, ENTRYPOINT)
    return {rule.code for rule in found.rules if rule.outcome == "fail"}


def test_a_kept_report_is_read_and_its_gates_listed_slowest_first(tmp_path: Path) -> None:
    """The head's run kept check-report: it is read, and the slowest gate is named first."""
    from ci_report import observe, slowest

    observed = observe(("264",), _gh(), tmp_path)
    assert _codes(observed) == set()
    assert observed.run_id == RUN
    assert [gate.name for gate in slowest(observed)] == ["test (integration)", "test", "lint"]


def test_a_run_that_kept_no_report_is_refused(tmp_path: Path) -> None:
    """A run with no check-report artifact is refused as unkept, never read as fast."""
    from ci_report import observe

    assert "ERR_CI_REPORT_UNKEPT" in _codes(observe(("264",), _gh(artifacts=()), tmp_path))


def test_a_report_that_is_not_a_gate_report_is_refused(tmp_path: Path) -> None:
    """A downloaded file that is not gate-report/v1 is refused, not partly read."""
    from ci_report import observe

    other = json.dumps({"contract": "something-else/v1"})
    assert "ERR_CI_REPORT_UNREADABLE" in _codes(observe(("264",), _gh(report=other), tmp_path))


def test_a_head_with_no_ci_run_is_refused(tmp_path: Path) -> None:
    """A head with no completed ci.yml run is refused; no other run is read in its place."""
    from ci_report import observe

    assert "ERR_CI_REPORT_NO_RUN" in _codes(observe(("264",), _gh(runs=()), tmp_path))


def test_a_failing_gh_call_is_refused_with_its_exit_code(tmp_path: Path) -> None:
    """gh exiting 4 (authentication required) is refused, and its exit code is kept as data."""
    from ci_report import observe

    observed = observe(("264",), _gh(failing=("pr view", 4)), tmp_path)
    assert "ERR_CI_REPORT_GH_FAILED" in _codes(observed)
    assert observed.calls[-1].exit_code == 4


def test_not_a_number_is_refused_before_github_is_asked(tmp_path: Path) -> None:
    """An argument that is not one pull request number never reaches gh."""
    from ci_report import observe

    def never(args: Sequence[str]) -> Answer:
        raise AssertionError(f"gh was asked: {list(args)}")

    observed = observe(("#264",), never, tmp_path)
    assert "ERR_CI_REPORT_NOT_A_NUMBER" in _codes(observed)
    assert observed.calls == ()


def test_an_absent_request_is_refused_by_the_policy(tmp_path: Path) -> None:
    """Evaluated under another subject, the request is absent, and the policy says so."""
    from ci_report import observe

    observed = observe(("264",), _gh(), tmp_path)
    assert "ERR_CI_REPORT_INPUT_MISSING" in _codes(observed, "not_ci_report")


def test_the_command_announces_the_report_it_read_and_keeps_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Run whole, it announces the report it read, slowest gate first, and keeps it."""
    from ci_report import main

    code = main(["264"], gh=_gh(), keep=tmp_path)
    announced = json.loads(capsys.readouterr().out)
    assert code == 0, announced
    assert announced["code"] == "ci_report_read"
    names = [gate["name"] for gate in announced["data"]["gates"]]
    assert names == ["test (integration)", "test", "lint"]
    assert (tmp_path / "ci-reports" / f"{RUN}.json").is_file()


def test_a_kept_report_lists_the_gate_jobs_steps_slowest_first(tmp_path: Path) -> None:
    """The gate job's steps are read with their seconds, slowest first, beside its gates."""
    from ci_report import observe, slowest_steps

    observed = observe(("264",), _gh(), tmp_path)
    assert _codes(observed) == set()
    steps = [(step.name, step.seconds) for step in slowest_steps(observed)]
    expected = [("install the toolchain", 360.0), ("mise run check", 300.0), ("Set up job", 60.0)]
    assert steps == expected


def test_a_run_without_the_gate_job_is_refused(tmp_path: Path) -> None:
    """A jobs listing with no quality gate job is refused, never read as no time spent."""
    from ci_report import observe

    other = ({"name": "lint only", "steps": []},)
    assert "ERR_CI_REPORT_GATE_JOB_MISSING" in _codes(observe(("264",), _gh(jobs=other), tmp_path))
