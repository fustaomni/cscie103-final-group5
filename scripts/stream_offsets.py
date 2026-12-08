# scripts/stream_offsets.py
"""Enforce SLV-006's pair: stream offset and optimize behavior (B.30).

The declaration names each stream's trigger and write, that it keeps no state and so no
watermark, how its offsets are recorded and never forced, that an empty batch after OPTIMIZE is
tolerated, and that each source has its own checkpoint over an append-only table (timeline,
page 7). A change that loosens any of these is refused before it merges.
"""

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "stream_offsets"
POLICY = ROOT / "policies" / "runs" / "stream_offsets"
ENTRYPOINT = "data.runs.stream_offsets.deny"
DECLARATION = "contracts/stream-offsets.toml"
COMMAND = "stream-offsets:gate"


class StreamOffsets(Contract):
    """The committed declaration of how each stream reads, writes and survives maintenance."""

    CONTRACT_ID: ClassVar[str] = "stream-offsets/v1"
    contract: Literal["stream-offsets/v1"]
    trigger: str = Field(min_length=1)
    write: str = Field(min_length=1)
    state: str = Field(min_length=1)
    watermark: str = Field(min_length=1)
    offsets: str = Field(min_length=1)
    version: str = Field(min_length=1)
    optimize: str = Field(min_length=1)
    checkpoint: str = Field(min_length=1)
    source: str = Field(min_length=1)


def observe(root: Path = ROOT) -> StreamOffsets:
    """Read the declaration, validated at the boundary."""
    return from_document(
        StreamOffsets,
        tomllib.loads((root / DECLARATION).read_text(encoding="utf-8")),
    )


def judge(observed: StreamOffsets) -> tuple[Decision, str]:
    """Ask the policy, which alone decides."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, StreamOffsets, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "stream_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """Judge the committed stream-offsets declaration, refusing what cannot be read."""
    try:
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{DECLARATION} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "stream_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = "offsets explained and never forced, and an empty batch after OPTIMIZE tolerated"
    return enforce(announce(COMMAND, decision, "stream_kept", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
