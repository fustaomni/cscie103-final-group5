# scripts/gh_scope.py
"""auth:gh-scope add|remove <scope>: change one declared gh token scope (D.674).

WHY: deleting a hosted repository needs the delete_repo scope, which a token should hold only
while a recreation runs. contracts/gh-scopes.toml declares the scopes a task may add or remove;
runs.gh_scope decides, and the token's scopes are read from GitHub's X-OAuth-Scopes header.
"""

from __future__ import annotations

import sys
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from bounded import Exited, run
from collaborators_apply import _gh
from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "auth:gh-scope"
SUBJECT = "gh_scope"
POLICY = ROOT / "policies" / "runs" / "gh_scope"
ENTRYPOINT = "data.runs.gh_scope.deny"
DECLARED = ROOT / "contracts" / "gh-scopes.toml"
USAGE = "usage: mise run run auth:gh-scope -- add|remove <scope>"
# GITHUB KEEPS A DEVICE CODE ALIVE 15 MINUTES (D.677): gh waits that long for the person, never
# the 60 s an API call gets, and the person is sent to the page where the code is pasted.
APPROVAL_DEADLINE = 900.0
DEVICE_PAGE = "https://github.com/login/device"

Action = Literal["add", "remove"]


class ScopeRequest(Contract):
    """gh-scope-request/v1: the change asked for, the scopes declared, and the token's scopes."""

    CONTRACT_ID: ClassVar[str] = "gh-scope-request/v1"

    contract: Literal["gh-scope-request/v1"] = "gh-scope-request/v1"
    action: Action
    scope: str
    declared: tuple[str, ...]
    before: tuple[str, ...]


class _Declaration(Reading):
    contract: Literal["gh-scopes/v1"]
    scopes: tuple[str, ...] = ()


def declared(path: Path = DECLARED) -> tuple[str, ...]:
    """The scopes a task may add or remove, as contracts/gh-scopes.toml declares them."""
    text = path.read_text(encoding="utf-8")
    return from_document(_Declaration, tomllib.loads(text)).scopes


def token_scopes() -> tuple[str, ...]:
    """The token's scopes, from the X-OAuth-Scopes header of an authenticated call."""
    _, answer = _gh("api", "--include", "user")
    for line in answer.splitlines():
        key, _, value = line.partition(":")
        if key.strip().lower() == "x-oauth-scopes":
            return tuple(sorted(part.strip() for part in value.split(",") if part.strip()))
    return ()


def _terminal() -> bool:
    """Whether stdin and stderr are the person's terminal, where gh asks and they answer."""
    return sys.stdin.isatty() and sys.stderr.isatty()


def _approve(argv: list[str], deadline: float) -> bool:
    """gh on the person's own terminal for as long as a person may take (D.679)."""
    if not _terminal():
        reason = "stdin or stderr is not a terminal, where gh shows its code"
        print(f"{COMMAND}: {reason}", file=sys.stderr)
        return False
    done = run(argv, deadline=deadline, cwd=ROOT, attached=True)
    return isinstance(done.termination, Exited) and done.termination.code == 0


def refresh(
    action: str, scope: str, *, approve: Callable[[list[str], float], bool] | None = None
) -> bool:
    """gh auth refresh adding or removing one scope, approved by a person at the device page.

    gh runs on the person's terminal (D.679), where it shows its one-time code and also copies it
    to the clipboard (D.677); the person is told where to paste it, and gh waits while it lives.
    """
    flag = "--scopes" if action == "add" else "--remove-scopes"
    argv = ["gh", "auth", "refresh", "--hostname", "github.com", "--clipboard", flag, scope]
    print(
        f"{COMMAND}: open {DEVICE_PAGE} and paste the one-time code gh copies to the clipboard",
        file=sys.stderr,
    )
    return (approve or _approve)(argv, APPROVAL_DEADLINE)


def main(
    argv: Sequence[str] | None = None,
    *,
    read: Callable[[], tuple[str, ...]] | None = None,
    change: Callable[[str, str], bool] | None = None,
) -> int:
    """auth:gh-scope add|remove <scope> -- observe, judge, then change."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2 or args[0] not in ("add", "remove"):
        rejected = schema_verdict(SUBJECT, ScopeRequest, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    action: Action = "add" if args[0] == "add" else "remove"
    scope = args[1]
    request = ScopeRequest(
        action=action, scope=scope, declared=declared(), before=(read or token_scopes)()
    )
    observation = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "scope_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observation))
    changed = (change or refresh)(action, scope)
    # READ BACK, NEVER ASSUMED (D.674): the token's scopes are asked of GitHub again.
    after = (read or token_scopes)()
    data = {**observation, "after": list(after)}
    if not changed or (scope in after) != (action == "add"):
        reason = f"gh was asked to {action} {scope}, and the token now holds: {', '.join(after)}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "scope_unconfirmed", reason, data))
    message = f"{action} {scope}: the token now holds {', '.join(after)}"
    return enforce(announce(COMMAND, decision, "scope_changed", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
