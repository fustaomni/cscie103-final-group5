# tests/test_slv_001_run.py
"""SLV-001 is proven where the run executes (B.51).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point on a copy of the committed
routing declaration and reads both its exit code and the reason it announced, so a refusal is
shown to come from the SLV-001 rule that fired, not from the run merely stopping.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import quality_routing_run
from quality_routing import DECLARATION

ROOT = Path(__file__).resolve().parent.parent
ESCAPED = "a row escaping routing fails the job and leaves the silver version unchanged"


def _tree(root: Path) -> Path:
    (root / "contracts").mkdir(parents=True)
    shutil.copyfile(ROOT / DECLARATION, root / DECLARATION)
    return root


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = quality_routing_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_slv_001_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.51: a run whose routing lets an escaped row continue is refused, naming the rule."""
    code, said = _ran(_tree(tmp_path / "kept"), capsys)
    assert code == 0, said
    broken = _tree(tmp_path / "broken")
    text = (broken / DECLARATION).read_text(encoding="utf-8")
    changed = text.replace('"FAIL_JOB_VERSION_UNCHANGED"', '"QUARANTINE_AND_CONTINUE"')
    assert changed != text
    (broken / DECLARATION).write_text(changed, encoding="utf-8")
    code, said = _ran(broken, capsys)
    assert code != 0, said
    assert ESCAPED in said, said


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\n", id="not-toml"),
    ],
)
def test_a_run_whose_routing_cannot_be_observed_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.51: a run that cannot read its routing declaration is refused, naming the file."""
    root = _tree(tmp_path / "repo")
    if text is None:
        (root / DECLARATION).unlink()
    else:
        (root / DECLARATION).write_text(text, encoding="utf-8")
    code, said = _ran(root, capsys)
    assert code != 0, said
    assert DECLARATION in said, said
