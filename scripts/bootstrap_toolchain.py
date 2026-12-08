# scripts/bootstrap_toolchain.py
"""bootstrap:toolchain -- the pinned mise and gh, planned and judged on the spine (D.348).

PORTED FROM cs1090a-recsys's bootstrap_toolchain (RS.2), IN TWO LAYERS. The installer is
bootstrap/toolchain_prelude.py: standard library only, because on a machine with nothing yet
(FAS OnDemand) no pydantic, OPA or mise exists, and it is run there directly. This task is the
same work where the environment does exist: it runs the prelude through the bounded runner,
reads its envelope into a model, and judges it on the spine, so an unsupported platform, an
unreadable declaration, a failed download or a digest mismatch is refused by rule.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import JsonValue, ValidationError

from bounded import run
from command_outcome import CommandOutcome, announce
from contract_base import Contract
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "bootstrap:toolchain"
SUBJECT = "toolchain"
POLICY = ROOT / "policies" / "runs" / "bootstrap_toolchain"
ENTRYPOINT = "data.runs.bootstrap_toolchain.deny"
PRELUDE = ROOT / "bootstrap" / "toolchain_prelude.py"
DEADLINE = 900.0
USAGE = "usage: bootstrap:toolchain [--yes]"


class ToolchainRun(Contract):
    """toolchain-run/v1: what the prelude answered, read through a model."""

    CONTRACT_ID: ClassVar[str] = "toolchain-run/v1"

    contract: Literal["toolchain-run/v1"] = "toolchain-run/v1"
    answered: bool
    detail: str
    code: str
    problem: str
    message: str
    data: dict[str, JsonValue]


def observe(args: list[str]) -> ToolchainRun:
    """Run the prelude and read its envelope; an envelope that does not parse is unanswered."""
    result = run([sys.executable, str(PRELUDE), *args], deadline=DEADLINE, cwd=ROOT)
    try:
        said = CommandOutcome.model_validate_json(result.stdout)
    except ValidationError as error:
        detail = " / ".join(str(error).splitlines()[:2])
        return ToolchainRun(answered=False, detail=detail, code="", problem="", message="", data={})
    problem = said.data.get("problem")
    return ToolchainRun(
        answered=True,
        detail="",
        code=said.code,
        problem=problem if isinstance(problem, str) else "",
        message=said.message,
        data=said.data,
    )


def _usage(args: list[str]) -> int:
    refused = CommandOutcome.model_validate(
        {
            "command": COMMAND,
            "outcome": "refused",
            "code": "usage",
            "message": f"{USAGE}  (got {args})",
            "data": {},
        }
    )
    print(refused.model_dump_json(indent=2))
    return refused.exit_code


def main(argv: Sequence[str] | None = None) -> int:
    """Plan, or with --yes install, the pinned toolchain, refused on the spine by rule."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args not in ([], ["--yes"]):
        return _usage(args)
    observed = observe(args)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "toolchain_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed.data))
    return enforce(announce(COMMAND, decision, observed.code, observed.message, observed.data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
