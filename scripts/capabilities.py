# scripts/capabilities.py
"""capabilities -- every task is a discoverable, versioned capability contract (D.292).

PORTED FROM cs1090a-recsys A.44 at 771684dd. A task was a name, a description and a command line.
contracts/capabilities.toml gives each its version, the file that implements it and the contract
it emits. Its effect, read-only or mutating, is not restated there but joined from
contracts/task-effects.toml, the declaration the gateway enforces. The register and mise.toml must
agree both ways, and each entry is checked against its implementation: a task emitting
command-outcome/v1 builds a CommandOutcome, one emitting another contract names it, and one
emitting text builds no envelope at all.

BESIDE THE CAPABILITY AUDIT, NOT INSTEAD OF IT. audit:capabilities (D.89) observes whether each
task is governed and owned; this register declares what each task is, and is held to its code.
"""

from __future__ import annotations

import re
import sys
import tomllib
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from run_task import declared_tasks, read_only_tasks
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
REGISTER = Path("contracts") / "capabilities.toml"
ENVELOPE = "command-outcome/v1"
BUILDS_ENVELOPE = ("CommandOutcome", "announce(")
COMMAND = "capabilities"
SUBJECT = "capability_register"
POLICY = ROOT / "policies" / "runs" / "capability_register"
ENTRYPOINT = "data.runs.capability_register.deny"
SCRIPT = re.compile(r"\bscripts/[A-Za-z0-9_]+\.py\b")
TRIPLE = "'" * 3
USAGE = "usage: mise run run capabilities:list, or capabilities:draft <spec under .artifacts>"


class Capability(Contract):
    """One task: its version, what implements it, and the contract it emits."""

    task: str = Field(min_length=1)
    version: str = Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    implementation: str = Field(min_length=1)
    emits: str = Field(pattern=r"^(text|[a-z][a-z-]*/v[0-9]+)$")


class Capabilities(Contract):
    """capabilities/v1: every task this repository declares, as a capability."""

    contract: Literal["capabilities/v1"] = "capabilities/v1"
    capabilities: tuple[Capability, ...]


class _Task(Reading):
    """One task of mise.toml, read for its run only."""

    run: str | list[str] = ""


class _Mise(Reading):
    """mise.toml, read for each task's run only."""

    tasks: dict[str, _Task] = Field(default_factory=dict)


class Listed(Capability):
    """A capability with the effect the gateway enforces for its task."""

    effect: Literal["read", "mutate"]


class Listing(Contract):
    """capabilities-listing/v1: the register joined with each task's enforced effect."""

    contract: Literal["capabilities-listing/v1"] = "capabilities-listing/v1"
    capabilities: tuple[Listed, ...]


class RegisterObservation(Contract):
    """capability-register/v1: whether the register exists, and every disagreement found."""

    contract: Literal["capability-register/v1"] = "capability-register/v1"
    mode: Literal["list", "draft"]
    registered: bool
    findings: tuple[str, ...] = ()


def load(root: Path = ROOT) -> Capabilities:
    """The register, validated."""
    text = (root / REGISTER).read_text(encoding="utf-8")
    return from_document(Capabilities, tomllib.loads(text))


def _evidenced(entry: Capability, source: str) -> bool:
    builds = any(marker in source for marker in BUILDS_ENVELOPE)
    if entry.emits == "text":
        return not builds
    if entry.emits == ENVELOPE:
        return builds
    return entry.emits in source


def _problem(entry: Capability, root: Path) -> str | None:
    path = root / entry.implementation
    if not path.is_file():
        return f"{entry.task}: {entry.implementation} is not a file"
    if not _evidenced(entry, path.read_text(encoding="utf-8")):
        return f"{entry.task}: {entry.implementation} does not emit {entry.emits}"
    return None


def findings(
    register: Capabilities, declared: Iterable[str], read_only: Iterable[str], root: Path
) -> list[str]:
    """Every way the register disagrees with mise.toml, task-effects or its implementations."""
    tasks = set(declared)
    named = Counter(entry.task for entry in register.capabilities)
    found = [f"{task}: a task with no capability" for task in sorted(tasks - set(named))]
    found += [f"{task}: a capability with no task" for task in sorted(set(named) - tasks)]
    found += [f"{task}: registered {n} times" for task, n in sorted(named.items()) if n > 1]
    problems = (_problem(entry, root) for entry in register.capabilities)
    found += [problem for problem in problems if problem is not None]
    stray = sorted(set(read_only) - tasks)
    found += [f"{task}: read-only but not a declared task" for task in stray]
    return found


