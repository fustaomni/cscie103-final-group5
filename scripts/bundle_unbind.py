# scripts/bundle_unbind.py
"""bundle:unbind <target> <kind.name>... -- unbind a schema or volume the plan recreates (F.228).

A SCHEMA CANNOT CHANGE CATALOG. F.219 moved prod to the _gh catalog, and the prod bundle state
still tracks the schema and volumes in the old one, so the plan for v15 recreates them and
bundle:deploy refuses it as destructive (ERR_BUNDLE_TASK_DESTRUCTIVE, run 49301790947). The
direct engine forgets a resource only through `databricks bundle deployment unbind KEY`, which
removes the binding and deletes nothing: the old objects and their data stay where they are, and
the next deploy creates the declared ones in the new catalog.

ONLY WHAT THE PLAN WOULD RECREATE. runs.bundle_unbind allows a key only when it names a schema or
volume the bundle declares for the target, under one kind alone, and the plan, read first, would
recreate it. A key the plan already creates was unbound before and is skipped, so a rerun after a
partial failure finishes the rest. bundle:deploy's own refusal of a destructive plan is unchanged.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from pydantic import ValidationError

from bundle import _planned, plan_command
from command_outcome import announce
from contract_base import Contract
from databricks_cli import call, cli
from deploy_preflight import _Json
from deploy_preflight import declared as declared_keys
from library_errors import ToolFailedError, ToolOutputUnreadableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "bundle:unbind"
SUBJECT = "bundle_unbind"
POLICY = ROOT / "policies" / "runs" / "bundle_unbind"
ENTRYPOINT = "data.runs.bundle_unbind.deny"
UNREADABLE = (ValueError, ToolFailedError, ToolOutputUnreadableError)
RECREATE = "recreate"
USAGE = "usage: mise run run bundle:unbind <target> <kind.name>...   e.g. prod schemas.<name>"

Plan = Callable[[str], tuple[int, str]]
Unbind = Callable[[tuple[str, ...]], int]
Declared = Callable[[str], Mapping[str, Sequence[str]]]


class UnbindRequest(Contract):
    """What bundle:unbind observed: the keys asked for, what is declared, what the plan does."""

    target: str
    requested: tuple[str, ...]
    declared: dict[str, tuple[str, ...]]
    readable: bool
    actions: dict[str, str]


# ONE SPAWN POINT (D.454): the plan is read and each key unbound through databricks_cli, so
# bundle:unbind declares no CLI call of its own; a failed or unreadable answer is a non-zero exit.
def _plan(target: str) -> tuple[int, str]:
    try:
        return 0, cli(_Json, *plan_command(target)[1:]).model_dump_json()
    except UNREADABLE:
        return 1, ""


def _unbind(argv: tuple[str, ...]) -> int:
    try:
        call(*argv)
    except ToolFailedError:
        return 1
    return 0


def _declared(target: str) -> Mapping[str, Sequence[str]]:
    return declared_keys(ROOT, target)


def observe(target: str, keys: Sequence[str], declared: Declared, plan: Plan) -> UnbindRequest:
    """The declared keys and each planned action, or an unreadable request."""
    found = {kind: tuple(names) for kind, names in declared(target).items()}
    code, text = plan(target)
    try:
        actions = {one.resource: one.action for one in _planned(text)} if code == 0 else None
    except ValidationError:
        actions = None
    return UnbindRequest(
        target=target,
        requested=tuple(keys),
        declared=found,
        readable=actions is not None,
        actions=actions or {},
    )


def unbind_command(target: str, key: str) -> tuple[str, ...]:
    """The unbind of one key, as databricks_cli takes it: the resource's name, on the target."""
    return ("bundle", "deployment", "unbind", key.split(".", 1)[1], "-t", target)


def pending(request: UnbindRequest) -> tuple[str, ...]:
    """The keys the plan would still recreate: a key it already creates was unbound before."""
    return tuple(
        key for key in request.requested if request.actions.get(f"resources.{key}") == RECREATE
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    declared: Declared = _declared,
    plan: Plan = _plan,
    unbind: Unbind = _unbind,
) -> int:
    """bundle:unbind <target> <kind.name>... -- unbind what the plan recreates, nothing else."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    request = observe(args[0], args[1:], declared, plan)
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = request.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "unbind_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    for key in pending(request):
        if unbind(unbind_command(request.target, key)) != 0:
            said = f"databricks bundle deployment unbind failed for {key} on {request.target}"
            stopped = halted(SUBJECT, ENTRYPOINT, POLICY, said)
            return enforce(announce(COMMAND, stopped, "unbind_failed", said, data))
    done = ", ".join(pending(request)) or "nothing left to unbind"
    message = f"{request.target}: unbound {done}"
    return enforce(announce(COMMAND, decision, "unbound", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
