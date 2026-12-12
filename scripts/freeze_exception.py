# scripts/freeze_exception.py
"""After the freeze only a declared exception changes the release (F.24, GOV-004).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is a release candidate: the
paths merges changed after the freeze, and the digest of the artifact built at the freeze beside
the digest of the artifact about to be released. freeze-exception/v1 carries them beside
contracts/freeze-exceptions.toml, and runs.freeze_exception decides.
"""

from __future__ import annotations

import tomllib
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, ClassVar, Literal

from pydantic import Field

from command_outcome import CommandOutcome, announce
from contract_base import Contract, Reading, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "freeze_exception"
POLICY_DIR = "policies/runs/freeze_exception"
ENTRYPOINT = "data.runs.freeze_exception.deny"
EXCEPTIONS = "contracts/freeze-exceptions.toml"

Digest = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]


class FreezeException(Contract):
    """One change declared on purpose after the freeze: its path, why, its step and its expiry."""

    path: str
    reason: str
    step: str
    expires: date


class FreezeExceptions(Contract):
    """freeze-exceptions/v1: contracts/freeze-exceptions.toml."""

    CONTRACT_ID: ClassVar[str] = "freeze-exceptions/v1"
    contract: Literal["freeze-exceptions/v1"] = "freeze-exceptions/v1"
    exceptions: tuple[FreezeException, ...] = ()


class FrozenRelease(Contract):
    """freeze-exception/v1: what changed after the freeze, both digests, and the exceptions."""

    CONTRACT_ID: ClassVar[str] = "freeze-exception/v1"
    contract: Literal["freeze-exception/v1"] = "freeze-exception/v1"
    today: date
    changed: tuple[str, ...]
    frozen_digest: Digest
    release_digest: Digest
    exceptions: tuple[FreezeException, ...]


def committed_exceptions(root: Path = ROOT) -> FreezeExceptions:
    """The freeze exceptions committed on this checkout, validated at the boundary."""
    text = (root / EXCEPTIONS).read_text(encoding="utf-8")
    return from_document(FreezeExceptions, tomllib.loads(text))


def observe(
    changed: tuple[str, ...],
    frozen_digest: str,
    release_digest: str,
    *,
    root: Path = ROOT,
    today: date | None = None,
) -> FrozenRelease:
    """A release candidate beside the freeze exceptions this checkout declares."""
    return FrozenRelease(
        today=today or datetime.now(tz=UTC).date(),
        changed=tuple(sorted(set(changed))),
        frozen_digest=frozen_digest,
        release_digest=release_digest,
        exceptions=committed_exceptions(root).exceptions,
    )


def judge(observed: FrozenRelease, *, policy: Path | None = None) -> tuple[Decision, str]:
    """runs.freeze_exception's decision over a release candidate."""
    found = evaluate(observed, SUBJECT, policy or ROOT / POLICY_DIR, ENTRYPOINT)
    return decide(found), reasons(found)


# THE GATE (F.109): the exceptions file is required and always validated, so a malformed one is
# refused even before any freeze; a release candidate is judged once release tooling writes one.
CANDIDATE = "contracts/release-candidate.toml"
COMMAND = "freeze-exception:gate"


class _Candidate(Reading):
    """contracts/release-candidate.toml, parsed straight into a model, never indexed raw."""

    changed: list[str]
    frozen_digest: Digest
    release_digest: Digest


def candidate(root: Path = ROOT, today: date | None = None) -> FrozenRelease | None:
    """The release candidate beside the committed exceptions, or None before any freeze."""
    committed_exceptions(root)
    path = root / CANDIDATE
    if not path.exists():
        return None
    read = from_document(_Candidate, tomllib.loads(path.read_text(encoding="utf-8")))
    return observe(
        tuple(read.changed),
        read.frozen_digest,
        read.release_digest,
        root=root,
        today=today,
    )


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, FrozenRelease, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "freeze_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT, today: date | None = None) -> int:
    """Judge the release candidate against the freeze, refusing what cannot be read."""
    try:
        observed = candidate(root, today)
    except (OSError, ValueError, KeyError) as failure:
        return _unjudged(f"{EXCEPTIONS} or {CANDIDATE} cannot be validated: {failure}")
    if observed is None:
        said = f"no freeze declared: {CANDIDATE} is absent and {EXCEPTIONS} is valid"
        kept = CommandOutcome.model_validate(
            {
                "command": COMMAND,
                "outcome": "success",
                "code": "no_freeze",
                "message": said,
                "data": {},
            }
        )
        print(kept.model_dump_json(indent=2))
        return 0
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "freeze_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "after the freeze only a declared exception changes the release"
    return enforce(announce(COMMAND, decision, "freeze_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