def _implementation(run: str | list[str]) -> str:
    """The script a task's run names, or mise.toml for a task whose command is inline."""
    text = " ".join(str(part) for part in run) if isinstance(run, list) else str(run)
    found = SCRIPT.search(text)
    return found.group(0) if found else "mise.toml"


def draft(root: Path = ROOT) -> str:
    """The register as the code stands: each task's implementation and what it emits."""
    text = (root / "mise.toml").read_text(encoding="utf-8")
    tasks = from_document(_Mise, tomllib.loads(text)).tasks
    lines = [
        "# contracts/capabilities.toml",
        "# capabilities/v1 (D.292): every task as a versioned capability, planned by",
        "# capabilities:draft and held to mise.toml and each implementation by its proofs.",
        'contract = "capabilities/v1"',
    ]
    for name in sorted(declared_tasks()):
        implementation = _implementation(tasks[name].run if name in tasks else "")
        path = root / implementation
        source = path.read_text(encoding="utf-8") if path.is_file() else ""
        emits = ENVELOPE if any(marker in source for marker in BUILDS_ENVELOPE) else "text"
        lines += ["", "[[capabilities]]", f'task = "{name}"', 'version = "1.0.0"']
        lines += [f'implementation = "{implementation}"', f'emits = "{emits}"']
    return "\n".join(lines) + "\n"


def _spec(root: Path, text: str) -> str:
    """The register planned as a source-apply/v1 spec: created, or replaced whole."""
    path, target = REGISTER.as_posix(), root / REGISTER
    if target.exists():
        old = target.read_text(encoding="utf-8")
        body = f'op = "replace"\npath = "{path}"\nanchor = {TRIPLE}\n{old}{TRIPLE}\n'
        body += f"replacement = {TRIPLE}\n{text}{TRIPLE}\n"
    else:
        body = f'op = "create"\npath = "{path}"\ncontent = {TRIPLE}\n{text}{TRIPLE}\n'
    return f'contract = "source-apply/v1"\n\n[[operations]]\n{body}'


def _observed(mode: Literal["list", "draft"]) -> RegisterObservation:
    """Whether the register exists and, if it does, every way it disagrees."""
    registered = (ROOT / REGISTER).is_file()
    found: list[str] = []
    if registered:
        found = findings(load(ROOT), declared_tasks(), read_only_tasks(ROOT), ROOT)
    return RegisterObservation(mode=mode, registered=registered, findings=tuple(found))


def _list() -> int:
    observed = _observed("list")
    data: dict[str, object] = observed.model_dump(mode="json")
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "capabilities_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    reads = read_only_tasks(ROOT)
    listed = tuple(
        Listed(**entry.model_dump(), effect="read" if entry.task in reads else "mutate")
        for entry in load(ROOT).capabilities
    )
    listing: dict[str, object] = Listing(capabilities=listed).model_dump(mode="json")
    message = f"{len(listed)} capabilities, each held to its task and its code"
    return enforce(announce(COMMAND, decision, "capabilities_listed", message, listing))


def _draft(out: str) -> int:
    observed = _observed("draft")
    data: dict[str, object] = observed.model_dump(mode="json")
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "capabilities_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    target = ROOT / out
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_spec(ROOT, draft(ROOT)), encoding="utf-8")
    message = f"planned the register into {out}; apply it with source:apply {out}"
    return enforce(announce(COMMAND, decision, "register_planned", message, data))


def main(argv: Sequence[str] | None = None) -> int:
    """capabilities:list, or capabilities:draft <spec> -- judged by runs.capability_register."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["list"]:
        return _list()
    if len(args) == 2 and args[0] == "draft" and Path(args[1]).parts[:1] == (".artifacts",):
        return _draft(args[1])
    stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
    return enforce(announce(COMMAND, stopped, "usage_invalid", USAGE, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
