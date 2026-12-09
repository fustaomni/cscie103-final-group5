# scripts/plan_parity.py
"""plan:parity: refuse while any inventory entry is neither done in the plan nor declined (D.275).

Ported from cs1090a-data-science, its PI.107. A sibling's inventory says which capabilities it
imported from this repository and which it built that this repository lacks. Parity is judged
from the plan, never from an entry's own hand-written state: an entry is settled when the plan
step with its id is decided done by plan:status, or a decision with its id declines it, and an
entry built in the sibling also needs its port here, its upstream disposition no longer pending.

OBSERVATION IS PURE: observe takes the entries, the decisions and a decided status, so every
proof runs without git or files. NOT IN PACKAGE plan: its denials would join data.plan.deny, and
plan:status, which judges that, would refuse for reasons that are not its own.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

import spine
from command_outcome import announce
from contract_base import Contract
from plan_files import load
from plan_models import PlanStatus, State
from plan_status import decide, gather, merged_prs_from_github
from port_inventory import Capability, LedgerEntry, read_inventory, read_ledger

ROOT = Path(__file__).resolve().parent.parent
INVENTORY = Path("context") / "port-inventory.toml"
# A HUB DECLARES ITS SIBLINGS (D.322) and keeps one ledger per sibling (D.333).
HUB = Path("contracts") / "siblings.toml"
LEDGERS = Path("contracts") / "siblings"
COMMAND = "plan:parity"
USAGE = "usage: mise run run plan:parity"
SUBJECT = "plan_parity"
POLICY = ROOT / "policies" / "runs" / "parity"
ENTRYPOINT = "data.runs.parity.deny"
DecisionState = Literal["declined", "deferred", "superseded"]


class ParityEntry(Contract):
    """One inventory entry, the state plan:status decided for its step, and its decision."""

    id: str = Field(pattern=r"^[A-Z][A-Z0-9]*[.][0-9]+$")
    name: str = Field(min_length=1)
    # None when the plan has no step with this id: the entry was never planned.
    step: State | None = None
    # None when the plan holds no decision with this id.
    decision_state: DecisionState | None = None
    # The entry's disposition toward this repository, when the sibling built it.
    upstream: str | None = None


class ParityEvidence(Contract):
    """parity-evidence/v2: every entry of the inventory, on the ref plan:status observed."""

    CONTRACT_ID: ClassVar[str] = "parity-evidence/v2"

    contract: Literal["parity-evidence/v2"] = "parity-evidence/v2"
    ref: str = Field(min_length=1)
    entries: tuple[ParityEntry, ...] = Field(min_length=1)


def observe(
    entries: Sequence[Capability],
    decisions: Mapping[str, DecisionState],
    status: PlanStatus,
) -> ParityEvidence:
    """Every inventory entry beside its step's decided state and its decision, if any."""
    return ParityEvidence(
        ref=status.ref,
        entries=tuple(
            ParityEntry(
                id=entry.id,
                name=entry.name,
                step=status.steps[entry.id].state if entry.id in status.steps else None,
                decision_state=decisions.get(entry.id),
                upstream=entry.upstream,
            )
            for entry in entries
        ),
    )


def _named(disposition: str | None, kind: str) -> str | None:
    """The plan id a disposition names after kind, or None."""
    prefix = f"{kind}:"
    if disposition is None or not disposition.startswith(prefix):
        return None
    return disposition.removeprefix(prefix)


def observe_hub(
    entries: Sequence[LedgerEntry],
    decisions: Mapping[str, DecisionState],
    status: PlanStatus,
) -> ParityEvidence:
    """Every sibling ledger entry beside the step that ported it or the decision declining it.

    IN THE HUB AN ENTRY IS NAMED FOR ITS SIBLING (D.333), not for a plan step, so the plan id is
    read from its disposition, ported:<step> or declined:<decision>, and the plan decides.
    """
    observed: list[ParityEntry] = []
    for entry in entries:
        disposition = entry.upstream
        step = _named(disposition, "ported")
        decision = _named(disposition, "declined")
        found = status.steps.get(step) if step is not None else None
        observed.append(
            ParityEntry(
                id=entry.id,
                name=entry.name,
                step=found.state if found is not None else None,
                decision_state=decisions.get(decision) if decision is not None else None,
                upstream=disposition,
            )
        )
    return ParityEvidence(ref=status.ref, entries=tuple(observed))


def hub_entries(root: Path) -> tuple[LedgerEntry, ...]:
    """Every entry of every sibling ledger the hub keeps, ledger by ledger (D.333)."""
    ledgers = sorted((root / LEDGERS).glob("*.toml"))
    if not ledgers:
        raise ValueError(f"{root} declares siblings but holds no sibling ledger to judge")
    return tuple(entry for ledger in ledgers for entry in read_ledger(ledger).capability)


def evidence_for(
    root: Path,
    decisions: Mapping[str, DecisionState],
    status: PlanStatus,
) -> ParityEvidence:
    """The hub judges its sibling ledgers (D.333); a sibling, its own inventory (D.275)."""
    if (root / HUB).is_file():
        return observe_hub(hub_entries(root), decisions, status)
    return observe(read_inventory(root / INVENTORY).capability, decisions, status)


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    """plan:parity: judge every inventory entry against the plan decided on origin/develop."""
    given = list(sys.argv[1:] if argv is None else argv)
    if given:
        reason = f"plan:parity takes no arguments, given {given}"
        stopped = spine.halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return spine.enforce(announce(COMMAND, stopped, "usage_invalid", USAGE, {}))
    try:
        status = decide(gather(root, "origin/develop", merged_prs=merged_prs_from_github))
        plan, _, _ = load(root)
        decisions = {item.id: item.state for item in plan.decisions}
        evidence = evidence_for(root, decisions, status)
    except (OSError, ValueError) as error:
        stopped = spine.halted(SUBJECT, ENTRYPOINT, POLICY, str(error))
        return spine.enforce(announce(COMMAND, stopped, "policy_unevaluable", str(error), {}))
    verdict = spine.evaluate(evidence, SUBJECT, POLICY, ENTRYPOINT)
    decision = spine.decide(verdict)
    done = sum(1 for entry in evidence.entries if entry.step == "done")
    declined = sum(1 for entry in evidence.entries if entry.decision_state == "declined")
    data = {
        "ref": evidence.ref,
        "entries": len(evidence.entries),
        "done": done,
        "declined": declined,
        "open": len(evidence.entries) - done - declined,
    }
    if decision.action != "proceed":
        code = spine.refusal_code(decision, "parity_open")
        return spine.enforce(announce(COMMAND, decision, code, spine.reasons(verdict), data))
    message = f"all {len(evidence.entries)} inventory entries done in the plan or declined"
    return spine.enforce(announce(COMMAND, decision, "parity_reached", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
