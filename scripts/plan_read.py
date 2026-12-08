# scripts/plan_read.py
"""plan:read reads a plan step from the plan on GitHub, never from the checkout (D.505).

Each project reads its steps back from its own GitHub repository, named by its identity, so
what is built is what was planned on the remote, not a local copy. context/plan.toml is
fetched at develop through GitHub's versioned contents API, by gh at the bounded runner; its
body is verified against the blob sha GitHub names (SHA-1 over "blob", its size, a NUL byte
and the bytes, as git hash-object computes it), then plan_step parses it. Each stage runs
only when the one before succeeded, and runs.plan_read decides.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field, JsonValue, PositiveInt, ValidationError

from bounded import Exited, run
from command_outcome import announce
from contract_base import Contract, Reading
from plan_step import PLAN, PlanStepView, view_of
from project_identity import load
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "plan:read"
SUBJECT = "plan_read"
ENTRYPOINT = "data.runs.plan_read.deny"
POLICY = ROOT / "policies" / "runs" / "plan_read"
USAGE = "usage: mise run run plan:read <id>, e.g. D.12"
REF = "develop"
GH_DEADLINE = 60.0
API_VERSION = "2026-03-10"
TOOLCHAIN = ROOT / "contracts" / "bootstrap-toolchain.json"
GITHUB = "https://github.com/"
VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")
CODES = {
    "ERR_PLAN_READ_GH_BELOW_FLOOR": "gh_below_floor",
    "ERR_PLAN_READ_REMOTE_UNREACHABLE": "remote_unreachable",
    "ERR_PLAN_READ_BLOB_MISMATCH": "blob_mismatch",
    "ERR_PLAN_READ_STEP_UNKNOWN": "step_unknown",
}

__all__ = ["ROOT", "main", "run"]


class _Tool(Reading):
    version: str


class _Toolchain(Reading):
    tools: dict[str, _Tool]


class GitHubContent(Reading):
    """A file as GitHub's contents API returns it: the fields read here, the rest ignored."""

    type: str
    encoding: str
    size: int
    sha: str
    content: str


class PlanReadEvidence(Contract):
    """plan-read-evidence/v1: what was observed reading one step from GitHub's plan."""

    CONTRACT_ID: ClassVar[str] = "plan-read-evidence/v1"

    contract: Literal["plan-read-evidence/v1"] = "plan-read-evidence/v1"
    step_id: str
    repository: str
    ref: str
    gh_version: str
    gh_floor: str
    gh_meets_floor: bool
    reachable: bool
    blob_sha: str
    blob_matches: bool
    step_found: bool


class PlanReadView(Contract):
    """plan-read/v1: one step as GitHub's plan holds it, and the blob it was read from."""

    CONTRACT_ID: ClassVar[str] = "plan-read/v1"

    contract: Literal["plan-read/v1"] = "plan-read/v1"
    repository: str
    ref: str
    path: str
    blob_sha: str
    first_line: PositiveInt
    last_line: PositiveInt
    step: dict[str, JsonValue]
    block: tuple[str, ...] = Field(min_length=2)


def _parts(text: str) -> tuple[int, ...]:
    found = VERSION.search(text)
    return tuple(int(part) for part in found.groups()) if found else ()


def _floor() -> str:
    """The gh this platform pins for a machine without Nix; an older one is not trusted."""
    pinned = _Toolchain.model_validate_json(TOOLCHAIN.read_text(encoding="utf-8"))
    return pinned.tools["gh"].version


def blob_sha(body: bytes) -> str:
    """Git's blob identity: SHA-1 over "blob", the size, a NUL byte, then the bytes."""
    header = b"blob " + str(len(body)).encode("ascii") + bytes(1)
    return hashlib.sha1(header + body, usedforsecurity=False).hexdigest()


def _gh(*args: str) -> tuple[bool, str]:
    """gh at the bounded runner: whether it exited 0 within its deadline, and its stdout."""
    done = run(["gh", *args], deadline=GH_DEADLINE, cwd=ROOT)
    ended = isinstance(done.termination, Exited) and done.termination.code == 0
    return ended, done.stdout


def _fetched(repository: str) -> GitHubContent | None:
    """context/plan.toml at develop, as GitHub holds it; None when GitHub did not answer."""
    path = f"repos/{repository}/contents/{PLAN.as_posix()}?ref={REF}"
    reached, out = _gh("api", "-H", f"X-GitHub-Api-Version: {API_VERSION}", path)
    if not reached:
        return None
    try:
        return GitHubContent.model_validate_json(out)
    except ValidationError:
        return None


def _decoded(content: GitHubContent | None) -> bytes | None:
    if content is None or content.encoding != "base64":
        return None
    try:
        return base64.b64decode(content.content)
    except binascii.Error:
        return None


def _viewed(body: bytes, step_id: str) -> PlanStepView | None:
    try:
        return view_of(body.decode("utf-8"), step_id)
    except LookupError:
        return None


def observe(root: Path, step_id: str) -> tuple[PlanReadEvidence, PlanReadView | None]:
    """Each stage in order, each only when the stage before it succeeded."""
    repository = load(root).repository.removeprefix(GITHUB)
    floor = _floor()
    probed, out = _gh("--version")
    seen = _parts(out) if probed else ()
    meets = bool(seen) and seen >= _parts(floor)
    content = _fetched(repository) if meets else None
    body = _decoded(content)
    matches = (
        content is not None
        and body is not None
        and len(body) == content.size
        and blob_sha(body) == content.sha
    )
    found = _viewed(body, step_id) if matches and body is not None else None
    evidence = PlanReadEvidence(
        step_id=step_id,
        repository=repository,
        ref=REF,
        gh_version=".".join(str(part) for part in seen),
        gh_floor=floor,
        gh_meets_floor=meets,
        reachable=content is not None,
        blob_sha=content.sha if content is not None else "",
        blob_matches=matches,
        step_found=found is not None,
    )
    if found is None or content is None:
        return evidence, None
    view = PlanReadView(
        repository=repository,
        ref=REF,
        path=PLAN.as_posix(),
        blob_sha=content.sha,
        first_line=found.first_line,
        last_line=found.last_line,
        step=found.step,
        block=found.block,
    )
    return evidence, view


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    """plan:read <id> -- the step as GitHub's plan holds it, or a refusal; never the checkout."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    evidence, view = observe(root, args[0])
    found = evaluate(evidence, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    observed = evidence.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, CODES.get(decision.reason_code, "plan_read_refused"))
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    if view is None:
        reason = "the policy passed a step that was not read"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "step_unread", reason, observed))
    message = f"{args[0]}: lines {view.first_line}-{view.last_line} of {view.path} at {view.ref}"
    return enforce(announce(COMMAND, decision, "step_read", message, view.model_dump(mode="json")))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
