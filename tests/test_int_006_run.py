# tests/test_int_006_run.py
"""INT-006 is proven where the run executes (F.64).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point on a copy of the committed
environments, bundle and resource files and reads both its exit code and the reason it announced,
so a refusal is shown to come from the INT-006 rule that fired, not from the run merely stopping.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import environment_portability_run
from environment_portability import BUNDLE, ENVIRONMENTS, RESOURCES

ROOT = Path(__file__).resolve().parent.parent
VARIABLE = "${var.catalog}"
OUTSIDE = "outside the declared catalog variable"


def _tree(root: Path) -> Path:
    (root / "contracts").mkdir(parents=True)
    shutil.copyfile(ROOT / ENVIRONMENTS, root / ENVIRONMENTS)
    shutil.copyfile(ROOT / BUNDLE, root / BUNDLE)
    shutil.copytree(ROOT / RESOURCES, root / RESOURCES)
    return root


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = environment_portability_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_int_006_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.64: a run whose resources name a literal catalog is refused, naming the rule."""
    code, said = _ran(_tree(tmp_path / "kept"), capsys)
    assert code == 0, said
    broken = _tree(tmp_path / "broken")
    changed = 0
    for path in sorted((broken / RESOURCES).glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        if VARIABLE in text:
            path.write_text(text.replace(VARIABLE, "main"), encoding="utf-8")
            changed += 1
    assert changed, "no resource file takes its catalog from the variable"
    code, said = _ran(broken, capsys)
    assert code != 0, said
    assert OUTSIDE in said, said


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("[[targets]\n", id="not-toml"),
    ],
)
def test_a_run_whose_environments_cannot_be_observed_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.64: a run that cannot read its declared environments is refused, naming the file."""
    root = _tree(tmp_path / "repo")
    if text is None:
        (root / ENVIRONMENTS).unlink()
    else:
        (root / ENVIRONMENTS).write_text(text, encoding="utf-8")
    code, said = _ran(root, capsys)
    assert code != 0, said
    assert ENVIRONMENTS in said, said
