# scripts/incremental_streams.py
"""Enforce SLV-004's pair: seven Enefit streams run incrementally, proven five ways (B.28).

The declaration names the trigger, availableNow, how many sources stream, seven, where each keeps
its checkpoint, per source, how it writes, MERGE in foreachBatch, its watermark, none, because the
MERGE is stateless, and the five proofs of incremental behaviour (timeline, page 7). A change that
loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "incremental_streams"
POLICY = ROOT / "policies" / "runs" / "incremental_streams"
ENTRYPOINT = "data.runs.incremental_streams.deny"
STREAMS = "contracts/incremental-streams.toml"
COMMAND = "incremental-streams:gate"


class IncrementalStreams(Contract):
    """The committed declaration of how bronze reaches silver, one incremental stream per source."""

    CONTRACT_ID: ClassVar[str] = "incremental-streams/v1"
    contract: Literal["incremental-streams/v1"]
    trigger: str = Field(min_length=1)
    streams: int
    checkpoint: str = Field(min_length=1)
    write_mode: str = Field(min_length=1)
    watermark: str = Field(min_length=1)
    proofs: list[str] = Field(min_length=1)


def observe(root: Path = ROOT) -> IncrementalStreams:
    """Read the declaration, validated at the boundary."""
    return from_document(
        IncrementalStreams, tomllib.loads((root / STREAMS).read_text(encoding="utf-8"))
    )


def judge(observed: IncrementalStreams) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, IncrementalStreams, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "streams_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed stream declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{STREAMS} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "streams_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "seven availableNow MERGE streams, each with its own checkpoint, proven five ways"
    return enforce(announce(COMMAND, decision, "streams_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
