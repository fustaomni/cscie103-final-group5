# tests/test_int_009_pre.py
"""The integration deadline and artifact provenance are gated before merge (F.32, INT-009).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import integration_deadline
from check_all import GATES, selected
from integration_deadline import DECLARATION

GATE = ("scripts/integration_deadline.py",)
DECLARED = (
    'contract = "integration-deadline/v1"\n'
    'gate_time = "19:00"\n'
    'gate_zone = "America/New_York"\n'
    'required_artifacts = ["model_version", "scoring_task", "dashboard_queries"]\n'
    'run_record_stores = ["commit", "model_version", "query_hashes"]\n'
    'artifact_cutoff = "BEFORE_STARTED_AT"\n'
    'late_artifact_used = "NEXT_RUN"\n'
)
MISSING = DECLARED.replace('gate_zone = "America/New_York"\n', "")
WRONG = DECLARED.replace(
    'required_artifacts = ["model_version", "scoring_task", "dashboard_queries"]',
    'required_artifacts = "model_version"',
)
BREACHES = [
    pytest.param('"19:00"', '"21:00"', "the integration gate closes at 19:00", id="time"),
    pytest.param(
        '"America/New_York"',
        '"UTC"',
        "the integration gate is kept in America/New_York time",
        id="zone",
    ),
    pytest.param(
        '"scoring_task", ',
        "",
        "every required artifact is named before the gate",
        id="artifacts",
    ),
    pytest.param(
        '"query_hashes"',
        '"queries"',
        "each run record stores its commit, model version and query hashes",
        id="record",
    ),
    pytest.param(
        '"BEFORE_STARTED_AT"',
        '"AFTER_STARTED_AT"',
        "every artifact predates the run that uses it",
        id="cutoff",
    ),
    pytest.param(
        '"NEXT_RUN"',
        '"SAME_RUN"',
        "an artifact that arrives late is first used by the next run",
        id="late",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = integration_deadline.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_int_009_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.32: the gate exits non-zero when integration no longer closes at 19:00."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"19:00"', '"21:00"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the integration gate closes at 19:00" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_int_009_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.32: every rule of runs.integration_deadline fires on its own breach, through the gate."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_integration_deadline_gate_runs_in_ci() -> None:
    """F.32: wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == GATE]
    assert len(gates) == 1, GATES
    (gate,) = gates
    assert gate.runs_in_ci, gate
    for toolchain in ("nix", "mise"):
        ran = selected(GATES, hooks=False, ci=True, toolchain=toolchain)
        assert gate in ran, (toolchain, [spec.name for spec in ran])


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_integration_deadline_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.32: a deadline declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
