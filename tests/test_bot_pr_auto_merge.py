# tests/test_bot_pr_auto_merge.py
"""A bot pull request queues itself (F.256).

README pull requests 640 and 642 sat green with no queue entry until a person merged them. The
README refresh now runs gh pr merge --auto on the pull request it opened, while it still holds
the App token, so the merge queue takes it once its checks pass. This proof reads the workflow
through typed models, so nothing here reaches GitHub.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "readme-refresh.yml"
STEP = "open the README pull request and dispatch its gate"
CREATE = 'gh pr create --base develop --head "$BRANCH" \\'
QUEUE = 'gh pr merge --auto "$BRANCH"'
HANDOFF = 'export GH_TOKEN="$DISPATCH_TOKEN"'
MINTED = "${{ steps.app-token.outputs.token }}"


class _Step(BaseModel):
    name: str = ""
    run: str = ""
    env: dict[str, str] = {}


class _Job(BaseModel):
    steps: tuple[_Step, ...] = ()


class _Workflow(BaseModel):
    jobs: dict[str, _Job]


def _step() -> _Step:
    loaded = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    workflow = _Workflow.model_validate({"jobs": loaded["jobs"]})
    return next(step for job in workflow.jobs.values() for step in job.steps if step.name == STEP)


def test_the_readme_refresh_queues_its_own_pull_request() -> None:
    """It queues the pull request after opening it and before giving up the App token."""
    step = _step()
    lines = [line.strip() for line in step.run.splitlines()]
    created = lines.index(CREATE)
    queued = lines.index(QUEUE)
    handed = lines.index(HANDOFF)
    assert created < queued < handed, lines
    assert step.env["GH_TOKEN"] == MINTED, step.env
