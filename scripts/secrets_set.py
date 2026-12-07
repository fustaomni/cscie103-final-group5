# scripts/secrets_set.py
"""secrets:set <name> -- a declared repository secret, its value read from stdin (D.526)."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal, TextIO

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
DECLARED = Path("contracts") / "secrets.toml"
COMMAND = "secrets:set"
SUBJECT = "secrets_set"
POLICY = ROOT / "policies" / "runs" / "secrets_set"
ENTRYPOINT = "data.runs.secrets_set.deny"
USAGE = "usage: printf '%s' VALUE | mise run run secrets:set <name>"
Store = Callable[[str, str], bool]


class SetRequest(Contract):
    """What secrets:set observed before storing anything: never the value itself (D.526)."""

    name: str
    declared: tuple[str, ...]
    value_chars: int


class _Declared(Reading):
    """The secret names this project lets secrets:set store (contracts/secrets.toml)."""

    contract: Literal["secrets/v1"]
    names: tuple[str, ...] = ()


def _declared(root: Path) -> tuple[str, ...]:
    text = (root / DECLARED).read_text(encoding="utf-8")
    return from_document(_Declared, tomllib.loads(text)).names


def _store(name: str, value: str, repository: str | None = None) -> bool:
    """gh secret set with the value on stdin: never an argument, never echoed (as D.90).

    A repository, when given, is named with --repo: gh never takes secrets' repository from a
    default, so another checkout's secrets would otherwise land in this one's (D.649).
    """
    named = () if repository is None else ("--repo", repository)
    done = subprocess.run(
        ["gh", "secret", "set", name, *named],
        input=value,
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode == 0


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    store: Store | None = None,
    stdin: TextIO | None = None,
) -> int:
    """secrets:set <name> -- observe, judge, then store the value read from stdin."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    try:
        declared = _declared(root)
    except (OSError, ValueError) as unreadable:
        reason = f"{DECLARED} could not be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, {}))
    value = (stdin or sys.stdin).read().strip()
    request = SetRequest(name=args[0], declared=declared, value_chars=len(value))
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "secrets_set_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    if not (store or _store)(request.name, value):
        reason = f"gh could not set {request.name}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "store_failed", reason, observed))
    message = f"{request.name} stored from stdin"
    return enforce(announce(COMMAND, decision, "secret_stored", message, observed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
