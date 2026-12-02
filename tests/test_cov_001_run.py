# tests/test_cov_001_run.py
"""The frozen expected-coverage profile holds where the run executes (B.68, COV-001 RUN).

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls main() on the committed declaration, or on
one a run would read after it was loosened, and reads both its exit code, which stops the run,
and the reason it announced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import expected_coverage
import expected_coverage_run

ROOT = Path(__file__).resolve().parents[1]
LOOSENED: dict[str, object] = {
    "local_day_hours": [24],
    "row_changes": ["update", "delete"],
    "change_path": "direct write",
    "unexpected_unit": "dropped",
    "recompute_diff_rows": 1,
}


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = expected_coverage_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_cov_001_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.68: the committed profile holds here; a loosened profile stops the run."""
    code, said = _ran(capsys)
    assert code == 0, said
    loosened = expected_coverage.observe(ROOT).model_copy(update=LOOSENED)
    monkeypatch.setattr(expected_coverage_run, "observe", lambda root: loosened)
    code, said = _ran(capsys)
    assert code != 0, said
    assert said, "a refusal names the rule that fired"


@pytest.mark.parametrize(
    "failure", [OSError("unreadable"), ValueError("invalid"), KeyError("built_from")]
)
def test_a_run_whose_coverage_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """B.68: an unreadable, invalid or incomplete declaration is refused; never passed."""

    def broken(root: Path) -> expected_coverage.ExpectedCoverage:
        raise failure

    monkeypatch.setattr(expected_coverage_run, "observe", broken)
    code, said = _ran(capsys)
    assert code != 0, said
