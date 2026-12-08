# scripts/env_describe.py
"""env:describe -- which declared environment variables are set, never their values (D.358).

PORTED FROM cscie103-olap-oltp's environment.describe (OO.13), onto this hub's own settings
model (environment.Environment, D.3). It ends "which credentials am I using" loops without
becoming the leak it was written to prevent: a diagnostic is exactly the output someone pastes
into an issue while asking for help.

NAMES ONLY, STRICTER THAN UPSTREAM. olap-oltp prints a non-secret value verbatim; here no value
is printed at all, because a workspace host or a client id is identity this hub keeps in slots
(D.96). Each declared variable reads set or not set and says whether it is a secret; a variable
in a namespace this project owns that no field declares is named, since a typo is
indistinguishable from an unset variable where it is used; a git routing variable is named,
since it redirects every git call.

IT REPORTS, IT DOES NOT JUDGE. A malformed value still reads as set: the gate that needs it
judges it. The run is still decided on the spine, which refuses an absent observation.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, Literal

from pydantic import JsonValue

from command_outcome import announce
from contract_base import Contract
from environment import (
    declared_aliases,
    present_routing,
    secret_aliases,
    set_aliases,
    unknown_owned_variables,
)
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "env:describe"
SUBJECT = "env_describe"
POLICY = ROOT / "policies" / "runs" / "env_describe"
ENTRYPOINT = "data.runs.env_describe.deny"
# THE VARIABLES THAT SELECT A MACHINE'S MODE come first (D.429).
MODE_SELECTING = ("MISE_ENV",)


class VariablePresence(Contract):
    """One declared variable: its name, whether it is set, and whether it is a secret."""

    name: str
    set: bool
    secret: bool


class EnvDescription(Contract):
    """env-description/v1: the environment by name, with no value anywhere in it (D.358)."""

    CONTRACT_ID: ClassVar[str] = "env-description/v1"

    contract: Literal["env-description/v1"] = "env-description/v1"
    declared: tuple[VariablePresence, ...]
    undeclared_owned: tuple[str, ...]
    git_routing: tuple[str, ...]


def observe() -> EnvDescription:
    """Read which declared variables are present, by name; no value is ever taken."""
    present = set_aliases()
    secrets = secret_aliases()
    declared = tuple(
        VariablePresence(name=name, set=name in present, secret=name in secrets)
        for name in sorted(
            declared_aliases(), key=lambda alias: (alias not in MODE_SELECTING, alias)
        )
    )
    undeclared = tuple(sorted(unknown_owned_variables()))
    return EnvDescription(
        declared=declared, undeclared_owned=undeclared, git_routing=present_routing()
    )


def main() -> int:
    """Describe the environment, judged on the spine: names and booleans are the whole data."""
    observed = observe()
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "env_describe_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    count = sum(1 for item in observed.declared if item.set)
    message = (
        f"{count} of {len(observed.declared)} declared variable(s) set; "
        f"{len(observed.undeclared_owned)} undeclared in an owned namespace"
    )
    data: dict[str, JsonValue] = {
        "declared": [
            {"name": item.name, "set": item.set, "secret": item.secret}
            for item in observed.declared
        ],
        "undeclared_owned": list(observed.undeclared_owned),
        "git_routing": list(observed.git_routing),
    }
    return enforce(announce(COMMAND, decision, "environment_described", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
