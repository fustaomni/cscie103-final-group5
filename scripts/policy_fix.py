# scripts/policy_fix.py
"""policy:fix -- Regal's own fixer applies the fixes Regal can make, judged on the spine (D.33).

regal fix is the remediating counterpart to regal lint. It runs over the paths given, or over
policies/ when none are, and runs.policy_fix judges its exit. Regal 0.41 dropped the refusal
of uncommitted files, so no --force is passed.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from command_outcome import announce
from contract_base import Contract
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "policy:fix"
SUBJECT = "policy_fix"
POLICY = ROOT / "policies" / "runs" / "policy_fix"
ENTRYPOINT = "data.runs.policy_fix.deny"


class PolicyFix(Contract):
    """What regal fix was given, how it exited, and what it said."""

    paths: tuple[str, ...]
    exit_code: int
    output: str


def observe(paths: Sequence[str]) -> PolicyFix:
    """Run regal fix once over the paths and record its answer."""
    done = subprocess.run(["regal", "fix", *paths], capture_output=True, text=True, check=False)
    output = (done.stdout + done.stderr).strip()
    return PolicyFix(paths=tuple(paths), exit_code=done.returncode, output=output)


def main(argv: Sequence[str] | None = None) -> int:
    """policy:fix [path ...] -- fix what Regal can, then report it on the spine."""
    args = list(sys.argv[1:] if argv is None else argv) or [str(ROOT / "policies")]
    observed = observe(args)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = observed.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "policy_fix_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"regal fix ran over {', '.join(observed.paths)}"
    return enforce(announce(COMMAND, decision, "policy_fixed", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
