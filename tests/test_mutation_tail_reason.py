# tests/test_mutation_tail_reason.py
"""A failed killer records the line that failed, not only pytest's closing counts (F.173).

pytest prints each failure's location as path:lineno: Exception before its short summary,
so a tail of the last three lines keeps "1 failed in 0.25s" and drops the reason.
"""

from __future__ import annotations

from pathlib import Path

import mutation_check

FAILING = "def test_fails() -> None:\n    expected = 2\n    assert 1 == expected\n"


def test_a_failed_killer_records_the_line_that_failed(tmp_path: Path) -> None:
    """The recorded tail names the failing file and line, so a reader sees why it failed."""
    (tmp_path / "test_fails.py").write_text(FAILING, encoding="utf-8")
    run = mutation_check._run(tmp_path, "test_fails.py")
    assert run.exit_code == 1, run
    assert "test_fails.py:3: AssertionError" in run.tail, run.tail
