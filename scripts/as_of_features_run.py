# scripts/as_of_features_run.py
"""As-of bronze feature snapshots hold where the run executes (E.25, ML-002 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the committed as-of feature
declaration the feature task reads. as-of-features/v1 validates it at the boundary, and
runs.as_of_features, the policy the merge gate (E.12) asks, decides it again before the run
builds features. A declaration that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from as_of_features import DECLARATION, SUBJECT, AsOfFeatures, judge, observe
from command_outcome import announce
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "as-of-features:run"
UNOBSERVED: tuple[type[Exception], ...] = (OSError, ValueError, KeyError)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, AsOfFeatures, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "features_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (E.25): the feature rule the run reads, judged by its policy."""
    try:
        observed = observe(root)
    except UNOBSERVED as failure:
        return _unjudged(f"{DECLARATION} cannot be observed on {target}: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "features_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"features on {target} are rebuilt as of their cutoff from append-only bronze"
    return enforce(announce(COMMAND, decision, "features_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
