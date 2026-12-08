# scripts/release_verify.py
"""release:verify -- a release re-run from a clean checkout of its tag, on Databricks (D.281).

PORTED FROM cs1090a-data-science's hw:verify (DS.24). An export cannot show that a release runs
from only what its tag holds: in the working tree an untracked file can stand in for a tracked
one, and nothing is left as evidence. So the tag is resolved first, its commit checked out as a
detached scratch worktree, that tree's own lock synced, and the release's job run from there.
Only a verified run is recorded, as evidence in .artifacts/verifications/<tag>.json (D.379).

ADAPTED TO DATABRICKS (D.378). Nothing is deployed or run: a tag's bundle deployed into dev
reads every resource added since the tag as a deletion, and a tag cannot be pointed at an
isolated deployment without editing it. So the tag's bundle is validated read-only, the job key
must be one it declares, and the run the release recorded in the tag (its Job run line) is
re-read: verified means that run's documented result_state is SUCCESS and its export passes the
release's own checks. THE HONEST LIMITS: the notebook is not re-executed, and cell outputs are
not compared, since Databricks keeps them only in an undocumented model inside the export.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field, JsonValue, ValidationError

from bounded import BoundedResult, Exited, LaunchFailed, Signaled, TimedOut, run
from command_outcome import CommandOutcome, announce
from contract_base import Contract, Reading
from gitenv import git
from library_errors import PreconditionError
from spine import decide, enforce, evaluate, reasons, refusal_code
from verify_export import MINIMUM_EXPORT_BYTES, ExportResponse
from worktree_fill import add_filled, unprovisioned

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "release:verify"
SUBJECT = "verify"
POLICY = ROOT / "policies" / "runs" / "release_verify"
ENTRYPOINT = "data.runs.release_verify.deny"
SCRATCH = Path(".artifacts") / "verify"
RECORDS = Path(".artifacts") / "verifications"
TARGET = "dev"
CLI_DEADLINE = 3600.0
# A FAILED STEP SAYS WHY IN ITS OWN WORDS (D.377): stderr's last lines, bounded so a long trace
# cannot swamp the refusal.
SAID_LINES = 3
SAID_CHARACTERS = 500
USAGE = "usage: release:verify <job> <tag>"
SYNC = ("uv", "sync", "--frozen")
VALIDATE = ("databricks", "bundle", "validate", "--strict", "-t", TARGET, "--output", "json")
# release writes "Job run: <id>" into every tag's message (scripts/release.py).
RECORDED = re.compile(r"^Job run: (\d+)$", re.MULTILINE)

Cli = Callable[[list[str], Path], BoundedResult]


class _State(Reading):
    result_state: str = ""


class _GotRun(Reading):
    """What jobs get-run says of the recorded run."""

    run_id: int = 0
    state: _State = _State()


class _Resources(Reading):
    jobs: dict[str, JsonValue] = Field(default_factory=dict)


class _Validated(Reading):
    """What bundle validate --output json says the tag's bundle declares."""

    resources: _Resources = _Resources()


class VerifyEvidence(Contract):
    """release-verify/v1: what a re-run of a tag showed: facts only, judged by the policy."""

    CONTRACT_ID: ClassVar[str] = "release-verify/v1"

    contract: Literal["release-verify/v1"] = "release-verify/v1"
    job: str
    tag: str
    resolved: bool
    commit: str
    ran: bool
    failed_step: str
    detail: str
    run_id: int
    result_state: str
    notebook_views: int
    export_bytes: int
    minimum_bytes: int


class VerifyRecord(Contract):
    """verification/v1: the committed evidence that a release ran from its tag."""

    CONTRACT_ID: ClassVar[str] = "verification/v1"

    contract: Literal["verification/v1"] = "verification/v1"
    verified: bool
    evidence: VerifyEvidence


def run_cli(args: list[str], cwd: Path) -> BoundedResult:
    """uv or the Databricks CLI through the bounded runner: a deadline and a typed ending."""
    return run(args, deadline=CLI_DEADLINE, cwd=cwd)


def _succeeded(result: BoundedResult) -> bool:
    return isinstance(result.termination, Exited) and result.termination.code == 0


