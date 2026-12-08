# scripts/bronze_contract_run.py
"""Bronze stays append-only and refuses rescued data where the run executes (B.62, ING-005 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed bronze
declaration the ingestion run reads. bronze-contract/v1 validates it at the boundary, and
runs.bronze_contract, the policy the merge gate (B.23) asks, decides it again before the run
writes bronze. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from bronze_contract import SUBJECT, BronzeContractCheck, judge, observe
from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "bronze-contract:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, BronzeContractCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "bronze_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (B.62): the bronze contract the run reads, judged by its policy."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"the bronze contract for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "bronze_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"bronze on {target} is append-only and refuses any batch with rescued data"
    return enforce(announce(COMMAND, decision, "bronze_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
