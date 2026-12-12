# scripts/repo_variable.py
"""repo:variable <NAME> <value> -- set one Actions repository variable CI reads (F.185).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is the name asked for, whether
a value was given, and the names contracts/repo-variables.toml declares; repo-variable/v1 carries
them, never the value itself, and runs.repo_variable decides: an undeclared name, a GITHUB_ name
(GitHub reserves the prefix) or an empty value is refused before gh variable set runs.
"""

from __future__ import annotations

import sys
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from bounded import Exited, run
from command_outcome import announce
from contract_base import Contract, from_document
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "repo_variable"
POLICY_DIR = "policies/runs/repo_variable"
ENTRYPOINT = "data.runs.repo_variable.deny"
DECLARED = "contracts/repo-variables.toml"
COMMAND = "repo:variable"
USAGE = "usage: mise run run repo:variable <NAME> <value>"
GH_DEADLINE = 60.0

Setter = Callable[[str, str], int]


class RepoVariables(Contract):
    """repo-variables/v1: contracts/repo-variables.toml -- each variable a workflow reads."""

    CONTRACT_ID: ClassVar[str] = "repo-variables/v1"
    contract: Literal["repo-variables/v1"] = "repo-variables/v1"
    variables: tuple[str, ...]


class RepoVariable(Contract):
    """repo-variable/v1: the name asked for beside the declared names; the value is never kept."""

    CONTRACT_ID: ClassVar[str] = "repo-variable/v1"
    contract: Literal["repo-variable/v1"] = "repo-variable/v1"
    name: str
    value_given: bool
    declared: tuple[str, ...]


def _gh_set(name: str, value: str) -> int:
    """gh variable set at the repository level of this checkout's GitHub remote."""
    result = run(["gh", "variable", "set", name, "--body", value], deadline=GH_DEADLINE, cwd=ROOT)
    ended = result.termination
    return ended.code if isinstance(ended, Exited) else -1


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    setter: Setter = _gh_set,
    policy: Path | None = None,
) -> int:
    """Observe, judge, then set the variable or refuse, naming why."""
    args = list(sys.argv[1:] if argv is None else argv)
    judged_by = policy or ROOT / POLICY_DIR
    if len(args) != 2:
        rejected = schema_verdict(SUBJECT, RepoVariable, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    name, value = args
    try:
        text = (root / DECLARED).read_text(encoding="utf-8")
        declared = from_document(RepoVariables, tomllib.loads(text))
    except (OSError, ValueError) as unreadable:
        reason = f"{DECLARED} cannot be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, judged_by, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, {}))
    observed = RepoVariable(name=name, value_given=bool(value.strip()), declared=declared.variables)
    shown = observed.model_dump(mode="json")
    found = evaluate(observed, SUBJECT, judged_by, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "repo_variable_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), shown))
    returned = setter(name, value)
    if returned != 0:
        reason = f"gh variable set {name} exited {returned}"
        stopped = halted(SUBJECT, ENTRYPOINT, judged_by, reason)
        return enforce(announce(COMMAND, stopped, "repo_variable_unset", reason, shown))
    message = f"{name} set on the repository's Actions variables"
    return enforce(announce(COMMAND, decision, "repo_variable_set", message, shown))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
