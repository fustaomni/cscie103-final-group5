# tests/test_plan_parity.py
"""D.275: parity is judged from the plan, never from the inventory's own state.

Ported from cs1090a-data-science, its PI.107. An inventory entry is settled when plan:status
decides the step with its id done, or a plan decision with its id declines it. Every other entry
holds parity open, and the refusal says which, and why. The observer is a pure function, so
nothing here needs git or the plan files.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import JsonValue

import spine
from contract_base import from_document
from plan_models import PlanStatus
from plan_parity import ENTRYPOINT, POLICY, SUBJECT, DecisionState, ParityEvidence, observe
from port_inventory import Capability, LedgerEntry


def _capability(entry_id: str, state: str = "present") -> Capability:
    """An inventory entry; its own state is set to claim presence, which must change nothing."""
    document: dict[str, JsonValue] = {
        "id": entry_id,
        "name": f"capability {entry_id}",
        "cscie103": [],
        "state": state,
    }
    return from_document(Capability, document)


def _status(**states: str) -> PlanStatus:
    steps: dict[str, JsonValue] = {
        step.replace("_", "."): {"state": state} for step, state in states.items()
    }
    return from_document(PlanStatus, {"ref": "origin/develop", "steps": steps})


def _denied(
    *entries: Capability,
    decisions: dict[str, DecisionState] | None = None,
    status: PlanStatus | None = None,
) -> list[str]:
    evidence = observe(entries, decisions or {}, status or _status())
    verdict = spine.evaluate(evidence, SUBJECT, POLICY, ENTRYPOINT)
    assert spine.decide(verdict).action != "halt", spine.reasons(verdict)
    return spine.findings_of(verdict)


def test_a_step_decided_done_settles_its_entry() -> None:
    """THE CONTROL: a policy that refused everything would pass every refusal below."""
    assert _denied(_capability("PI.01"), status=_status(PI_01="done")) == []


def test_a_declining_decision_settles_its_entry() -> None:
    assert _denied(_capability("PI.85"), decisions={"PI.85": "declined"}) == []


def test_an_entry_neither_done_nor_declined_is_refused() -> None:
    """THE RULE D.275 IS PROVED BY: a step in the plan but not done holds parity open."""
    denied = _denied(_capability("PI.03"), status=_status(PI_03="ready"))
    assert denied == [
        "[ERR_PARITY_OPEN] PI.03 (capability PI.03): its plan step is ready, not done"
    ]


def test_an_entry_the_plan_never_names_is_refused() -> None:
    """The inventory claims the capability present; with no step and no decision, it is open."""
    denied = _denied(_capability("PI.09", state="present"))
    assert denied == [
        "[ERR_PARITY_OPEN] PI.09 (capability PI.09): "
        "the plan has neither a step nor a decision for it"
    ]


def test_a_deferred_decision_is_not_a_decline() -> None:
    """Deferring says not yet; only declining settles an entry without doing it."""
    denied = _denied(_capability("PI.72"), decisions={"PI.72": "deferred"})
    assert denied == [
        "[ERR_PARITY_OPEN] PI.72 (capability PI.72): the plan's decision is deferred, not declined"
    ]


def test_the_observer_pairs_each_entry_with_its_step_and_decision() -> None:
    evidence = observe(
        (_capability("PI.01"), _capability("PI.02"), _capability("PI.85")),
        {"PI.85": "declined"},
        _status(PI_01="done", PI_02="blocked"),
    )
    assert [(e.id, e.step, e.decision_state) for e in evidence.entries] == [
        ("PI.01", "done", None),
        ("PI.02", "blocked", None),
        ("PI.85", None, "declined"),
    ]


def test_no_entries_observed_is_a_refusal() -> None:
    """FAIL CLOSED: evidence that reaches the policy under the wrong name judges nothing."""
    evidence = observe((_capability("PI.01"),), {}, _status(PI_01="done"))
    verdict = spine.evaluate(evidence, "not_plan_parity", POLICY, ENTRYPOINT)
    codes = [finding.split(" ", 1)[0] for finding in spine.findings_of(verdict)]
    assert codes == ["[ERR_PARITY_UNOBSERVED]"]


def test_the_evidence_holds_every_entry_once() -> None:
    evidence: ParityEvidence = observe((_capability("PI.01"), _capability("PI.02")), {}, _status())
    assert [entry.id for entry in evidence.entries] == ["PI.01", "PI.02"]


def _built(entry_id: str, upstream: str) -> Capability:
    """An entry built in the sibling, owing this repository the given disposition."""
    document: dict[str, JsonValue] = {
        "id": entry_id,
        "name": f"capability {entry_id}",
        "cscie103": [],
        "state": "new",
        "upstream": upstream,
    }
    return from_document(Capability, document)


def test_a_new_entry_pending_upstream_holds_parity_open() -> None:
    """Built in the sibling and done there is not done until this repository has it too."""
    denied = _denied(_built("PI.127", "pending"), status=_status(PI_127="done"))
    assert denied == [
        "[ERR_PARITY_UPSTREAM_PENDING] PI.127 (capability PI.127): "
        "built in the sibling, and its port here is still pending"
    ]


def test_a_new_entry_ported_upstream_settles() -> None:
    """THE CONTROL: once this repository has merged it, a done entry settles."""
    ported = _built("PI.127", "ported:" + "a" * 40)
    assert _denied(ported, status=_status(PI_127="done")) == []


def _sibling(entry_id: str, upstream: str) -> LedgerEntry:
    """An entry of a sibling ledger in the hub, owing the given disposition (D.333)."""
    document: dict[str, JsonValue] = {
        "id": entry_id,
        "name": f"capability {entry_id}",
        "cscie103": [],
        "state": "new",
        "upstream": upstream,
    }
    return from_document(LedgerEntry, document)


def _hub_denied(
    *entries: LedgerEntry,
    decisions: dict[str, DecisionState] | None = None,
    status: PlanStatus | None = None,
) -> list[str]:
    from plan_parity import observe_hub

    evidence = observe_hub(entries, decisions or {}, status or _status())
    verdict = spine.evaluate(evidence, SUBJECT, POLICY, ENTRYPOINT)
    assert spine.decide(verdict).action != "halt", spine.reasons(verdict)
    return spine.findings_of(verdict)


def test_a_sibling_entry_ported_to_a_done_step_is_settled() -> None:
    """THE CONTROL: a sibling capability the hub ported, by a step done on develop, settles."""
    assert _hub_denied(_sibling("DS.1", "ported:D.279"), status=_status(D_279="done")) == []


def test_a_sibling_entry_ported_to_an_open_step_is_refused() -> None:
    """A disposition is a claim; the plan decides it, so a port still open holds parity open."""
    denied = _hub_denied(_sibling("DS.1", "ported:D.279"), status=_status(D_279="ready"))
    assert denied == ["[ERR_PARITY_OPEN] DS.1 (capability DS.1): its plan step is ready, not done"]


def test_a_pending_sibling_entry_is_refused() -> None:
    """Undecided is held, never passed: no step, no decision, and the port still pending."""
    codes = sorted(f.split(" ", 1)[0] for f in _hub_denied(_sibling("RS.4", "pending")))
    assert codes == ["[ERR_PARITY_OPEN]", "[ERR_PARITY_UPSTREAM_PENDING]"]


def test_a_declined_sibling_entry_is_settled() -> None:
    """A decline names a plan decision that declines it, reviewed on disk, never a free reason."""
    entry = _sibling("OO.9", "declined:X.4")
    assert _hub_denied(entry, decisions={"X.4": "declined"}) == []


def test_a_hub_is_judged_from_its_ledgers(tmp_path: Path) -> None:
    """A hub keeps no inventory of its own: its parity is its sibling ledgers' (D.333)."""
    from plan_parity import evidence_for

    (tmp_path / "contracts" / "siblings").mkdir(parents=True)
    (tmp_path / "contracts" / "siblings.toml").write_text("[siblings]\n", encoding="utf-8")
    ledger = (
        'contract = "sibling-ledger/v2"\nsource = "sib"\n\n[[capability]]\n'
        'id = "SB.1"\nname = "born here"\ncscie103 = []\nstate = "new"\nupstream = "pending"\n'
    )
    (tmp_path / "contracts" / "siblings" / "sib.toml").write_text(ledger, encoding="utf-8")
    evidence = evidence_for(tmp_path, {}, _status())
    assert [entry.id for entry in evidence.entries] == ["SB.1"]


def test_a_hub_without_ledgers_is_refused(tmp_path: Path) -> None:
    """A hub declaring siblings with no ledger has nothing to judge: refused, never passed."""
    import pytest

    from plan_parity import hub_entries

    (tmp_path / "contracts").mkdir()
    (tmp_path / "contracts" / "siblings.toml").write_text("[siblings]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no sibling ledger"):
        hub_entries(tmp_path)
