# scripts/load_bearing_tally.py
"""Enforce F.121: the load-bearing tally is counted from plan:status's own decision.

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation joins F.27's
obligation-to-step mapping with the state plan:status decides for every mapped step.
load-bearing-tally/v1 validates it at the boundary. runs.load_bearing_tally recounts the
obligations whose every step is decided done and refuses a tally that disagrees, an obligation
no step names, a mapped step plan:status did not decide, and an empty order. A mapping or a
status that cannot be read refuses: nothing unread is counted.
"""

from __future__ import annotations

import ast
import re
import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

import mutation_check
import obligation_plan
from command_outcome import announce
from contract_base import Contract, from_document
from enforcement_points import _Registry
from gitenv import git
from mutation_check import MutationEvidence, MutationSpec
from plan_models import PathEvidence, ProjectPlan, ProofEvidence
from plan_status import decide as decide_status
from plan_status import gather, merged_prs_from_github
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "load_bearing_tally"
POLICY = ROOT / "policies" / "runs" / "load_bearing_tally"
ENTRYPOINT = "data.runs.load_bearing_tally.deny"
COMMAND = "load-bearing:tally"
REF = "origin/develop"
UNOBSERVED: tuple[type[Exception], ...] = (
    OSError,
    ValueError,
    KeyError,
    RuntimeError,
    SyntaxError,
)
# THE FIVE CHECKS (F.128), each observed from the code, never declared by hand. An obligation's
# own proofs are tests/test_<contract>_<stage>.py, the name every lane gives them; its mutants are
# the mutation specs its step's done_when names.
CHECKS = ("fails_closed", "mutants", "enforcement", "in_ci", "canary")
TESTS = "tests"
SPECS = "contracts/mutations/"
POINTS = "contracts/enforcement-points.toml"
# A SCRIPT'S POLICY is what it declares, POLICY = ROOT / "policies" / "runs" / <name> or
# POLICY_PACKAGE = "runs.<name>", read from the syntax tree: a mention in prose is no policy.
# The names a script gives its policy: any POLICY-prefixed constant, or the ENTRYPOINT
# (data.runs.<name>.deny) it hands the spine. A run script that imports its gate module's judge
# is enforced by that module's policy, one import away.
POLICY_PREFIX = "POLICY"
ENTRY_NAME = "ENTRYPOINT"
POLICY_NAME = re.compile(r"(?:^|[/.])runs[./]([a-z][a-z0-9_]*)")
DECIDERS = frozenset({"judge", "verdict"})
SKIPPED = re.compile(r"^pytestmark = .*\bmark\.(spark|integration|acceptance)\b", re.MULTILINE)

States = Callable[[Path], Mapping[str, str]]
# A CHANGED MUTATION SPEC IS RUN (F.128): the specs changed since HEAD left REF, and
# whether runs.mutation passes one. Both are seams, as States is, so the proofs
# drive the gate's own entry point on a fixture repository.
Changed = Callable[[Path], tuple[str, ...]]
Kills = Callable[[Path, str], bool]


class Tallied(Contract):
    """One obligation, the steps that deliver it, and the state plan:status decided for each."""

    n: int = Field(ge=1)
    contract: str = Field(min_length=1)
    stage: str = Field(min_length=1)
    steps: tuple[str, ...]
    states: tuple[str, ...]
    module: str = Field(min_length=1)
    present: bool
    fails_closed: bool
    mutants: bool
    enforcement: bool
    in_ci: bool
    canary: bool


class ChangedSpec(Contract):
    """One mutation spec the pull request changed, and whether its named killers kill."""

    path: str = Field(min_length=1)
    killed: bool


class LoadBearingTally(Contract):
    """The mapping joined with plan:status's decision and Checks 1-5, judged by the policy."""

    CONTRACT_ID: ClassVar[str] = "load-bearing-tally/v3"
    contract: Literal["load-bearing-tally/v3"] = "load-bearing-tally/v3"
    obligations: tuple[Tallied, ...]
    done: int = Field(ge=0)
    checked: int = Field(ge=0)
    changed: tuple[ChangedSpec, ...]


def _decided(root: Path) -> Mapping[str, str]:
    """The state plan:status itself decides for every step on the integration branch."""
    status = decide_status(gather(root, REF, merged_prs=merged_prs_from_github))
    return {step: found.state for step, found in status.steps.items()}


def _counted(obligation: Tallied) -> bool:
    decided = len(obligation.states) == len(obligation.steps)
    return bool(obligation.steps) and decided and all(s == "done" for s in obligation.states)


def _module(contract: str, stage: str) -> str:
    """An obligation's own proofs: tests/test_<contract>_<stage>.py, as every lane names them."""
    return f"{TESTS}/test_{contract.lower().replace('-', '_')}_{stage.lower()}.py"


