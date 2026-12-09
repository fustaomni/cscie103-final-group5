# scripts/command_outcome.py
"""What a command says when it finishes, as data.

WHY THIS EXISTS. Every command here prints prose, so a caller reads it with
grep: presentation filtering, not evidence. check_all.py prints PASS and FAIL,
pr.py prints sentences, and nix_contract.py prints JSON of its own invented
shape. None of it is a declared contract, so nothing downstream can depend on
it without breaking when the wording changes.

2026 practice for a command an agent may run is stream separation -- stdout
carries the payload and nothing else, stderr carries progress and diagnostics --
with a contract field naming the schema, a stable machine code rather than
prose, and deterministic exit codes.

SEPARATE OUTCOMES, NOT ONE FAILURE, AND THAT IS THE POINT.

A refusal is not a failure: the command worked and denied what was asked. This
repository already draws that line INSIDE the Nix contract -- POLICY_DENIED is
not an error, and absence is an observation rather than an exception -- and then
loses it at the process boundary, where exit 1 means both "the policy said no"
and "the command broke".

    success   0   it did what was asked
    failed    1   the command itself broke
    refused   2   the request or the repository state was not allowed
    pending   8   nothing has concluded yet; asking again later may succeed (D.372)

A caller branches on the exit code without reading a word, and a CI step can
treat a refusal differently from a crash.

WHY THE CODE IS SNAKE_CASE WHILE POLICY CODES ARE NOT.

policies/ emits ERR_TASK_MISE_EXEC and WARN_NIX_UNKNOWN_PLATFORM: a RULE's
identity, read from its annotation by `opa inspect -a`. This code is a
COMMAND's: what the command did, not what a rule found. Two namespaces, kept
visibly distinct so a reader never has to ask which kind of code they are
holding. A command that reports a policy denial carries the rule's codes in
`data`, where they stay the policy's own.
"""

from __future__ import annotations

import functools
import json
import sys
import tomllib
import traceback
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field, JsonValue, ValidationError, model_validator

from contract_base import Contract, Reading
from spine import Decision

__all__ = [
    "EXIT_CODES",
    "CommandOutcome",
    "Verdict",
]

Verdict = Literal["success", "refused", "failed", "pending"]

# DETERMINISTIC, AND THE ONLY THING A SHELL NEEDS TO READ.
#
# 2 rather than some high number: the convention for "the input was rejected"
# in tools that distinguish it at all, and far enough from 1 that a `|| true`
# cannot swallow a refusal by accident.
#
# 8 FOR PENDING (D.372): nothing has concluded yet, so asking again later may succeed. It is the
# code gh pr checks gives pending checks, reserved here so that no task means anything else by 8.
EXIT_CODES: dict[Verdict, int] = {"success": 0, "failed": 1, "refused": 2, "pending": 8}

# EVERY COMMAND DECLARES THE CODES IT EMITS (D.220), as data in one registry.
REGISTRY = Path(__file__).resolve().parent.parent / "contracts" / "command-codes.toml"


class DeclaredCommand(Contract):
    """One command and every outcome code it may emit."""

    name: str = Field(min_length=1)
    codes: tuple[str, ...] = Field(min_length=1)


class CommandCodes(Contract):
    """command-codes/v1: each declared command and the exhaustive list of its codes (D.220)."""

    CONTRACT_ID: ClassVar[str] = "command-codes/v1"

    contract: Literal["command-codes/v1"] = "command-codes/v1"
    # SHARED BY EVERY COMMAND: the codes the gateway and the boundary end any command with
    # (D.145, D.175). A command declares only its own; these are declared once, here.
    framework: tuple[str, ...] = Field(min_length=1)
    commands: tuple[DeclaredCommand, ...]


class _DeclaredReading(Reading):
    """One declared command, as a running process reads it."""

    name: str
    codes: tuple[str, ...] = ()


class _CodesReading(Reading):
    """The registry as every running process reads it: unknown fields ignored (D.220).

    A STRICT WRITER, A UNION READER. A process imported before the registry gained a field
    must still read it, or every command breaks while the registry is extended. The gate
    judges the file against the strict CommandCodes contract instead.
    """

    framework: tuple[str, ...] = ()
    commands: tuple[_DeclaredReading, ...] = ()


@functools.cache
def declared_codes() -> dict[str, frozenset[str]]:
    """Each declared command's codes; a command not yet declared is not judged (D.183)."""
    if not REGISTRY.is_file():
        return {}
    registry = _CodesReading.model_validate(tomllib.loads(REGISTRY.read_text(encoding="utf-8")))
    shared = frozenset(registry.framework)
    return {entry.name: frozenset(entry.codes) | shared for entry in registry.commands}


