# scripts/deploy_dispatch.py
"""deploy:dispatch -- run the production deploy on main, and follow it to its conclusion (F.161).

THE DEPLOY NO TASK RAN. deploy.yml is workflow_dispatch only: it re-reads the quality gate on
main's commit, then deploys the bundle to prod in the production environment as the CI
principal. F.1, F.6, F.8 and F.9 each need that deploy, and the only way to start it was a
hand-run gh command, which no run record holds.

DECIDE, THEN ACT, THEN FOLLOW, as ci:dispatch does (D.513). runs.deploy_dispatch allows it only
for a dispatchable deploy.yml and a main head the quality gate passed. GitHub names the run the
dispatch made (return_run_details), and success is that run completed with success, never gh
accepting the dispatch.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import yaml
from pydantic import ValidationError

from bounded import Exited, run
from ci_dispatch import _GateWorkflow
from command_outcome import announce
from contract_base import Contract, Reading
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "deploy:dispatch"
SUBJECT = "deploy_dispatch"
POLICY = ROOT / "policies" / "runs" / "deploy_dispatch"
ENTRYPOINT = "data.runs.deploy_dispatch.deny"
WORKFLOW = ".github/workflows/deploy.yml"
REF = "main"
GATE = "quality gate"
PASSED = "success"
GH_DEADLINE = 60.0
FOLLOW_POLLS = 180
FOLLOW_SECONDS = 20

Gh = Callable[[list[str]], tuple[int, str]]


class DeployRequest(Contract):
    """What deploy:dispatch observed before deciding: main's head, the workflow, the gate."""

    ref: str
    head: str | None
    workflow: str
    triggers: tuple[str, ...] | None
    gate: str | None


class _Commit(Reading):
    sha: str


class _CheckRun(Reading):
    id: int
    name: str
    status: str
    conclusion: str | None = None


class _CheckRuns(Reading):
    check_runs: tuple[_CheckRun, ...] = ()


class _Status(Reading):
    context: str
    state: str


class _Combined(Reading):
    statuses: tuple[_Status, ...] = ()


class _Dispatched(Reading):
    """GitHub's answer to a dispatch asked to name the run it made (return_run_details)."""

    workflow_run_id: int


class DeployRun(Reading):
    """The one run the dispatch made, as GitHub serves it by its id."""

    id: int
    path: str
    head_sha: str
    status: str
    conclusion: str | None = None
    html_url: str = ""


def _gh(args: list[str]) -> tuple[int, str]:
    result = run(["gh", *args], deadline=GH_DEADLINE, cwd=ROOT)
    ended = result.termination
    return (ended.code if isinstance(ended, Exited) else -1), result.stdout


def _head(gh: Gh) -> str | None:
    """main's head commit on GitHub, the one deploy.yml checks out; None when unread."""
    code, out = gh(["api", f"repos/{{owner}}/{{repo}}/commits/{REF}"])
    try:
        return _Commit.model_validate_json(out).sha if code == 0 else None
    except ValidationError:
        return None


def _gate(gh: Gh, head: str) -> str | None:
    """The quality gate's verdict on the head, from its check runs and its commit status.

    Each source contributes its latest verdict. The gate passed only when at least one source
    reports it and every source that does reports success; "absent" when neither does, and None
    when either could not be read.
    """
    code, out = gh(["api", f"repos/{{owner}}/{{repo}}/commits/{head}/check-runs"])
    statuses_code, statuses_out = gh(["api", f"repos/{{owner}}/{{repo}}/commits/{head}/status"])
    if code != 0 or statuses_code != 0:
        return None
    try:
        checks = _CheckRuns.model_validate_json(out).check_runs
        statuses = _Combined.model_validate_json(statuses_out).statuses
    except ValidationError:
        return None
    verdicts: list[str] = []
    named = [check for check in checks if check.name == GATE]
    if named:
        latest = max(named, key=lambda check: check.id)
        verdicts.append(latest.conclusion or latest.status)
    verdicts += [status.state for status in statuses if status.context == GATE]
    if not verdicts:
        return "absent"
    failed = [verdict for verdict in verdicts if verdict != PASSED]
    return failed[0] if failed else PASSED


def _triggers(root: Path = ROOT) -> tuple[str, ...] | None:
    """deploy.yml's triggers as the committed file declares them; None when it cannot be read."""
    try:
        text = (root / WORKFLOW).read_text(encoding="utf-8")
        workflow = _GateWorkflow.model_validate(yaml.safe_load(text))
    except (OSError, ValueError, yaml.YAMLError):
        return None
    if isinstance(workflow.on, str):
        return (workflow.on,)
    if isinstance(workflow.on, list):
        return tuple(workflow.on)
    if isinstance(workflow.on, dict):
        return tuple(sorted(workflow.on))
    return None


