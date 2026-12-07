# scripts/ci_report.py
"""ci:report <number> -- the gate report a pull request's CI run kept, slowest first (D.366).

WHY THIS EXISTS. D.363's ci.yml keeps `check --report` as the check-report artifact on every
run, but pr:logs reads failed runs only, so a passing run's per-gate times had no governed
reader, and a slow gate in CI could only be guessed at.

BY RUN ID, NEVER "LATEST". gh run download takes the latest artifact by default, and artifacts
can be deleted or overwritten, so the run is chosen first, from the pull request's head commit,
and its artifact is downloaded by that run's id.

LISTED BEFORE DOWNLOADED. Whether the run kept check-report is read from the run's artifact
list, as data. A failed download alone cannot say whether the artifact is absent or gh failed,
short of reading its prose; an expired artifact counts as not kept.

EVERY gh CALL IS RECORDED, NEVER RAISED. Each call's arguments and exit code are evidence; a
non-zero exit ends the reading, and the policy refuses it, naming the call and its code.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field, TypeAdapter, ValidationError

from artifacts_path import observe as evidence_folder
from check_all import GateReport, GateRun
from command_outcome import announce
from contract_base import Contract, Reading
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "ci:report"
SUBJECT = "ci_report"
POLICY = ROOT / "policies" / "runs" / "ci_report"
ENTRYPOINT = "data.runs.ci_report.deny"
ARTIFACT = "check-report"
REPORT_FILE = "check-report.json"
WORKFLOW = "ci.yml"
# THE JOB ci.yml RUNS check IN (D.368): its steps say where the rest of a run's time goes.
GATE_JOB = "quality gate"
# THE SHELL'S OWN "COMMAND NOT FOUND": a missing gh is evidence, never a crash.
NOT_FOUND = 127

Gh = Callable[[Sequence[str]], tuple[int, str]]


class GhCall(Contract):
    """One gh call: its arguments and how it exited."""

    args: tuple[str, ...]
    exit_code: int


class CiReport(Contract):
    """ci-report/v1: what gh answered for one pull request's CI run, and the report it kept."""

    CONTRACT_ID: ClassVar[str] = "ci-report/v1"

    contract: Literal["ci-report/v1"] = "ci-report/v1"
    request: str
    number: int | None
    calls: tuple[GhCall, ...]
    head_sha: str | None = None
    run_id: int | None = None
    run_url: str | None = None
    artifact_kept: bool | None = None
    readable: bool | None = None
    report: GateReport | None = None
    # D.368, additive: whether the run's jobs held the gate job, and its timed steps.
    gate_job_found: bool | None = None
    steps: tuple[StepTime, ...] = ()


class StepTime(Contract):
    """One step of the gate job and how long it took."""

    name: str
    number: int
    seconds: float


class GateTime(Contract):
    """One gate's outcome and time, as ci:report lists it."""

    name: str
    state: str
    seconds: float


class CiReportRead(Contract):
    """What ci:report announces once a report is read: the run, where it was kept, its gates."""

    pr: int
    run_id: int
    run_url: str
    kept_at: str
    gates: tuple[GateTime, ...]
    steps: tuple[StepTime, ...]


class _Head(Reading):
    head_ref_oid: str = Field(alias="headRefOid")


class _Run(Reading):
    database_id: int = Field(alias="databaseId")
    url: str


class _Artifact(Reading):
    name: str
    expired: bool = False


class _Artifacts(Reading):
    artifacts: tuple[_Artifact, ...] = ()


class _Step(Reading):
    name: str
    number: int
    started_at: datetime | None = None
    completed_at: datetime | None = None


class _Job(Reading):
    name: str
    steps: tuple[_Step, ...] = ()


class _Jobs(Reading):
    jobs: tuple[_Job, ...] = ()


def _seconds(step: _Step) -> float | None:
    """A step's duration, or None when GitHub recorded no start or finish (skipped, unfinished)."""
    if step.started_at is None or step.completed_at is None:
        return None
    return (step.completed_at - step.started_at).total_seconds()


_RUNS = TypeAdapter(tuple[_Run, ...])


def _gh(args: Sequence[str]) -> tuple[int, str]:
    try:
        result = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    except OSError:
        return NOT_FOUND, ""
    return result.returncode, result.stdout