class CommandOutcome(Contract):
    """One command's result: the only thing it writes to stdout.

    FROZEN, extra="forbid" AND STRICT, like every contract here (D.147). A
    field appearing is as much a contract change as a field vanishing, and both
    fail at the boundary rather than downstream.
    """

    CONTRACT_ID: ClassVar[str] = "command-outcome/v1"

    # THE DOCUMENT NAMES ITS OWN SCHEMA, so a consumer dispatches on this rather
    # than guessing from the shape. Literal, not str: a document claiming
    # another contract is not this one, and must fail to parse as it.
    contract: Literal["command-outcome/v1"] = "command-outcome/v1"

    command: str = Field(min_length=1)
    outcome: Verdict

    # A STABLE MACHINE TOKEN, NEVER PROSE. A caller matches on this, so it must
    # survive rewording the message. The pattern refuses a sentence, a hyphen
    # and a leading digit -- the three shapes that look like a code and are not.
    code: str = Field(pattern=r"^[a-z][a-z0-9_]*$")

    # A CODE WITH NO MESSAGE IS UNACTIONABLE. min_length=1 rather than a
    # default, because an empty message is a mistake rather than a choice.
    message: str = Field(min_length=1)

    # JsonValue, NOT Any. The payload stays open -- each command decides what it
    # carries -- while remaining typed, so mypy keeps working and an object that
    # cannot be serialised fails HERE rather than at the moment of writing.
    #
    # Required but defaulted: every envelope carries a payload, even an empty
    # one, so a consumer never branches on whether the key exists.
    data: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _a_declared_code(self) -> CommandOutcome:
        """A declared command emits no code outside its declaration (D.220)."""
        declared = declared_codes().get(self.command)
        if declared is not None and self.code not in declared:
            raise ValueError(f"{self.command} emits undeclared code {self.code}")
        return self

    @property
    def exit_code(self) -> int:
        """The process exit code this outcome implies.

        Derived, never stored: a record carrying both an outcome and an exit
        code could contradict itself, and then a reader has to decide which to
        believe.
        """
        return EXIT_CODES[self.outcome]


# DERIVED, NEVER CHOSEN: the envelope's outcome follows the decision, so the two cannot
# disagree, and its exit code (0, 2, 1) is the one enforce() returns for the same decision.
OUTCOMES: dict[str, str] = {"proceed": "success", "refuse": "refused", "halt": "failed"}


def announce(
    command: str, decision: Decision, code: str, message: str, data: Mapping[str, object]
) -> Decision:
    """Print command-outcome/v1 FROM a decision, and hand the decision back to be enforced.

    One function where six entry points each kept a _report (D.68). Returning the decision
    unchanged lets every main end `return enforce(announce(...))`.
    """
    try:
        envelope = CommandOutcome.model_validate(
            {
                "command": command,
                "outcome": OUTCOMES[decision.action],
                "code": code,
                "message": message,
                "data": data,
            }
        )
    except ValidationError as invalid:
        # THE LAST RESORT (D.175, R42): an outcome that cannot be built still ends as one, and
        # the decision becomes a halt, so the exit code says the command broke, not refused.
        print(json.dumps(_internal_error(command, code, invalid), indent=2))
        return decision.model_copy(update={"action": "halt"})
    print(json.dumps(envelope.model_dump(), indent=2))
    return decision


def _internal_error(command: str, code: str, invalid: ValidationError) -> dict[str, object]:
    """internal_error, built from strings alone so the last resort itself cannot fail."""
    return {
        "contract": "command-outcome/v1",
        "command": command or "unknown",
        "outcome": "failed",
        "code": "internal_error",
        "message": f"the outcome of {command or 'a command'} did not validate",
        "data": {
            "cause": {"type": type(invalid).__name__, "message": str(invalid)},
            "attempted_code": str(code),
            "traceback": traceback.format_exception(invalid),
        },
    }


def boundary(command: str, entry: Callable[[], int]) -> int:
    """The one way a governed entrypoint ends: every exit is a typed outcome (D.145).

    An integer exit passes through unchanged. A prose SystemExit keeps its exit code and its
    words on stderr, while stdout carries a typed outcome with a stable code (stream
    separation). Any other escaped exception ends in internal_error, the last resort (D.175),
    never in a bare traceback.
    """
    name = Path(command).stem if command.endswith(".py") else command
    try:
        # THE RUNTIME CONTRACT FIRST (D.74): a task on the wrong interpreter ends here, typed.
        import runtime_contract

        runtime_contract.enforce()
        return entry()
    except SystemExit as stopped:
        if stopped.code is None or isinstance(stopped.code, int):
            return stopped.code or 0
        said = str(stopped.code)
        print(said, file=sys.stderr)
        print(json.dumps(_stopped(name, said), indent=2))
        return EXIT_CODES["failed"]
    except Exception as escaped:
        print(json.dumps(_escaped(name, escaped), indent=2))
        return EXIT_CODES["failed"]


def _stopped(command: str, message: str) -> dict[str, object]:
    """A prose exit, kept as the message of a failure that carries a stable code."""
    return {
        "contract": "command-outcome/v1",
        "command": command or "unknown",
        "outcome": "failed",
        "code": "stopped",
        "message": message or "the command stopped without saying why",
        "data": {},
    }


def _escaped(command: str, escaped: Exception) -> dict[str, object]:
    """internal_error for an exception no entrypoint caught, built from strings alone."""
    return {
        "contract": "command-outcome/v1",
        "command": command or "unknown",
        "outcome": "failed",
        "code": "internal_error",
        "message": f"{command or 'a command'} ended on an exception it did not handle",
        "data": {
            "cause": {"type": type(escaped).__name__, "message": str(escaped)},
            "traceback": traceback.format_exception(escaped),
        },
    }
