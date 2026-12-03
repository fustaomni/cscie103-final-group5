# tests/test_int_001_run.py
"""INT-001 is proven where the run executes (F.50).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point on a copy of the committed
gate, skeleton and registry, and reads both its exit code and the reason it announced, so a
refusal is shown to come from the INT-001 rule that fired, not from the run merely stopping.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

import skeleton_gate_run
from skeleton_gate import GATE, ORDER, SKELETON

ROOT = Path(__file__).resolve().parent.parent
UNREGISTERED = "ZZZ-999"


def _tree(root: Path) -> Path:
    (root / "contracts").mkdir(parents=True)
    shutil.copyfile(ROOT / GATE, root / GATE)
    shutil.copyfile(ROOT / SKELETON, root / SKELETON)
    shutil.copyfile(ROOT / ORDER, root / ORDER)
    return root


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = skeleton_gate_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_int_001_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.50: a run whose skeleton check names an unregistered contract is refused, naming it."""
    code, said = _ran(_tree(tmp_path / "kept"), capsys)
    assert code == 0, said
    broken = _tree(tmp_path / "broken")
    text = (broken / GATE).read_text(encoding="utf-8")
    changed = re.sub(r'governs = "[^"]+"', f'governs = "{UNREGISTERED}"', text, count=1)
    assert changed != text
    (broken / GATE).write_text(changed, encoding="utf-8")
    code, said = _ran(broken, capsys)
    assert code != 0, said
    assert UNREGISTERED in said, said


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\n", id="not-toml"),
    ],
)
def test_a_run_whose_skeleton_cannot_be_observed_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.50: a run that cannot read its skeleton gate is refused, naming the file."""
    root = _tree(tmp_path / "repo")
    if text is None:
        (root / GATE).unlink()
    else:
        (root / GATE).write_text(text, encoding="utf-8")
    code, said = _ran(root, capsys)
    assert code != 0, said
    assert GATE in said, said
