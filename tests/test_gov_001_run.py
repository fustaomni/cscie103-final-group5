# tests/test_gov_001_run.py
"""Contract before code is proven at runtime (F.47, GOV-001 RUN).

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls main() on a copy of the tree a run would
execute and reads both its exit code, which stops the run, and the outcome it announced.
"""

from __future__ import annotations

import json
import re
import shutil
import tomllib
from pathlib import Path

import pytest

import contracts_gate_run
from contracts_gate import LAYERS, PACKAGE

ROOT = Path(__file__).resolve().parent.parent
BUILT = "def built() -> int:\n    return 1\n"


def _tree(root: Path) -> Path:
    shutil.copytree(ROOT / "contracts", root / "contracts")
    shutil.copytree(ROOT / "src", root / "src")
    return root


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, dict[str, object]]:
    code = contracts_gate_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}")
    return code, said


def _ahead_of_its_schema(root: Path) -> None:
    declared = tomllib.loads((root / LAYERS).read_text(encoding="utf-8"))
    first = declared["layers"][0]
    schema = root / first["schema_file"]
    if schema.is_file():
        text = schema.read_text(encoding="utf-8")
        proposed = re.sub(r'(?m)^status = ".*"$', 'status = "proposed"', text)
        schema.write_text(proposed, encoding="utf-8")
    package = root / PACKAGE / first["package"]
    package.mkdir(parents=True, exist_ok=True)
    (package / "canary_built.py").write_text(BUILT, encoding="utf-8")


def test_a_run_breaking_gov_001_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.47: the tree as merged runs; code ahead of its agreed schema stops the run."""
    code, said = _ran(_tree(tmp_path / "kept"), capsys)
    assert code == 0, said
    assert said.get("code") == "contracts_gated", said
    broken = _tree(tmp_path / "broken")
    _ahead_of_its_schema(broken)
    code, said = _ran(broken, capsys)
    assert code != 0, said
    assert said.get("code") != "contracts_gated", said


@pytest.mark.parametrize("failure", ["absent", "not-toml"])
def test_a_run_whose_tree_cannot_be_observed_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], failure: str
) -> None:
    """F.47: a tree whose layers cannot be read is refused, naming them; never passed."""
    root = _tree(tmp_path / "repo")
    if failure == "absent":
        (root / LAYERS).unlink()
    else:
        (root / LAYERS).write_text("contract = [\n", encoding="utf-8")
    code, said = _ran(root, capsys)
    assert code != 0, said
    assert said.get("code") == "contracts_unobserved", said
    assert str(LAYERS) in str(said.get("message", "")), said
