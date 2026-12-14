"""Decide each step's status by policy, from facts observed on the integration branch.

THE PAIR. This module observes: what holds on the ref, as plan-facts/v1.
policies/plan decides each step's state. plan-status/v1 validates the decision
on its way back, because OPA's output crosses a boundary like any other.

OBSERVED ON THE REF, NEVER THE DISK. An uncommitted file must not make a step
look done, so paths, tasks and test functions are read from the ref itself.

A PROOF IS A DEFINED TEST. The source this is ported from checked only that the
test FILE was in the tree, though its own comment promised the named function;
a renamed test went on reading as proof. Here the function must be defined.

UNOBSERVED IS NOT ABSENT. Merged pull requests come from GitHub, which tests and
offline gates cannot reach; unless a reader is passed in, that kind is recorded
as blind, and the policy leaves such a step unknown rather than undone.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from pydantic import Field, JsonValue, RootModel

from command_outcome import CommandOutcome
from contract_base import Reading, from_document
from gitenv import git
from library_errors import ToolFailedError
from opa import query
from plan_files import load
from plan_models import Facts, Kind, PlanFacts, PlanObservation, PlanStatus, ProjectPlan
from plan_render import render

ROOT = Path(__file__).resolve().parent.parent
POLICIES = ROOT / "policies"
RECORDS = ROOT / ".artifacts" / "plan-status"
BASE_REFS = frozenset(
    {"HEAD", "origin/HEAD", "origin", "main", "origin/main", "develop", "origin/develop"}
)
# GITHUB'S OWN GATEWAY ERRORS ARE TRANSIENT (F.204): a read that failed with one is read again,
# with exponential backoff, up to ATTEMPTS reads. Only reads are retried, never a write, and any
# other failure stops the read at once. One caller, so no jitter is needed to spread a herd.
TRANSIENT = re.compile(r"HTTP (?:500|502|503|504)\b")
ATTEMPTS = 4
BACKOFF_SECONDS = 2.0
MERGED = ["pr", "list", "--state", "merged", "--limit", "1000", "--json", "number"]

Gh = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


class _MiseTasks(Reading):
    tasks: dict[str, JsonValue] = Field(default_factory=dict)


class _Pr(Reading):
    number: int


class _MergedPrs(RootModel[tuple[_Pr, ...]]):
    """gh pr list answers with a top-level array."""


def defined_tests(path: str, source: str) -> set[str]:
    """Every module-level test function a file defines, as path::name."""
    tree = ast.parse(source)
    return {
        f"{path}::{node.name}"
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith("test")
    }


def _lines(root: Path, *args: str) -> list[str]:
    result = git(*args, cwd=root)
    if result.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return [line for line in result.stdout.splitlines() if line]


def _show(root: Path, ref: str, path: str) -> str | None:
    shown = git("show", "--end-of-options", f"{ref}:{path}", cwd=root)
    return shown.stdout if shown.returncode == 0 else None


def _gh(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=False)


def merged_prs_from_github(
    gh: Gh = _gh, sleep: Callable[[float], None] = time.sleep
) -> frozenset[int]:
    """Every merged pull request, read through a model of what gh answers, past gateway errors."""
    result = gh(MERGED)
    for attempt in range(1, ATTEMPTS):
        if result.returncode == 0 or not TRANSIENT.search(result.stderr):
            break
        sleep(BACKOFF_SECONDS * 2 ** (attempt - 1))
        result = gh(MERGED)
    if result.returncode != 0:
        raise SystemExit(f"gh pr list failed: {result.stderr.strip()}")
    return frozenset(pr.number for pr in _MergedPrs.model_validate_json(result.stdout).root)


def gather(
    root: Path, ref: str, *, merged_prs: Callable[[], frozenset[int]] | None = None
) -> PlanFacts:
    """Observe the evidence ON THE REF, and pair it with the plan's own steps."""
    paths = _lines(root, "ls-tree", "-r", "--name-only", "--end-of-options", ref)
    mise = _show(root, ref, "mise.toml")
    tasks = tuple(_MiseTasks.model_validate(tomllib.loads(mise)).tasks) if mise else ()
    proofs: set[str] = set()
    for path in paths:
        name = Path(path).name
        if path.startswith("tests/") and name.startswith("test_") and name.endswith(".py"):
            source = _show(root, ref, path)
            if source is not None:
                proofs |= defined_tests(path, source)
    # COUNTED FROM THE ID IT WAS LISTED AT (D.283): a branch deleted mid-read still counts.
    listing = _lines(
        root,
        "for-each-ref",
        "--format=%(objectname) %(refname:short)",
        "refs/heads",
        "refs/remotes/origin",
    )
    with_work = tuple(
        name.removeprefix("origin/")
        for tip, name in (line.split(" ", 1) for line in listing)
        if name not in BASE_REFS
        and int(_lines(root, "rev-list", "--count", "--end-of-options", f"{ref}..{tip}")[0]) > 0
    )
    blind: tuple[Kind, ...] = () if merged_prs is not None else ("pr",)
    facts = Facts(
        ref=ref,
        paths=tuple(paths),
        tasks=tasks,
        merged_prs=tuple(sorted(merged_prs())) if merged_prs is not None else (),
        tags=tuple(_lines(root, "tag", "--list")),
        proofs=tuple(sorted(proofs)),
        branches_with_work=tuple(sorted(set(with_work))),
        blind=blind,
    )
    plan, _, _ = load(root)
    return PlanFacts(facts=facts, steps=plan.steps)