def _said(result: BoundedResult) -> str:
    """Why a step failed, in its own words: stderr's last lines, or else how it ended."""
    lines = [line.strip() for line in result.stderr.splitlines() if line.strip()]
    if lines:
        return " / ".join(lines[-SAID_LINES:])[:SAID_CHARACTERS]
    ended = result.termination
    if isinstance(ended, TimedOut):
        return f"timed out after {ended.deadline_seconds:.0f} seconds"
    if isinstance(ended, LaunchFailed):
        return f"{ended.program} could not start: {ended.reason}"
    if isinstance(ended, Signaled):
        return f"ended by {ended.name}"
    return f"exit {ended.code} with nothing on stderr"


def _evidence(
    job: str,
    tag: str,
    commit: str,
    *,
    ran: bool = False,
    failed_step: str = "",
    detail: str = "",
    run_id: int = 0,
    result_state: str = "",
    notebook_views: int = 0,
    export_bytes: int = 0,
) -> VerifyEvidence:
    return VerifyEvidence(
        job=job,
        tag=tag,
        resolved=bool(commit),
        commit=commit,
        ran=ran,
        failed_step=failed_step,
        detail=detail,
        run_id=run_id,
        result_state=result_state,
        notebook_views=notebook_views,
        export_bytes=export_bytes,
        minimum_bytes=MINIMUM_EXPORT_BYTES,
    )


def _resolve(root: Path, tag: str) -> str:
    """The tag's commit, or nothing: asked before any tree or workspace is touched."""
    done = git(
        "rev-parse",
        "--verify",
        "--quiet",
        "--end-of-options",
        f"{tag}^{{commit}}",
        cwd=root,
    )
    return done.stdout.strip() if done.returncode == 0 else ""


@contextmanager
def _checkout(root: Path, tag: str, commit: str) -> Iterator[Path]:
    """The tag's commit as a detached scratch worktree, removed whatever happens inside."""
    tree = root / SCRATCH / tag
    tree.parent.mkdir(parents=True, exist_ok=True)
    # FILLED, NEVER CHECKED OUT (D.500): the tree needs nothing before its files, and a checkout's
    # reset would run the reference-transaction hook inside it first.
    failure = add_filled(root, tree, None, commit, unprovisioned)
    if failure is not None:
        git("worktree", "remove", "--force", str(tree), cwd=root)
        raise OSError(failure)
    try:
        yield tree
    finally:
        git("worktree", "remove", str(tree), cwd=root)


def _recorded_run(root: Path, tag: str) -> int:
    """The run the release recorded in its tag's message, or 0 when it names none."""
    done = git("for-each-ref", "--format=%(contents)", f"refs/tags/{tag}", cwd=root)
    found = RECORDED.search(done.stdout) if done.returncode == 0 else None
    return int(found.group(1)) if found else 0


def _reproduce(
    root: Path, job: str, tag: str, commit: str, run_id: int, cli: Cli
) -> VerifyEvidence:
    """Check the tag out, sync its lock, validate its bundle, re-read its recorded run."""
    try:
        with _checkout(root, tag, commit) as tree:
            synced = cli(list(SYNC), tree)
            if not _succeeded(synced):
                said = _said(synced)
                return _evidence(job, tag, commit, ran=True, failed_step="sync", detail=said)
            validated = cli(list(VALIDATE), tree)
            if not _succeeded(validated):
                said = _said(validated)
                return _evidence(job, tag, commit, ran=True, failed_step="validate", detail=said)
            try:
                declared = _Validated.model_validate_json(validated.stdout).resources.jobs
            except ValidationError:
                said = _said(validated)
                return _evidence(job, tag, commit, ran=True, failed_step="validate", detail=said)
            if job not in declared:
                named = ", ".join(sorted(declared)) or "none"
                return _evidence(job, tag, commit, ran=True, failed_step="job", detail=named)
            got = cli(["databricks", "jobs", "get-run", str(run_id), "--output", "json"], tree)
            try:
                state = _GotRun.model_validate_json(got.stdout).state.result_state
            except ValidationError:
                said = _said(got)
                return _evidence(job, tag, commit, ran=True, failed_step="run", detail=said)
            if state != "SUCCESS":
                return _evidence(job, tag, commit, ran=True, run_id=run_id, result_state=state)
            path = f"/api/2.2/jobs/runs/export?run_id={run_id}"
            fetched = cli(["databricks", "api", "get", path], tree)
            try:
                views = ExportResponse.model_validate_json(fetched.stdout).notebooks
            except ValidationError:
                said = _said(fetched)
                return _evidence(job, tag, commit, ran=True, failed_step="export", detail=said)
            size = len(views[0].content.encode("utf-8")) if views else 0
            return _evidence(
                job,
                tag,
                commit,
                ran=True,
                run_id=run_id,
                result_state=state,
                notebook_views=len(views),
                export_bytes=size,
            )
    except OSError as error:
        return _evidence(job, tag, commit, ran=True, failed_step="checkout", detail=str(error))


