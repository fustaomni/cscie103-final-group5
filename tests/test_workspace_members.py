# tests/test_workspace_members.py
"""workspace:members reconciles the team's workspace users with a declared list (D.511).

The identity API is replaced by an inventory the proof builds and an apply it records, so no
proof reaches a workspace.
"""

from __future__ import annotations

import pytest

import workspace_members
from command_outcome import CommandOutcome
from library_errors import ToolFailedError
from workspace_members import CATALOG_PRIVILEGES, SCHEMA_PRIVILEGES, Inventory, MembersRequest

A = "a@example.invalid"
B = "b@example.invalid"
Z = "z@example.invalid"


def _inventory(
    declared: tuple[str, ...] = (),
    *,
    users: tuple[str, ...] = (),
    members: tuple[str, ...] = (),
    schema: tuple[str, ...] = SCHEMA_PRIVILEGES,
) -> Inventory:
    return Inventory(
        declared=declared,
        team_group="example_team",
        users=users,
        members=members,
        schema_privileges=schema,
        catalog_privileges=CATALOG_PRIVILEGES,
    )


def _run(
    capsys: pytest.CaptureFixture[str], inventory: Inventory, *args: str
) -> tuple[int, CommandOutcome, list[MembersRequest]]:
    applied: list[MembersRequest] = []

    def apply(request: MembersRequest) -> bool:
        applied.append(request)
        return True

    code = workspace_members.main(list(args), observe=lambda: inventory, apply=apply)
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out), applied


def test_a_dry_run_lists_additions_and_changes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    """Each declared email the workspace lacks is proposed, and nothing is applied."""
    code, outcome, applied = _run(capsys, _inventory((A, B)))
    assert code == 0, outcome
    assert outcome.code == "apply_planned", outcome
    assert outcome.data["additions"] == [A, B], outcome
    assert applied == [], applied


def test_yes_adds_each_declared_user_and_membership_once(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """With --yes, only the user and the membership still missing are applied, once."""
    inventory = _inventory((A, B), users=(A,), members=(A,))
    code, outcome, applied = _run(capsys, inventory, "--yes")
    assert code == 0, outcome
    assert outcome.code == "applied", outcome
    assert [(one.additions, one.memberships) for one in applied] == [((B,), (B,))], applied


def test_the_team_group_holds_exactly_its_schema_privileges(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A missing schema privilege is proposed, and one beyond the team's is reported."""
    held = ("USE_SCHEMA", "SELECT", "ALL_PRIVILEGES")
    code, outcome, _ = _run(capsys, _inventory(schema=held))
    assert code == 0, outcome
    assert outcome.data["grants_missing"] == ["CREATE_TABLE", "MODIFY"], outcome
    assert outcome.data["grants_extra"] == ["ALL_PRIVILEGES"], outcome


def test_an_undeclared_member_is_proposed_for_removal(capsys: pytest.CaptureFixture[str]) -> None:
    """A team member nobody declared is reported for removal, never removed here."""
    inventory = _inventory((A,), users=(A, Z), members=(A, Z))
    code, outcome, applied = _run(capsys, inventory, "--yes")
    assert code == 0, outcome
    assert outcome.data["removals"] == [Z], outcome
    assert applied == [], applied
    assert Z in outcome.message, outcome


def test_an_empty_list_proposes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    """No declared member and every privilege held: nothing is proposed or applied."""
    code, outcome, applied = _run(capsys, _inventory(), "--yes")
    assert code == 0, outcome
    proposed = (outcome.data["additions"], outcome.data["removals"], outcome.data["grants_missing"])
    assert proposed == ([], [], []), outcome
    assert applied == [], applied


def test_an_unavailable_identity_api_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """An identity API that does not answer refuses as unreadable evidence, never as empty."""

    def unreachable() -> Inventory:
        raise ToolFailedError(
            "databricks api get failed", remediation="Run auth:login.", tool="databricks"
        )

    code = workspace_members.main([], observe=unreachable, apply=lambda request: True)
    outcome = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert code != 0, outcome
    assert outcome.code == "evidence_unreadable", outcome
