# tests/test_pr_revert.py
"""A merged pull request is undone by one commit that cancels its merge, never a rewrite (D.353).

PORTED FROM cs1090a-recsys's pr:revert (RS.23), written there when a dependency merge broke the
build on develop and the rule against rewriting lineage offered nothing in its place. A revert
adds a commit; the merge stays in history. --mainline 1 keeps the branch that was merged into,
and the revert is applied without committing so its one commit is written once, never amended.

ADAPTED. The revert lands in the current feature worktree rather than switching the caller's
checkout, and it names the plan steps the reverted commits named, since every commit here
carries Plan-Step. These run on a real --no-ff merge, with GitHub's answer passed in.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import pr_revert
from command_outcome import CommandOutcome


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return done.stdout.strip()


def _identify(repo: Path) -> None:
    _git(repo, "config", "user.name", "proof")
    _git(repo, "config", "user.email", "proof")
    _git(repo, "config", "commit.gpgsign", "false")


def _repos(
    tmp_path: Path, *, traced: bool = True, second_step: str | None = None
) -> tuple[Path, str]:
    """develop holds a --no-ff merge of feature/x; mine stands on feature/revert-pr-7."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--quiet", "--bare", "-b", "develop", str(origin))
    seed = tmp_path / "seed"
    _git(tmp_path, "clone", "--quiet", str(origin), str(seed))
    _identify(seed)
    (seed / "base.txt").write_text("base\n", encoding="utf-8")
    _git(seed, "add", "--", "base.txt")
    _git(seed, "commit", "--quiet", "-m", "base")
    _git(seed, "push", "--quiet", "origin", "HEAD:refs/heads/develop")
    _git(seed, "switch", "--quiet", "-c", "feature/x")
    (seed / "feature.txt").write_text("feature\n", encoding="utf-8")
    _git(seed, "add", "--", "feature.txt")
    trailer = ["-m", "Plan-Step: D.1"] if traced else []
    _git(seed, "commit", "--quiet", "-m", "feat: x", *trailer)
    if second_step is not None:
        (seed / "more.txt").write_text("more\n", encoding="utf-8")
        _git(seed, "add", "--", "more.txt")
        _git(seed, "commit", "--quiet", "-m", "feat: more", "-m", f"Plan-Step: {second_step}")
    _git(seed, "switch", "--quiet", "develop")
    _git(seed, "merge", "--quiet", "--no-ff", "-m", "Merge pull request #7", "feature/x")
    _git(seed, "push", "--quiet", "origin", "develop")
    merge = _git(seed, "rev-parse", "HEAD")
    mine = tmp_path / "mine"
    _git(tmp_path, "clone", "--quiet", str(origin), str(mine))
    _identify(mine)
    _git(mine, "switch", "--quiet", "-c", "feature/revert-pr-7")
    return mine, merge


def _payload(merge: str, **overrides: object) -> str:
    found: dict[str, object] = {
        "number": 7,
        "title": "feat: x",
        "state": "MERGED",
        "baseRefName": "develop",
        "mergeCommit": {"oid": merge},
    }
    found.update(overrides)
    return json.dumps(found)


def _revert(
    mine: Path, payload: str, capsys: pytest.CaptureFixture[str]
) -> tuple[int, CommandOutcome]:
    code = pr_revert.main(["7"], root=mine, read_pr=lambda _number: (True, payload))
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out)


def test_a_merged_pull_request_is_reverted_by_one_new_commit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One commit on the merge, the merged-into side's tree back, and the steps it undoes."""
    mine, merge = _repos(tmp_path)
    code, outcome = _revert(mine, _payload(merge), capsys)
    assert code == 0, outcome
    assert _git(mine, "rev-parse", "HEAD^") == merge
    assert _git(mine, "rev-parse", "HEAD^{tree}") == _git(mine, "rev-parse", f"{merge}^1^{{tree}}")
    message = _git(mine, "log", "-1", "--format=%B")
    assert "Plan-Step: D.1" in message, message
    assert "reverted" in message, message


def test_every_step_undone_is_its_own_trailer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two steps reverted are two trailers git reads apart, on real lines (D.376)."""
    mine, merge = _repos(tmp_path, second_step="D.2")
    code, outcome = _revert(mine, _payload(merge), capsys)
    assert code == 0, outcome
    read = _git(mine, "log", "-1", "--format=%(trailers:key=Plan-Step,valueonly)")
    assert read.splitlines() == ["D.1", "D.2"], read
    assert "\\n" not in _git(mine, "log", "-1", "--format=%B")


def test_a_pull_request_not_merged_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nothing to undo: a revert would invent a change nobody made."""
    mine, merge = _repos(tmp_path)
    code, outcome = _revert(mine, _payload(merge, state="OPEN", mergeCommit=None), capsys)
    assert code == 2, outcome
    assert "ERR_PR_REVERT_NOT_MERGED" in outcome.message, outcome


def test_a_squashed_pull_request_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No merge commit means no second parent, so --mainline 1 has nothing to keep."""
    mine, merge = _repos(tmp_path)
    code, outcome = _revert(mine, _payload(merge, mergeCommit=None), capsys)
    assert code == 2, outcome
    assert "ERR_PR_REVERT_NO_MERGE_COMMIT" in outcome.message, outcome


def test_a_pull_request_against_another_branch_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Work on develop is what this undoes, and nothing else."""
    mine, merge = _repos(tmp_path)
    code, outcome = _revert(mine, _payload(merge, baseRefName="main"), capsys)
    assert code == 2, outcome
    assert "ERR_PR_REVERT_WRONG_BASE" in outcome.message, outcome


def test_a_merge_whose_commits_name_no_step_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A revert here carries Plan-Step, so a merge naming none has nothing to trace it to."""
    mine, merge = _repos(tmp_path, traced=False)
    code, outcome = _revert(mine, _payload(merge), capsys)
    assert code == 2, outcome
    assert "ERR_PR_REVERT_UNTRACED" in outcome.message, outcome


def test_a_dirty_checkout_is_refused_and_nothing_is_reverted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Uncommitted work would be swept into the revert: refused, HEAD unmoved."""
    mine, merge = _repos(tmp_path)
    (mine / "base.txt").write_text("edited\n", encoding="utf-8")
    before = _git(mine, "rev-parse", "HEAD")
    code, outcome = _revert(mine, _payload(merge), capsys)
    assert code == 2, outcome
    assert "ERR_PR_REVERT_DIRTY" in outcome.message, outcome
    assert _git(mine, "rev-parse", "HEAD") == before


def test_a_protected_branch_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A revert reaches develop by pull request, like every other change."""
    mine, merge = _repos(tmp_path)
    _git(mine, "switch", "--quiet", "develop")
    code, outcome = _revert(mine, _payload(merge), capsys)
    assert code == 2, outcome
    assert "ERR_PR_REVERT_PROTECTED" in outcome.message, outcome
