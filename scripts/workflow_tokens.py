# scripts/workflow_tokens.py
"""workflows:tokens -- no workflow opens or updates a pull request with GITHUB_TOKEN (F.187).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. GitHub starts no pull_request workflow for a
pull request GITHUB_TOKEN opened or pushed to, so its checks never run on the pull request's own
event and the ruleset waits forever (#447, #455). The observation is every step under
.github/workflows that opens or updates a pull request -- a gh pr command, a git push, or a
create-pull-request action -- with the token it uses, read through workflow, job and step env.
workflow-tokens/v1 carries them, and runs.workflow_tokens refuses each one whose token is
GITHUB_TOKEN or absent (which falls back to it); a GitHub App installation token passes.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

import yaml
from pydantic import Field, JsonValue

from command_outcome import announce
from contract_base import Contract, Reading
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "workflow_tokens"
POLICY_DIR = "policies/runs/workflow_tokens"
ENTRYPOINT = "data.runs.workflow_tokens.deny"
COMMAND = "workflows:tokens"
USAGE = "usage: mise run run workflows:tokens (no arguments)"
WORKFLOWS = Path(".github") / "workflows"
# WHAT OPENS OR UPDATES A PULL REQUEST: a gh pr command that writes, or a push to its branch.
PR_COMMAND = re.compile(r"\bgh\s+pr\s+(?:create|edit|close|merge|reopen|ready)\b|\bgit\s+push\b")
PR_ACTION = re.compile(r"/create-pull-request@")
GITHUB_TOKEN = re.compile(r"\bgithub\.token\b|\bsecrets\.GITHUB_TOKEN\b")
TOKEN_NAMES = ("GH_TOKEN", "GITHUB_TOKEN")


class _Step(Reading):
    """A step as written; env is read too, which audit:workflows' step reading leaves out."""

    name: str | None = None
    run: str | None = None
    uses: str | None = None
    env: dict[str, JsonValue] = Field(default_factory=dict)
    inputs: dict[str, JsonValue] = Field(default_factory=dict, alias="with")


class _Job(Reading):
    env: dict[str, JsonValue] = Field(default_factory=dict)
    steps: tuple[_Step, ...] = ()


class _Workflow(Reading):
    env: dict[str, JsonValue] = Field(default_factory=dict)
    jobs: dict[str, _Job] = Field(default_factory=dict)


class PrStep(Contract):
    """One step that opens or updates a pull request, and the token it does it with."""

    workflow: str
    job: str
    step: int
    name: str
    token: str
    uses_github_token: bool


class WorkflowTokens(Contract):
    """workflow-tokens/v1: every pull-request-writing step under .github/workflows."""

    CONTRACT_ID: ClassVar[str] = "workflow-tokens/v1"
    contract: Literal["workflow-tokens/v1"] = "workflow-tokens/v1"
    pr_steps: tuple[PrStep, ...]


def _github_token(token: str) -> bool:
    """GITHUB_TOKEN by name, or no token at all, which gh and git fall back to it for."""
    return not token or GITHUB_TOKEN.search(token) is not None


def _token(workflow: _Workflow, job: _Job, step: _Step) -> str:
    """The token a step runs with: the action's token input, else the nearest env, as written."""
    if step.uses is not None and PR_ACTION.search(step.uses):
        return str(step.inputs.get("token", ""))
    env = {**workflow.env, **job.env, **step.env}
    named = [str(env[name]) for name in TOKEN_NAMES if name in env]
    return named[0] if named else ""


def observe(root: Path = ROOT) -> WorkflowTokens:
    """Every step under .github/workflows that opens or updates a pull request, with its token."""
    found: list[PrStep] = []
    for path in sorted((root / WORKFLOWS).glob("*.y*ml")):
        name = str(path.relative_to(root))
        workflow = _Workflow.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        for job_name, job in workflow.jobs.items():
            for number, step in enumerate(job.steps, start=1):
                by_action = step.uses is not None and PR_ACTION.search(step.uses) is not None
                if PR_COMMAND.search(step.run or "") is None and not by_action:
                    continue
                token = _token(workflow, job, step)
                found.append(
                    PrStep(
                        workflow=name,
                        job=job_name,
                        step=number,
                        name=step.name or "",
                        token=token,
                        uses_github_token=_github_token(token),
                    )
                )
    return WorkflowTokens(pr_steps=tuple(found))


def main(
    argv: Sequence[str] | None = None, *, root: Path = ROOT, policy: Path | None = None
) -> int:
    """Observe every pull-request-writing step, judge its token, then report or refuse."""
    args = list(sys.argv[1:] if argv is None else argv)
    judged_by = policy or ROOT / POLICY_DIR
    if args:
        rejected = schema_verdict(SUBJECT, WorkflowTokens, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    try:
        observed = observe(root)
    except (OSError, ValueError, yaml.YAMLError) as unreadable:
        reason = f"a workflow cannot be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, judged_by, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, {}))
    shown = observed.model_dump(mode="json")
    found = evaluate(observed, SUBJECT, judged_by, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "workflow_tokens_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), shown))
    message = f"{len(observed.pr_steps)} pull request step(s), none with GITHUB_TOKEN"
    return enforce(announce(COMMAND, decision, "workflow_tokens_read", message, shown))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
