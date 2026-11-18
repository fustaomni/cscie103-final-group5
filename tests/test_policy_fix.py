# tests/test_policy_fix.py
"""policy:fix -- Regal's own fixer applies the fixes Regal can make, on the spine (D.33).

regal fix is the remediating counterpart to regal lint: it rewrites the violations Regal can
fix itself, honouring the same configuration. policy:fix runs it over the paths it is given,
so a style violation is fixed by a task rather than by hand.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

POLICY = "package probe\n\n#no space before this comment\nallow := true\n"
LINT = ("regal", "lint", "--disable-all", "--enable", "no-whitespace-comment")


def test_a_fixable_violation_is_fixed(tmp_path: Path) -> None:
    """D.33: a comment with no space after # is rewritten, and lint then passes."""
    from policy_fix import main

    folder = tmp_path / "probe"
    folder.mkdir()
    target = folder / "probe.rego"
    target.write_text(POLICY, encoding="utf-8")
    assert main([str(tmp_path)]) == 0
    assert "# no space before this comment" in target.read_text(encoding="utf-8")
    linted = subprocess.run([*LINT, str(tmp_path)], capture_output=True, check=False)
    assert linted.returncode == 0, linted.stdout
