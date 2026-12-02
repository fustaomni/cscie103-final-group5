# tests/test_slv_001_pre.py
"""Quality routing and the integrity backstop are gated before merge (B.25, SLV-001).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import quality_routing
from check_all import GATES, selected
from quality_routing import DECLARATION

GATE = ("scripts/quality_routing.py",)
DECLARED = (
    'contract = "quality-routing/v1"\n'
    "dispositions_per_rule = 1\n"
    'reject_file_point = "ADMIT_FILES"\n'
    'quarantine_point = "SILVER_WRITE"\n'
    'silver_backstop = ["NOT_NULL", "CHECK"]\n'
    'gold_backstop = ["NOT_NULL", "ASSERTION_TASK"]\n'
    'escaped_row = "FAIL_JOB_VERSION_UNCHANGED"\n'
    'recorded = ["job_status", "bronze_count", "silver_version", "quarantine_count", "alert"]\n'
)
MISSING = DECLARED.replace('escaped_row = "FAIL_JOB_VERSION_UNCHANGED"\n', "")
WRONG = DECLARED.replace("dispositions_per_rule = 1", 'dispositions_per_rule = "one"')
BREACHES = [
    pytest.param(
        "dispositions_per_rule = 1",
        "dispositions_per_rule = 2",
        "each quality rule has one primary disposition at one enforcement point",
        id="dispositions",
    ),
    pytest.param(
        '"ADMIT_FILES"',
        '"BRONZE_WRITE"',
        "an unreadable or mistyped file is rejected at admit_files, before bronze",
        id="reject",
    ),
    pytest.param(
        '"SILVER_WRITE"',
        '"GOLD_WRITE"',
        "a row breaking a rule is quarantined at the silver write",
        id="quarantine",
    ),
    pytest.param(
        '["NOT_NULL", "CHECK"]',
        '["NOT_NULL"]',
        "silver carries NOT NULL and CHECK as the backstop for a routing bug",
        id="silver",
    ),
    pytest.param(
        '"ASSERTION_TASK"]',
        '"CHECK"]',
        "row-filtered gold is guarded by NOT NULL and an assertion task before publish",
        id="gold",
    ),
    pytest.param(
        '"FAIL_JOB_VERSION_UNCHANGED"',
        '"QUARANTINE_AND_CONTINUE"',
        "a row escaping routing fails the job and leaves the silver version unchanged",
        id="escaped",
    ),
    pytest.param(
        '"quarantine_count", "alert"]',
        '"quarantine_count"]',
        "each run records job status, bronze count, silver version, quarantine count and alert",
        id="recorded",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = quality_routing.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_slv_001_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.25: the gate exits non-zero when an escaped row would not fail the job, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"FAIL_JOB_VERSION_UNCHANGED"', '"QUARANTINE_AND_CONTINUE"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a row escaping routing fails the job and leaves the silver version unchanged" in said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_slv_001_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.25: every rule of runs.quality_routing fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_quality_routing_gate_runs_in_ci() -> None:
    """B.25: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("contract = [\\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_routing_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.25: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
