# tests/test_contract_registry.py
"""One contract per concept: one model per contract id, and decisions are decision/v1 (D.292).

Ported from cs1090a-recsys A.71 and A.19 at 771684dd.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from contract_registry import ROOT, contract_findings, decision_findings, sources, stale_exceptions

ONE = 'class A(Contract):\n    contract: Literal["probe/v1"] = "probe/v1"\n'
TWO = 'class B(Contract):\n    contract: Literal["probe/v1"] = "probe/v1"\n'
DRIFT = (
    'class C(Contract):\n    CONTRACT_ID: ClassVar[str] = "probe/v2"\n'
    '    contract: Literal["probe/v3"] = "probe/v3"\n'
)
ROLLED = "from plan_models import Decision\n\n\nclass R(Contract):\n    decision: Decision\n"
PROPER = (
    "from spine import Decision\n\n\nclass S(Contract):\n    decision: Decision | None = None\n"
)


REGISTRY_ROLES = (
    '[[roles]]\nid = "data-engineer"\nduty = "builds the ingestion layers"\n\n'
    '[[roles]]\nid = "platform-engineer"\nduty = "keeps the hub and its gates"\n'
)
TRIPS = 'owner = "data-engineer"\nbackup = "platform-engineer"\n'


def _registry_repo(
    tmp_path: Path,
    *,
    family: str = "ingestion",
    approver: str = "platform-engineer",
    body: str = TRIPS,
) -> Path:
    """A repository whose one contract was approved at TRIPS' bytes (D.611)."""
    import hashlib

    root = tmp_path / "repo"
    (root / "contracts" / "ingestion").mkdir(parents=True)
    (root / "contracts" / "roles.toml").write_text(REGISTRY_ROLES, encoding="utf-8")
    (root / "contracts" / "ingestion" / "trips.toml").write_text(body, encoding="utf-8")
    approved = hashlib.sha256(TRIPS.encode("utf-8")).hexdigest()
    registry = (
        '[[families]]\nid = "ingestion"\npath = "contracts/ingestion"\n\n'
        '[[contracts]]\nid = "trips/v1"\n'
        f'family = "{family}"\npath = "contracts/ingestion/trips.toml"\n'
        f'author = "data-engineer"\napprover = "{approver}"\n'
        f'state = "approved"\napproved_sha256 = "{approved}"\n'
    )
    (root / "contracts" / "registry.toml").write_text(registry, encoding="utf-8")
    return root


def _refusal(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    import json

    import check_contract_registry

    code = check_contract_registry.main([], root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_contract_outside_a_declared_family_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A contract names a family the registry declares, or it is no governed asset (D.611)."""
    code, said = _refusal(_registry_repo(tmp_path, family="payments"), capsys)
    assert code == 2, said
    assert "trips/v1 names family 'payments', which is not declared" in said


def test_an_edit_after_approval_returns_the_contract_to_draft(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Approval binds the bytes: one edit after it and the approval no longer holds (D.611)."""
    edited = TRIPS + 'grain = "trip"\n'
    code, said = _refusal(_registry_repo(tmp_path, body=edited), capsys)
    assert code == 2, said
    assert "trips/v1 changed after its approval, so it is a draft again" in said


def test_an_author_role_cannot_approve_its_own_contract(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The role that wrote a contract never approves it: separation of duties (D.611)."""
    code, said = _refusal(_registry_repo(tmp_path, approver="data-engineer"), capsys)
    assert code == 2, said
    assert "trips/v1 is approved by its own author role, data-engineer" in said


def test_a_second_model_with_a_registered_contract_id_is_refused() -> None:
    assert contract_findings([("a.py", ONE), ("b.py", TWO), ("c.py", DRIFT)]) == [
        "probe/v1: declared by a.py::A, b.py::B",
        "c.py::C: CONTRACT_ID probe/v2 is not its contract",
    ]
    assert contract_findings(sources(ROOT)) == []


def test_only_decision_v1_may_carry_a_decision() -> None:
    assert decision_findings([("r.py", ROLLED), ("s.py", PROPER)]) == [
        "r.py:5: decision is not decision/v1"
    ]
    assert decision_findings(sources(ROOT)) == []


LISTED = 'class Readiness(Contract):\n    decision: Literal["wait", "merge", "refuse"]\n'


def test_a_listed_decision_passes_only_where_it_is_listed() -> None:
    """A policy's own answer passes in pr.Readiness, and nowhere else."""
    assert decision_findings([("scripts/pr.py", LISTED)]) == []
    assert decision_findings([("scripts/other.py", LISTED)]) == [
        "scripts/other.py:2: decision is not decision/v1"
    ]


def test_an_exception_that_matches_nothing_is_stale() -> None:
    """An exception whose field is gone is reported, so none outlives its code."""
    assert stale_exceptions([("scripts/pr.py", PROPER)]) == ["scripts/pr.py::Readiness.decision"]
    assert stale_exceptions(sources(ROOT)) == []
