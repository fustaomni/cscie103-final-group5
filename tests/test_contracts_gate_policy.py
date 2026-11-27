# tests/test_contracts_gate_policy.py
"""C.1: no layer holds implemented code before its schema is agreed, judged by policy.

contracts/schemas/layers.toml names each governed layer, its package and its schema file.
scripts/contracts_gate.py observes every layer's schema status and the functions its package
implements; runs.contracts_gate refuses a package that implements a function while its
schema is proposed or missing. A function whose body only raises is a refusing stub, not code.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
LAYERS = (
    'contract = "layer-schemas/v1"\n\n'
    "[[layers]]\n"
    'layer = "silver"\n'
    'package = "silver"\n'
    'schema_file = "contracts/schemas/silver.toml"\n'
)
STUB = (
    "def build() -> None:\n"
    '    """Refused until the schema is agreed."""\n'
    "    raise NotImplementedError\n"
)
CODE = "def build() -> int:\n    return 1\n"


def _gate() -> ModuleType:
    """The observation module, asserted present so a missing gate fails on behaviour."""
    found = importlib.util.find_spec("contracts_gate")
    assert found is not None, "scripts/contracts_gate.py observes the layers C.1 governs"
    return importlib.import_module("contracts_gate")


def _repo(tmp_path: Path, *, status: str | None, body: str) -> Path:
    """A repository with one governed layer, its schema at status, its package holding body."""
    root = tmp_path / "repo"
    schemas = root / "contracts" / "schemas"
    schemas.mkdir(parents=True)
    (schemas / "layers.toml").write_text(LAYERS, encoding="utf-8")
    if status is not None:
        (schemas / "silver.toml").write_text(f'status = "{status}"\n', encoding="utf-8")
    package = root / "src" / "prosumers_pipeline" / "silver"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(body, encoding="utf-8")
    return root


def _judged(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = _gate().main([], root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_code_behind_a_proposed_schema_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A function that does work under a proposed schema is code before its contract."""
    code, said = _judged(_repo(tmp_path, status="proposed", body=CODE), capsys)
    assert code == 2, said
    assert "silver implements build while its schema is proposed" in said


def test_code_behind_a_missing_schema_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A schema file that does not exist is not agreed either."""
    code, said = _judged(_repo(tmp_path, status=None, body=CODE), capsys)
    assert code == 2, said
    assert "silver implements build while its schema is missing" in said


def test_a_refusing_stub_behind_a_proposed_schema_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A stub that only raises declares the entry point without implementing it."""
    code, said = _judged(_repo(tmp_path, status="proposed", body=STUB), capsys)
    assert code == 0, said


def test_code_behind_an_agreed_schema_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Once the schema is agreed its package may hold code."""
    code, said = _judged(_repo(tmp_path, status="agreed", body=CODE), capsys)
    assert code == 0, said


def test_the_repository_holds_no_code_before_its_contract(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The repository's own three governed layers pass the gate."""
    observed = _gate().observe(ROOT)
    assert len(nonempty(observed.layers)) == 3
    code, said = _judged(ROOT, capsys)
    assert code == 0, said
