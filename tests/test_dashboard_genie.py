# tests/test_dashboard_genie.py
"""Ask Genie answers over report_published only, graded on SQL answers (D.13).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import genie_benchmarks
from check_all import GATES, selected
from genie_benchmarks import DECLARATION
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
SOURCE = re.compile(r"\b(?:from|join)\s+([a-z_.`]+)")


def _judged(root: Path, text: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    """The gate's exit code and announcement on a fixture repository holding `text`."""
    (root / "contracts").mkdir(parents=True, exist_ok=True)
    (root / DECLARATION).write_text(text, encoding="utf-8")
    code = genie_benchmarks.main(root=root)
    said = capsys.readouterr()
    return code, said.out + said.err


def test_a_dataset_reading_beyond_report_published_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The committed declaration passes and reads report_published alone; gold is refused."""
    declared = (ROOT / DECLARATION).read_text(encoding="utf-8")
    assert genie_benchmarks.main(root=ROOT) == 0
    capsys.readouterr()
    for one in nonempty(genie_benchmarks.observe(ROOT).benchmarks):
        assert set(SOURCE.findall(one.sql_answer.lower())) == {"report_published"}, one
    broken = declared.replace('"REPORT_PUBLISHED_ONLY"', '"GOLD_TABLES"')
    assert broken != declared
    code, said = _judged(tmp_path, broken, capsys)
    assert code != 0, said
    assert "the companion Genie reads only report_published" in said, said


def test_a_benchmark_without_its_sql_answer_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A benchmark question whose SQL answer is removed fails closed, naming the field."""
    declared = (ROOT / DECLARATION).read_text(encoding="utf-8")
    first = genie_benchmarks.observe(ROOT).benchmarks[0].sql_answer
    stripped = declared.replace(f'sql_answer = "{first}"\n', "", 1)
    assert stripped != declared
    code, said = _judged(tmp_path, stripped, capsys)
    assert code != 0, said
    assert "sql_answer" in said, said


def test_the_benchmark_accuracy_meets_its_declared_threshold(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every benchmark question must be answered correctly; a looser threshold is refused."""
    declared = (ROOT / DECLARATION).read_text(encoding="utf-8")
    assert genie_benchmarks.observe(ROOT).accuracy_threshold == 1.0
    loosened = declared.replace("accuracy_threshold = 1.0", "accuracy_threshold = 0.5", 1)
    assert loosened != declared
    code, said = _judged(tmp_path, loosened, capsys)
    assert code != 0, said
    assert "every benchmark question is answered correctly" in said, said


def test_the_genie_benchmarks_gate_runs_in_ci() -> None:
    """Wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == ("scripts/genie_benchmarks.py",)]
    assert len(gates) == 1, GATES
    (gate,) = gates
    assert gate.runs_in_ci, gate
    for toolchain in ("nix", "mise"):
        ran = selected(GATES, hooks=False, ci=True, toolchain=toolchain)
        assert gate in ran, (toolchain, [spec.name for spec in ran])
