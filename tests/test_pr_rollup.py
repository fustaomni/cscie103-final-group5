# tests/test_pr_rollup.py
"""pr reads a pull request's rollup as the union GitHub returns (D.517).

statusCheckRollup holds check runs, named by name and settled by conclusion, and commit
statuses, named by context and settled by state. The gate mirror posts quality gate as a
commit status (D.515), so a status is named, settled and judged as a check run is.
"""

from __future__ import annotations

import pytest

import pr
from pr import PullRequest

GUARDIAN = {"__typename": "CheckRun", "name": "GitGuardian", "conclusion": "SUCCESS"}


def _with(*entries: dict[str, str]) -> PullRequest:
    return PullRequest.model_validate(
        {
            "number": 1,
            "state": "OPEN",
            "mergeStateStatus": "BLOCKED",
            "url": "https://github.com/o/r/pull/1",
            "statusCheckRollup": list(entries),
        }
    )


def _status(state: str) -> dict[str, str]:
    return {"__typename": "StatusContext", "context": "quality gate", "state": state}


def test_a_commit_status_is_named_by_its_context(monkeypatch: pytest.MonkeyPatch) -> None:
    """The expected quality gate is present when GitHub reports it as a commit status."""
    monkeypatch.setattr(pr, "expected_checks", lambda: ("quality gate",))
    observed = _with(_status("PENDING"))
    assert [check.name for check in observed.checks] == ["quality gate"], observed
    assert pr.missing_checks(observed) == (), observed


def test_a_successful_status_counts_as_passing() -> None:
    """A success status settles the wait and passes the gate, beside a check run."""
    observed = _with(_status("SUCCESS"), GUARDIAN)
    assert observed.checks_settled, observed
    pr.verify_checks(observed.checks)


def test_a_pending_status_keeps_the_wait_open() -> None:
    """A pending or expected status is named, and the wait stays open until it settles."""
    for state in ("PENDING", "EXPECTED"):
        observed = _with(_status(state))
        assert [check.name for check in observed.checks] == ["quality gate"], observed
        assert not observed.checks_settled, observed


def test_a_failed_or_errored_status_fails_the_gate() -> None:
    """A failure or error status settles the wait and is refused, never read as pending."""
    for state in ("FAILURE", "ERROR"):
        observed = _with(_status(state))
        assert observed.checks_settled, observed
        with pytest.raises(SystemExit, match="unacceptable checks: quality gate"):
            pr.verify_checks(observed.checks)