def observe(argv: Sequence[str], gh: Gh, scratch: Path) -> CiReport:
    """Ask gh, call by call, for the PR's head, its run, the run's artifacts and the report."""
    request = " ".join(argv)
    text = argv[0] if len(argv) == 1 else ""
    number = int(text) if text.isascii() and text.isdigit() and int(text) > 0 else None
    calls: list[GhCall] = []
    gate_found: bool | None = None
    gate_steps: tuple[StepTime, ...] = ()

    def ask(*args: str) -> str | None:
        code, out = gh(args)
        calls.append(GhCall(args=args, exit_code=code))
        return out if code == 0 else None

    def seen(
        sha: str | None = None,
        run: _Run | None = None,
        kept: bool | None = None,
        readable: bool | None = None,
        report: GateReport | None = None,
    ) -> CiReport:
        return CiReport(
            request=request,
            number=number,
            calls=tuple(calls),
            head_sha=sha,
            run_id=None if run is None else run.database_id,
            run_url=None if run is None else run.url,
            artifact_kept=kept,
            readable=readable,
            report=report,
            gate_job_found=gate_found,
            steps=gate_steps,
        )

    if number is None:
        return seen()
    head = ask("pr", "view", str(number), "--json", "headRefOid")
    if head is None:
        return seen()
    sha = _Head.model_validate_json(head).head_ref_oid
    listed = ask(
        "run",
        "list",
        "--commit",
        sha,
        "--workflow",
        WORKFLOW,
        "--status",
        "completed",
        "--limit",
        "1",
        "--json",
        "databaseId,url",
    )
    runs = () if listed is None else _RUNS.validate_json(listed)
    if not runs:
        return seen(sha)
    run = runs[0]
    listed_jobs = ask("api", f"repos/{{owner}}/{{repo}}/actions/runs/{run.database_id}/jobs")
    if listed_jobs is None:
        return seen(sha, run)
    jobs = _Jobs.model_validate_json(listed_jobs).jobs
    gate = next((job for job in jobs if job.name == GATE_JOB), None)
    if gate is None:
        gate_found = False
        return seen(sha, run)
    gate_found = True
    timed = ((step, _seconds(step)) for step in gate.steps)
    gate_steps = tuple(
        StepTime(name=step.name, number=step.number, seconds=seconds)
        for step, seconds in timed
        if seconds is not None
    )
    found = ask("api", f"repos/{{owner}}/{{repo}}/actions/runs/{run.database_id}/artifacts")
    if found is None:
        return seen(sha, run)
    named = _Artifacts.model_validate_json(found).artifacts
    kept = any(artifact.name == ARTIFACT and not artifact.expired for artifact in named)
    if not kept:
        return seen(sha, run, kept=False)
    if ask("run", "download", str(run.database_id), "-n", ARTIFACT, "-D", str(scratch)) is None:
        return seen(sha, run, kept=True)
    try:
        report = GateReport.model_validate_json((scratch / REPORT_FILE).read_text(encoding="utf-8"))
    except (OSError, ValidationError):
        return seen(sha, run, kept=True, readable=False)
    return seen(sha, run, kept=True, readable=True, report=report)


def slowest(observed: CiReport) -> tuple[GateRun, ...]:
    """The report's gates, slowest first: the question is which gates take the time."""
    gates = () if observed.report is None else observed.report.gates
    return tuple(sorted(gates, key=lambda gate: gate.duration_seconds, reverse=True))


def slowest_steps(observed: CiReport) -> tuple[StepTime, ...]:
    """The gate job's steps, slowest first: where a CI run spends the time check does not."""
    return tuple(sorted(observed.steps, key=lambda step: -step.seconds))


def _evidence_root() -> Path:
    """The main checkout's .artifacts, which outlives worktrees, else this checkout's own."""
    folder = evidence_folder(ROOT)
    return Path(folder.path) if folder.answer == "checkout" else ROOT / ".artifacts"


def _keep(report: GateReport, run_id: int, root: Path) -> Path:
    """Keep the report as evidence under root, one file per run."""
    target = root / "ci-reports" / f"{run_id}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return target


def main(argv: Sequence[str] | None = None, gh: Gh = _gh, keep: Path | None = None) -> int:
    """ci:report <number>: the run's gate report, slowest gate first, or why it was not read.

    gh and keep are the command's two effects, passed in so its whole run is proven (D.367).
    """
    with tempfile.TemporaryDirectory() as scratch:
        observed = observe(sys.argv[1:] if argv is None else argv, gh, Path(scratch))
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed" or observed.report is None or observed.run_id is None:
        code = refusal_code(decision, "ci_report_refused")
        data = observed.model_dump(mode="json")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    kept = _keep(observed.report, observed.run_id, _evidence_root() if keep is None else keep)
    gates = tuple(
        GateTime(name=gate.name, state=gate.state, seconds=gate.duration_seconds)
        for gate in slowest(observed)
    )
    read = CiReportRead(
        pr=observed.number or 0,
        run_id=observed.run_id,
        run_url=observed.run_url or "",
        kept_at=str(kept),
        gates=gates,
        steps=slowest_steps(observed),
    )
    message = f"run {observed.run_id}: {len(gates)} gate(s), slowest first, kept at {kept}"
    # JSON MODE (D.367): a plain dump keeps tuples, which announce refuses as not JSON.
    data = read.model_dump(mode="json")
    return enforce(announce(COMMAND, decision, "ci_report_read", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
