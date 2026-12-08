# scripts/end_of_options_audit.py
"""Every git call ends options before a value its caller supplied (D.267).

git keeps parsing options past positional arguments, so a caller's value that starts with a
dash is read as one: --output=<path> opens and truncates that path (CWE-88). Every call of
gitenv's git or worktree's git_run whose positional argument is built from the enclosing
function's own parameter is found by syntax tree, with whether --end-of-options or -- came
first. The inventory is evidence judged by runs.end_of_options (D.65).
"""

from __future__ import annotations

import ast
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Literal

from contract_base import Contract
from spine import Decision, decide, evaluate

ROOT = Path(__file__).resolve().parent.parent
SCANNED = "scripts"
POLICY = ROOT / "policies" / "runs" / "end_of_options"
ENTRYPOINT = "data.runs.end_of_options.deny"
SUBJECT = "end_of_options"
# THE GIT SINKS, BY DEFINING MODULE, with how many leading arguments come before git's argv:
# gitenv.git takes the argv first; git_observe.git takes the repository root first.
SINKS = (("gitenv", "git", 0), ("git_observe", "git", 1))
# A git or git_run whose import is not resolved is judged as taking the argv first.
FALLBACK = (("git", 0), ("git_run", 0))
ENDS = frozenset({"--end-of-options", "--"})
# GLOBAL OPTIONS TAKING THE NEXT ARGUMENT AS THEIR VALUE: git never reads it as an option.
VALUED = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace"})
# COMMAND OPTIONS TAKING THE NEXT ARGUMENT AS THEIR VALUE, by subcommand, as git parses them:
# grep -e names its pattern; check-ref-format --branch reads its one operand by position.
COMMAND_VALUED = frozenset({("grep", "-e"), ("check-ref-format", "--branch")})

Function = ast.FunctionDef | ast.AsyncFunctionDef


class CallerValue(Contract):
    """One git call given a caller's value, and whether options ended before it."""

    path: str
    line: int
    function: str
    parameter: str
    options_ended: bool


class EndOfOptionsInventory(Contract):
    """end-of-options-inventory/v1: every git call under scripts/ given a caller's value."""

    contract: Literal["end-of-options-inventory/v1"] = "end-of-options-inventory/v1"
    files_scanned: int
    calls: tuple[CallerValue, ...]


def _parameters(function: Function) -> frozenset[str]:
    """Every name the function takes from its caller, self and cls excepted."""
    arguments = function.args
    named = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
    if arguments.vararg is not None:
        named.append(arguments.vararg)
    if arguments.kwarg is not None:
        named.append(arguments.kwarg)
    return frozenset(argument.arg for argument in named) - {"self", "cls"}


def _built_from(argument: ast.expr, parameters: frozenset[str]) -> str | None:
    """The first parameter this argument is built from, if any."""
    for inner in ast.walk(argument):
        if isinstance(inner, ast.Name) and inner.id in parameters:
            return inner.id
    return None


def _own_nodes(function: Function) -> Iterator[ast.AST]:
    """Every node of the function's own body; a nested function is judged on its own."""
    pending: list[ast.AST] = [*function.body]
    while pending:
        node = pending.pop()
        yield node
        for child in ast.iter_child_nodes(node):
            if not isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                pending.append(child)


def _git_call(node: ast.AST, callers: Mapping[str, int]) -> tuple[ast.Call, int] | None:
    """The call, and how many leading arguments it takes before git's argv, if it reaches git."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in callers:
        return node, callers[node.func.id]
    return None


def _forwarded(function: Function) -> frozenset[str]:
    """The function's own *args, when it has one: forwarded whole, judged at its callers."""
    star = function.args.vararg
    return frozenset() if star is None else frozenset({star.arg})


def _leading(function: Function, callers: Mapping[str, int]) -> int:
    """How many positional parameters come before git's argv: the wrapper's own arguments."""
    named = [*function.args.posonlyargs, *function.args.args]
    own = [argument.arg for argument in named if argument.arg not in {"self", "cls"}]
    whole = _whole(function, callers)
    return next((index for index, name in enumerate(own) if name in whole), len(own))


def _argv(call: ast.Call, skip: int) -> list[ast.expr]:
    """git's argv at a call: past the wrapper's own arguments, or inside one list or tuple."""
    rest = call.args[skip:]
    if len(rest) == 1 and isinstance(rest[0], ast.List | ast.Tuple):
        return list(rest[0].elts)
    return list(rest)


def _whole(function: Function, callers: Mapping[str, int]) -> frozenset[str]:
    """A positional parameter handed to a git sink first and whole, as *argv: git's argv."""
    named = [*function.args.posonlyargs, *function.args.args]
    positional = {argument.arg for argument in named}
    whole: set[str] = set()
    for node in _own_nodes(function):
        found = _git_call(node, callers)
        if found is None:
            continue
        head = next(iter(_argv(*found)), None)
        if (
            isinstance(head, ast.Starred)
            and isinstance(head.value, ast.Name)
            and head.value.id in positional
        ):
            whole.add(head.value.id)
    return frozenset(whole)


