# scripts/run_watch.py
"""run:watch <id> -- a detached run read back: still running, or exited with its code (D.428)."""

from __future__ import annotations

import sys
from collections.abc import Sequence

import run_detach
from command_outcome import announce
from run_detach import ROOT, watch
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

WATCH = "run:watch"
SUBJECT = "run_watch"
POLICY = ROOT / "policies" / "runs" / "run_watch"
ENTRYPOINT = "data.runs.run_watch.deny"


def main(argv: Sequence[str] | None = None) -> int:
    """Read one launch back by the id run:detach reported, judged on the spine."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1 or not (run_detach.RUNS / f"{args[0]}.json").exists():
        reason = f"usage: run:watch <id>, an id run:detach reported  (got {args})"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(WATCH, stopped, "usage_invalid", reason, {}))
    state = watch(args[0])
    data: dict[str, object] = state.model_dump(mode="json")
    found = evaluate(state, SUBJECT, POLICY, ENTRYPOINT)
    judged = decide(found)
    if judged.action != "proceed":
        code = refusal_code(judged, "watch_refused")
        return enforce(announce(WATCH, judged, code, reasons(found), data))
    seen = "running" if state.running else f"exited with {state.exit_code}"
    return enforce(announce(WATCH, judged, "watched", f"{state.id} {seen}", data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
