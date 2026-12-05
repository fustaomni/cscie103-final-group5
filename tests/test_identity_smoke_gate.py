# tests/test_identity_smoke_gate.py
"""Identity smoke is enforced before merge, not only proven (D.65, D.16, INT-007).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import identity_smoke
from authorization_matrix import MATRIX
from check_all import GATES, selected
from identity_smoke import SMOKE

GATE = ("scripts/identity_smoke.py",)
ROLES = (
    'contract = "security-matrix/v1"\n\n'
    '[[roles]]\nrole = "team-reader"\nprincipal = "readers"\n\n'
    '[[roles.permits]]\nobject = "schema:bronze"\nactions = ["USE_SCHEMA", "SELECT"]\n'
)
IDENTITY = 'contract = "identity-smoke/v1"\n\n[[identities]]\nidentity = "team-reader"\n'
PROBE = '\n[[identities.probes]]\nobject = "schema:bronze"\n'
MISSING = IDENTITY + PROBE + 'action = "SELECT"\n'
WRONG = IDENTITY + 'principal = "readers"\n' + PROBE + "action = 7\n"


def _smoke(action: str) -> str:
    return IDENTITY + 'principal = "readers"\n' + PROBE + f'action = "{action}"\n'


def _repo(root: Path, smoke: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    (root / MATRIX).write_text(ROLES, encoding="utf-8")
    if smoke is not None:
        (root / SMOKE).write_text(smoke, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = identity_smoke.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_int_007_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.65: the gate exits non-zero for a probe beyond the matrix, naming the action."""
    code, said = _gated(_repo(tmp_path / "kept", _smoke("SELECT")), capsys)
    assert code == 0, said
    code, said = _gated(_repo(tmp_path / "broken", _smoke("MODIFY")), capsys)
    assert code != 0, said
    assert "MODIFY" in said, said


def test_the_identity_smoke_gate_runs_in_ci() -> None:
    """D.65: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("[[identities]\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_identity_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.65: a declaration that cannot be validated is refused, naming it; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert SMOKE in said, said
