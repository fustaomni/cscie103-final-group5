# tests/test_fmt_verdict.py
"""fmt reports a finding it could not fix (D.365).

fmt runs ruff check --fix, then the formatter, regardless: the formatter often resolves what the
fix pass could not, since line length is fixed by rewrapping. A final cache-free check after the
formatter decides the verdict, so a finding nothing fixed fails fmt instead of passing it.

The body under test is the real one, read from mise.toml through the house reader. Only its
launcher is swapped, so it runs in a scratch project with this interpreter's ruff.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from task_commands import task_input

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = "uv run --no-sync ruff"
CONFIG = '[tool.ruff]\nline-length = 88\n\n[tool.ruff.lint]\nselect = ["E501", "F841"]\n'


def _fmt(project: Path) -> subprocess.CompletedProcess[str]:
    body = task_input(ROOT / "mise.toml").tasks["fmt"]
    assert LAUNCHER in body, body
    command = body.replace(LAUNCHER, f"{sys.executable} -m ruff")
    return subprocess.run(
        ["sh", "-c", command], cwd=project, capture_output=True, text=True, check=False
    )


def test_fmt_fails_while_a_finding_it_cannot_fix_remains(tmp_path: Path) -> None:
    """D.365: an unused local has only an unsafe fix, so it stands, and fmt says so."""
    (tmp_path / "pyproject.toml").write_text(CONFIG, encoding="utf-8")
    (tmp_path / "unused.py").write_text(
        "def answer() -> int:\n    unused = 1\n    return 0\n", encoding="utf-8"
    )

    done = _fmt(tmp_path)

    assert done.returncode != 0, done.stdout + done.stderr
    assert "F841" in done.stdout + done.stderr


def test_fmt_passes_once_the_formatter_resolves_a_finding(tmp_path: Path) -> None:
    """D.365: a line too long fails the fix pass, the formatter rewraps it, and fmt passes."""
    (tmp_path / "pyproject.toml").write_text(CONFIG, encoding="utf-8")
    values = ", ".join(f"value_{number}={number}" for number in range(12))
    (tmp_path / "long.py").write_text(f"result = dict({values})\n", encoding="utf-8")

    done = _fmt(tmp_path)

    assert done.returncode == 0, done.stdout + done.stderr
    lines = (tmp_path / "long.py").read_text(encoding="utf-8").splitlines()
    assert max(len(line) for line in lines) <= 88, lines