LEGACY = Path("verifications")


class LegacyRecordDiffersError(PreconditionError):
    """A record at verifications/ whose name RECORDS already holds with other bytes (D.456)."""


def migrate_legacy(root: Path) -> list[str]:
    """Records a run before D.379 left at verifications/, moved into RECORDS (D.456).

    A record already in RECORDS with other bytes is never overwritten: the move is refused, naming
    both, and nothing moves. A record already there with the same bytes is only removed here.
    """
    old = root / LEGACY
    if not old.is_dir():
        return []
    pairs = [(found, root / RECORDS / found.name) for found in sorted(old.glob("*.json"))]
    clashes = [
        f"{found} differs from {kept}"
        for found, kept in pairs
        if kept.exists() and kept.read_bytes() != found.read_bytes()
    ]
    if clashes:
        raise LegacyRecordDiffersError(
            "; ".join(clashes),
            remediation="keep the right record in .artifacts/verifications, then run again",
        )
    (root / RECORDS).mkdir(parents=True, exist_ok=True)
    for found, kept in pairs:
        if not kept.exists():
            kept.write_bytes(found.read_bytes())
        found.unlink()
    if not any(old.iterdir()):
        old.rmdir()
    return [str(kept) for _, kept in pairs]


def _usage(args: list[str]) -> int:
    refused = CommandOutcome.model_validate(
        {
            "command": COMMAND,
            "outcome": "refused",
            "code": "usage",
            "message": f"{USAGE}  (got {args})",
            "data": {},
        }
    )
    print(refused.model_dump_json(indent=2))
    return refused.exit_code


def main(argv: Sequence[str] | None = None, root: Path = ROOT, cli: Cli = run_cli) -> int:
    """release:verify <job> <tag>: resolved, checked out, validated, re-read, judged, recorded."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2 or args[0].startswith("-") or args[1].startswith("-"):
        return _usage(args)
    job, tag = args
    try:
        migrate_legacy(root)
    except LegacyRecordDiffersError as differs:
        refused = CommandOutcome.model_validate(
            {
                "command": COMMAND,
                "outcome": "refused",
                "code": "legacy_record_differs",
                "message": str(differs),
                "data": {},
            }
        )
        print(refused.model_dump_json(indent=2))
        return refused.exit_code
    commit = _resolve(root, tag)
    run_id = _recorded_run(root, tag) if commit else 0
    if not commit:
        observed = _evidence(job, tag, commit)
    elif not run_id:
        observed = _evidence(job, tag, commit, ran=True, failed_step="record")
    else:
        observed = _reproduce(root, job, tag, commit, run_id, cli)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data: dict[str, JsonValue] = {"evidence": observed.model_dump(mode="json")}
    if decision.action != "proceed":
        code = refusal_code(decision, "verify_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    record = root / RECORDS / f"{tag}.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    document = VerifyRecord(verified=True, evidence=observed).model_dump_json(indent=2)
    record.write_text(document + "\n", encoding="utf-8")
    message = f"{tag} verified at {commit[:12]}: its bundle validates, run {observed.run_id} holds"
    data["record"] = str(record)
    return enforce(announce(COMMAND, decision, "release_verified", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
