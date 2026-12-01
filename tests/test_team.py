# tests/test_team.py
"""The team is declared in this repository: five teammates beside its owner (A.4, A.5).

Each teammate is an outside collaborator at push, GitHub's Write: the least permission that lets
a contributor push branches and open pull requests, never admin or maintain, and never an
organization member, whose base role would reach every private repository the organization owns.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from contract_base import Reading, from_document
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
COLLABORATORS = ROOT / "contracts" / "collaborators.toml"
TEAM_SIZE = 5


class _Collaborator(Reading):
    github: str
    permission: str = "push"


class _Collaborators(Reading):
    collaborators: tuple[_Collaborator, ...] = ()


def test_the_team_is_declared_as_push_collaborators() -> None:
    """Five distinct GitHub usernames are declared, each at push."""
    text = COLLABORATORS.read_text(encoding="utf-8")
    declared = from_document(_Collaborators, tomllib.loads(text)).collaborators
    assert len({one.github.lower() for one in declared}) == TEAM_SIZE, declared
    assert len(declared) == TEAM_SIZE, declared
    assert all(one.permission == "push" for one in nonempty(declared)), declared
