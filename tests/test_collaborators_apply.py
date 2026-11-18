# tests/test_collaborators_apply.py
"""collaborators:apply reconciles a repository's outside collaborators with a list (D.510).

Classmates join a group repository as outside collaborators, never as members of the owning
organization, whose base role would let members read all its private repositories. The list is
declared and changed by review; this task invites what it names, skips a pending invitation,
refuses admin or maintain, and only reports an undeclared collaborator for removal. The
observation and the inviter are injected at the task's boundary, so no proof reaches GitHub.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import pytest

from collaborators_apply import Declared, Inventory, Permission, Present, main


class _Inviter:
    """Records each invitation asked of it, and sends none."""

    def __init__(self) -> None:
        self.invited: list[str] = []

    def __call__(self, wanted: Declared) -> bool:
        self.invited.append(wanted.github)
        return True


def _declared(github: str, permission: Permission = "push") -> Declared:
    return Declared(github=github, permission=permission)


def _present(github: str, *, pending: bool = False) -> Present:
    return Present(github=github, permission="push", pending=pending)


def _run(
    capsys: pytest.CaptureFixture[str],
    declared: Sequence[Declared],
    present: Sequence[Present],
    args: Sequence[str],
) -> tuple[int, _Inviter, dict[str, object]]:
    inviter = _Inviter()
    inventory = Inventory(declared=tuple(declared), present=tuple(present))
    code = main(list(args), observe=lambda: inventory, invite=inviter)
    out = capsys.readouterr().out
    assert out, f"collaborators:apply printed nothing and exited {code}"
    outcome: dict[str, object] = json.loads(out)
    return code, inviter, outcome


def test_a_dry_run_lists_invitations_and_changes_nothing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """D.510: without --yes the invitation is named, and none is sent."""
    code, inviter, outcome = _run(capsys, [_declared("alice")], [], [])
    message = str(outcome["message"])
    assert (code, inviter.invited) == (0, []), message
    assert "would invite" in message and "alice" in message, message


def test_yes_invites_each_declared_user_once_and_skips_a_pending_invitation(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """D.510: with --yes only the user with no invitation yet is invited."""
    declared = [_declared("alice"), _declared("bob")]
    code, inviter, outcome = _run(capsys, declared, [_present("bob", pending=True)], ["--yes"])
    assert (code, inviter.invited) == (0, ["alice"]), outcome


def test_admin_or_maintain_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """D.510: a classmate never holds admin or maintain; such a list is refused, unsent."""
    code, inviter, outcome = _run(capsys, [_declared("mallory", "admin")], [], ["--yes"])
    assert code != 0 and inviter.invited == [], outcome
    assert outcome["outcome"] == "refused" and "mallory" in str(outcome["message"]), outcome


def test_an_undeclared_collaborator_is_proposed_for_removal(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """D.510: a collaborator the list does not name is reported, and nothing is removed."""
    present = [_present("alice"), _present("eve")]
    code, inviter, outcome = _run(capsys, [_declared("alice")], present, ["--yes"])
    message = str(outcome["message"])
    assert (code, inviter.invited) == (0, []), message
    assert "eve" in message and "remove" in message, message


def test_an_empty_list_proposes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    """D.510: before anyone answers, the list is empty and nothing is proposed or sent."""
    code, inviter, outcome = _run(capsys, [], [], ["--yes"])
    message = str(outcome["message"])
    assert (code, inviter.invited) == (0, []), message
    assert "nothing" in message, message
