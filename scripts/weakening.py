# scripts/weakening.py
"""A test is never weakened silently (F.19, GOV-002).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is a pull request's range:
the proofs, skip and xfail marks, mutants and killers, and fixtures at its base and its head.
test-weakening/v1 carries each weakening beside contracts/test-exceptions.toml, and
runs.test_weakening, read from the base so a range never loosens its own judge, decides.
"""

from __future__ import annotations

import ast
import tomllib
from datetime import UTC, date, datetime
from pathlib import Path
from typing import ClassVar, Literal

from contract_base import Contract, Reading, from_document
from gitenv import git
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "test_weakening"
POLICY_DIR = "policies/runs/test_weakening"
ENTRYPOINT = "data.runs.test_weakening.deny"
EXCEPTIONS = "contracts/test-exceptions.toml"
MUTATIONS = "contracts/mutations"
FIXTURES = "tests/fixtures"
TESTS = "tests"
MARKERS = frozenset({"skip", "skipif", "xfail"})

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
    listed = git("ls-tree", "-r", ref, "--", prefix, cwd=root)
    if listed.returncode != 0:
        raise ValueError(f"{ref} cannot be listed: {listed.stderr.strip()}")
    entries: dict[str, str] = {}
    for line in listed.stdout.splitlines():
        meta, _, path = line.partition("\t")
        entries[path] = meta.split()[-1]
    return entries


def _show(ref: str, path: str, root: Path) -> str:
    """The text of path at ref."""
    shown = git("show", f"{ref}:{path}", cwd=root)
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
