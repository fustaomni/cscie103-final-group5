# tests/test_team_answered.py
"""Every teammate who has answered is an outside collaborator at push (A.8).

A.4 waits for all five teammates; A.8 invites each one as they answer, so the repository never
waits on the slowest reply. Push is GitHub's Write: enough to push branches and open pull
requests, never admin or maintain.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from contract_base import Reading, from_document
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
COLLABORATORS = ROOT / "contracts" / "collaborators.toml"
TEAM_SIZE = 5
FREEZE = ROOT / "contracts" / "freeze.toml"
# REVISIT IF a teammate answers or changes account: the GitHub usernames given in Slack.
ANSWERED = frozenset({"joeross999", "paulu3", "amano-20", "madisondong", "vaibhav-ahuja028"})


class _Collaborator(Reading):
    github: str
    permission: str


class _Collaborators(Reading):
    collaborators: tuple[_Collaborator, ...] = ()


class _Freeze(Reading):
    """contracts/freeze.toml: only whether the code freeze holds (F.182)."""

    holds: bool = False


def _expected() -> str:
    """Push is the team's standing permission; while the code freeze holds it is pull (F.182)."""
    frozen = _Freeze.model_validate(tomllib.loads(FREEZE.read_text(encoding="utf-8"))).holds
    return "pull" if frozen else "push"


def test_every_answered_teammate_is_a_push_collaborator() -> None:
    """Each answered username is declared once, at push or frozen pull, and nobody else is."""
    text = COLLABORATORS.read_text(encoding="utf-8")
    declared = from_document(_Collaborators, tomllib.loads(text)).collaborators
    names = [one.github.lower() for one in declared]
    assert set(names) >= ANSWERED, names
    assert len(names) == len(set(names)) <= TEAM_SIZE, names
    assert all(one.permission == _expected() for one in nonempty(declared)), declared
