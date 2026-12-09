# scripts/artifacts_path.py
"""artifacts:path -- the main checkout's evidence folder, from any worktree (D.340).

WHY NOT THIS WORKTREE'S. git removes a linked worktree whole once nothing in it is untracked or
modified, and ignored files are neither: an ignored .artifacts inside one would go with it. So
evidence is recorded in the main checkout's .artifacts, which outlives every worktree.

NO SIDE EFFECTS. The folder is made by whatever writes into it; asking where it is changes
nothing. A bare main repository, or a git that cannot answer, ends the task, never a guess.

Ported from cs1090a-data-science and cs1090a-recsys.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract
from git_observe import NoWorkingTree, main_checkout
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "artifacts:path"
SUBJECT = "artifacts_path"
POLICY = ROOT / "policies" / "runs" / "artifacts_path"
ENTRYPOINT = "data.runs.artifacts_path.deny"


class ArtifactsPathObservation(Contract):
    """artifacts-path/v1: what git answered when asked for the main checkout (D.340)."""

    CONTRACT_ID: ClassVar[str] = "artifacts-path/v1"

    contract: Literal["artifacts-path/v1"] = "artifacts-path/v1"
    answer: Literal["checkout", "bare", "failure"]
    path: str
    detail: str


def observe(root: Path) -> ArtifactsPathObservation:
    """Ask git once, and record its answer: a folder, a bare main, or why it could not say."""
    found = main_checkout(root)
    if isinstance(found, Path):
        folder = str(found / ".artifacts")
        return ArtifactsPathObservation(answer="checkout", path=folder, detail="")
    if isinstance(found, NoWorkingTree):
        return ArtifactsPathObservation(answer="bare", path=found.path, detail="")
    return ArtifactsPathObservation(answer="failure", path="", detail=found.detail)


def main() -> int:
    """Report the shared evidence folder, judged on the spine: its path is message and data."""
    observed = observe(ROOT)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "artifacts_path_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    data = {"path": observed.path}
    return enforce(announce(COMMAND, decision, "artifacts_path", observed.path, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
