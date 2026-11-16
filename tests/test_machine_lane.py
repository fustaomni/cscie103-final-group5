# tests/test_machine_lane.py
"""A claim about this machine runs in this machine's gates, never on CI's runner (D.293).

Ported from cs1090a-recsys A.104. A gate that needs this machine, such as siblings accounted, which
reads the sibling checkouts, is declared runs_in_ci=False. A full check here runs it; check:ci,
which CI runs, drops it, since CI's runner is not this machine. recsys also moves its machine-state
proofs into a tests/machine lane; the hub has no such proofs to move.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from check_all import GATES, selected

ROOT = Path(__file__).resolve().parent.parent


def _toml(*parts: str) -> dict[str, object]:
    return tomllib.loads(ROOT.joinpath(*parts).read_text(encoding="utf-8"))


def test_a_machine_claim_runs_here_and_never_on_ci() -> None:
    local = {spec.name for spec in GATES if not spec.runs_in_ci}
    assert local, "no gate is declared to need this machine"
    here = {spec.name for spec in selected(GATES, hooks=False, toolchain="nix")}
    on_ci = {spec.name for spec in selected(GATES, hooks=False, ci=True, toolchain="nix")}
    assert local <= here, sorted(local - here)
    assert not local & on_ci, sorted(local & on_ci)
    runnable = {spec.name for spec in GATES if spec.toolchain in ("any", "nix")}
    assert on_ci == {name for name in runnable if name not in local}, sorted(on_ci)

    tasks = _toml("mise.toml")["tasks"]
    assert isinstance(tasks, dict), tasks
    assert tasks["check:ci"]["run"] == "uv run --no-sync python scripts/check_all.py --ci"
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "run: mise run check:ci" in workflow, "CI must run the gate without the machine lane"