def _dispatch() -> list[str]:
    """deploy.yml dispatched on main, asked to name the run it makes."""
    path = f"repos/{{owner}}/{{repo}}/actions/workflows/{Path(WORKFLOW).name}/dispatches"
    return ["api", "-X", "POST", path, "-f", f"ref={REF}", "-F", "return_run_details=true"]


# THE KEYS TO UNBIND RIDE THE DISPATCH (F.228): deploy.yml's bundle:unbind reads them from one
# input, space-separated, and runs.bundle_unbind judges each before anything is forgotten.
UNBINDABLE = ("schemas.", "volumes.")


def _dispatch_with(unbind: Sequence[str]) -> list[str]:
    """The dispatch, carrying the keys to unbind as deploy.yml's unbind input when there are any."""
    keys = ["-f", f"inputs[unbind]={' '.join(unbind)}"] if unbind else []
    return [*_dispatch(), *keys]


def _carrying(gh: Gh, unbind: Sequence[str]) -> Gh:
    """gh, with the keys to unbind added to deploy.yml's dispatch and to no other call."""
    if not unbind:
        return gh
    dispatch = _dispatch()

    def sent(args: list[str]) -> tuple[int, str]:
        return gh(_dispatch_with(unbind) if args == dispatch else args)

    return sent


def _run_id(code: int, out: str) -> int | None:
    """The run the dispatch made, or None when GitHub refused it or named none."""
    try:
        return _Dispatched.model_validate_json(out).workflow_run_id if code == 0 else None
    except ValidationError:
        return None


def _deploy_run(gh: Gh, run_id: int) -> DeployRun | None:
    """The run the dispatch made, read by its id; None until GitHub serves it as deploy.yml."""
    code, out = gh(["api", f"repos/{{owner}}/{{repo}}/actions/runs/{run_id}"])
    try:
        made = DeployRun.model_validate_json(out) if code == 0 else None
    except ValidationError:
        return None
    if made is None or made.path.split("@")[0] != WORKFLOW:
        return None
    return made


def main(
    argv: Sequence[str] | None = None,
    *,
    gh: Gh = _gh,
    triggers: Callable[[], tuple[str, ...] | None] = _triggers,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """deploy:dispatch -- deploy main's head to prod through deploy.yml, then follow the run."""
    args = list(sys.argv[1:] if argv is None else argv)
    unbind = tuple(key for key in args if key.startswith(UNBINDABLE))
    args = [key for key in args if key not in unbind]
    gh = _carrying(gh, unbind)
    if args:
        usage = "usage: mise run run deploy:dispatch"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, usage)
        return enforce(announce(COMMAND, stopped, "usage", usage, {}))
    head = _head(gh)
    request = DeployRequest(
        ref=REF,
        head=head,
        workflow=WORKFLOW,
        triggers=triggers(),
        gate=None if head is None else _gate(gh, head),
    )
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "deploy_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    if head is None:
        reason = "the policy allowed a deploy with no head to deploy"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "deploy_unobservable", reason, observed))
    made = _run_id(*gh(_dispatch()))
    sent = {**observed, "run": made}
    if made is None:
        reason = f"GitHub named no run for the {WORKFLOW} dispatch on {REF}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "dispatch_unnamed", reason, sent))
    seen: DeployRun | None = None
    for _ in range(FOLLOW_POLLS):
        sleep(FOLLOW_SECONDS)
        # GH ACCEPTING IS NOT THE DEPLOY: only the run it made, followed to completed, counts.
        seen = _deploy_run(gh, made) or seen
        if seen is not None and seen.status == "completed":
            break
    followed = {**sent, "deployed": None if seen is None else seen.model_dump(mode="json")}
    if seen is not None and seen.status == "completed" and seen.conclusion == PASSED:
        message = f"{WORKFLOW} run {made} deployed {seen.head_sha[:12]} from {REF}"
        return enforce(announce(COMMAND, decision, "deployed", message, followed))
    if seen is None or seen.status != "completed":
        reason = f"{WORKFLOW} run {made} did not complete within the follow window"
        code = "deploy_unfinished"
    else:
        reason = f"{WORKFLOW} run {made} concluded {seen.conclusion}"
        code = "deploy_failed"
    stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
    return enforce(announce(COMMAND, stopped, code, reason, followed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
