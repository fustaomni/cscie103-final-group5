# tests/test_ref_lineage.py
"""git refuses a local lineage rewrite at its own hooks (D.500).

WHY: the lineage audit (D.297) judges only what scripts run, and the pre-push hook (D.301)
catches a rewrite only on its way out. git calls reference-transaction for every ref update any
command makes, and a non-zero exit while the transaction is prepared aborts it; it calls
pre-rebase before a rebase starts. An update of a branch or tag passes only as a creation, a
fast-forward of its old value, or a deletion of a tip origin/develop or another ref holds.

REAL REPOSITORIES, BUILT LOCALLY, as test_pre_push_lineage builds them.
"""

from __future__ import annotations

import importlib
import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType

import yaml

ROOT = Path(__file__).resolve().parent.parent
ZERO = "0" * 40
IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")


def _module() -> ModuleType:
    found = importlib.util.find_spec("ref_lineage")
    assert found is not None, "scripts/ref_lineage.py does not judge ref updates yet"
    return importlib.import_module("ref_lineage")


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *IDENTITY, *args], cwd=repo, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _repo(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """develop at A then B, fetched as origin/develop; topic at D and amended at B2, off A."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "develop")
    commits: dict[str, str] = {}
    for name in ("A", "B"):
        _git(repo, "commit", "-q", "--allow-empty", "-m", name)
        commits[name] = _git(repo, "rev-parse", "HEAD")
    _git(repo, "remote", "add", "origin", str(repo))
    _git(repo, "fetch", "-q", "origin")
    for branch, name in (("topic", "D"), ("amended", "B2")):
        _git(repo, "checkout", "-q", "-b", branch, commits["A"])
        _git(repo, "commit", "-q", "--allow-empty", "-m", name)
        commits[name] = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "develop")
    return repo, commits


def _line(old: str, new: str, ref: str) -> str:
    return f"{old} {new} {ref}"


def test_a_commit_and_a_merge_move_a_branch_forward(tmp_path: Path) -> None:
    repo, c = _repo(tmp_path)
    _git(repo, "merge", "-q", "--no-ff", "-m", "M", "topic")
    merged = _git(repo, "rev-parse", "HEAD")
    lines = [
        _line(c["A"], c["B"], "refs/heads/develop"),
        _line(c["B"], merged, "refs/heads/develop"),
        _line(ZERO, c["D"], "refs/heads/fresh"),
    ]
    decision = _module().judge(repo, "prepared", lines)
    assert decision.action == "proceed", decision


def test_an_amend_or_a_reset_of_a_branch_is_refused_by_its_code(tmp_path: Path) -> None:
    repo, c = _repo(tmp_path)
    for new in (c["B2"], c["A"]):
        decision = _module().judge(repo, "prepared", [_line(c["B"], new, "refs/heads/develop")])
        assert decision.action == "refuse", (new, decision)
        assert decision.reason_code == "ERR_REF_NOT_FAST_FORWARD", (new, decision)


def test_deleting_an_unmerged_branch_is_refused_by_its_code(tmp_path: Path) -> None:
    repo, c = _repo(tmp_path)
    decision = _module().judge(repo, "prepared", [_line(c["D"], ZERO, "refs/heads/topic")])
    assert decision.action == "refuse", decision
    assert decision.reason_code == "ERR_REF_DELETION_UNPRESERVED", decision


def test_deleting_a_merged_branch_is_accepted(tmp_path: Path) -> None:
    repo, c = _repo(tmp_path)
    _git(repo, "branch", "done", c["B"])
    decision = _module().judge(repo, "prepared", [_line(c["B"], ZERO, "refs/heads/done")])
    assert decision.action == "proceed", decision


PACKING = (("git", "pack-refs", "--all", "--prune"),)


def test_packing_refs_is_not_a_deletion(tmp_path: Path) -> None:
    """D.511: pack-refs prunes a loose ref packed-refs holds at the same commit: kept."""
    repo, c = _repo(tmp_path)
    _git(repo, "pack-refs", "--all")
    line = _line(c["D"], ZERO, "refs/heads/topic")
    decision = _module().judge(repo, "prepared", [line], ancestry=PACKING)
    assert decision.action == "proceed", decision


def test_deleting_a_packed_branch_outside_pack_refs_is_refused(tmp_path: Path) -> None:
    """D.511: packed state alone never passes a deletion; only pack-refs' prune is a move."""
    repo, c = _repo(tmp_path)
    _git(repo, "pack-refs", "--all")
    line = _line(c["D"], ZERO, "refs/heads/topic")
    deleting = (("git", "branch", "-D", "topic"),)
    decision = _module().judge(repo, "prepared", [line], ancestry=deleting)
    assert decision.reason_code == "ERR_REF_DELETION_UNPRESERVED", decision


def test_a_rebase_is_refused_before_it_starts(tmp_path: Path) -> None:
    repo, _ = _repo(tmp_path)
    decision = _module().judge_rebase(repo)
    assert decision.action == "refuse", decision
    assert decision.reason_code == "ERR_REF_REBASE_REFUSED", decision


def test_an_absent_observation_is_refused_by_the_policy() -> None:
    from spine import decide, evaluate

    module = _module()
    observed = module.RefTransaction(state="prepared", updates=())
    decision = decide(evaluate(observed, "elsewhere", module.POLICY, module.ENTRYPOINT))
    assert decision.action == "refuse", decision
    assert decision.reason_code == "ERR_REF_LINEAGE_INPUT_MISSING", decision


def test_lefthook_runs_both_jobs() -> None:
    config = yaml.safe_load((ROOT / "lefthook.yml").read_text(encoding="utf-8"))
    runs = {
        hook: [str(job.get("run", "")) for job in config.get(hook, {}).get("jobs", [])]
        for hook in ("reference-transaction", "pre-rebase")
    }
    assert any("hook:ref-lineage" in run for run in runs["reference-transaction"]), runs
    assert any("hook:no-rebase" in run for run in runs["pre-rebase"]), runs
