# scripts/safe_exec.py
"""safe_exec -- every subprocess runs through one helper: a pinned program, a declared
environment and a deadline (D.146).

exec-request/v1 is judged by policies/runs/exec_request before anything starts: a program not
given as an absolute path is refused, so PATH never chooses what runs. A proceeding request runs
through bounded.run with only its declared environment, never the caller's. exec-inventory/v1
counts the direct subprocess calls under scripts/, and policies/runs/exec_ratchet refuses any
script whose count rises above contracts/exec-baseline.toml, so those calls only ever fall.
"""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field, PositiveFloat

from bounded import BoundedResult, LaunchFailed
from bounded import run as bounded_run
from contract_base import Contract, from_document
from spine import Decision, decide, evaluate, reasons

ROOT = Path(__file__).resolve().parent.parent
REQUEST_SUBJECT = "exec_request"
REQUEST_POLICY = ROOT / "policies" / "runs" / "exec_request"
REQUEST_ENTRYPOINT = "data.runs.exec_request.deny"
RATCHET_SUBJECT = "exec_inventory"
RATCHET_POLICY = ROOT / "policies" / "runs" / "exec_ratchet"
RATCHET_ENTRYPOINT = "data.runs.exec_ratchet.deny"
BASELINE = Path("contracts") / "exec-baseline.toml"
# THE HELPERS THEMSELVES: the only modules that may start a process directly.
HELPERS = frozenset({"bounded.py", "safe_exec.py"})
SPAWNERS = frozenset({"run", "Popen", "check_output", "check_call", "call"})


class ExecRequest(Contract):
    """exec-request/v1: one program to run, its arguments, its environment and its deadline."""

    CONTRACT_ID: ClassVar[str] = "exec-request/v1"

    contract: Literal["exec-request/v1"] = "exec-request/v1"
    program: str = Field(min_length=1)
    arguments: tuple[str, ...]
    deadline_seconds: PositiveFloat
    environment: dict[str, str]
    cwd: str | None = None


class ExecInventory(Contract):
    """exec-inventory/v1: direct subprocess calls per script under scripts/, beside the baseline."""

    CONTRACT_ID: ClassVar[str] = "exec-inventory/v1"

    contract: Literal["exec-inventory/v1"] = "exec-inventory/v1"
    scanned: int
    counts: dict[str, int]
    baseline: dict[str, int]


class _Baseline(Contract):
    """exec-baseline/v1: the direct calls each script held when safe_exec arrived."""

    contract: Literal["exec-baseline/v1"]
    calls: dict[str, int]


def judge(request: ExecRequest) -> Decision:
    """runs.exec_request's decision on a request, before anything starts."""
    return decide(evaluate(request, REQUEST_SUBJECT, REQUEST_POLICY, REQUEST_ENTRYPOINT))


def run(request: ExecRequest) -> BoundedResult:
    """The request run bounded, with only its declared environment; a refusal never starts."""
    found = evaluate(request, REQUEST_SUBJECT, REQUEST_POLICY, REQUEST_ENTRYPOINT)
    argv = (request.program, *request.arguments)
    if decide(found).action != "proceed":
        refused = LaunchFailed(program=request.program, reason=reasons(found))
        return BoundedResult(
            argv=argv, termination=refused, stdout="", stderr="", duration_seconds=0.0
        )
    return bounded_run(
        argv,
        deadline=request.deadline_seconds,
        cwd=None if request.cwd is None else Path(request.cwd),
        env=request.environment,
    )


def _direct_calls(source: str) -> int:
    """The direct calls in one module: subprocess.<spawner>(...)."""
    return sum(
        1
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in SPAWNERS
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "subprocess"
    )


def observe(root: Path = ROOT) -> ExecInventory:
    """Every direct call under root/scripts, helpers excepted, beside the committed baseline."""
    files = sorted((root / "scripts").glob("*.py"))
    counts = {
        f"scripts/{path.name}": found
        for path in files
        if path.name not in HELPERS and (found := _direct_calls(path.read_text(encoding="utf-8")))
    }
    recorded = root / BASELINE
    baseline: dict[str, int] = {}
    if recorded.exists():
        text = recorded.read_text(encoding="utf-8")
        baseline = from_document(_Baseline, tomllib.loads(text)).calls
    return ExecInventory(scanned=len(files), counts=counts, baseline=baseline)


def audit(root: Path = ROOT) -> Decision:
    """runs.exec_ratchet's decision: no script holds more direct calls than its baseline."""
    return decide(evaluate(observe(root), RATCHET_SUBJECT, RATCHET_POLICY, RATCHET_ENTRYPOINT))
