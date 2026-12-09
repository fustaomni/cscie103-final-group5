# scripts/auth_describe.py
"""auth:describe: how the Databricks CLI authenticates, reported on the spine (D.90).

THE TASK IT REPLACES ran databricks auth describe and printed whatever it said. Here the CLI is
asked for JSON, never with --sensitive, and never with --host, which the CLI once ignored and so
described another workspace (databricks/cli#5343). The answer is read into a model declaring only
what may be reported: the status, the user, the auth type, the host, each attribute's name with
the kind of source it came from, and where tokens are kept. No attribute's value is even loaded,
so a CLI that unmasked a secret still could not have it printed. A failed authentication is
refused by runs.auth_describe, and the CLI's error is never loaded: it carries config values.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import Field

from ci_secret import _read
from command_outcome import announce
from contract_base import Contract, Reading
from library_errors import ToolFailedError, ToolOutputUnreadableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "policies" / "runs" / "auth_describe"
ENTRYPOINT = "data.runs.auth_describe.deny"
SUBJECT = "auth_describe"
COMMAND = "auth:describe"
DESCRIBE = ("auth", "describe", "--output", "json")

Runner = Callable[[Sequence[str]], str | None]


class _Source(Reading):
    type: str


class _Attribute(Reading):
    """An attribute's provenance only: its value is deliberately not a field."""

    source: _Source
    auth_type_mismatch: bool = False


class _Details(Reading):
    auth_type: str = ""
    host: str = ""
    configuration: dict[str, _Attribute] = Field(default_factory=dict)


class _Storage(Reading):
    mode: str = ""


class _Described(Reading):
    """The CLI's answer, without its error text, which can carry configuration values."""

    status: str
    username: str = ""
    details: _Details = Field(default_factory=_Details)
    token_storage: _Storage = Field(default_factory=_Storage)


class AuthDescription(Contract):
    """How the CLI reported its authentication: facts only, never a value (D.90)."""

    cli_status: str
    username: str
    auth_type: str
    host: str
    sources: dict[str, str]
    mismatched: tuple[str, ...]
    token_storage: str


def _run(args: Sequence[str]) -> str | None:
    """The CLI's JSON answer, or None when it gave none; its stderr is never echoed."""
    done = subprocess.run(["databricks", *args], capture_output=True, text=True, check=False)
    return done.stdout or None


def _description(run: Runner) -> AuthDescription:
    answer = _read(_Described, run(DESCRIBE), "describe its authentication")
    configuration = answer.details.configuration
    mismatched = sorted(name for name, item in configuration.items() if item.auth_type_mismatch)
    return AuthDescription(
        cli_status=answer.status,
        username=answer.username,
        auth_type=answer.details.auth_type,
        host=answer.details.host,
        sources={name: item.source.type for name, item in sorted(configuration.items())},
        mismatched=tuple(mismatched),
        token_storage=answer.token_storage.mode,
    )


def main(*, run: Runner = _run) -> int:
    """Describe how the CLI authenticates, judge it, and report only what may be shown."""
    try:
        description = _description(run)
    except (ToolFailedError, ToolOutputUnreadableError) as failed:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, failed.message)
        detail = {"decision": stopped.model_dump(mode="json"), "error": failed.as_dict()}
        return enforce(announce(COMMAND, stopped, "describe_unreadable", failed.message, detail))
    found = evaluate(description, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = {**description.model_dump(mode="json"), "decision": decision.model_dump(mode="json")}
    if decision.action != "proceed":
        code = refusal_code(decision, "describe_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"authenticated as {description.username} with {description.auth_type}"
    return enforce(announce(COMMAND, decision, "described", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
