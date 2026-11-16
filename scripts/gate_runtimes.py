# scripts/gate_runtimes.py
"""Each gate's runtime as recorded on the machines the project runs on (D.462).

A DEADLINE WAS A GUESS. check_all.py sized each one loosely from runtimes observed on the
laptop (D.176) and recorded none of them, so a machine that runs a gate slower outgrew its
deadline with nothing to say so: on FAS OnDemand the type gates timed out at 300 seconds.
contracts/gate-runtimes.toml records each slow run, and every deadline must be at least
HEADROOM times the slowest of them; a run that timed out took at least the deadline it hit.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field, model_validator

from contract_base import Contract, from_document

ROOT = Path(__file__).resolve().parent.parent
RUNTIMES = Path("contracts") / "gate-runtimes.toml"
HEADROOM = 2.0


class Runtime(Contract):
    """One run of one gate on one machine, and the run it was recorded from."""

    gate: str = Field(min_length=1)
    machine: str = Field(pattern="^[a-z0-9][a-z0-9-]*$")
    seconds: float = Field(gt=0)
    timed_out: bool = False
    # THE DEADLINE A TIMED-OUT RUN HIT: it ran at least that long, so it is the floor.
    deadline: float | None = Field(default=None, gt=0)
    run: str = Field(min_length=1)

    @model_validator(mode="after")
    def _a_timeout_names_its_deadline(self) -> Runtime:
        if self.timed_out != (self.deadline is not None):
            raise ValueError("a timed-out run names the deadline it hit, and only it does")
        return self


class GateRuntimes(Contract):
    """gate-runtimes/v1: the recorded runtimes every gate deadline is checked against."""

    CONTRACT_ID: ClassVar[str] = "gate-runtimes/v1"

    contract: Literal["gate-runtimes/v1"] = "gate-runtimes/v1"
    runtimes: tuple[Runtime, ...] = ()


def recorded(root: Path = ROOT) -> tuple[Runtime, ...]:
    """The committed runtimes."""
    text = (root / RUNTIMES).read_text(encoding="utf-8")
    return from_document(GateRuntimes, tomllib.loads(text)).runtimes


def floor(runtime: Runtime) -> float:
    """The least a run took: a timed-out run took at least the deadline it hit."""
    return max(runtime.seconds, runtime.deadline or 0.0)


def shortfalls(deadlines: Mapping[str, float], runtimes: Sequence[Runtime]) -> tuple[str, ...]:
    """Each gate whose deadline is under HEADROOM times its slowest recorded run."""
    short: list[str] = []
    for gate, deadline in deadlines.items():
        needed = [HEADROOM * floor(runtime) for runtime in runtimes if runtime.gate == gate]
        if needed and deadline < max(needed):
            short.append(f"{gate}: {deadline:g}s < {max(needed):g}s")
    return tuple(short)


def unknown(deadlines: Mapping[str, float], runtimes: Sequence[Runtime]) -> tuple[str, ...]:
    """Each recorded gate no deadline is declared for: a stale or misspelt record."""
    return tuple(sorted({runtime.gate for runtime in runtimes} - set(deadlines)))
