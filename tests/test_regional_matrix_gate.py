# tests/test_regional_matrix_gate.py
"""Regional matrix is enforced before merge, not only proven (D.64, D.15, SEC-004).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import regional_matrix
from check_all import GATES, selected
from regional_matrix import MATRIX

GATE = ("scripts/regional_matrix.py",)
CASE = 'case = "a"\nreader = "harju_readers"\npositive = true\n'
ROWS = 'expected_rows = "report_published rows where county is Harju"\n'
DECLARED = 'contract = "regional-matrix/v1"\nrequired = ["a"]\n\n[[cases]]\n'
MISSING = DECLARED + CASE
WRONG = DECLARED + CASE + "expected_rows = 7\n"


def _matrix(required: str) -> str:
    head = f'contract = "regional-matrix/v1"\nrequired = [{required}]\n\n[[cases]]\n'
    return head + CASE + ROWS


def _repo(root: Path, text: str | None) -> Path:
    root.mkdir()
    if text is not None:
        (root / "contracts").mkdir()
        (root / MATRIX).write_text(text, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = regional_matrix.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_sec_004_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.64: the gate exits non-zero for a required case left undeclared, naming the case."""
    kept = _repo(tmp_path / "kept", _matrix('"a"'))
    code, said = _gated(kept, capsys)
    assert code == 0, said
    broken = _repo(tmp_path / "broken", _matrix('"a", "b"'))
    code, said = _gated(broken, capsys)
    assert code != 0, said
    assert "case b is required" in said, said


def test_the_regional_matrix_gate_runs_in_ci() -> None:
    """D.64: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("[[cases]\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_regional_matrix_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.64: a matrix that cannot be validated is refused, naming it; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert MATRIX in said, said
