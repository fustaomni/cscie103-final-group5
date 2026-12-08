# scripts/machine_mode.py
"""machine:mode -- the machine selects its mise mode in its own miserc (D.434).

A MODE IS SELECTED BEFORE ANY CONFIG LOADS, so mise.toml cannot select one, and an untracked
per-checkout override reaches only the checkout that has it: never pr's snapshot or a new
worktree. mise puts one machine's selection in ~/.config/mise/miserc.local.toml, outside every
checkout, so every tree of a commit on the machine loads the same reviewed mise.<env>.toml.
The modes are the checkout's tracked mise.<env>.toml files, never a list written here.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from command_outcome import announce
from contract_base import Contract
from machine_trust import environments
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "machine:mode"
SUBJECT = "machine_mode"
POLICY = ROOT / "policies" / "runs" / "machine_mode"
ENTRYPOINT = "data.runs.machine_mode.deny"
MISERC = Path.home() / ".config" / "mise" / "miserc.local.toml"
MARKER = "# written by machine:mode (D.434): this machine's mise mode"


class ModeSelection(Contract):
    """mode-selection/v1: the mode written, and where."""

    contract: Literal["mode-selection/v1"] = "mode-selection/v1"
    mode: str
    modes: tuple[str, ...]
    miserc: str
    foreign: bool
    written: bool


def select(mode: str, *, modes: tuple[str, ...], miserc: Path | None = None) -> ModeSelection:
    """The selection observed: written only for a declared mode and this task's own miserc."""
    target = MISERC if miserc is None else miserc
    foreign = target.exists() and not target.read_text(encoding="utf-8").startswith(MARKER)
    written = mode in modes and not foreign
    if written:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f'{MARKER}\nenv = ["{mode}"]\n', encoding="utf-8")
    return ModeSelection(
        mode=mode, modes=modes, miserc=str(target), foreign=foreign, written=written
    )


def declared_modes(checkout: Path) -> tuple[str, ...]:
    """Each tracked mise.<env>.toml's environment: the modes a machine may select (D.427)."""
    names = environments(checkout)
    return tuple(name.removeprefix("mise.").removesuffix(".toml") for name in names)


def main(argv: Sequence[str] | None = None) -> int:
    """machine:mode <mode> -- select this machine's mise mode from this checkout's modes."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        usage = f"usage: machine:mode <mode>  (got {args})"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, usage)
        return enforce(announce(COMMAND, stopped, "usage_invalid", usage, {}))
    selection = select(args[0], modes=declared_modes(ROOT))
    data: dict[str, object] = selection.model_dump(mode="json")
    found = evaluate(selection, SUBJECT, POLICY, ENTRYPOINT)
    judged = decide(found)
    if judged.action != "proceed":
        code = refusal_code(judged, "mode_refused")
        return enforce(announce(COMMAND, judged, code, reasons(found), data))
    message = f"{selection.miserc} selects {selection.mode}"
    return enforce(announce(COMMAND, judged, "mode_selected", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
