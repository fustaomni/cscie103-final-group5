# scripts/secrets_check.py
"""Every secret deploy.yml references is set, read by name only (F.165).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the secret names
.github/workflows/deploy.yml references, beside the names gh secret list returns for the
repository and for the production environment: gh lists names, never values.
secrets-check-request/v1 validates them; runs.secrets_check refuses a referenced name set on
neither level, because GitHub resolves an unset secret to an empty string and the deploy job
would only fail later, inside the deploy. tests/test_secrets_check.py proves the pair bites.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import RootModel, ValidationError

from bounded import Exited, run
from command_outcome import announce
from contract_base import Contract, Reading
from spine import decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "secrets:check"
SUBJECT = "secrets_check"
POLICY = ROOT / "policies" / "runs" / "secrets_check"
ENTRYPOINT = "data.runs.secrets_check.deny"
WORKFLOW = ".github/workflows/deploy.yml"
ENVIRONMENT = "production"
GH_DEADLINE = 60.0
REPOSITORY_LISTING = ("secret", "list", "--json", "name")
ENVIRONMENT_LISTING = (*REPOSITORY_LISTING, "--env", ENVIRONMENT)
REFERENCE = re.compile(r"\$\{\{\s*secrets\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")

Gh = Callable[[list[str]], tuple[int, str]]


class SecretsRequest(Contract):
    """secrets-check-request/v1: the names deploy.yml references, beside each level's names."""

    CONTRACT_ID: ClassVar[str] = "secrets-check-request/v1"
    contract: Literal["secrets-check-request/v1"] = "secrets-check-request/v1"
    referenced: tuple[str, ...]
    repository: tuple[str, ...]
    environment: tuple[str, ...]
    environment_name: str


class _Secret(Reading):
    """One entry of gh secret list --json name."""

    name: str


class _Listing(RootModel[tuple[_Secret, ...]]):
    """gh secret list --json name: a JSON array of names."""


def _gh(args: list[str]) -> tuple[int, str]:
    result = run(["gh", *args], deadline=GH_DEADLINE, cwd=ROOT)
    ended = result.termination
    return (ended.code if isinstance(ended, Exited) else -1), result.stdout


def referenced(root: Path) -> tuple[str, ...]:
    """Every secret name deploy.yml references, once each and sorted."""
    text = (root / WORKFLOW).read_text(encoding="utf-8")
    return tuple(sorted(set(REFERENCE.findall(text))))


def _names(gh: Gh, args: tuple[str, ...]) -> tuple[str, ...] | None:
    """The names one level holds; None when gh failed or answered something not a listing.

    GH'S EXIT CODE IS READ FIRST: 4 means not signed in, which is never "no secrets are set".
    """
    code, out = gh([*args])
    if code != 0:
        return None
    try:
        return tuple(secret.name for secret in _Listing.model_validate_json(out).root)
    except ValidationError:
        return None


def _refused(code: str, reason: str) -> int:
    """A refusal before the policy can judge: the request could not be observed."""
    rejected = schema_verdict(SUBJECT, SecretsRequest, reason)
    return enforce(announce(COMMAND, decide(rejected), code, reasons(rejected), {}))


def _unread(args: tuple[str, ...]) -> str:
    return f"gh {' '.join(args)} failed or answered something that is not a listing of names"


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT, gh: Gh = _gh) -> int:
    """secrets:check: judged by runs.secrets_check over names, never values."""
    if argv:
        return _refused("usage", f"{COMMAND} takes no arguments, got: {' '.join(argv)}")
    try:
        names = referenced(root)
    except OSError as failure:
        return _refused("evidence_unreadable", f"{WORKFLOW} cannot be read: {failure}")
    repository = _names(gh, REPOSITORY_LISTING)
    if repository is None:
        return _refused("evidence_unreadable", _unread(REPOSITORY_LISTING))
    environment = _names(gh, ENVIRONMENT_LISTING)
    if environment is None:
        return _refused("evidence_unreadable", _unread(ENVIRONMENT_LISTING))
    request = SecretsRequest(
        referenced=names,
        repository=repository,
        environment=environment,
        environment_name=ENVIRONMENT,
    )
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "secrets_unset")
        why = reasons(found)
        return enforce(announce(COMMAND, decision, code, why, {"referenced": list(names)}))
    said = f"{len(names)} secret(s) deploy.yml references, each set or given"
    return enforce(announce(COMMAND, decision, "secrets_set", said, {"referenced": list(names)}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