def ref_plan(root: Path, ref: str) -> ProjectPlan:
    """The plan as committed on ref (F.227): what plan:status counts, never the checkout's file.

    gather() pairs the ref's evidence with the checkout's steps on purpose: the gates judge a
    branch's own plan against develop's evidence. Only the reported count must be the ref's.
    """
    text = _show(root, ref, "context/plan.toml")
    return from_document(ProjectPlan, tomllib.loads(text)) if text is not None else load(root)[0]


def status_on(
    root: Path, ref: str, *, merged_prs: Callable[[], frozenset[int]] | None = None
) -> tuple[ProjectPlan, PlanStatus]:
    """The ref's own steps decided over the ref's evidence: what plan:status reports (F.227)."""
    plan = ref_plan(root, ref)
    gathered = gather(root, ref, merged_prs=merged_prs)
    return plan, decide(PlanFacts(facts=gathered.facts, steps=plan.steps))


def _query(entrypoint: str, payload: dict[str, JsonValue]) -> JsonValue:
    return query(entrypoint, dict(payload))


def decide(observed: PlanFacts) -> PlanStatus:
    """The policy's decision for every step, validated as plan-status/v1."""
    decided = _query("data.plan.status", {"plan_facts": observed.model_dump(mode="json")})
    return from_document(PlanStatus, {"ref": observed.facts.ref, "steps": decided})


def _status_at(root: Path, ref: str) -> PlanStatus:
    """The plan policy's own decision at a ref: the judgement plan:status makes."""
    return decide(gather(root, ref))


def _merge_base(root: Path, base: str, head: str) -> str:
    """Where the head forked from the base: what its own changes are measured against."""
    found = git("merge-base", "--end-of-options", base, head, cwd=root)
    if found.returncode != 0:
        raise ToolFailedError(
            f"git merge-base {base} {head} failed: {found.stderr.strip()}",
            remediation="Fetch origin so the base exists, then run again.",
            tool="git",
        )
    return found.stdout.strip()


def lost_evidence(
    root: Path = ROOT,
    base: str = "origin/develop",
    head: str = "HEAD",
    *,
    status_at: Callable[[Path, str], PlanStatus] = _status_at,
    fork: Callable[[Path, str, str], str] = _merge_base,
) -> tuple[str, ...]:
    """Steps done where the head forked from the base, and not done on the head (D.81).

    D.78 moved seven steps' policies. Judged on origin/develop, its pull request read clean
    and develop failed once merged. Measured from the fork point, a branch merely behind its
    base loses nothing, and a branch that removes a finished step's evidence is refused.
    """

    def done(ref: str) -> set[str]:
        decided = status_at(root, ref).steps
        return {step for step, status in decided.items() if status.state == "done"}

    fork_ref = fork(root, base, head)
    return tuple(sorted(done(fork_ref) - done(head)))


def record(records: Path, ref: str, commit: str, status: PlanStatus, when: datetime) -> Path:
    """Write one decision with the moment it was taken at, as plan-observation/v1 (D.350)."""
    records.mkdir(parents=True, exist_ok=True)
    path = records / f"{when:%Y%m%dT%H%M%S%fZ}.json"
    observed = PlanObservation(ref=ref, commit=commit, observed_at=when, status=status)
    path.write_text(observed.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return path


def main() -> int:
    """plan:status -- decide, record, and report as a command-outcome envelope."""
    # ONE MOMENT (D.350): the ref is resolved once, and the evidence is gathered on that commit.
    commit = _lines(ROOT, "rev-parse", "--verify", "origin/develop^{commit}")[0]
    # THE REPORT COUNTS THE REF'S OWN STEPS (F.227), whatever checkout plan:status runs in.
    plan, status = status_on(ROOT, commit, merged_prs=merged_prs_from_github)
    written = record(RECORDS, "origin/develop", commit, status, datetime.now(UTC))

    # THE REPORT FOR A PERSON ON STDERR; STDOUT CARRIES ONLY THE ENVELOPE.
    print(render(plan, status), file=sys.stderr)

    counts: dict[str, int] = {}
    for entry in status.steps.values():
        counts[entry.state] = counts.get(entry.state, 0) + 1

    done = counts.get("done", 0)
    outcome = CommandOutcome.model_validate(
        {
            "command": "plan:status",
            "outcome": "success",
            "code": "plan_observed",
            "message": f"{done} of {len(status.steps)} steps done on {status.ref}",
            "data": {"ref": status.ref, "states": counts, "record": str(written.relative_to(ROOT))},
        }
    )
    print(json.dumps(outcome.model_dump(), indent=2))
    return outcome.exit_code


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
