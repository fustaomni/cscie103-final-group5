# scripts/one_trace.py
"""One trace runs from the gateway to every child it starts (D.190).

The gateway's run id is the trace id, unless the gateway itself was started inside a trace:
then that trace id is kept and only a new span id is made (W3C Trace Context). TRACEPARENT is
injected into a copy of the environment handed to the child; the gateway's own is never changed.
"""

from __future__ import annotations

import secrets
from collections.abc import Mapping

from nix_observability import parse_traceparent


def _span() -> str:
    """A random 8-byte span id; all zeros is invalid in W3C Trace Context."""
    span = secrets.token_hex(8)
    return span if set(span) != {"0"} else "0000000000000001"


def traceparent(run_id: str, inherited: str | None) -> str:
    """Continue an inherited trace with a new span, or start one whose trace id is the run id."""
    trace_id, _ = parse_traceparent(inherited) if inherited else (None, None)
    return f"00-{trace_id or run_id}-{_span()}-01"


def child_environment(base: Mapping[str, str], run_id: str) -> dict[str, str]:
    """A copy of base carrying this run's TRACEPARENT; base itself is left as it was."""
    return {**base, "TRACEPARENT": traceparent(run_id, base.get("TRACEPARENT"))}
