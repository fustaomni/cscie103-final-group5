# tests/test_release_verify.py
"""A release is re-run from a clean checkout of its tag in its own locked environment (D.281).

PORTED FROM cs1090a-data-science's hw:verify (DS.24). An export cannot show that a release runs
from only what its tag holds: in the working tree an untracked file can stand in for a tracked
one. So the tag is resolved first, its commit checked out as a detached scratch worktree, that
tree's own lock synced, and the job run from there. Only a verified run is recorded.

ADAPTED (D.378). The hub's notebooks run only on Databricks, and a tag's bundle deployed into
dev reads every resource added since the tag as a deletion, so nothing is deployed or run. The
tag's bundle is validated read-only, its job must be one it declares, and the release's recorded
run (the Job run line in the tag's message) is re-read: it must have succeeded, and its export
must pass the release's own checks. Cell outputs are not compared, and the notebook is not
re-executed. These use a real repository and tag; uv and Databricks answer as scripted.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import release_verify
from bounded import BoundedResult, Exited
from command_outcome import CommandOutcome

JOB = "assignment_01"
TAG = "assignment-01-v1"
LARGE = 60_000
DEPLOY = ["databricks", "bundle", "deploy", "-t", "dev"]


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return done.stdout.strip()


def _identify(repo: Path) -> None:
    _git(repo, "config", "user.name", "proof")
    _git(repo, "config", "user.email", "proof")
    _git(repo, "config", "commit.gpgsign", "false")


def _released(tmp_path: Path, *, recorded: bool = True) -> tuple[Path, str]:
    """A repository whose tag holds a.txt, with an untracked stray file beside it."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "--quiet", "--initial-branch", "develop")
    _identify(repo)
    (repo / "a.txt").write_text("released\n", encoding="utf-8")
    _git(repo, "add", "--", "a.txt")
    _git(repo, "commit", "--quiet", "-m", "release", "-m", "Plan-Step: D.1")
    message = f"Release {TAG}\n\nCommit: tagged\nJob run: 42" if recorded else f"Release {TAG}"
    _git(repo, "tag", "-a", TAG, "-m", message)
    (repo / "stray.txt").write_text("untracked\n", encoding="utf-8")
    return repo, _git(repo, "rev-parse", f"{TAG}^{{commit}}")


def _ended(args: list[str], code: int, stdout: str, stderr: str = "") -> BoundedResult:
    """What the bounded runner reports for a command that exited with code."""
    return BoundedResult(
        argv=tuple(args),
        termination=Exited(code=code),
        stdout=stdout,
        stderr=stderr,
        duration_seconds=0.0,
    )


class _Workspace:
    """Answers uv and the Databricks CLI as they would, recording what each call's tree held."""

    def __init__(
        self,
        *,
        state: str = "SUCCESS",
        views: int = 1,
        size: int = LARGE,
        fails: str = "",
        printed: str = "",
        jobs: tuple[str, ...] = (JOB,),
    ) -> None:
        self.state = state
        self.views = views
        self.size = size
        self.fails = fails
        self.printed = printed
        self.jobs = jobs
        self.calls: list[list[str]] = []
        self.seen: list[tuple[list[str], bool, bool]] = []

    def __call__(self, args: list[str], cwd: Path) -> BoundedResult:
        self.calls.append(args)
        self.seen.append((args, (cwd / "a.txt").is_file(), (cwd / "stray.txt").exists()))
        if self.fails and args[:3] == ["databricks", "bundle", self.fails]:
            return _ended(args, 1, "", self.printed)
        if args[:3] == ["databricks", "bundle", "validate"]:
            declared: dict[str, object] = {"resources": {"jobs": {job: {} for job in self.jobs}}}
            return _ended(args, 0, json.dumps(declared))
        if args[:3] == ["databricks", "jobs", "get-run"]:
            recorded = {"run_id": 42, "state": {"result_state": self.state}}
            return _ended(args, 0, json.dumps(recorded))
        if args[:3] == ["databricks", "bundle", "run"]:
            run = {"metadata": {"run_id": 42, "state": {"result_state": self.state}}}
            return _ended(args, 0, json.dumps(run))
        if args[:3] == ["databricks", "api", "get"]:
            view = {"type": "NOTEBOOK", "name": "notebook", "content": "x" * self.size}
            return _ended(args, 0, json.dumps({"views": [view] * self.views}))
        return _ended(args, 0, "")


def _verify(
    repo: Path, workspace: _Workspace, capsys: pytest.CaptureFixture[str], *argv: str
) -> tuple[int, CommandOutcome]:
    code = release_verify.main([JOB, TAG, *argv], root=repo, cli=workspace)
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out)


def test_a_record_at_the_old_path_is_moved_into_artifacts(tmp_path: Path) -> None:
    old = tmp_path / "verifications"
    old.mkdir()
    (old / "assignment-02-v1.json").write_text('{"verified": true}', encoding="utf-8")
    moved = release_verify.migrate_legacy(tmp_path)
    kept = tmp_path / ".artifacts" / "verifications" / "assignment-02-v1.json"
    assert moved == [str(kept)], moved
    assert kept.read_text(encoding="utf-8") == '{"verified": true}'
    assert not old.exists()


