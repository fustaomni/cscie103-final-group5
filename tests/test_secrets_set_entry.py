# tests/test_secrets_set_entry.py
"""secrets:set runs its main when executed the way the task runs it (F.115).

An in-process call to main() cannot see a missing entry point: the file would import, define
main and exit 0 having refused nothing. So this proof runs the script as its own process, as the
task does, with an undeclared name and an empty value, and reads both the exit and the outcome.
Neither input can reach gh, so nothing is ever stored.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "secrets_set.py"


def test_the_script_refuses_an_empty_value_when_run_as_the_task_runs_it() -> None:
    """F.115: run as a process, an empty value exits non-zero and announces the refusal."""
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "NOT_A_DECLARED_SECRET"],
        input="",
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
        timeout=120,
    )
    assert done.returncode != 0, (done.stdout, done.stderr)
    assert '"command": "secrets:set"' in done.stdout, (done.stdout, done.stderr)
