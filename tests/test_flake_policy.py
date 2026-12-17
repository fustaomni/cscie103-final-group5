# tests/test_flake_policy.py
"""The lock refresher keeps the age limit CI's flake checker enforces (F.238).

ci.yml fails every gate leg once nixpkgs in flake.lock is older than its checker's condition, and
nix:lock-update keeps a refreshed lock only within MAX_AGE_DAYS. Were the two to drift apart, the
refresher could keep a lock every pull request is then refused for, as #577 was in the queue.
"""

from __future__ import annotations

import re
from pathlib import Path

from nix_lock_update import MAX_AGE_DAYS

ROOT = Path(__file__).resolve().parent.parent
CONDITION = re.compile(r'condition: "numDaysOld < (\d+)"')


def test_the_lock_refresher_keeps_the_ci_flake_checker_age_limit() -> None:
    """F.238: every flake checker in ci.yml holds the age limit nix:lock-update keeps a lock by."""
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    limits = {int(found) for found in CONDITION.findall(text)}
    assert limits == {MAX_AGE_DAYS}, limits