def _forwards(function: Function, callers: Mapping[str, int]) -> bool:
    """Whether the function passes its own *args into git's argv: a wrapper."""
    if _whole(function, callers):
        return True
    own = _forwarded(function)
    if not own:
        return False
    for node in _own_nodes(function):
        found = _git_call(node, callers)
        if found is None:
            continue
        call, skip = found
        for argument in _argv(call, skip):
            if isinstance(argument, ast.Starred) and _built_from(argument.value, own):
                return True
    return False


def _callers(functions: list[Function], seeds: Mapping[str, int]) -> dict[str, int]:
    """A module's git sinks, and each wrapper in it that forwards to one, to a fixed point."""
    callers = dict(seeds)
    while True:
        wrappers = {
            each.name: _leading(each, callers)
            for each in functions
            if each.name not in callers and _forwards(each, callers)
        }
        if not wrappers:
            return callers
        callers.update(wrappers)


def _safe(argument: ast.expr, previous: ast.expr | None, command: str | None) -> bool:
    """A value git cannot read as an option: an option's value, or text after a constant."""
    if isinstance(previous, ast.Constant) and (
        previous.value in VALUED or (command, previous.value) in COMMAND_VALUED
    ):
        return True
    if isinstance(argument, ast.JoinedStr) and argument.values:
        return isinstance(argument.values[0], ast.Constant)
    return False


def _subcommand(argv: list[ast.expr]) -> str | None:
    """git's subcommand: the first constant word that is neither an option nor its value."""
    previous: ast.expr | None = None
    for argument in argv:
        valued = isinstance(previous, ast.Constant) and previous.value in VALUED
        word = argument.value if isinstance(argument, ast.Constant) else None
        if isinstance(word, str) and not word.startswith("-") and not valued:
            return word
        previous = argument
    return None


def _calls(
    function: Function, parameters: frozenset[str], callers: Mapping[str, int]
) -> Iterator[tuple[int, str, bool]]:
    """Each git call's line, the parameter it is handed, and whether options ended before it."""
    judged = parameters - _forwarded(function) - _whole(function, callers)
    for node in _own_nodes(function):
        found = _git_call(node, callers)
        if found is None:
            continue
        call, skip = found
        argv = _argv(call, skip)
        command = _subcommand(argv)
        ended = False
        previous: ast.expr | None = None
        for argument in argv:
            if isinstance(argument, ast.Constant) and argument.value in ENDS:
                ended = True
            elif not _safe(argument, previous, command):
                value = argument.value if isinstance(argument, ast.Starred) else argument
                used = _built_from(value, judged)
                if used is not None:
                    yield call.lineno, used, ended
            previous = argument


Module = tuple[str, ast.Module, list[Function]]


def _seeds(
    name: str, tree: ast.Module, exported: Mapping[str, Mapping[str, int]]
) -> dict[str, int]:
    """The sinks a module starts from: what it imports, then what it defines."""
    seeds = dict(FALLBACK)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            offered = exported.get(node.module, {})
            for alias in node.names:
                if alias.name in offered:
                    seeds[alias.asname or alias.name] = offered[alias.name]
    seeds.update(exported.get(name, {}))
    return seeds


def _exported(modules: Mapping[str, Module]) -> dict[str, dict[str, int]]:
    """Each module's top-level sinks and wrappers, to a fixed point across imports."""
    exported: dict[str, dict[str, int]] = {}
    for module, name, skip in SINKS:
        exported.setdefault(module, {})[name] = skip
    while True:
        changed = False
        for name, (_, tree, functions) in modules.items():
            top = {
                node.name
                for node in tree.body
                if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            }
            callers = _callers(functions, _seeds(name, tree, exported))
            mine = {each: skip for each, skip in callers.items() if each in top}
            merged = {**exported.get(name, {}), **mine}
            if merged != exported.get(name, {}):
                exported[name] = merged
                changed = True
        if not changed:
            return exported


def observe(root: Path = ROOT) -> EndOfOptionsInventory:
    """Every git call under scripts/ handed a caller's value, by syntax tree."""
    files = sorted((root / SCANNED).rglob("*.py"))
    modules: dict[str, Module] = {}
    for file in files:
        relative = file.relative_to(root).as_posix()
        tree = ast.parse(file.read_text(encoding="utf-8"), filename=relative)
        functions: list[Function] = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        ]
        modules[file.stem] = (relative, tree, functions)
    # SINKS ARE RESOLVED THROUGH IMPORTS: one module's git is not another module's.
    exported = _exported(modules)
    found: set[tuple[str, int, str, str, bool]] = set()
    for name, (relative, tree, functions) in modules.items():
        callers = _callers(functions, _seeds(name, tree, exported))
        for function in functions:
            for line, parameter, ended in _calls(function, _parameters(function), callers):
                found.add((relative, line, function.name, parameter, ended))
    calls = tuple(
        CallerValue(path=path, line=line, function=name, parameter=used, options_ended=ended)
        for path, line, name, used, ended in sorted(found)
    )
    return EndOfOptionsInventory(files_scanned=len(files), calls=calls)


def judge(root: Path = ROOT) -> Decision:
    """The inventory, judged by runs.end_of_options."""
    return decide(evaluate(observe(root), SUBJECT, POLICY, ENTRYPOINT))
