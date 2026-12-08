# scripts/parser_parity_run.py
"""Python and Spark parse every file alike where the run executes (B.61, ING-009 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed parity
record the ingestion run reads. parser-parity/v1 validates it at the boundary, and
runs.parser_parity, the policy the merge gate (B.22) asks, decides it again before the run
parses a file. A record that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from parser_parity import SUBJECT, ParserParityCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "parser-parity:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ParserParityCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "parity_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.61): the parity the run reads, judged by runs.parser_parity."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the parser parity for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "parity_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"the Python and Spark parsers agree on every typed row run on {target}"
    return enforce(announce(COMMAND, decision, "parity_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
