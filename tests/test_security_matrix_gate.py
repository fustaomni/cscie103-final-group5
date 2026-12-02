# tests/test_security_matrix_gate.py
"""The role and authorization matrix is enforced before merge, not only proven (D.63, SEC-001).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import authorization_matrix
from authorization_matrix import GRANTS, MATRIX
from check_all import GATES, selected

GATE = ("scripts/authorization_matrix.py",)
ROLE = '[[roles]]\nrole = "team-reader"\n'
PERMIT = '\n[[roles.permits]]\nobject = "schema:bronze"\nactions = ["USE_SCHEMA", "SELECT"]\n'
HEAD = 'contract = "security-matrix/v1"\n\n' + ROLE
DECLARED = HEAD + 'principal = "readers"\n' + PERMIT
MISSING = HEAD + PERMIT
WRONG = HEAD + "principal = 7\n" + PERMIT


def _grants(principal: str) -> str:
    grant = f'        - principal: "{principal}"\n          privileges: ["SELECT"]\n'
    return "resources:\n  schemas:\n    bronze:\n      name: bronze\n      grants:\n" + grant


def _repo(root: Path, matrix: str | None, principal: str = "readers") -> Path:
    (root / "resources").mkdir(parents=True)
    (root / GRANTS).write_text(_grants(principal), encoding="utf-8")
    if matrix is not None:
        (root / "contracts").mkdir()
        (root / MATRIX).write_text(matrix, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = authorization_matrix.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_sec_001_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.63: the gate exits non-zero for a grant no role declares, naming its principal."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    code, said = _gated(_repo(tmp_path / "broken", DECLARED, "account users"), capsys)
    assert code != 0, said
    assert "account users" in said, said


def test_the_security_matrix_gate_runs_in_ci() -> None:
    """D.63: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("[[roles]\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_security_matrix_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.63: a matrix that cannot be validated is refused, naming it; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert MATRIX in said, said
