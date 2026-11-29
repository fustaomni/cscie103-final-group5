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

from contract_base import Contract, from_document
from spine import Decision, decide, evaluate, reasons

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
