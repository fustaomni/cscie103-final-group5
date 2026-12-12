# scripts/repository_identity.py
"""repository_identity -- a mutation runs only in the repository the project pins (D.160).

contracts/project-identity.toml declares the repository. repository-identity/v1 carries it and
the repository origin names, each reduced to host/owner/name, so every spelling of one remote is
one repository; policies/runs/repository_identity refuses an origin naming any other, or none.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import field_validator

from contract_base import Contract
from git_observe import GitOutput, git
from project_identity import load as load_identity
from spine import Decision, decide, evaluate

ROOT = Path(__file__).resolve().parent.parent
DECLARATION = Path("contracts") / "project-identity.toml"
SUBJECT = "repository_identity"
POLICY = ROOT / "policies" / "runs" / "repository_identity"
ENTRYPOINT = "data.runs.repository_identity.deny"
# git@host:owner/name, ssh://[user@]host[:port]/owner/name and https://host/owner/name alike.
_REMOTE = re.compile(
    r"^(?:[a-z+]+://)?(?:[^@/]+@)?(?P<host>[^/:]+)(?::\d+)?[:/](?P<path>.+?)(?:\.git)?/*$"
)


def canonical(remote: str) -> str:
    """One spelling for one repository: host/owner/name, the host lowercased; empty if none."""
    found = _REMOTE.match(remote.strip())
    return "" if found is None else f"{found['host'].lower()}/{found['path']}"


class RepositoryIdentity(Contract):
    """repository-identity/v1: the repository declared, and the one origin names, as host/path."""

    CONTRACT_ID: ClassVar[str] = "repository-identity/v1"

    contract: Literal["repository-identity/v1"] = "repository-identity/v1"
    declared: str
    observed: str

    @field_validator("declared", "observed")
    @classmethod
    def _canonical(cls, value: str) -> str:
        return canonical(value)


def observe(root: Path = ROOT) -> RepositoryIdentity:
    """The declared repository, and the one origin names; a checkout with no origin names none."""
    declared = load_identity(root).repository
    found = git(root, "remote", "get-url", "origin")
    observed = found.stdout.strip() if isinstance(found, GitOutput) else ""
    return RepositoryIdentity(declared=str(declared), observed=observed)


def judge(identity: RepositoryIdentity) -> Decision:
    """runs.repository_identity's decision on what was observed."""
    return decide(evaluate(identity, SUBJECT, POLICY, ENTRYPOINT))


def check() -> Decision:
    """The gateway's question before a mutation: is this the repository the project pins?"""
    return judge(observe())