def test_a_record_differing_from_the_one_in_artifacts_is_refused(tmp_path: Path) -> None:
    old = tmp_path / "verifications"
    old.mkdir()
    (old / "t.json").write_text("old", encoding="utf-8")
    kept = tmp_path / ".artifacts" / "verifications"
    kept.mkdir(parents=True)
    (kept / "t.json").write_text("new", encoding="utf-8")
    with pytest.raises(release_verify.LegacyRecordDiffersError):
        release_verify.migrate_legacy(tmp_path)
    assert (old / "t.json").read_text(encoding="utf-8") == "old"
    assert (kept / "t.json").read_text(encoding="utf-8") == "new"


def test_a_release_is_verified_from_a_clean_checkout_of_its_tag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Deployed from a tree holding the tag's file and not the stray; the tag's commit recorded."""
    repo, commit = _released(tmp_path)
    workspace = _Workspace()
    code, outcome = _verify(repo, workspace, capsys)
    assert code == 0, outcome
    validate = ["databricks", "bundle", "validate"]
    trees = [(held, stray) for args, held, stray in workspace.seen if args[:3] == validate]
    assert trees == [(True, False)], workspace.seen
    path = repo / ".artifacts" / "verifications" / f"{TAG}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["verified"] is True, record
    assert record["evidence"]["commit"] == commit, record


def test_the_record_is_kept_out_of_the_tree(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A record holds a commit's digits, which read as PII, and an export size that changes on
    every fetch; so it is evidence under .artifacts, never a tracked file (D.379)."""
    repo, _ = _released(tmp_path)
    code, outcome = _verify(repo, _Workspace(), capsys)
    assert code == 0, outcome
    assert (repo / ".artifacts" / "verifications" / f"{TAG}.json").is_file(), outcome
    assert not (repo / "verifications").exists(), outcome


def test_the_tag_is_resolved_before_anything_is_checked_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A tag that names no commit stops everything before a tree or a workspace is touched."""
    repo, _ = _released(tmp_path)
    workspace = _Workspace()
    code = release_verify.main([JOB, "no-such-tag"], root=repo, cli=workspace)
    outcome = CommandOutcome.model_validate_json(capsys.readouterr().out)
    assert code == 2, outcome
    assert "ERR_VERIFY_TAG_UNRESOLVED" in outcome.message, outcome
    assert workspace.calls == [], workspace.calls
    assert not (repo / ".artifacts" / "verify").exists()


def test_a_run_that_did_not_succeed_fails_the_verification(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A notebook task fails when a cell raises; a run Databricks did not call a success is not."""
    repo, _ = _released(tmp_path)
    code, outcome = _verify(repo, _Workspace(state="FAILED"), capsys)
    assert code == 2, outcome
    assert "ERR_VERIFY_RUN_FAILED" in outcome.message, outcome
    assert not (repo / ".artifacts" / "verifications" / f"{TAG}.json").exists()


def test_an_export_too_small_to_hold_outputs_fails_the_verification(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The release's own size check: source without results is refused here as there."""
    repo, _ = _released(tmp_path)
    code, outcome = _verify(repo, _Workspace(size=10), capsys)
    assert code == 2, outcome
    assert "ERR_VERIFY_EXPORT_EMPTY" in outcome.message, outcome


def test_an_export_of_several_notebooks_fails_the_verification(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A verification must be unambiguous about what it re-ran, as a release is."""
    repo, _ = _released(tmp_path)
    code, outcome = _verify(repo, _Workspace(views=2), capsys)
    assert code == 2, outcome
    assert "ERR_VERIFY_EXPORT_AMBIGUOUS" in outcome.message, outcome


def test_nothing_is_deployed_or_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A tag deployed into dev reads newer resources as deletions, so verification never deploys."""
    repo, _ = _released(tmp_path)
    workspace = _Workspace()
    code, outcome = _verify(repo, workspace, capsys)
    assert code == 0, outcome
    acts = [DEPLOY[:3], ["databricks", "bundle", "run"]]
    assert [call for call in workspace.calls if call[:3] in acts] == [], workspace.calls


def test_a_job_the_tags_bundle_does_not_declare_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The job key is the bundle's own, as release takes it; one the tag never declared is named."""
    repo, _ = _released(tmp_path)
    code, outcome = _verify(repo, _Workspace(jobs=("another_job",)), capsys)
    assert code == 2, outcome
    assert "ERR_VERIFY_JOB_UNDECLARED" in outcome.message, outcome


def test_a_tag_without_a_recorded_run_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every release records its run in the tag; a tag without one has nothing to re-read."""
    repo, _ = _released(tmp_path, recorded=False)
    workspace = _Workspace()
    code, outcome = _verify(repo, workspace, capsys)
    assert code == 2, outcome
    assert "ERR_VERIFY_RUN_UNRECORDED" in outcome.message, outcome
    assert workspace.calls == [], workspace.calls


def test_a_failed_step_names_what_it_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A refusal that cannot say why is no evidence: the step's last words are kept (D.377)."""
    repo, _ = _released(tmp_path)
    reason = "Error: cannot resolve bundle variable catalog"
    code, outcome = _verify(repo, _Workspace(fails="validate", printed=reason), capsys)
    assert code == 2, outcome
    assert "ERR_VERIFY_STEP_FAILED" in outcome.message, outcome
    assert reason in outcome.message, outcome


def test_the_checkout_is_removed_whatever_happens(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A failed verification leaves no scratch worktree behind."""
    repo, _ = _released(tmp_path)
    code, outcome = _verify(repo, _Workspace(state="FAILED"), capsys)
    assert code == 2, outcome
    listed = _git(repo, "worktree", "list", "--porcelain")
    assert listed.count("worktree ") == 1, listed
    assert not (repo / ".artifacts" / "verify" / TAG).exists()
