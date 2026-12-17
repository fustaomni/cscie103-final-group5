# scripts/evidence_ci.py
"""evidence:ci -- record and compose prod evidence as the CI principal, then fetch it (F.234).

A RECORD IS READ BY THE IDENTITY THAT OWNS THE DATA. The prod schema is the CI principal's, and
no member's account holds USE SCHEMA on it (F.233 named that refusal), so evidence:record and
evidence:compose run in deploy.yml, in the production environment, as that principal. This
dispatches deploy.yml on main with the record to compose and the runs it is composed from,
follows the run GitHub names, then downloads the evidence it uploaded into evidence/.

DECIDE, THEN ACT, THEN FOLLOW, as job:dispatch does (F.189), whose readers this imports.
runs.evidence_ci allows it only for a record contracts/evidence-queries.toml declares, with
runs named, a dispatchable deploy.yml and a main head the quality gate passed.
"""

from __future__ import annotations

import shutil
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import yaml
from pydantic import Field

from command_outcome import announce
from contract_base import Contract, Reading
from deploy_dispatch import REF, ROOT, WORKFLOW, Gh, _gate, _gh, _head, _run_id, _triggers
from evidence_compose import load_queries
from job_dispatch import _follow, _succeeded
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

COMMAND = "evidence:ci"
SUBJECT = "evidence_ci"
POLICY = ROOT / "policies" / "runs" / "evidence_ci"
ENTRYPOINT = "data.runs.evidence_ci.deny"
USAGE = "usage: mise run run evidence:ci <record> <commit> [compose options...] <run_id>..."
ARTIFACT = "evidence"
EVIDENCE = Path("evidence")
# F.236: the commands that change prod; the job that composes runs none of them.
DEPLOYING = ("deploy:preflight", "bundle:deploy", "bundle:unbind", "bundle:run", "landing:fetch")
# F.236: the step guard that skips a prod-changing step on a dispatch that composes.
SKIPPED_ON_COMPOSE = "inputs.compose == '' && inputs.runs == ''"

Declared = Callable[[str], bool]
Deploying = Callable[[], tuple[str, ...] | None]


class EvidenceRequest(Contract):
    """What evidence:ci observed before deciding: the record, its runs, main and the gate."""

    record: str
    commit: str
    options: tuple[str, ...]
    runs: tuple[int, ...]
    declared: bool
    ref: str
    head: str | None
    workflow: str
    triggers: tuple[str, ...] | None
    gate: str | None
    deploying: tuple[str, ...] | None


class _Step(Reading):
    run: str | None = None
    if_: str | None = Field(default=None, alias="if")


class _Job(Reading):
    steps: tuple[_Step, ...] = ()


class _Workflow(Reading):
    jobs: dict[str, _Job]


def _deploying(root: Path = ROOT) -> tuple[str, ...] | None:
    """The prod-changing commands the job that composes would run (F.236); None when unread.

    Read from the workflow itself, so a deploy step moved back beside evidence:compose is seen
    before anything is dispatched, never after prod has been redeployed.
    """
    try:
        text = (root / WORKFLOW).read_text(encoding="utf-8")
        workflow = _Workflow.model_validate(yaml.safe_load(text))
    except (OSError, ValueError, yaml.YAMLError):
        return None
    composing = [
        job
        for job in workflow.jobs.values()
        if any("evidence:compose" in (step.run or "") for step in job.steps)
    ]
    if len(composing) != 1:
        return None
    # A step guarded by SKIPPED_ON_COMPOSE never runs when composing; any other step does.
    runs = "\n".join(
        step.run or "" for step in composing[0].steps if step.if_ != SKIPPED_ON_COMPOSE
    )
    return tuple(command for command in DEPLOYING if command in runs)


def _declared(record: str) -> bool:
    """Whether contracts/evidence-queries.toml declares the record; False when it is unreadable."""
    try:
        return any(one.name == record for one in load_queries().records)
    except (OSError, ValueError):
        return False


def _parse(args: list[str]) -> tuple[str, str, tuple[str, ...], tuple[int, ...]] | None:
    """The record, its commit, compose's own options, and the trailing run ids."""
    if len(args) < 3:
        return None
    rest = args[2:]
    cut = len(rest)
    while cut > 0 and rest[cut - 1].isdigit():
        cut -= 1
    return args[0], args[1], tuple(rest[:cut]), tuple(int(one) for one in rest[cut:])


def _dispatch(request: EvidenceRequest) -> list[str]:
    """deploy.yml dispatched on main with the record to compose and its runs, naming its run."""
    path = f"repos/{{owner}}/{{repo}}/actions/workflows/{Path(WORKFLOW).name}/dispatches"
    compose = " ".join((request.record, request.commit, *request.options))
    runs = " ".join(str(one) for one in request.runs)
    return [
        "api",
        "-X",
        "POST",
        path,
        "-f",
        f"ref={REF}",
        "-f",
        f"inputs[compose]={compose}",
        "-f",
        f"inputs[runs]={runs}",
        "-F",
        "return_run_details=true",
    ]


def _copied(fetched: Path, into: Path) -> tuple[str, ...]:
    """Every record the artifact holds, copied under evidence/ at its own relative path."""
    kept: list[str] = []
    for found in sorted(fetched.rglob("*.json")):
        relative = found.relative_to(fetched)
        target = into / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(found, target)
        kept.append(str(EVIDENCE / relative))
    return tuple(kept)


def main(
    argv: Sequence[str] | None = None,
    *,
    gh: Gh = _gh,
    root: Path = ROOT,
    declared: Declared = _declared,
    sleep: Callable[[float], None] = time.sleep,
    deploying: Deploying = _deploying,
) -> int:
    """evidence:ci <record> <commit> [options] <run_id>... -- compose as CI, then fetch it."""
    parsed = _parse(list(sys.argv[1:] if argv is None else argv))
    if parsed is None:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    record, commit, options, runs = parsed
    head = _head(gh)
    request = EvidenceRequest(
        record=record,
        commit=commit,
        options=options,
        runs=runs,
        declared=declared(record),
        ref=REF,
        head=head,
        workflow=WORKFLOW,
        triggers=_triggers(),
        gate=None if head is None else _gate(gh, head),
        deploying=deploying(),
    )
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "evidence_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    made = _run_id(*gh(_dispatch(request)))
    sent = {**observed, "run": made}
    if made is None:
        reason = f"GitHub named no run for the {WORKFLOW} dispatch of {record}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "dispatch_unnamed", reason, sent))
    seen = _follow(gh, made, sleep)
    followed = {**sent, "workflow_run": None if seen is None else seen.model_dump(mode="json")}
    if not _succeeded(seen):
        ended = "did not complete" if seen is None else f"ended {seen.conclusion}"
        reason = f"{WORKFLOW} run {made} {ended}: nothing was composed to fetch"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "compose_failed", reason, followed))
    fetched = root / ".artifacts" / "evidence" / str(made)
    pulled, said = gh(["run", "download", str(made), "--name", ARTIFACT, "--dir", str(fetched)])
    if pulled != 0:
        reason = f"the {ARTIFACT} artifact of run {made} could not be downloaded: {said.strip()}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "fetch_failed", reason, followed))
    kept = _copied(fetched, root / EVIDENCE)
    done = {**followed, "fetched": list(kept)}
    message = f"{record} composed as the CI principal in {WORKFLOW} run {made}: {len(kept)} file(s)"
    return enforce(announce(COMMAND, decision, "evidence_fetched", message, done))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
