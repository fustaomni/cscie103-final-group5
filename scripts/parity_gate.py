# scripts/parity_gate.py
"""check:parity -- while any sibling ledger entry is open, only a port may land (D.380, G6).

plan:parity reached zero open entries, and nothing kept it there: a sibling capability newly
recorded in a ledger, or a port reverted, would reopen it while feature work went on. This gate
judges the BRANCH's ledgers and plan against what has merged on origin/develop, so a branch that
records a new capability must plan its port in the same branch.

ONLY A PORT MAY LAND. An entry is open unless its step is done or a decision declines it; its
step is the one its ported:<step> disposition names. An open entry with no step refuses every
branch until one is planned. While entries are open, a branch passes only if its Plan-Step
trailers name the step of at least one of them, so the port that closes a gap is never refused
for it. THE HONEST LIMIT: a port branch may carry other work beside it.

A project that declares no siblings (no contracts/siblings.toml, no inventory) passes without
reading anything: every project generated from the template is one. The gate asks GitHub what
has merged, so it runs in CI and full mode, never in a hook.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import JsonValue

import spine
from command_outcome import announce
from contract_base import Contract
from gitenv import git
from plan_files import load
from plan_parity import HUB, INVENTORY, ParityEvidence, evidence_for
from plan_status import decide, gather, merged_prs_from_github

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "check:parity"
USAGE = "usage: mise run run check:parity"
SUBJECT = "parity_gate"
POLICY = ROOT / "policies" / "runs" / "parity_gate"
ENTRYPOINT = "data.runs.parity_gate.deny"
BASE = "origin/develop"
PORTED = "ported:"
TRAILERS = "--format=%(trailers:key=Plan-Step,valueonly)"

Reader = Callable[[Path], tuple[ParityEvidence, tuple[str, ...]]]


class OpenEntry(Contract):
    """One ledger entry neither done nor declined, and the step that would settle it."""

    id: str
    name: str
    # "" when the entry's disposition names no step yet.
    step: str


class ParityGate(Contract):
    """parity-gate/v1: what is open, and which open entries this branch ports: facts only."""

    CONTRACT_ID: ClassVar[str] = "parity-gate/v1"

    contract: Literal["parity-gate/v1"] = "parity-gate/v1"
    declared: bool
    open: tuple[OpenEntry, ...]
    named: tuple[str, ...]
    porting: tuple[str, ...]


def _step(upstream: str | None) -> str:
    """The step a ported:<step> disposition names, or "" for any other disposition."""
    if upstream is None or not upstream.startswith(PORTED):
        return ""
    return upstream.removeprefix(PORTED)


def observe(parity: ParityEvidence, named: Sequence[str]) -> ParityGate:
    """The open entries, and those whose step the branch's Plan-Step trailers name."""
    open_entries = tuple(
        OpenEntry(id=entry.id, name=entry.name, step=_step(entry.upstream))
        for entry in parity.entries
        if entry.step != "done" and entry.decision_state != "declined"
    )
    porting = tuple(entry.id for entry in open_entries if entry.step and entry.step in named)
    return ParityGate(declared=True, open=open_entries, named=tuple(named), porting=porting)


def read_branch(root: Path) -> tuple[ParityEvidence, tuple[str, ...]]:
    """The branch's parity against what has merged, and the steps its commits name."""
    status = decide(gather(root, BASE, merged_prs=merged_prs_from_github))
    plan, _, _ = load(root)
    decisions = {item.id: item.state for item in plan.decisions}
    parity = evidence_for(root, decisions, status)
    logged = git("log", f"{BASE}..HEAD", TRAILERS, cwd=root)
    if logged.returncode != 0:
        raise ValueError(logged.stderr.strip() or f"git log {BASE}..HEAD failed")
    named = sorted({line.strip() for line in logged.stdout.splitlines() if line.strip()})
    return parity, tuple(named)


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    read: Reader = read_branch,
) -> int:
    """check:parity: a branch lands only while parity holds, or as a port of what is open."""
    given = list(sys.argv[1:] if argv is None else argv)
    if given:
        reason = f"check:parity takes no arguments, given {given}"
        stopped = spine.halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return spine.enforce(announce(COMMAND, stopped, "usage_invalid", USAGE, {}))
    if not ((root / HUB).is_file() or (root / INVENTORY).is_file()):
        observed = ParityGate(declared=False, open=(), named=(), porting=())
    else:
        try:
            parity, named = read(root)
        except (OSError, ValueError) as error:
            reason = str(error)
            stopped = spine.halted(SUBJECT, ENTRYPOINT, POLICY, reason)
            return spine.enforce(announce(COMMAND, stopped, "policy_unevaluable", reason, {}))
        observed = observe(parity, named)
    verdict = spine.evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = spine.decide(verdict)
    data: dict[str, JsonValue] = {"evidence": observed.model_dump(mode="json")}
    if decision.action != "proceed":
        code = spine.refusal_code(decision, "parity_gate_refused")
        return spine.enforce(announce(COMMAND, decision, code, spine.reasons(verdict), data))
    if not observed.declared:
        message = "no siblings declared here, so there is no parity to keep"
        return spine.enforce(announce(COMMAND, decision, "no_siblings", message, data))
    if observed.open:
        ported = ", ".join(observed.porting)
        message = f"{len(observed.open)} entries open; this branch ports {ported}"
        return spine.enforce(announce(COMMAND, decision, "port_in_flight", message, data))
    message = "every sibling ledger entry is done or declined"
    return spine.enforce(announce(COMMAND, decision, "parity_holds", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
