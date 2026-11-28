# tests/test_onboarding.py
"""A role's machine runs the project toolchain (A.23).

REAL OPA JUDGES EVERY PROOF: onboarding/v1 validates the records and runs.onboarding decides,
so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

import onboarding
from nonvacuous import nonempty
from onboarding import Onboarded, Onboarding

RUN = "b188d4e2-902e-4552-a9e3-9c8c329e3701"


def _judged(
    *, outcome: str = "satisfied", platform: str = "aarch64-darwin", run_id: str = RUN
) -> tuple[str, str]:
    record = Onboarded(
        role="data-engineer-ingestion", platform=platform, outcome=outcome, run_id=run_id
    )
    decision, said = onboarding.judge(Onboarding(records=(record,)))
    return decision.action, said


def test_a_satisfied_record_proceeds() -> None:
    """A.23: the passing case, so each refusal below is the rule biting."""
    action, said = _judged()
    assert action == "proceed", said


def test_a_role_onboarded_without_a_passing_nix_contract_run_is_refused() -> None:
    """A.23: only a satisfied nix:contract run onboards a role's machine."""
    action, said = _judged(outcome="unsatisfied")
    assert action != "proceed"
    assert "unsatisfied" in said


def test_every_onboarding_record_names_its_platform_and_run() -> None:
    """A.23: a record without its platform or its run id proves nothing."""
    for field in nonempty(("platform", "run_id")):
        action, said = _judged(**{field: ""})
        assert action != "proceed", field
        assert field in said, said


def test_the_committed_records_proceed() -> None:
    """A.23: the records on this ref are judged as committed, not only as built here."""
    decision, said = onboarding.judge(onboarding.observe())
    assert decision.action == "proceed", said
