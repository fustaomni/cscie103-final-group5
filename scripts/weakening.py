# scripts/weakening.py
"""A test is never weakened silently (F.19, GOV-002).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is a pull request's range:
the proofs, skip and xfail marks, mutants and killers, and fixtures at its base and its head.
test-weakening/v1 carries each weakening beside contracts/test-exceptions.toml, and
runs.test_weakening, read from the base so a range never loosens its own judge, decides.
"""

from __future__ import annotations

import ast
import sys
import tomllib
from datetime import UTC, date, datetime
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from gitenv import git
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "test_weakening"
POLICY_DIR = "policies/runs/test_weakening"
ENTRYPOINT = "data.runs.test_weakening.deny"
EXCEPTIONS = "contracts/test-exceptions.toml"
MUTATIONS = "contracts/mutations"
FIXTURES = "tests/fixtures"
TESTS = "tests"
MARKERS = frozenset({"skip", "skipif", "xfail"})
BASE = "origin/develop"
# THE DEPLOY RANGE STARTS WHERE ITS TARGET WAS LAST INTEGRATED (F.48): develop for dev, main for
# prod, so every weakening a deploy carries is judged before anything reaches the workspace.
# F.260: staging replays the release prod deploys, so it is judged against the same base.
RELEASE_BASES = {"dev": "origin/develop", "prod": "origin/main", "staging": "origin/main"}
COMMAND = "test-weakening:gate"

Kind = Literal["removed_proof", "new_skip", "removed_mutant", "changed_fixture"]


class WeakeningException(Contract):
    """One weakening declared on purpose: what, why, the approving step and when it lapses."""

    kind: Kind
    target: str
    reason: str
    step: str
    expires: date


class WeakeningExceptions(Contract):
    """test-exceptions/v1: contracts/test-exceptions.toml."""

    CONTRACT_ID: ClassVar[str] = "test-exceptions/v1"
    contract: Literal["test-exceptions/v1"] = "test-exceptions/v1"
    exceptions: tuple[WeakeningException, ...] = ()


class Weakening(Contract):
    """One way a range weakens the tests."""

    kind: Kind
    target: str


class RangeWeakening(Contract):
    """test-weakening/v1: a range's weakenings, its exceptions and the ref whose policy judges."""

    CONTRACT_ID: ClassVar[str] = "test-weakening/v1"
    contract: Literal["test-weakening/v1"] = "test-weakening/v1"
    base: str
    head: str
    today: date
    policy_ref: str
    found: tuple[Weakening, ...]
    exceptions: tuple[WeakeningException, ...]


class _Mutant(Reading):
    """One mutant of a contracts/mutations spec, read for its id and killers."""

    id: str
    killers: tuple[str, ...] = ()


class _Mutations(Reading):
    """A contracts/mutations spec."""

    mutants: tuple[_Mutant, ...] = ()


def _tree(ref: str, prefix: str, root: Path) -> dict[str, str]:
    """Every path under prefix at ref, with the blob it names."""
    listed = git("ls-tree", "-r", "--end-of-options", ref, "--", prefix, cwd=root)
    if listed.returncode != 0:
        raise ValueError(f"{ref} cannot be listed: {listed.stderr.strip()}")
    entries: dict[str, str] = {}
    for line in listed.stdout.splitlines():
        meta, _, path = line.partition("\t")
        entries[path] = meta.split()[-1]
    return entries


def _show(ref: str, path: str, root: Path) -> str:
    """The text of path at ref."""
    shown = git("show", "--end-of-options", f"{ref}:{path}", cwd=root)
    if shown.returncode != 0:
        raise ValueError(f"{ref}:{path} cannot be read: {shown.stderr.strip()}")
    return str(shown.stdout)


def _tests(ref: str, root: Path) -> tuple[set[str], set[str]]:
    """The proofs a ref holds, and every skip or xfail mark on them."""
    proofs: set[str] = set()
    marked: set[str] = set()
    for path in _tree(ref, TESTS, root):
        if not (Path(path).name.startswith("test_") and path.endswith(".py")):
            continue
        for node in ast.walk(ast.parse(_show(ref, path, root))):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                proofs.add(f"{path}::{node.name}")
                for inner in ast.walk(node):
                    if isinstance(inner, ast.Attribute) and inner.attr in MARKERS:
                        marked.add(f"{path}::{node.name}::{inner.attr}")
    return proofs, marked


