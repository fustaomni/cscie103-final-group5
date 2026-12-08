"""centralization:inventory -- what this repository has that cscie103 lacks, classified (A.205).

A capability born in a sibling reaches cscie103, the repository every sibling and every
generated project ports from. A capability is a mise task or a script. cscie103 is read at the
commit its develop resolves to (A.204), checked out from trees alone (A.113), and every
capability here that it lacks must be classified in contracts/centralization.toml as generic,
to be centralized, or project-specific, each with its reason. An unclassified one is refused
by its id, so nothing born here is forgotten.
"""

from __future__ import annotations

import sys
import tomllib
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from pydantic import Field

import upstream
from command_outcome import announce
from contract_base import Contract, Reading, from_document
from library_errors import PreconditionError
from nix_remediation import ActionableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
REGISTER = ROOT / "contracts" / "centralization.toml"
PROVENANCE = ROOT / "contracts" / "provenance.toml"
# THE HUB AS DATA (D.453, from cs1090a-recsys A.277): a private hub cannot be read by CI's token
# or inside a hermetic gate, so --record writes its capabilities here and a proof reads them.
UPSTREAM = ROOT / "contracts" / "centralization-upstream.toml"
BRANCH = "develop"
CLASSES = ("generic", "project")
COMMAND = "centralization:inventory"
RECORD_COMMAND = "centralization:record"
SUBJECT = "centralization"
POLICY = ROOT / "policies" / "runs" / "centralization"
ENTRYPOINT = "data.runs.centralization.deny"


class CentralizationInventory(Contract):
    """centralization-inventory/v1: what this checkout has that its source lacks, observed."""

    contract: Literal["centralization-inventory/v1"] = "centralization-inventory/v1"
    source: str
    commit: str
    absent: tuple[str, ...]
    unclassified: tuple[str, ...]


class _Tasks(Reading):
    """A checkout's mise.toml, read for its task names only."""

    tasks: dict[str, object] = Field(default_factory=dict)


class _Entry(Reading):
    """One classified capability: its id, its class and the reason for it."""

    id: str
    class_: str | None = Field(default=None, alias="class")
    reason: str | None = None


class _Register(Reading):
    """contracts/centralization.toml, read for its classified capabilities."""

    capabilities: tuple[_Entry, ...] = ()


class _Source(Reading):
    """contracts/provenance.toml, read for the source this checkout ports from."""

    source: str


class _Upstream(Reading):
    """contracts/centralization-upstream.toml, read for the capabilities it recorded."""

    capabilities: tuple[str, ...] = ()


def capabilities(root: Path) -> frozenset[str]:
    """A checkout's tasks and scripts, as task:<name> and script:scripts/<file>.py."""
    text = (root / "mise.toml").read_text(encoding="utf-8")
    config = from_document(_Tasks, tomllib.loads(text))
    tasks = {f"task:{name}" for name in config.tasks}
    scripts = {f"script:scripts/{path.name}" for path in (root / "scripts").glob("*.py")}
    return frozenset(tasks | scripts)


def absent(ours: Path, theirs: Path) -> tuple[str, ...]:
    """Every capability ours has and theirs lacks, sorted."""
    return tuple(sorted(capabilities(ours) - capabilities(theirs)))


def unclassified(listed: tuple[str, ...], register: Path) -> tuple[str, ...]:
    """Every listed capability the register does not classify with a class and a reason."""
    text = register.read_text(encoding="utf-8") if register.exists() else ""
    entries = from_document(_Register, tomllib.loads(text)).capabilities
    classified = {entry.id for entry in entries if entry.class_ in CLASSES and entry.reason}
    return tuple(item for item in listed if item not in classified)


def recorded(path: Path = UPSTREAM) -> frozenset[str]:
    """The capabilities the hub had when centralization:record last read it."""
    text = path.read_text(encoding="utf-8")
    return frozenset(from_document(_Upstream, tomllib.loads(text)).capabilities)


def write_record(path: Path, source: str, commit: str, names: Iterable[str]) -> int:
    """Record the hub's capabilities at commit, so a sibling's proof reads them offline."""
    listed = sorted(names)
    lines = [
        f"# contracts/{path.name}",
        "# centralization-upstream/v1 (D.453): the hub's capabilities at its resolved develop tip,",
        "# written by centralization:record and read offline by the classification proof.",
        'contract = "centralization-upstream/v1"',
        f'source = "{source}"',
        f'branch = "{BRANCH}"',
        f'commit = "{commit}"',
        "capabilities = [",
        *(f'  "{name}",' for name in listed),
        "]",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    return len(listed)


def judge(listed: tuple[str, ...], register: Path) -> None:
    """Refuse, naming each, every listed capability the register does not classify."""
    left = unclassified(listed, register)
    if left:
        named = ", ".join(left)
        raise PreconditionError(
            f"not classified in contracts/centralization.toml: {named}",
            remediation="classify each as generic or project, with its reason",
            unclassified=left,
        )


def main() -> int:
    """List what cscie103 lacks at its resolved develop tip, judged on the spine."""
    if not PROVENANCE.exists():
        reason = f"{PROVENANCE} names no source; only a sibling of cscie103 has one to compare"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "centralization_unsourced", reason, {}))
    source = from_document(_Source, tomllib.loads(PROVENANCE.read_text(encoding="utf-8"))).source
    try:
        commit = upstream.tip(source, BRANCH)
        theirs = upstream.checkout(source, commit)
    except ActionableError as failed:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, failed.message)
        detail = {"problem": failed.code, "remediation": failed.remediation}
        code = "centralization_unreadable"
        return enforce(announce(COMMAND, stopped, code, failed.message, detail))
    listed = absent(ROOT, theirs)
    inventory = CentralizationInventory(
        source=source, commit=commit, absent=listed, unclassified=unclassified(listed, REGISTER)
    )
    found = evaluate(inventory, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = inventory.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "centralization_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    if sys.argv[1:] == ["--record"]:
        count = write_record(UPSTREAM, source, commit, capabilities(theirs))
        message = f"recorded {count} capabilities of {source} at {commit[:12]} in {UPSTREAM.name}"
        data["record"] = str(UPSTREAM)
        return enforce(announce(RECORD_COMMAND, decision, "centralization_recorded", message, data))
    message = f"{source} {BRANCH} at {commit[:12]}: {len(listed)} it lacks, each classified"
    return enforce(announce(COMMAND, decision, "centralization_inventoried", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
