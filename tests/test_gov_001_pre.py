# tests/test_gov_001_pre.py
"""No layer holds code before its schema is agreed, gated before merge (C.1, GOV-001 PRE).

THE GATE ITSELF IS DRIVEN: each proof calls contracts_gate.main on a fixture repository and reads
both its exit code, which reaches the quality gate, and the reason it announced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import contracts_gate
from check_all import GATES, selected
from contracts_gate import LAYERS

GATE = ("scripts/contracts_gate.py",)
SCHEMA = Path("contracts") / "schemas" / "silver.toml"
DECLARED = (
    'contract = "layer-schemas/v1"\n'
    "\n"
    "[[layers]]\n"
    'layer = "silver"\n'
    'package = "silver"\n'
    f'schema_file = "{SCHEMA.as_posix()}"\n'
)
MISSING = DECLARED.replace('package = "silver"\n', "")
WRONG = DECLARED.replace('contract = "layer-schemas/v1"', "contract = 1")
CODE = "def write() -> None:\n    return None\n"


def _repo(root: Path, declared: str | None, status: str = "agreed") -> Path:
    (root / SCHEMA.parent).mkdir(parents=True)
    if declared is not None:
        (root / LAYERS).write_text(declared, encoding="utf-8")
    (root / SCHEMA).write_text(f'status = "{status}"\n', encoding="utf-8")
    package = root / "src" / "prosumers_pipeline" / "silver"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(CODE, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = contracts_gate.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_gov_001_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.1: code under an agreed schema passes; the same code under a proposed one is refused."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    code, said = _gated(_repo(tmp_path / "broken", DECLARED, "proposed"), capsys)
    assert code != 0, said
    assert "silver" in said, said


def test_the_contracts_gate_runs_in_ci() -> None:
    """C.1: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_layers_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.130: a layers declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert LAYERS.as_posix() in said, said
