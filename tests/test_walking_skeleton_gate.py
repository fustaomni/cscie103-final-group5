# tests/test_walking_skeleton_gate.py
"""The walking skeleton is enforced before merge, not only proven (F.108, F.21, INT-001).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import skeleton_gate
from check_all import GATES, selected
from skeleton_gate import GATE, ORDER, SKELETON

SCRIPT = ("scripts/skeleton_gate.py",)
BRONZE = '[[checks]]\ncomponent = "Bronze"\ngoverns = "ING-005"\n'
SILVER = '[[checks]]\ncomponent = "Silver"\ngoverns = "SLV-001"\n'
GOVERNED = 'contract = "skeleton-checks/v1"\n\n' + BRONZE + "\n" + SILVER
MISSING = 'contract = "skeleton-checks/v1"\n\n[[checks]]\ncomponent = "Bronze"\n'
WRONG = MISSING + "governs = 7\n"
REGISTRY = '[[contracts]]\nid = "ING-005"\n\n[[contracts]]\nid = "SLV-001"\n'


def _accepted(*components: str) -> str:
    return "".join(f'[[checks]]\ncomponent = "{name}"\n\n' for name in components)


def _repo(root: Path, governed: str | None, *components: str) -> Path:
    (root / "contracts").mkdir(parents=True)
    if governed is not None:
        (root / GATE).write_text(governed, encoding="utf-8")
    (root / SKELETON).write_text(_accepted(*components), encoding="utf-8")
    (root / ORDER).write_text(REGISTRY, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = skeleton_gate.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_int_001_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.108: the gate exits non-zero for a dropped governed check, naming it."""
    kept = _repo(tmp_path / "kept", GOVERNED, "Bronze", "Silver")
    code, said = _gated(kept, capsys)
    assert code == 0, said
    code, said = _gated(_repo(tmp_path / "broken", GOVERNED, "Bronze"), capsys)
    assert code != 0, said
    assert "Silver" in said, said


def test_the_walking_skeleton_gate_runs_in_ci() -> None:
    """F.108: wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == SCRIPT]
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
        pytest.param("[[checks]\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_check_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.108: a check declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text, "Bronze", "Silver"), capsys)
    assert code != 0, said
    assert GATE in said, said
