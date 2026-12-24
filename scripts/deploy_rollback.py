# scripts/deploy_rollback.py
"""deploy:rollback -- redeploy a release tag to prod through deploy.yml on main (F.160).

A CODE ROLLBACK REDEPLOYS THE PREVIOUS RELEASE TAG (OPS-009, contracts/rollback-distinction.toml).
deploy.yml stays a main-only workflow in the production environment (F.137, F.139): this task
dispatches it on main with the tag and the commit it resolves to as inputs, its gate reads the
quality gate on that commit, and its deploy job checks the tag out only after confirming the tag
is a release tag, resolves to that commit and is an ancestor of main.

DECIDE, THEN ACT, THEN FOLLOW, as deploy:dispatch does (F.161). runs.deploy_rollback refuses a
ref that is not a release tag, a tag whose commit main does not contain, a commit the quality
gate did not pass, and anything it could not read. Success is the run GitHub names completing
with success, never gh accepting the dispatch. deploy:dispatch then restores main's head.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import ValidationError

from command_outcome import announce
from contract_base import Contract, Reading
from deploy_dispatch import (
    FOLLOW_POLLS,
    FOLLOW_SECONDS,
    PASSED,
    REF,
    WORKFLOW,
    DeployRun,
    Gh,
    _deploy_run,
    _gate,
    _gh,
    _run_id,
    _triggers,
)
from job_dispatch import Logged, _logged
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "deploy:rollback"
SUBJECT = "deploy_rollback"
POLICY = ROOT / "policies" / "runs" / "deploy_rollback"
ENTRYPOINT = "data.runs.deploy_rollback.deny"
# GitHub's compare status of main against the release commit: main ahead of it or equal to it
# means main contains it.
CONTAINED = ("ahead", "identical")


class RollbackRequest(Contract):
    """What deploy:rollback observed before deciding: the tag, its commit, main and the gate."""

    release: str
    commit: str | None
    contained: bool | None
    workflow: str
    triggers: tuple[str, ...] | None
    gate: str | None


class _Commit(Reading):
    sha: str


class _Comparison(Reading):
    status: str


def _commit(gh: Gh, release: str) -> str | None:
    """The commit the tag resolves to on GitHub; None when it could not be read."""
    code, out = gh(["api", f"repos/{{owner}}/{{repo}}/commits/refs/tags/{release}"])
    try:
        return _Commit.model_validate_json(out).sha if code == 0 else None
    except ValidationError:
        return None


def _contained(gh: Gh, commit: str) -> bool | None:
    """Whether main contains the commit; None when the comparison could not be read."""
    code, out = gh(["api", f"repos/{{owner}}/{{repo}}/compare/{commit}...{REF}"])
    try:
        return _Comparison.model_validate_json(out).status in CONTAINED if code == 0 else None
    except ValidationError:
        return None


def _dispatch(release: str, commit: str, job: str | None = None) -> list[str]:
    """deploy.yml dispatched on main with the release and its commit, naming the run it makes.

    A ROLLBACK THAT RUNS NOTHING PROVES NOTHING (F.232): given a job, deploy.yml runs it on the
    redeployed release after deploying, so the rolled-back release has a run of its own.
    """
    path = f"repos/{{owner}}/{{repo}}/actions/workflows/{Path(WORKFLOW).name}/dispatches"
    ran = ["-f", f"inputs[job]={job}"] if job else []
    return [
        "api",
        "-X",
        "POST",
        path,
        "-f",
        f"ref={REF}",
        "-f",
        f"inputs[release]={release}",
        "-f",
        f"inputs[commit]={commit}",
        *ran,
        "-F",
        "return_run_details=true",
    ]


def main(
    argv: Sequence[str] | None = None,
    *,
    gh: Gh = _gh,
    triggers: Callable[[], tuple[str, ...] | None] = _triggers,
    sleep: Callable[[float], None] = time.sleep,
    logged: Logged = _logged,
) -> int:
    """deploy:rollback <tag> -- redeploy a gated release tag on main to prod, then follow it."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) not in (1, 2):
        usage = "usage: mise run run deploy:rollback <release tag> [job]"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, usage)
        return enforce(announce(COMMAND, stopped, "usage", usage, {}))
    release, job = args[0], (args[1] if len(args) == 2 else None)
    commit = _commit(gh, release)
    request = RollbackRequest(
        release=release,
        commit=commit,
        contained=None if commit is None else _contained(gh, commit),
        workflow=WORKFLOW,
        triggers=triggers(),
        gate=None if commit is None else _gate(gh, commit),
    )
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed" or commit is None:
        code = refusal_code(decision, "rollback_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    made = _run_id(*gh(_dispatch(release, commit, job)))
    sent = {**observed, "run": made}
    if made is None:
        reason = f"GitHub named no run for the {WORKFLOW} rollback dispatch of {release}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "dispatch_unnamed", reason, sent))
    seen: DeployRun | None = None
    for _ in range(FOLLOW_POLLS):
        sleep(FOLLOW_SECONDS)
        seen = _deploy_run(gh, made) or seen
        if seen is not None and seen.status == "completed":
            break
    followed = {**sent, "deployed": None if seen is None else seen.model_dump(mode="json")}
    if seen is not None and seen.status == "completed" and seen.conclusion == PASSED:
        message = f"{WORKFLOW} run {made} redeployed {release} ({commit[:12]}) to prod"
        if job is None:
            return enforce(announce(COMMAND, decision, "rolled_back", message, followed))
        # F.257: the workflow's own log names the job run it started, as job:dispatch reads it.
        ran = logged(gh, made)
        named = {**followed, "databricks_run": ran}
        if ran is not None:
            message = f"{message}; {job} ran as Databricks run {ran}"
            return enforce(announce(COMMAND, decision, "rolled_back", message, named))
        reason = f"{message}, but its log names no Databricks run of {job}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "rollback_run_unnamed", reason, named))
    if seen is None or seen.status != "completed":
        reason = f"{WORKFLOW} run {made} did not complete within the follow window"
        code = "rollback_unfinished"
    else:
        reason = f"{WORKFLOW} run {made} concluded {seen.conclusion}"
        code = "rollback_failed"
    stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
    return enforce(announce(COMMAND, stopped, code, reason, followed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
