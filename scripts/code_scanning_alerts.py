# scripts/code_scanning_alerts.py
"""code-scanning:alerts <pr> -- the open code scanning alerts on a pull request, as data (F.196).

A PROMOTION BLOCKED BY A CHECK NOBODY COULD READ. release:promote refused with "CodeQL concluded
unacceptably": code scanning merge protection held develop's promotion to main, and pr:logs read
no failed run, because the CodeQL results check is not a workflow run. This reads the open alerts
on the pull request's merge ref, refs/pull/<n>/merge, through gh api, each parsed by its model at
the boundary, and runs.code_scanning names every blocking one by tool, rule, file and line.

UNREAD IS NEVER CLEAR. An answer gh could not give, or that does not parse, is refused, never
reported as no alerts.

THE CHECK OUTRANKS THE LIST (F.200). On #480 the alert list read empty while CodeQL failed on a
high-severity alert. The CodeQL check runs on the head are read too, and a failed run is refused
whatever the list says; check-run:read <pr> CodeQL then names its annotated lines.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import RootModel, ValidationError

from bounded import Exited, run
from check_run_read import observe as read_check
from command_outcome import announce
from contract_base import Contract, Reading
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "code-scanning:alerts"
SUBJECT = "code_scanning"
POLICY = ROOT / "policies" / "runs" / "code_scanning"
ENTRYPOINT = "data.runs.code_scanning.deny"
GH_DEADLINE = 60.0
CHECK = "CodeQL"
USAGE = "usage: mise run run code-scanning:alerts <pull request number>   e.g. 480"

Gh = Callable[[list[str]], tuple[int, str]]


class Alert(Contract):
    """One open code scanning alert on the pull request's merge ref."""

    number: int
    tool: str
    rule: str
    severity: str
    security_severity: str | None
    path: str
    line: int
    description: str


class AlertsRequest(Contract):
    """What code-scanning:alerts observed: the pull request, whether gh answered, the alerts."""

    pull: int
    readable: bool
    alerts: tuple[Alert, ...]
    check: str = CHECK
    check_readable: bool = False
    check_conclusions: tuple[str, ...] = ()


class _Rule(Reading):
    id: str
    severity: str | None = None
    security_severity_level: str | None = None
    description: str = ""


class _Tool(Reading):
    name: str


class _Location(Reading):
    path: str = ""
    start_line: int = 0


class _Instance(Reading):
    location: _Location = _Location()


class _Alert(Reading):
    number: int
    rule: _Rule
    tool: _Tool
    most_recent_instance: _Instance = _Instance()


class _Pages(RootModel[tuple[tuple[_Alert, ...], ...]]):
    """gh api --paginate --slurp answers with one array per page."""


def _gh(args: list[str]) -> tuple[int, str]:
    result = run(["gh", *args], deadline=GH_DEADLINE, cwd=ROOT)
    ended = result.termination
    return (ended.code if isinstance(ended, Exited) else -1), result.stdout


def _alert(one: _Alert) -> Alert:
    where = one.most_recent_instance.location
    return Alert(
        number=one.number,
        tool=one.tool.name,
        rule=one.rule.id,
        severity=one.rule.severity or "none",
        security_severity=one.rule.security_severity_level,
        path=where.path,
        line=where.start_line,
        description=one.rule.description,
    )


def observe(pull: int, gh: Gh) -> AlertsRequest:
    """The open alerts on the pull request's merge ref, or an unreadable request."""
    ref = f"refs/pull/{pull}/merge"
    path = f"repos/{{owner}}/{{repo}}/code-scanning/alerts?ref={ref}&state=open&per_page=100"
    code, out = gh(["api", "--paginate", "--slurp", path])
    try:
        pages = _Pages.model_validate_json(out).root if code == 0 else None
    except ValidationError:
        pages = None
    alerts = () if pages is None else tuple(_alert(one) for page in pages for one in page)
    runs = read_check(pull, CHECK, gh)
    return AlertsRequest(
        pull=pull,
        readable=pages is not None,
        alerts=alerts,
        check=CHECK,
        check_readable=runs.readable and bool(runs.runs),
        check_conclusions=tuple(one.conclusion or one.status for one in runs.runs),
    )


def main(argv: Sequence[str] | None = None, *, gh: Gh = _gh) -> int:
    """code-scanning:alerts <pr> -- name every blocking open alert, refusing what is unread."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1 or not args[0].isdigit():
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    request = observe(int(args[0]), gh)
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = request.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "alerts_open")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"no blocking code scanning alert on pull request {request.pull}"
    return enforce(announce(COMMAND, decision, "alerts_clear", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
