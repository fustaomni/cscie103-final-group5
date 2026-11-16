# scripts/lineage_audit.py
"""No script runs a git command that rewrites lineage (D.297).

WHY: a rebase, an amend, a reset, a cherry-pick, a filtered history, a moved ref or a forced
push replaces commits that other worktrees, CI runs, signed records and plan trailers already
name. Integration is by merge commit and undo is forward, so none of them may appear here.

WHAT IS OBSERVED, NOT JUDGED: every call under scripts/ whose positional arguments pass one of
the trigger tokens, through any wrapper, with every literal token that call passes. Tokens come
from string constants, list and tuple elements, starred values, both branches of a conditional
and the literal head of an f-string. Keyword arguments are not git arguments and are skipped.
A push argument list built apart from the call that runs it, as publish_push.py builds its
leased push, is observed too; only lists holding push are, so a tuple that merely names the
rebase operation, as merge_state.py observes one to refuse it, is never recorded.
runs.lineage decides; git_spawn_audit's syntax-tree walk is the model (D.65).
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path
from typing import Literal

from contract_base import Contract
from spine import Decision, decide, evaluate

ROOT = Path(__file__).resolve().parent.parent
SCANNED = "scripts"
POLICY = ROOT / "policies" / "runs" / "lineage"
ENTRYPOINT = "data.runs.lineage.deny"
SUBJECT = "lineage"
TRIGGERS = frozenset(
    {"rebase", "--amend", "reset", "cherry-pick", "filter-branch", "filter-repo", "update-ref"}
    | {"push"}
)


class LineageCall(Contract):
    """One call that passes a git token able to rewrite lineage, with every token it passes."""

    path: str
    line: int
    tokens: tuple[str, ...]


class LineageInventory(Contract):
    """lineage-inventory/v1: every such call under scripts/."""

    contract: Literal["lineage-inventory/v1"] = "lineage-inventory/v1"
    files_scanned: int
    calls: tuple[LineageCall, ...]


def _strings(node: ast.expr) -> Iterator[str]:
    """The literal strings an argument can carry, as written."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.List | ast.Tuple):
        for element in node.elts:
            yield from _strings(element)
    elif isinstance(node, ast.Starred):
        yield from _strings(node.value)
    elif isinstance(node, ast.IfExp):
        yield from _strings(node.body)
        yield from _strings(node.orelse)
    elif isinstance(node, ast.JoinedStr) and node.values:
        head = node.values[0]
        if isinstance(head, ast.Constant) and isinstance(head.value, str):
            yield head.value


def _tokens(call: ast.Call) -> tuple[str, ...]:
    return tuple(token for argument in call.args for token in _strings(argument))


def _observed(node: ast.expr, arguments: set[int]) -> tuple[str, ...]:
    """A call's tokens, or a push argument list's when it is built apart from its call."""
    if isinstance(node, ast.Call):
        return _tokens(node)
    if isinstance(node, ast.List | ast.Tuple) and id(node) not in arguments:
        tokens = tuple(_strings(node))
        if "push" in tokens:
            return tokens
    return ()


def observe(root: Path = ROOT) -> LineageInventory:
    """Every call under scripts/ passing a lineage-relevant git token, by syntax tree."""
    files = sorted((root / SCANNED).rglob("*.py"))
    calls: list[LineageCall] = []
    for file in files:
        relative = file.relative_to(root).as_posix()
        tree = ast.parse(file.read_text(encoding="utf-8"), filename=relative)
        arguments = {
            id(argument)
            for call in ast.walk(tree)
            if isinstance(call, ast.Call)
            for argument in call.args
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.expr):
                continue
            tokens = _observed(node, arguments)
            if TRIGGERS.intersection(tokens):
                calls.append(LineageCall(path=relative, line=node.lineno, tokens=tokens))
    ordered = tuple(sorted(calls, key=lambda call: (call.path, call.line)))
    return LineageInventory(files_scanned=len(files), calls=ordered)


def judge(root: Path = ROOT) -> Decision:
    """The inventory, judged by runs.lineage."""
    inventory = observe(root)
    return decide(evaluate(inventory, SUBJECT, POLICY, ENTRYPOINT))