def _mutants(ref: str, root: Path) -> set[str]:
    """Every mutant and every killer a ref's mutation specs hold."""
    held: set[str] = set()
    for path in _tree(ref, MUTATIONS, root):
        if not path.endswith(".toml"):
            continue
        spec = from_document(_Mutations, tomllib.loads(_show(ref, path, root)))
        for mutant in spec.mutants:
            held.add(f"{path}#{mutant.id}")
            held.update(f"{path}#{mutant.id}<-{killer}" for killer in mutant.killers)
    return held


def _declared(ref: str, root: Path) -> tuple[WeakeningException, ...]:
    """The exceptions a ref declares, or none when it holds no exceptions file."""
    if EXCEPTIONS not in _tree(ref, EXCEPTIONS, root):
        return ()
    text = _show(ref, EXCEPTIONS, root)
    return from_document(WeakeningExceptions, tomllib.loads(text)).exceptions


def committed_exceptions(root: Path = ROOT) -> WeakeningExceptions:
    """The exceptions committed on this checkout, validated at the boundary."""
    text = (root / EXCEPTIONS).read_text(encoding="utf-8")
    return from_document(WeakeningExceptions, tomllib.loads(text))


def observe_range(
    base: str, head: str, *, root: Path = ROOT, today: date | None = None
) -> RangeWeakening:
    """Every weakening from base to head, beside the exceptions the head declares."""
    base_proofs, base_marked = _tests(base, root)
    head_proofs, head_marked = _tests(head, root)
    pairs = {("removed_proof", proof) for proof in base_proofs - head_proofs}
    pairs |= {("new_skip", mark) for mark in head_marked - base_marked}
    pairs |= {("removed_mutant", gone) for gone in _mutants(base, root) - _mutants(head, root)}
    before, after = _tree(base, FIXTURES, root), _tree(head, FIXTURES, root)
    changed = {path for path, blob in before.items() if after.get(path) != blob}
    pairs |= {("changed_fixture", path) for path in changed}
    found = tuple(Weakening.model_validate({"kind": k, "target": t}) for k, t in sorted(pairs))
    return RangeWeakening(
        base=base,
        head=head,
        today=today or datetime.now(tz=UTC).date(),
        policy_ref=base,
        found=found,
        exceptions=_declared(head, root),
    )


def judge(
    observed: RangeWeakening, *, root: Path = ROOT, policy: Path | None = None
) -> tuple[Decision, str]:
    """runs.test_weakening's decision, with the policy read from the range's base by default."""
    if policy is None:
        policy = root / ".artifacts" / "test-weakening" / observed.policy_ref[:12]
        policy.mkdir(parents=True, exist_ok=True)
        for path in _tree(observed.policy_ref, POLICY_DIR, root):
            text = _show(observed.policy_ref, path, root)
            (policy / Path(path).name).write_text(text, encoding="utf-8")
    found = evaluate(observed, SUBJECT, policy, ENTRYPOINT)
    return decide(found), reasons(found)


def _merge_base(root: Path, base: str) -> str | None:
    """The commit HEAD left base at, where a pull request's three-dot diff starts."""
    found = git("merge-base", "--end-of-options", base, "HEAD", cwd=root)
    return str(found.stdout).strip() if found.returncode == 0 else None


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, RangeWeakening, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "range_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT, base: str = BASE) -> int:
    """The test weakening gate (F.110): the range judged by its base's policy."""
    start = _merge_base(root, base)
    if not start:
        return _unjudged(f"cannot find where HEAD left {base}")
    try:
        observed = observe_range(start, "HEAD", root=root)
        decision, why = judge(observed, root=root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{EXCEPTIONS} or the range from {base} cannot be validated: {failure}")
    if decision.action != "proceed":
        code = refusal_code(decision, "weakening_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.found)} weakening(s) since {base}, each declared"
    return enforce(announce(COMMAND, decision, "range_kept", message, {}))


def at_deploy(target: str, *, root: Path = ROOT, bases: dict[str, str] | None = None) -> int:
    """The deploy gate (F.48): the range a target's deploy carries, judged before it deploys."""
    known = RELEASE_BASES if bases is None else bases
    return main(root=root, base=known.get(target, f"no-release-base-for-{target}"))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(
        boundary(__file__, lambda: at_deploy(sys.argv[1]) if len(sys.argv) > 1 else main())
    )
