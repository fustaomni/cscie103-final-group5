# tests/test_int_003_run.py
"""INT-003 is proven where the run executes (F.55).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point on a copy of the committed
DAG declaration and job file and reads both its exit code and the reason it announced, so a
refusal is shown to come from the INT-003 rule that fired, not from the run merely stopping.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

import job_dag_run
from job_dag import DAG, JOB

ROOT = Path(__file__).resolve().parent.parent
UNDECLARED = "depends on tasks the declared DAG does not give it"
UPSTREAM = re.compile(r"upstream = \[[^\]]*\]")


def _tree(root: Path) -> Path:
    for relative in (DAG, JOB):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, root / relative)
    return root


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = job_dag_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_int_003_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.55: a job whose tasks wait on upstream the DAG no longer declares is refused."""
    code, said = _ran(_tree(tmp_path / "kept"), capsys)
    assert code == 0, said
    broken = _tree(tmp_path / "broken")
    text = (broken / DAG).read_text(encoding="utf-8")
    changed = UPSTREAM.sub("upstream = []", text)
    assert changed != text
    (broken / DAG).write_text(changed, encoding="utf-8")
    code, said = _ran(broken, capsys)
    assert code != 0, said
    assert UNDECLARED in said, said


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("[[tasks]\n", id="not-toml"),
    ],
)
def test_a_run_whose_dag_cannot_be_observed_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.55: a run that cannot read its declared DAG is refused, naming the file."""
    root = _tree(tmp_path / "repo")
    if text is None:
        (root / DAG).unlink()
    else:
        (root / DAG).write_text(text, encoding="utf-8")
    code, said = _ran(root, capsys)
    assert code != 0, said
    assert DAG in said, said
