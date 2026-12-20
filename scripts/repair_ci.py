# scripts/repair_ci.py
"""repair:ci -- repair a failed prod run of the daily job as the CI principal (F.244).

A PROD RUN IS REPAIRED BY THE IDENTITY THAT OWNS IT. The prod job is the CI principal's, and a
member's sign-in is never used to change prod (F.234 moved composing off it for the same reason),
so bundle:repair runs in deploy.yml, in the production environment, as that principal. This
dispatches deploy.yml on main with the run to repair, then follows the run GitHub names.

THE REPAIR NEVER REDEPLOYS. The same run is named as runs, so deploy.yml's deploy step, which
skips every dispatch naming runs (F.236), is skipped, and evidence:record keeps the repaired run.

DECIDE, THEN ACT, THEN FOLLOW, as evidence:ci does (F.234), whose readers this imports.
runs.repair_ci allows it only when deploy.yml is dispatchable and declares the repair step, and
main's head is one the quality gate passed. bundle:repair's own policy then judges the run.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import yaml

from command_outcome import announce
from contract_base import Contract
from deploy_dispatch import REF, ROOT, WORKFLOW, Gh, _gate, _gh, _head, _run_id, _triggers
from evidence_ci import _Workflow
from job_dispatch import _follow, _succeeded
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

COMMAND = "repair:ci"
SUBJECT = "repair_ci"
POLICY = ROOT / "policies" / "runs" / "repair_ci"
ENTRYPOINT = "data.runs.repair_ci.deny"
USAGE = "usage: mise run run repair:ci <run_id>"
REPAIRS = "mise run run bundle:repair"
# F.244: the guard that runs the repair step only on a dispatch naming a run to repair.
REPAIR_GUARD = "inputs.repair != ''"

Repairs = Callable[[], bool | None]


class RepairCiRequest(Contract):
    """What repair:ci observed before deciding: the run, main, the gate and the workflow."""

    run_id: int
    ref: str
    head: str | None
    workflow: str
    triggers: tuple[str, ...] | None
    gate: str | None
    repairs: bool | None


def _repairs(root: Path = ROOT) -> bool | None:
    """Whether deploy.yml runs bundle:repair on a repair dispatch; None when it is unread."""
    try:
        text = (root / WORKFLOW).read_text(encoding="utf-8")
        workflow = _Workflow.model_validate(yaml.safe_load(text))
    except (OSError, ValueError, yaml.YAMLError):
        return None
    steps = [step for job in workflow.jobs.values() for step in job.steps]
    return any(REPAIRS in (step.run or "") and step.if_ == REPAIR_GUARD for step in steps)


def _dispatch(request: RepairCiRequest) -> list[str]:
    """deploy.yml dispatched on main with the run to repair, named as runs too, naming its run."""
    path = f"repos/{{owner}}/{{repo}}/actions/workflows/{Path(WORKFLOW).name}/dispatches"
    return [
        "api",
        "-X",
        "POST",
        path,
        "-f",
        f"ref={REF}",
        "-f",
        f"inputs[repair]={request.run_id}",
        "-f",
        f"inputs[runs]={request.run_id}",
        "-F",
        "return_run_details=true",
    ]


def main(
    argv: Sequence[str] | None = None,
    *,
    gh: Gh = _gh,
    sleep: Callable[[float], None] = time.sleep,
    repairs: Repairs = _repairs,
) -> int:
    """repair:ci <run_id> -- the failed run repaired as the CI principal, then followed."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1 or not args[0].isdigit():
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    head = _head(gh)
    request = RepairCiRequest(
        run_id=int(args[0]),
        ref=REF,
        head=head,
        workflow=WORKFLOW,
        triggers=_triggers(),
        gate=None if head is None else _gate(gh, head),
        repairs=repairs(),
    )
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "repair_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    made = _run_id(*gh(_dispatch(request)))
    sent = {**observed, "run": made}
    if made is None:
        reason = f"GitHub named no run for the {WORKFLOW} repair of run {request.run_id}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "dispatch_unnamed", reason, sent))
    seen = _follow(gh, made, sleep)
    followed = {**sent, "workflow_run": None if seen is None else seen.model_dump(mode="json")}
    if not _succeeded(seen):
        ended = "did not complete" if seen is None else f"ended {seen.conclusion}"
        reason = f"{WORKFLOW} run {made} {ended}: run {request.run_id} was not repaired"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "repair_failed", reason, followed))
    message = f"run {request.run_id} repaired as the CI principal in {WORKFLOW} run {made}"
    return enforce(announce(COMMAND, decision, "repaired", message, followed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
