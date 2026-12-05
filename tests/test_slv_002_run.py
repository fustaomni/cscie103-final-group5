# tests/test_slv_002_run.py
"""SLV-002 is proven where the run executes (B.52).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point on a copy of the committed
quarantine declaration and reads both its exit code and the reason it announced, so a refusal is
shown to come from the SLV-002 rule that fired, not from the run merely stopping.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import violation_quarantine_run
from violation_quarantine import DECLARATION

ROOT = Path(__file__).resolve().parent.parent
REPLAYED = "a replay changes nothing"


def _tree(root: Path) -> Path:
    (root / "contracts").mkdir(parents=True)
    shutil.copyfile(ROOT / DECLARATION, root / DECLARATION)
    return root


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = violation_quarantine_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_slv_002_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.52: a run whose replay would append rows again is refused, naming the rule."""
    code, said = _ran(_tree(tmp_path / "kept"), capsys)
    assert code == 0, said
    broken = _tree(tmp_path / "broken")
    text = (broken / DECLARATION).read_text(encoding="utf-8")
    changed = text.replace('"NO_CHANGE"', '"APPEND"')
    assert changed != text
    (broken / DECLARATION).write_text(changed, encoding="utf-8")
    code, said = _ran(broken, capsys)
    assert code != 0, said
    assert REPLAYED in said, said


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\n", id="not-toml"),
    ],
)
def test_a_run_whose_quarantine_cannot_be_observed_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.52: a run that cannot read its quarantine declaration is refused, naming the file."""
    root = _tree(tmp_path / "repo")
    if text is None:
        (root / DECLARATION).unlink()
    else:
        (root / DECLARATION).write_text(text, encoding="utf-8")
    code, said = _ran(root, capsys)
    assert code != 0, said
    assert DECLARATION in said, said
