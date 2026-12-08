# tests/test_clone_port.py
"""clone:port carries work from a checkout cut before a history rewrite into a fresh one (D.643).

Each branch holding work origin lacks, and each worktree holding uncommitted work, has its base
paired with its rewritten commit through commit-map/v1; only the content difference is applied in
a fresh worktree of the same branch, so no old commit or message reaches the fresh clone. A base
with no rewritten counterpart is refused, and nothing is created.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import clone_port

IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *IDENTITY, *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _rewritten(tmp_path: Path, *, keep_tree: bool) -> tuple[Path, Path, Path]:
    """An old clone with a worktree on feature/x, origin's develop rewritten, then a fresh clone."""
    seed = tmp_path / "seed"
    seed.mkdir()
    _git(seed, "init", "--initial-branch=develop")
    (seed / "README.md").write_text("hub\\n", encoding="utf-8")
    _git(seed, "add", "README.md")
    _git(seed, "commit", "-m", "chore: start, first wording")
    origin = tmp_path / "origin.git"
    _git(tmp_path, "clone", "--bare", "--no-local", str(seed), str(origin))
    old = tmp_path / "old"
    _git(tmp_path, "clone", "--no-local", str(origin), str(old))
    worktree = tmp_path / "old-x"
    _git(old, "worktree", "add", "-b", "feature/x", str(worktree))
    rewriter = tmp_path / "rewriter"
    _git(tmp_path, "clone", "--no-local", str(origin), str(rewriter))
    if not keep_tree:
        (rewriter / "README.md").write_text("changed\\n", encoding="utf-8")
        _git(rewriter, "add", "README.md")
    _git(rewriter, "commit", "--amend", "-m", "chore: start")
    _git(rewriter, "push", "--force", "origin", "develop")
    fresh = tmp_path / "fresh"
    _git(tmp_path, "clone", "--no-local", str(origin), str(fresh))
    return old, worktree, fresh


