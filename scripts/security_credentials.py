# scripts/security_credentials.py
"""security:credentials -- refuse while a credential this hub retired is live or unseen (D.354).

PORTED FROM cs1090a-recsys's security:credentials (RS.28). Three credentials were carried as a
to-do across sessions and each session repeated the note while revoking nothing: a note is not a
revocation. Only what contracts/retired-credentials.toml names is judged, so a working laptop's
keys are never a finding.

NO SECRET IS RECORDED. A credential is named by what GitHub reports, never by its value; GitHub's
key lists are read into a model holding an id and a title only, so the material it returns is
dropped where it enters. A token's value is deliberately not held, so a token is never confirmed
gone: a person revokes it and removes it from the declaration.

OBSERVE, ACT, OBSERVE. 200 with the key present is live, the key absent is revoked, and anything
GitHub did not answer is unverifiable, which is never clean. --revoke plans each deletion and
says what it may disturb first (a deploy key's repository's last push); --revoke --yes deletes,
then judges again, because an intent is not an outcome.
"""

from __future__ import annotations

import sys
import tomllib
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import AwareDatetime, Field, JsonValue, TypeAdapter, ValidationError

from bounded import Exited, run
from command_outcome import CommandOutcome, announce
from contract_base import Contract, Reading, from_document
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "security:credentials"
SUBJECT = "credentials"
POLICY = ROOT / "policies" / "runs" / "credentials"
ENTRYPOINT = "data.runs.credentials.deny"
DECLARATION = Path("contracts") / "retired-credentials.toml"
GH_DEADLINE = 60.0
USAGE = "usage: security:credentials [--revoke [--yes]]"
REVOCATION_ADVICE = (
    "Revoke it at https://github.com/settings/tokens, then remove it from the declaration; "
    "its value is not held, so nothing here can confirm it"
)

Kind = Literal["ssh-key", "deploy-key", "token"]
State = Literal["live", "revoked", "unverifiable"]
Gh = Callable[[list[str]], tuple[int, str]]


class Retired(Contract):
    """One credential that must not exist, and why."""

    kind: Kind
    identity: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class RetiredCredentials(Contract):
    """retired-credentials/v1: the credentials this hub declares must not exist."""

    CONTRACT_ID: ClassVar[str] = "retired-credentials/v1"

    contract: Literal["retired-credentials/v1"] = "retired-credentials/v1"
    retired: tuple[Retired, ...]


class Credential(Contract):
    """One retired credential's state, by identity, never by value."""

    kind: Kind
    identity: str
    state: State
    reason: str


class CredentialAudit(Contract):
    """credential-audit/v1: every retired credential's state, observed at one moment."""

    CONTRACT_ID: ClassVar[str] = "credential-audit/v1"

    contract: Literal["credential-audit/v1"] = "credential-audit/v1"
    readable: bool
    detail: str
    observed_at: AwareDatetime
    credentials: tuple[Credential, ...]


class _Key(Reading):
    """A key as GitHub lists it: its id and title, and nothing of its material."""

    id: int
    title: str = ""


KEYS = TypeAdapter(list[_Key])


def read_from_github(args: list[str]) -> tuple[int, str]:
    """gh through the bounded runner: a deadline and a typed ending."""
    result = run(["gh", *args], deadline=GH_DEADLINE, cwd=ROOT)
    ended = result.termination
    return (ended.code if isinstance(ended, Exited) else -1), result.stdout


def retired(root: Path) -> RetiredCredentials:
    """The declaration, read through a model."""
    text = (root / DECLARATION).read_text(encoding="utf-8")
    return from_document(RetiredCredentials, tomllib.loads(text))


def _listed(gh: Gh, path: str) -> list[_Key] | None:
    """The keys GitHub lists at path, or None when it did not answer."""
    code, out = gh(["api", path])
    if code != 0:
        return None
    try:
        return KEYS.validate_json(out)
    except ValidationError:
        return None


def _credential(item: Retired, state: State, reason: str) -> Credential:
    return Credential(kind=item.kind, identity=item.identity, state=state, reason=reason)


def _judge(item: Retired, gh: Gh) -> tuple[Credential, tuple[str, ...]]:
    """A retired credential's state now, and the deletions that would revoke it."""
    if item.kind == "token":
        return _credential(item, "unverifiable", f"{item.reason}. {REVOCATION_ADVICE}"), ()
    path = "user/keys" if item.kind == "ssh-key" else f"repos/{item.identity}/keys"
    keys = _listed(gh, path)
    if keys is None:
        return _credential(item, "unverifiable", f"GitHub did not answer for {path}"), ()
    held = [key for key in keys if item.kind == "deploy-key" or key.title == item.identity]
    if not held:
        return _credential(item, "revoked", "no longer present"), ()
    reason = f"{len(held)} still present: {item.reason}"
    return _credential(item, "live", reason), tuple(f"{path}/{key.id}" for key in held)


def _disturbs(item: Credential, gh: Gh) -> str:
    """What a deletion may break, said before anything goes."""
    if item.kind != "deploy-key":
        return "an account key: no repository records which machine uses it"
    code, out = gh(["api", f"repos/{item.identity}", "--jq", ".pushed_at"])
    return f"last push {out.strip()}" if code == 0 and out.strip() else "last push unknown"


def _refused(code: str, message: str) -> int:
    outcome = CommandOutcome.model_validate(
        {"command": COMMAND, "outcome": "refused", "code": code, "message": message, "data": {}}
    )
    print(outcome.model_dump_json(indent=2))
    return outcome.exit_code


def main(argv: Sequence[str] | None = None, root: Path = ROOT, gh: Gh = read_from_github) -> int:
    """Judge every retired credential; with --revoke plan, with --yes delete and judge again."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args not in ([], ["--revoke"], ["--revoke", "--yes"]):
        return _refused("usage", f"{USAGE}  (got {args})")
    planned: list[JsonValue] = []
    try:
        declared = retired(root)
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as error:
        first = " / ".join(str(error).splitlines()[:2])
        audit = CredentialAudit(
            readable=False, detail=first, observed_at=datetime.now(UTC), credentials=()
        )
    else:
        judged = [_judge(item, gh) for item in declared.retired]
        for credential, deletions in judged:
            if args and deletions:
                planned.append(
                    {
                        "identity": credential.identity,
                        "deletes": list(deletions),
                        "disturbs": _disturbs(credential, gh),
                    }
                )
        if args == ["--revoke", "--yes"]:
            for _, deletions in judged:
                for path in deletions:
                    gh(["api", "-X", "DELETE", path])
            judged = [_judge(entry, gh) for entry in declared.retired]
        audit = CredentialAudit(
            readable=True,
            detail="",
            observed_at=datetime.now(UTC),
            credentials=tuple(credential for credential, _ in judged),
        )
    found = evaluate(audit, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data: dict[str, JsonValue] = {
        "planned": planned,
        "credentials": [item.model_dump(mode="json") for item in audit.credentials],
    }
    if decision.action != "proceed":
        code = refusal_code(decision, "credentials_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"{len(audit.credentials)} retired credential(s) checked: none live, none unseen"
    return enforce(announce(COMMAND, decision, "credentials_retired", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
