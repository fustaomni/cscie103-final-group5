# scripts/deps_upgrade.py
"""deps:upgrade -- raise named locked packages, and change nothing else in uv.lock (D.359).

THE GAP check:deps FOUND. Its first live run (D.356) refused four vulnerable locked
packages, and no governed task could upgrade one: deps:add refuses any change to a locked
version, rightly, for an addition. uv never treats a lock as outdated when a release
appears, so upgrading is its own explicit act, and this is it.

ONE FLAG PER NAME, THEN THE WHOLE LOCK JUDGED. uv lock --upgrade-package raises a package
within its constraints but does not promise that only its entry changes, so the lock is
read before and after: every named package must rise, nothing unnamed may change or leave,
and a package a newer release pulls in is recorded. A refusal, or a uv that fails, restores
both files byte for byte.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from packaging.version import InvalidVersion, Version

from command_outcome import announce
from contract_base import Contract
from deps_add import _locked, normalise
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "policies" / "runs" / "deps_upgrade"
ENTRYPOINT = "data.runs.deps_upgrade.deny"
SUBJECT = "deps_upgrade"
COMMAND = "deps:upgrade"
FILES = ("pyproject.toml", "uv.lock")

Uv = Callable[[Sequence[str], Path], int]


def _uv(args: Sequence[str], root: Path) -> int:
    """uv's exit code in the project; a uv that cannot start is a failure, as 127."""
    try:
        done = subprocess.run(list(args), cwd=root, capture_output=True, text=True, check=False)
    except OSError:
        return 127
    return done.returncode


class Upgrade(Contract):
    """One named package: its locked version before and after, and whether it rose."""

    name: str
    before: str | None
    after: str | None
    rose: bool


class DepsUpgrade(Contract):
    """deps-upgrade/v1: the named packages, and everything else the upgrade did to the lock."""

    CONTRACT_ID: ClassVar[str] = "deps-upgrade/v1"

    contract: Literal["deps-upgrade/v1"] = "deps-upgrade/v1"
    lock_current: bool
    named: tuple[Upgrade, ...]
    changed: tuple[str, ...]
    removed: tuple[str, ...]
    added: tuple[str, ...]


def _rose(before: str | None, after: str | None) -> bool:
    """Whether after is a later release than before; an unreadable version never counts."""
    if before is None or after is None:
        return False
    try:
        return Version(after) > Version(before)
    except InvalidVersion:
        return False


def observe(
    names: Sequence[str], before: dict[str, str], after: dict[str, str], current: bool
) -> DepsUpgrade:
    """The lock before and after, as evidence: the named packages, and what else moved."""
    named = tuple(
        Upgrade(
            name=name,
            before=before.get(name),
            after=after.get(name),
            rose=_rose(before.get(name), after.get(name)),
        )
        for name in names
    )
    others = set(before) - set(names)
    return DepsUpgrade(
        lock_current=current,
        named=named,
        changed=tuple(sorted(n for n in others if n in after and after[n] != before[n])),
        removed=tuple(sorted(others - set(after))),
        added=tuple(sorted(set(after) - set(before))),
    )


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT, uv: Uv = _uv) -> int:
    """deps:upgrade <package> [<package>...]: raise each, judge the whole lock, keep or restore."""
    given = sys.argv[1:] if argv is None else argv
    names = tuple(dict.fromkeys(normalise(name) for name in given))
    saved = {name: (root / name).read_bytes() for name in FILES}

    def restore() -> None:
        for name, content in saved.items():
            (root / name).write_bytes(content)

    before = _locked(root)
    if names and all(name in before for name in names):
        flags = [word for name in names for word in ("--upgrade-package", name)]
        ran = uv(["uv", "lock", *flags], root)
        if ran != 0:
            # A FAILED uv IS A HALT: whatever it left behind is undone before anything is said.
            restore()
            reason = f"uv lock exited {ran}; uv.lock and pyproject.toml are restored"
            stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
            detail = {"decision": stopped.model_dump(mode="json")}
            return enforce(announce(COMMAND, stopped, "deps_upgrade_failed", reason, detail))
    current = uv(["uv", "lock", "--check"], root) == 0
    state = observe(names, before, _locked(root), current)
    found = evaluate(state, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = {**state.model_dump(mode="json"), "decision": decision.model_dump(mode="json")}
    if decision.action != "proceed":
        restore()
        code = refusal_code(decision, "deps_upgrade_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    raised = ", ".join(f"{p.name} {p.before} -> {p.after}" for p in state.named)
    return enforce(announce(COMMAND, decision, "deps_upgraded", f"raised {raised}", data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
