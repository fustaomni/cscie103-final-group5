# scripts/no_names.py
"""names:gate -- no tracked file names a team member (A.25).

The denylist is never committed: CI reads it from the TEAM_NAMES_DENYLIST secret and a laptop
from the untracked .names-denylist, one name per line. The observation records whether this run
is CI, whether a denylist was found, and each tracked line naming a listed member by its path and
line only, so no name ever reaches a log. runs.no_names decides; CI without a denylist fails closed.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "names:gate"
SUBJECT = "no_names"
POLICY = ROOT / "policies" / "runs" / "no_names"
ENTRYPOINT = "data.runs.no_names.deny"
USAGE = "usage: no_names.main() takes no arguments"
DENYLIST_VARIABLE = "TEAM_NAMES_DENYLIST"
LOCAL = Path(".names-denylist")


class Finding(Contract):
    """One tracked line naming a listed member, by its path and line number only."""

    path: str = Field(min_length=1)
    line: int = Field(ge=1)


class NoNames(Contract):
    """no-names/v1: whether this run is CI, whether a denylist was found, and every finding."""

    CONTRACT_ID: ClassVar[str] = "no-names/v1"

    contract: Literal["no-names/v1"] = "no-names/v1"
    ci: bool
    denylist: bool
    findings: tuple[Finding, ...]


def _names(root: Path, environ: Mapping[str, str]) -> tuple[str, ...]:
    """The listed names: the CI secret, else the untracked local file, else none."""
    text = environ.get(DENYLIST_VARIABLE, "")
    if not text.strip() and (root / LOCAL).is_file():
        text = (root / LOCAL).read_text(encoding="utf-8")
    lines = (line.strip() for line in text.splitlines())
    return tuple(line for line in lines if line and not line.startswith("#"))


def _tracked(root: Path) -> tuple[str, ...]:
    """Every path git tracks here; a listing git refuses is raised, never read as empty."""
    listed = git("ls-files", "-z", cwd=root)
    if listed.returncode != 0:
        raise OSError(f"git ls-files: {listed.stderr.strip()}")
    return tuple(name for name in listed.stdout.split("\0") if name)


def _findings(root: Path, names: tuple[str, ...]) -> tuple[Finding, ...]:
    """Every tracked line naming a listed member, by path and line; none without a denylist."""
    if not names:
        return ()
    alternatives = "|".join(re.escape(name) for name in names)
    named = re.compile(rf"\b(?:{alternatives})\b", re.IGNORECASE)
    found: list[Finding] = []
    for path in _tracked(root):
        try:
            text = (root / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        lines = enumerate(text.splitlines(), start=1)
        found.extend(
            Finding(path=path, line=number) for number, line in lines if named.search(line)
        )
    return tuple(found)


def observe(root: Path, environ: Mapping[str, str]) -> NoNames:
    """Whether this run is CI, whether it holds a denylist, and what the tracked files name."""
    names = _names(root, environ)
    return NoNames(
        ci=environ.get("CI") == "true",
        denylist=bool(names),
        findings=_findings(root, names),
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    environ: Mapping[str, str] | None = None,
) -> int:
    """names:gate: observed, judged by runs.no_names, reported in one pass."""
    if list(argv or []):
        rejected = schema_verdict(SUBJECT, NoNames, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    try:
        observed = observe(root, os.environ if environ is None else environ)
    except OSError as unread:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, str(unread))
        return enforce(announce(COMMAND, stopped, "names_unlisted", str(unread), {}))
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "names_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    held = "checked against the denylist" if observed.denylist else "no denylist here; CI holds it"
    message = f"no tracked file names a team member ({held})"
    return enforce(announce(COMMAND, decision, "names_absent", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