def _outcome(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    return dict(json.loads(capsys.readouterr().out or "{}"))


def _worktree_of(fresh: Path, branch: str) -> Path:
    """The fresh clone's worktree checked out on branch, as git lists it."""
    for block in _git(fresh, "worktree", "list", "--porcelain").split("\n\n"):
        lines = block.splitlines()
        if f"branch refs/heads/{branch}" in lines:
            return Path(lines[0].removeprefix("worktree "))
    raise AssertionError(f"no worktree of {branch} in {fresh}")


def _port(old: Path, fresh: Path) -> int:
    return clone_port.main(["--checkout", str(old), "--fresh", str(fresh), "--yes"])


def _own_work(where: Path, name: str, text: str) -> None:
    """One new file committed where it stands, as a branch's own work (D.675)."""
    (where / name).write_text(text, encoding="utf-8")
    _git(where, "add", name)
    _git(where, "commit", "-m", f"feat: add {name}")


def test_a_rewritten_branch_whose_changes_the_fresh_clone_holds_is_skipped(
    tmp_path: Path,
) -> None:
    """D.675: the fresh branch holds the change under a new id and moved on: held."""
    old, worktree, fresh = _rewritten(tmp_path, keep_tree=False)
    _own_work(worktree, "a.txt", "a\n")
    held = _holding(fresh, tmp_path / "fresh-x", "feature/x")
    _own_work(held, "a.txt", "a\n")
    _own_work(held, "b.txt", "b\n")
    port = clone_port.observe(old, fresh)
    found = [item.held for item in port.carried if item.branch == "feature/x"]
    assert found == ["same"], found


def test_a_rewritten_branch_with_a_change_the_fresh_clone_lacks_is_diverged(
    tmp_path: Path,
) -> None:
    """D.675: an old commit whose change the fresh branch lacks keeps the branch diverged."""
    old, worktree, fresh = _rewritten(tmp_path, keep_tree=False)
    _own_work(worktree, "a.txt", "a\n")
    _own_work(worktree, "d.txt", "d\n")
    held = _holding(fresh, tmp_path / "fresh-x", "feature/x")
    _own_work(held, "a.txt", "a\n")
    port = clone_port.observe(old, fresh)
    found = [item.held for item in port.carried if item.branch == "feature/x"]
    assert found == ["diverged"], found


def _diverged(tmp_path: Path) -> tuple[Path, Path, Path]:
    """After a rewrite keeping every tree, as the trailer scrub does: a.txt held, d.txt not."""
    old, worktree, fresh = _rewritten(tmp_path, keep_tree=True)
    _own_work(worktree, "a.txt", "a\n")
    _own_work(worktree, "d.txt", "d\n")
    held = _holding(fresh, tmp_path / "fresh-x", "feature/x")
    _own_work(held, "a.txt", "a\n")
    return old, fresh, held


def test_a_diverged_branch_is_carried_beside_the_fresh_one_when_asked(tmp_path: Path) -> None:
    """D.676: --carry-diverged puts the old content on feature/x-carried, uncommitted."""
    old, fresh, held = _diverged(tmp_path)
    code = clone_port.main(
        ["--checkout", str(old), "--fresh", str(fresh), "--yes", "--carry-diverged"]
    )
    carried = tmp_path / "fresh-x-carried"
    assert code == 0, code
    assert (carried / "d.txt").read_text(encoding="utf-8") == "d\n"
    assert _git(carried, "rev-parse", "--abbrev-ref", "HEAD").strip() == "feature/x-carried"
    assert not (held / "d.txt").exists(), "the fresh branch was overwritten"


def test_a_diverged_branch_is_still_refused_without_the_flag(tmp_path: Path) -> None:
    """D.676: without --carry-diverged the port refuses a diverged branch and carries nothing."""
    old, fresh, _held = _diverged(tmp_path)
    assert _port(old, fresh) != 0
    assert not (tmp_path / "fresh-x-carried").exists()


def test_an_empty_commit_the_fresh_clone_holds_by_ancestry_is_skipped(tmp_path: Path) -> None:
    """D.672 under D.675: a change-free commit has no patch-id, so only ancestry can hold it."""
    old, worktree, fresh = _rewritten(tmp_path, keep_tree=False)
    _git(worktree, "commit", "--allow-empty", "-m", "chore: mark")
    _git(fresh, "fetch", str(old), "feature/x:feature/x")
    held = tmp_path / "fresh-x"
    _git(fresh, "worktree", "add", str(held), "feature/x")
    _own_work(held, "b.txt", "b\n")
    port = clone_port.observe(old, fresh)
    found = [item.held for item in port.carried if item.branch == "feature/x"]
    assert found == ["same"], found


def test_an_empty_commit_whose_tree_the_fresh_clone_holds_is_skipped(tmp_path: Path) -> None:
    """D.671 under D.675: no patch-id and no shared commit, so only tree equality can hold it."""
    old, worktree, fresh = _rewritten(tmp_path, keep_tree=True)
    _git(worktree, "commit", "--allow-empty", "-m", "chore: mark")
    _holding(fresh, tmp_path / "fresh-x", "feature/x")
    port = clone_port.observe(old, fresh)
    found = [item.held for item in port.carried if item.branch == "feature/x"]
    assert found == ["same"], found


def test_unpushed_work_is_applied_without_its_old_commits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A commit origin never saw arrives as its content only, on the rewritten base."""
    old, worktree, fresh = _rewritten(tmp_path, keep_tree=True)
    (worktree / "work.txt").write_text("work\\n", encoding="utf-8")
    _git(worktree, "add", "work.txt")
    _git(worktree, "commit", "-m", "feat: work origin never saw")
    carried = _git(worktree, "rev-parse", "HEAD")
    assert _port(old, fresh) == 0, _outcome(capsys)
    ported = _worktree_of(fresh, "feature/x")
    assert (ported / "work.txt").read_text(encoding="utf-8") == "work\\n"
    found = subprocess.run(["git", "cat-file", "-e", carried], cwd=fresh, check=False)
    assert found.returncode != 0, "an old commit reached the fresh clone"


def test_uncommitted_work_is_carried(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A worktree's uncommitted file lands in the fresh worktree of the same branch."""
    old, worktree, fresh = _rewritten(tmp_path, keep_tree=True)
    (worktree / "draft.txt").write_text("unsaved\\n", encoding="utf-8")
    assert _port(old, fresh) == 0, _outcome(capsys)
    ported = _worktree_of(fresh, "feature/x")
    assert (ported / "draft.txt").read_text(encoding="utf-8") == "unsaved\\n"


def _holding(fresh: Path, where: Path, branch: str) -> Path:
    """A branch the fresh clone already holds, in a worktree of its own (D.671)."""
    _git(fresh, "worktree", "add", "-b", branch, str(where))
    return where


def test_a_branch_the_fresh_clone_holds_unchanged_is_skipped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A branch the fresh clone already holds with the same tree is left as it is (D.671)."""
    old, worktree, fresh = _rewritten(tmp_path, keep_tree=True)
    for checkout in (worktree, _holding(fresh, tmp_path / "held-x", "feature/x")):
        (checkout / "work.txt").write_text("work\n", encoding="utf-8")
        _git(checkout, "add", "work.txt")
        _git(checkout, "commit", "-m", "feat: the same work")
    before = _git(fresh, "rev-parse", "refs/heads/feature/x")
    assert _port(old, fresh) == 0, _outcome(capsys)
    assert _git(fresh, "rev-parse", "refs/heads/feature/x") == before
    assert not (tmp_path / "fresh-x").exists(), "a held branch was ported again"
    assert not (tmp_path / "fresh-x-carried").exists(), "a held branch was carried beside itself"


def test_a_diverged_branch_is_refused_by_name_and_nothing_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A branch the fresh clone holds with other content stops the port before any write."""
    old, _worktree, fresh = _rewritten(tmp_path, keep_tree=True)
    for branch, where, text in (
        ("feature/y", tmp_path / "old-y", "lacking\n"),
        ("feature/z", tmp_path / "old-z", "carried\n"),
    ):
        _git(old, "worktree", "add", "-b", branch, str(where))
        (where / "work.txt").write_text(text, encoding="utf-8")
        _git(where, "add", "work.txt")
        _git(where, "commit", "-m", f"feat: {branch} work")
    held = _holding(fresh, tmp_path / "held-z", "feature/z")
    (held / "work.txt").write_text("diverged\n", encoding="utf-8")
    _git(held, "add", "work.txt")
    _git(held, "commit", "-m", "feat: other work")
    code = _port(old, fresh)
    said = str(_outcome(capsys).get("message", ""))
    assert code == 2, said
    assert "feature/z" in said, said
    assert not (tmp_path / "fresh-y").exists(), "a branch was written while another was refused"


def test_a_branch_the_fresh_clone_holds_ahead_is_skipped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A fresh branch that holds the old tip and moved on is held, not diverged (D.672)."""
    old, worktree, fresh = _rewritten(tmp_path, keep_tree=True)
    (worktree / "work.txt").write_text("work\n", encoding="utf-8")
    _git(worktree, "add", "work.txt")
    _git(worktree, "commit", "-m", "feat: work the fresh clone already holds")
    _git(fresh, "fetch", str(old), "feature/x:feature/x")
    held = tmp_path / "held-x"
    _git(fresh, "worktree", "add", str(held), "feature/x")
    (held / "later.txt").write_text("later\n", encoding="utf-8")
    _git(held, "add", "later.txt")
    _git(held, "commit", "-m", "feat: work after the old tip")
    before = _git(fresh, "rev-parse", "refs/heads/feature/x")
    assert _port(old, fresh) == 0, _outcome(capsys)
    assert _git(fresh, "rev-parse", "refs/heads/feature/x") == before
    assert not (tmp_path / "fresh-x").exists(), "a branch held ahead was ported again"


def test_a_branch_whose_old_tip_the_fresh_clone_lacks_is_judged_by_tree(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An old tip the fresh clone never received is judged by its tree, not refused (D.672)."""
    old, worktree, fresh = _rewritten(tmp_path, keep_tree=True)
    for checkout in (worktree, _holding(fresh, tmp_path / "held-x", "feature/x")):
        (checkout / "work.txt").write_text("work\n", encoding="utf-8")
        _git(checkout, "add", "work.txt")
        _git(checkout, "commit", "-m", "feat: the same work")
    assert _port(old, fresh) == 0, _outcome(capsys)
    assert not (tmp_path / "fresh-x").exists(), "a held branch was ported again"


def test_develop_and_main_are_never_carried(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The integration branches come from the fresh clone, never from the old checkout (D.671)."""
    old, _worktree, fresh = _rewritten(tmp_path, keep_tree=True)
    (old / "extra.txt").write_text("extra\n", encoding="utf-8")
    _git(old, "add", "extra.txt")
    _git(old, "commit", "-m", "chore: a commit origin never saw")
    _git(old, "branch", "main")
    assert clone_port.main(["--checkout", str(old), "--fresh", str(fresh)]) == 0, _outcome(capsys)
    # JSON IN, JSON PARSED (D.147): a strict model takes a JSON array as its tuple only from JSON.
    data = json.dumps(_outcome(capsys).get("data"))
    planned = clone_port.ClonePort.model_validate_json(data)
    assert {item.branch for item in planned.carried}.isdisjoint({"develop", "main"}), planned


def _rewritten_late(tmp_path: Path) -> tuple[Path, Path, Path]:
    """D.681: feature/x merges develop's second commit; a rewrite then rewords only it."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    seed = tmp_path / "seed"
    seed.mkdir()
    _git(seed, "init", "--initial-branch=develop")
    (seed / "README.md").write_text("hub\n", encoding="utf-8")
    _git(seed, "add", "README.md")
    _git(seed, "commit", "-m", "chore: start")
    origin = tmp_path / "origin.git"
    _git(tmp_path, "clone", "--bare", "--no-local", str(seed), str(origin))
    old = tmp_path / "old"
    _git(tmp_path, "clone", "--no-local", str(origin), str(old))
    worktree = tmp_path / "old-x"
    _git(old, "worktree", "add", "-b", "feature/x", str(worktree))
    writer = tmp_path / "writer"
    _git(tmp_path, "clone", "--no-local", str(origin), str(writer))
    _own_work(writer, "two.txt", "two\n")
    _git(writer, "push", "origin", "develop")
    _git(old, "fetch", "origin")
    _git(worktree, "merge", "--no-ff", "-m", "chore: merge develop", "origin/develop")
    _own_work(worktree, "x.txt", "x\n")
    _git(writer, "commit", "--amend", "-m", "feat: add two.txt, reworded")
    _git(writer, "push", "--force", "origin", "develop")
    _git(old, "fetch", "origin")
    fresh = tmp_path / "fresh"
    _git(tmp_path, "clone", "--no-local", str(origin), str(fresh))
    return old, worktree, fresh


def _wrong_base(fresh: Path, where: Path, files: dict[str, str]) -> None:
    """A worktree an earlier port left on the root commit, the old content uncommitted."""
    root = _git(fresh, "rev-list", "--max-parents=0", "develop")
    _git(fresh, "worktree", "add", "-b", "feature/x", str(where), root)
    for name, text in files.items():
        (where / name).write_text(text, encoding="utf-8")


def test_a_branch_that_merged_rewritten_develop_is_based_on_its_fork_point(
    tmp_path: Path,
) -> None:
    """D.681: the base is the fork point the reflog recorded, mapped to its rewrite."""
    old, _, fresh = _rewritten_late(tmp_path)
    assert _port(old, fresh) == 0
    carried = tmp_path / "fresh-x"
    assert _git(carried, "rev-parse", "HEAD") == _git(fresh, "rev-parse", "develop")
    assert _git(carried, "status", "--porcelain") == "?? x.txt"


def test_a_branch_with_no_fork_point_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.681: with no tip of develop recorded under the branch, nothing is ported."""
    old, _, fresh = _rewritten_late(tmp_path)
    _git(old, "reset", "--hard", "origin/develop")
    _git(old, "reflog", "expire", "--expire=now", "--expire-unreachable=now", "--all")
    assert _port(old, fresh) == 2
    said = str(_outcome(capsys).get("message", ""))
    assert "feature/x: no fork point" in said, said
    assert "feature/x" not in _git(fresh, "branch", "--list")


def test_a_carried_worktree_on_a_wrong_base_is_replaced_only_when_its_content_is_held(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.681: a root-based carried worktree is replaced only when it holds the old content."""
    held = tmp_path / "held"
    old, _, fresh = _rewritten_late(held)
    _wrong_base(fresh, held / "fresh-x", {"two.txt": "two\n", "x.txt": "x\n"})
    assert _port(old, fresh) == 0, _outcome(capsys)
    assert _git(held / "fresh-x", "rev-parse", "HEAD") == _git(fresh, "rev-parse", "develop")
    assert _git(held / "fresh-x", "status", "--porcelain") == "?? x.txt"
    other = tmp_path / "other"
    old, _, fresh = _rewritten_late(other)
    _wrong_base(fresh, other / "fresh-x", {"two.txt": "two\n", "x.txt": "x\n", "y.txt": "y\n"})
    assert _port(old, fresh) == 2
    assert (other / "fresh-x" / "y.txt").exists()


def test_a_base_with_no_rewritten_counterpart_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A base whose tree the rewrite changed pairs with nothing, so nothing is ported."""
    old, worktree, fresh = _rewritten(tmp_path, keep_tree=False)
    (worktree / "work.txt").write_text("work\\n", encoding="utf-8")
    _git(worktree, "add", "work.txt")
    _git(worktree, "commit", "-m", "feat: work on a base the rewrite changed")
    assert _port(old, fresh) == 2
    said = str(_outcome(capsys).get("message", ""))
    assert "no rewritten counterpart" in said, said
    assert "feature/x" not in _git(fresh, "branch", "--list")


def _cut_below_tip(tmp_path: Path, *, reword_base: bool) -> tuple[Path, Path]:
    """D.683: feature/x is cut from develop's second commit while its tip is the third."""
    seed = tmp_path / "seed"
    seed.mkdir()
    _git(seed, "init", "--initial-branch=develop")
    for name in ("one.txt", "two.txt", "three.txt"):
        _own_work(seed, name, f"{name}\n")
    origin = tmp_path / "origin.git"
    _git(tmp_path, "clone", "--bare", "--no-local", str(seed), str(origin))
    old = tmp_path / "old"
    _git(tmp_path, "clone", "--no-local", str(origin), str(old))
    worktree = tmp_path / "old-x"
    _git(old, "worktree", "add", "-b", "feature/x", str(worktree), "develop~1")
    _own_work(worktree, "x.txt", "x\n")
    writer = tmp_path / "writer"
    _git(tmp_path, "clone", "--no-local", str(origin), str(writer))
    if reword_base:
        _git(writer, "reset", "--hard", "develop~2")
        _own_work(writer, "two.txt", "two, changed\n")
        _own_work(writer, "three.txt", "three.txt\n")
    else:
        _git(writer, "commit", "--amend", "-m", "feat: add three.txt, reworded")
    _git(writer, "push", "--force", "origin", "develop")
    _git(old, "fetch", "origin")
    fresh = tmp_path / "fresh"
    _git(tmp_path, "clone", "--no-local", str(origin), str(fresh))
    return old, fresh


def test_a_branch_forked_below_every_reflog_tip_is_based_on_its_mapped_merge_base(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.683: cut below develop's tip, the base is its merge-base with develop, mapped."""
    old, fresh = _cut_below_tip(tmp_path, reword_base=False)
    assert _port(old, fresh) == 0, _outcome(capsys)
    carried = tmp_path / "fresh-x"
    assert _git(carried, "rev-parse", "HEAD") == _git(fresh, "rev-parse", "develop~1")
    assert _git(carried, "status", "--porcelain") == "?? x.txt"


def test_a_merge_base_the_commit_map_lacks_is_still_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.683: a merge-base the rewrite changed maps to nothing, so the branch is refused."""
    old, fresh = _cut_below_tip(tmp_path, reword_base=True)
    assert _port(old, fresh) == 2
    said = str(_outcome(capsys).get("message", ""))
    assert "feature/x: no fork point" in said, said
    assert "feature/x" not in _git(fresh, "branch", "--list")


def test_a_branch_without_a_worktree_is_carried_in_the_run_that_replaces_worktrees(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.683: one carrying run replaces a misplaced worktree and carries a branch-only one."""
    old, _, fresh = _rewritten_late(tmp_path)
    _wrong_base(fresh, tmp_path / "fresh-x", {"two.txt": "two\n", "x.txt": "x\n"})
    lone = tmp_path / "old-w"
    _git(old, "worktree", "add", "-b", "feature/w", str(lone))
    _own_work(lone, "w.txt", "w\n")
    _git(old, "worktree", "remove", str(lone))
    _own_work(_holding(fresh, tmp_path / "held-w", "feature/w"), "w.txt", "other\n")
    code = clone_port.main(
        ["--checkout", str(old), "--fresh", str(fresh), "--yes", "--carry-diverged"]
    )
    assert code == 0, _outcome(capsys)
    assert _git(tmp_path / "fresh-x", "rev-parse", "HEAD") == _git(fresh, "rev-parse", "develop")
    assert _git(tmp_path / "fresh-x", "status", "--porcelain") == "?? x.txt"
    assert (tmp_path / "fresh-w-carried" / "w.txt").read_text(encoding="utf-8") == "w\n"
