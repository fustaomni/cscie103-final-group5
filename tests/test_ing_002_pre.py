# tests/test_ing_002_pre.py
"""Validation before admission is gated before merge (B.18, ING-002).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import admission_validation
from admission_validation import VALIDATION
from check_all import GATES, selected

GATE = ("scripts/admission_validation.py",)
DECLARED = (
    'contract = "admission-validation/v1"\n'
    "read_passes = 1\n"
    'read_order = "SEQUENTIAL_BYTE_ORDER"\n'
    'checks = ["HEADER", "COLUMN_COUNT", "VALUE_CAST"]\n'
    'record_numbering = "PHYSICAL_1_TO_N"\n'
    'on_failure = "REJECTED_WITH_COLUMN_COUNTS"\n'
    'business_rule_breaks = "VALIDATED_QUARANTINED_AT_SILVER"\n'
    "timeout_minutes = 60\n"
    "duration_logged = true\n"
)
MISSING = DECLARED.replace('on_failure = "REJECTED_WITH_COLUMN_COUNTS"\n', "")
WRONG = DECLARED.replace("read_passes = 1", 'read_passes = "once"')
BREACHES = [
    pytest.param(
        "read_passes = 1",
        "read_passes = 2",
        "admit_files reads the whole file once",
        id="reads",
    ),
    pytest.param(
        '"SEQUENTIAL_BYTE_ORDER"',
        '"RANDOM_ACCESS"',
        "the file is read sequentially in byte order",
        id="order",
    ),
    pytest.param(
        '"COLUMN_COUNT", ',
        "",
        "validation checks the header, the column count and every value cast",
        id="checks",
    ),
    pytest.param(
        '"PHYSICAL_1_TO_N"',
        '"LOGICAL"',
        "each physical record is numbered 1..n",
        id="numbering",
    ),
    pytest.param(
        '"REJECTED_WITH_COLUMN_COUNTS"',
        '"SKIPPED"',
        "any failure rejects the file with per-column counts",
        id="failure",
    ),
    pytest.param(
        '"VALIDATED_QUARANTINED_AT_SILVER"',
        '"REJECTED"',
        "a business-rule break stays validated and is quarantined at the silver write",
        id="business",
    ),
    pytest.param(
        "timeout_minutes = 60",
        "timeout_minutes = 90",
        "validation runs inside the task's 60 min timeout",
        id="timeout",
    ),
    pytest.param(
        "duration_logged = true",
        "duration_logged = false",
        "the validation duration is logged per file",
        id="duration",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / VALIDATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = admission_validation.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ing_002_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.18: the gate exits non-zero when a failure no longer rejects the file, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"REJECTED_WITH_COLUMN_COUNTS"', '"SKIPPED"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "any failure rejects the file with per-column counts" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ing_002_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.18: every rule of runs.admission_validation fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_admission_validation_gate_runs_in_ci() -> None:
    """B.18: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_validation_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.18: a validation declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert VALIDATION in said, said
