# scripts/source_evidence_run.py
"""Only sources with their whole evidence chain reach a run (C.28, SRC-010 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is every source staged
under the raw volume's landing/, read as C.20 reads it, each beside its evidence chain.
source-evidence/v1 validates the declaration at the boundary, and runs.source_evidence, the
policy the merge gate (C.18) asks, refuses a staged source that is not admitted or lacks a
link. A listing or an evidence file that cannot be read refuses: nothing unread passes.
"""

from __future__ import annotations

import sys
from pathlib import Path

from command_outcome import announce
from source_approval_run import LANDING, UNOBSERVED, listing, staged, staged_root
from source_evidence import SUBJECT, SourceChain, SourceEvidenceCheck, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "source-evidence:run"


def chains(names: tuple[str, ...], root: Path = ROOT) -> SourceEvidenceCheck:
    """Each staged source's chain: an admitted one as declared, any other with no row."""
    admitted = {chain.source: chain for chain in observe(root).sources}
    found = [
        admitted.get(name, SourceChain(source=name, present=False, missing=[])) for name in names
    ]
    return SourceEvidenceCheck(sources=found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SourceEvidenceCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "evidence_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (C.28): each staged source judged by runs.source_evidence."""
    try:
        path = staged_root(target, root)
        if "${" in path:
            raise ValueError(f"{path} holds an unresolved name")
        observed = chains(staged(listing(f"{path}/{LANDING}")), root)
    except UNOBSERVED as failure:
        return _unjudged(f"the sources staged for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "evidence_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    held = len(observed.sources)
    message = f"{held} staged source(s) on {target}, each with its whole evidence chain"
    return enforce(announce(COMMAND, decision, "evidence_held", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
