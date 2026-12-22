# tests/test_readme_refresh.py
"""F.117: after every merge to develop the README is rendered from the plan observed there.

The refresh observes, renders, opens the README pull request and dispatches its gate, in that
order. It never admits the pull request to the merge queue with GITHUB_TOKEN: a merge group that
token creates starts no merge_group run and would hold the queue's head until its timeout.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "readme-refresh.yml"
ORDER = (
    "mise run plan:status",
    "mise run readme:render",
    "gh pr create --base develop",
    "gh workflow run ci.yml --ref develop",
)


def test_the_refresh_runs_after_every_merge_to_develop() -> None:
    """A push to develop, and only that, starts the refresh; its steps run in the plan's order."""
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    trigger = lines.index("on:")
    assert lines[trigger + 1 : trigger + 3] == ["  push:", "    branches: [develop]"]
    assert lines[trigger + 3] == "", lines[trigger + 3]
    text = "\n".join(lines)
    positions = [text.find(step) for step in ORDER]
    assert -1 not in positions, dict(zip(ORDER, positions, strict=True))
    assert positions == sorted(positions), dict(zip(ORDER, positions, strict=True))
    # F.256: the bot only queues its own pull request; no line merges it past the gate.
    merges = [line.strip() for line in lines if "gh pr merge" in line]
    assert merges == ['gh pr merge --auto "$BRANCH"'], merges
    assert "refresh=false" in text