def _defined(root: Path, relative: str) -> tuple[str, ...]:
    """The test functions a file defines at module level; none when the file is absent."""
    path = root / relative
    if not path.is_file():
        return ()
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
    return tuple(
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    )


def _plan(root: Path) -> ProjectPlan:
    """The plan, parsed into project-plan/v1 at the boundary: no raw dict is read after this."""
    text = (root / obligation_plan.PLAN).read_text(encoding="utf-8")
    return from_document(ProjectPlan, tomllib.loads(text))


def _specs(root: Path) -> dict[str, tuple[str, ...]]:
    """Each plan step's mutation specs, as its done_when names them."""
    return {
        step.id: tuple(
            item.path
            for item in step.done_when
            if isinstance(item, PathEvidence) and item.path.startswith(SPECS)
        )
        for step in _plan(root).steps
    }


def _proofs(root: Path) -> dict[str, tuple[str, ...]]:
    """Each plan step's proofs, as its done_when links them: tests/<file>.py::<test>."""
    return {
        step.id: tuple(item.test for item in step.done_when if isinstance(item, ProofEvidence))
        for step in _plan(root).steps
    }


def _evidence(root: Path, module: str, linked: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """An obligation's proofs that exist: its own module's tests and each test its steps link."""
    found = [(module, name) for name in _defined(root, module)]
    for proof in linked:
        path, _, name = proof.partition("::")
        if name in _defined(root, path):
            found.append((path, name))
    return tuple(dict.fromkeys(found))


def _declared_policy(path: Path) -> frozenset[str]:
    """The policy package a script declares in POLICY or POLICY_PACKAGE, from its syntax tree."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = [target.id for target in node.targets if isinstance(target, ast.Name)]
            value: ast.expr | None = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names, value = [node.target.id], node.value
        else:
            continue
        if value is None or not any(_names_policy(name) for name in names):
            continue
        leaves = [
            leaf
            for leaf in ast.walk(value)
            if isinstance(leaf, ast.Constant) and isinstance(leaf.value, str)
        ]
        leaves.sort(key=lambda leaf: (leaf.lineno, leaf.col_offset))
        match = POLICY_NAME.search("/".join(str(leaf.value) for leaf in leaves))
        if match is not None:
            found.add("runs." + match.group(1))
    return frozenset(found)


def _names_policy(name: str) -> bool:
    """POLICY, POLICY_DIR, POLICY_PACKAGE or the ENTRYPOINT a script hands the spine."""
    return name.startswith(POLICY_PREFIX) or name == ENTRY_NAME


def _decided_by(path: Path) -> frozenset[str]:
    """A script's policy: its own, or the module's whose judge or policy name it imports."""
    found = set(_declared_policy(path))
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom) or node.module is None or node.level:
            continue
        sibling = path.parent / f"{node.module}.py"
        imported = {alias.name for alias in node.names}
        if sibling.is_file() and (DECIDERS & imported or any(map(_names_policy, imported))):
            found |= _declared_policy(sibling)
    return frozenset(found)


def _declared(root: Path) -> frozenset[str]:
    """Every package contracts/enforcement-points.toml declares a point for."""
    text = (root / POINTS).read_text(encoding="utf-8")
    registry = from_document(_Registry, tomllib.loads(text))
    return frozenset(point.package for point in registry.points)


def _mutation(root: Path, specs: tuple[str, ...]) -> tuple[bool, frozenset[str]]:
    """Whether every spec's mutants name only killers that exist, and the packages they touch."""
    sound = bool(specs)
    packages: set[str] = set()
    for relative in specs:
        # A SPEC NOT YET WRITTEN is a check not met, never evidence that cannot be read: an open
        # step's done_when names the spec its lane will write. A held obligation is still
        # refused through its mutants check; a spec that exists and does not parse fails closed.
        path = root / relative
        if not path.is_file():
            sound = False
            continue
        spec = from_document(MutationSpec, tomllib.loads(path.read_text(encoding="utf-8")))
        sound = sound and bool(spec.mutants)
        for mutant in spec.mutants:
            for killer in mutant.killers:
                test_file, _, name = killer.partition("::")
                if name not in _defined(root, test_file):
                    sound = False
            if mutant.file.startswith("policies/runs/"):
                packages.add("runs." + mutant.file.split("/")[2])
            elif mutant.file.endswith(".py") and (root / mutant.file).is_file():
                packages.update(_decided_by(root / mutant.file))
    return sound, frozenset(packages)


def _in_ci(stage: str, names: tuple[str, ...], texts: tuple[str, ...]) -> bool:
    """PRE: the gate's own run-in-CI proof; RUN and REL: proofs CI's test gate does not skip."""
    if stage == "PRE":
        return any("runs_in_ci" in name for name in names)
    return bool(names) and not any(SKIPPED.search(text) for text in texts)


def _tallied(
    root: Path,
    found: obligation_plan.Obligation,
    decided: Mapping[str, str],
    specs: Mapping[str, tuple[str, ...]],
    declared: frozenset[str],
    proofs: Mapping[str, tuple[str, ...]],
) -> Tallied:
    convention = _module(found.contract, found.stage)
    linked = tuple(proof for step in found.steps for proof in proofs.get(step, ()))
    evidence = _evidence(root, convention, linked)
    names = tuple(name for _, name in evidence)
    files = tuple(dict.fromkeys(path for path, _ in evidence))
    texts = tuple((root / path).read_text(encoding="utf-8") for path in files)
    module = files[0] if files else convention
    named = tuple(spec for step in found.steps for spec in specs.get(step, ()))
    sound, packages = _mutation(root, named)
    return Tallied(
        n=found.n,
        contract=found.contract,
        stage=found.stage,
        steps=found.steps,
        states=tuple(decided[step] for step in found.steps if step in decided),
        module=module,
        present=bool(evidence),
        fails_closed=any("fails_closed" in name for name in names),
        mutants=sound,
        enforcement=bool(packages) and packages <= declared,
        in_ci=_in_ci(found.stage, names, texts),
        canary=any("refused" in name or "breaking" in name for name in names),
    )


def _changed(root: Path) -> tuple[str, ...]:
    """The mutation specs a pull request adds or changes since HEAD left REF."""
    start = git("merge-base", REF, "HEAD", cwd=root)
    if start.returncode != 0:
        raise RuntimeError(f"cannot find where HEAD left {REF}: {start.stderr.strip()}")
    base = start.stdout.strip()
    listed = git("diff", "--name-only", "--diff-filter=ACMR", base, "--", SPECS, cwd=root)
    if listed.returncode != 0:
        raise RuntimeError(f"the range from {REF} cannot be listed: {listed.stderr.strip()}")
    return tuple(path for path in listed.stdout.splitlines() if path.endswith(".toml"))


def _observed(spec: MutationSpec, root: Path) -> MutationEvidence:
    """mutation_check.observe, returning the MutationEvidence audit:evidence resolves."""
    return mutation_check.observe(spec, root)


def _kills(root: Path, relative: str) -> bool:
    """Whether runs.mutation passes the spec: every named killer kills its mutant, run alone."""
    text = (root / relative).read_text(encoding="utf-8")
    spec = from_document(MutationSpec, tomllib.loads(text))
    evidence = _observed(spec, root)
    found = evaluate(evidence, "mutation", mutation_check.POLICY, mutation_check.ENTRYPOINT)
    return decide(found).action == "proceed"


def _meets(obligation: Tallied) -> bool:
    checks = (
        obligation.fails_closed,
        obligation.mutants,
        obligation.enforcement,
        obligation.in_ci,
        obligation.canary,
    )
    return _counted(obligation) and all(checks)


def observe(
    root: Path = ROOT, states: States = _decided, changed: Changed = _changed, kills: Kills = _kills
) -> LoadBearingTally:
    """Join the mapping with each step's decided state and each obligation's five checks."""
    mapping = obligation_plan.observe(root)
    decided = states(root)
    specs = _specs(root)
    declared = _declared(root)
    proofs = _proofs(root)
    obligations = tuple(
        _tallied(root, found, decided, specs, declared, proofs) for found in mapping.obligations
    )
    done = sum(1 for obligation in obligations if _counted(obligation))
    checked = sum(1 for obligation in obligations if _meets(obligation))
    ran = tuple(ChangedSpec(path=path, killed=kills(root, path)) for path in changed(root))
    return LoadBearingTally(obligations=obligations, done=done, checked=checked, changed=ran)


def judge(observed: LoadBearingTally) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, LoadBearingTally, reason)
    decision = decide(rejected)
    code = "load_bearing_tally_unobserved"
    return enforce(announce(COMMAND, decision, code, reasons(rejected), {}))


def main(
    *,
    root: Path = ROOT,
    states: States = _decided,
    changed: Changed = _changed,
    kills: Kills = _kills,
) -> int:
    """Count the load-bearing obligations from plan:status, refusing what cannot be read."""
    try:
        observed = observe(root, states, changed, kills)
    except UNOBSERVED as failure:
        reason = f"the obligation mapping or the plan status cannot be read: {failure}"
        return _unjudged(reason)
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "load_bearing_tally_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    total = len(observed.obligations)
    ran = len(observed.changed)
    message = (
        f"{observed.done} of {total} obligations are decided done by plan:status; "
        f"{observed.checked} meet checks 1-5; {ran} changed mutation spec(s) run and killed"
    )
    tally = {"done": observed.done, "checked": observed.checked, "total": total, "changed": ran}
    return enforce(announce(COMMAND, decision, "load_bearing_tally_kept", message, tally))


if __name__ == "__main__":
    raise SystemExit(main())
