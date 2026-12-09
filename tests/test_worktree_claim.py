# tests/test_worktree_claim.py
"""worktree:add claims its branch on origin as it is cut, and refuses one origin holds (D.425).

GIT IS FAKED AT worktree.py'S OWN SEAMS, as test_worktree_inspect.py fakes them, so no proof
adds a worktree to this repository or pushes to its origin.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import worktree
import worktree_request
from spine import Decision

SHA = "4d1602ab2561875a2ab57a1b531255083cc8da30"


class _StoppedError(Exception):
    """Raised where setup would begin, so a proof ends before anything runs."""


def _fake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, held: str, local: bool = False
) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []

    def git_run(*args: str, **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if args[:2] == ("ls-remote", "--heads"):
            return subprocess.CompletedProcess(list(args), 0, held, "")
        if args[:3] == ("rev-parse", "--verify", "--quiet"):
            return subprocess.CompletedProcess(list(args), 0 if local else 1, "", "")
        raise AssertionError(f"the fake git does not recognise git_run{args}")

    def git(*args: str, **_: object) -> str:
        calls.append(args)
        if args[:2] == ("fetch", "origin"):
            return ""
        if args[:3] == ("worktree", "add", "-b"):
            Path(args[4]).mkdir()
            return ""
        raise AssertionError(f"the fake git does not recognise _git{args}")

    def stopped(*_: object, **__: object) -> object:
        raise _StoppedError

    monkeypatch.setattr(worktree, "sibling_path", lambda slug: tmp_path / f"hub-{slug}")
    monkeypatch.setattr(worktree, "git_run", git_run)
    monkeypatch.setattr(worktree, "_git", git)

    def filled(
        _root: Path, path: Path, branch: str | None, start: str, *_: object, adopt: bool = False
    ) -> None:
        flags = () if adopt else ("--detach",) if branch is None else ("-b", branch)
        calls.append(("worktree", "add", *flags, str(path), start))
        path.mkdir()

    monkeypatch.setattr(worktree, "setup_environment", stopped)
    # PATCHED WHERE WORKTREE USES IT (D.425): the real add_filled registered hub-fresh in ROOT.
    monkeypatch.setattr(worktree, "add_filled", filled)
    # THE REQUEST IS AUTHORIZED AT ITS SEAM (D.135): these proofs are about the claim, and
    # test_worktree_request.py proves the request's own refusals.
    proceed = Decision(action="proceed", reason_code="ALL_RULES_PASS", verdict_digest="0" * 64)
    monkeypatch.setattr(worktree_request, "verdict", lambda _request: (proceed, ""))
    return calls


def test_a_slug_whose_branch_origin_holds_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.425: a branch origin already holds is never cut again, before any worktree exists."""
    calls = _fake(tmp_path, monkeypatch, f"{SHA}\trefs/heads/feature/taken\n")
    with pytest.raises(SystemExit, match="origin already holds"):
        worktree.cmd_add("taken")
    from nonvacuous import nonempty

    assert not any(call[:2] == ("worktree", "add") for call in nonempty(calls)), calls


def test_a_new_branch_is_on_origin_once_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.425: the new branch is claimed through the one publication once set up (D.524)."""
    _fake(tmp_path, monkeypatch, "")
    claimed: list[str] = []

    def claim(_path: Path, branch: str) -> bool:
        claimed.append(branch)
        return True

    from types import SimpleNamespace

    trusted = SimpleNamespace(config="mise.toml", trusted=True)
    monkeypatch.setattr(worktree, "setup_environment", dict)
    monkeypatch.setattr(worktree, "_trust", lambda _path: trusted)
    monkeypatch.setattr("machine_trust.trust_environments", lambda _path: ())
    monkeypatch.setattr("subprocess.run", lambda *a, **_: subprocess.CompletedProcess(a, 0))
    monkeypatch.setattr(worktree, "claim", claim, raising=False)
    assert worktree.cmd_add("fresh") == 0
    assert claimed == ["feature/fresh"], claimed


def test_a_new_worktree_is_set_up_before_its_branch_is_claimed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.524: setup runs first, so the claim's push meets hooks that have their environment."""
    from types import SimpleNamespace

    _fake(tmp_path, monkeypatch, "")
    order: list[str] = []

    def setup(*_: object, **__: object) -> subprocess.CompletedProcess[str]:
        order.append("setup")
        return subprocess.CompletedProcess([], 0, "", "")

    def claim(_path: Path, _branch: str) -> bool:
        order.append("claim")
        return True

    trusted = SimpleNamespace(config="mise.toml", trusted=True)
    monkeypatch.setattr(worktree, "setup_environment", dict)
    monkeypatch.setattr(worktree, "_trust", lambda _path: trusted)
    monkeypatch.setattr("machine_trust.trust_environments", lambda _path: ())
    monkeypatch.setattr("subprocess.run", setup)
    monkeypatch.setattr(worktree, "claim", claim)
    assert worktree.cmd_add("fresh") == 0
    assert order == ["setup", "claim"], order


def test_the_claim_keeps_its_ssh_connection_alive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.534: the claim's push idles through the pre-push gate, so it carries pr's keepalive."""
    seen: dict[str, object] = {}

    def git_run(*args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        seen["env"] = kwargs.get("extra_env")
        return subprocess.CompletedProcess(list(args), 0, "", "")

    monkeypatch.setenv("GIT_SSH_COMMAND", "ssh")
    monkeypatch.setattr(worktree, "git_run", git_run)
    worktree.claim(tmp_path, "feature/fresh")
    env = seen.get("env") or {}
    command = str(env.get("GIT_SSH_COMMAND", "")) if isinstance(env, dict) else ""
    assert "ServerAliveInterval=30" in command, env
    assert "ServerAliveCountMax=4" in command, env


def test_a_refused_claim_names_the_push_exit_and_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.534: a refused claim says how the push failed, so the next step is never a guess."""

    def git_run(*args: str, **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(list(args), 128, "", "fatal: permission denied\\n")

    monkeypatch.setenv("GIT_SSH_COMMAND", "ssh")
    monkeypatch.setattr(worktree, "git_run", git_run)
    with pytest.raises(SystemExit, match=r"exited 128: fatal: permission denied"):
        worktree.claim(tmp_path, "feature/fresh")


def test_an_unpublished_local_branch_is_adopted_not_recut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F.149: a local branch origin lacks is checked out as it stands, then claimed."""
    from types import SimpleNamespace

    calls = _fake(tmp_path, monkeypatch, "", local=True)
    claimed: list[str] = []

    def claim(_path: Path, branch: str) -> bool:
        claimed.append(branch)
        return True

    trusted = SimpleNamespace(config="mise.toml", trusted=True)
    monkeypatch.setattr(worktree, "setup_environment", dict)
    monkeypatch.setattr(worktree, "_trust", lambda _path: trusted)
    monkeypatch.setattr("machine_trust.trust_environments", lambda _path: ())
    monkeypatch.setattr("subprocess.run", lambda *a, **_: subprocess.CompletedProcess(a, 0))
    monkeypatch.setattr(worktree, "claim", claim)
    assert worktree.cmd_add("kept") == 0
    added = [call for call in calls if call[:2] == ("worktree", "add")]
    assert added == [("worktree", "add", str(tmp_path / "hub-kept"), "feature/kept")], calls
    assert claimed == ["feature/kept"], claimed


def test_an_adopted_branch_refuses_a_base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """F.149: a local branch already has its history, so no base is put under it."""
    from nonvacuous import nonempty

    calls = _fake(tmp_path, monkeypatch, "", local=True)
    with pytest.raises(SystemExit, match="is adopted as it stands"):
        worktree.cmd_add("kept", "feature/elsewhere")
    assert not any(call[:2] == ("worktree", "add") for call in nonempty(calls)), calls


# LEFTHOOK'S OWN SHAPE (D.543): its header box carries the same glove as a failed job, so only
# the lines after "summary:" name jobs. Escapes keep the glyphs exact and the source ASCII.
SUMMARY = (
    "\u2502 \U0001f94a lefthook  v2.1.10   hook:  pre-push \u2502\n"
    "summary: (done in 12.66 seconds)\n"
    "\u2714\ufe0f fast-forward only (0.90 seconds)\n"
    "\U0001f94a gate (offline) (12.66 seconds)\n"
    "\U0001f94a declared trailers (0.31 seconds)\n"
)
GIT_SAID = "error: failed to push some refs to 'github.com:owner/hub.git'\n"
HOOK_SAID = "ERR_PUSH_ANCESTRY_UNKNOWN: fetch and merge first\n"


def _refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stdout: str, stderr: str) -> str:
    """The claim's push refused with these streams; what the refusal says."""

    def git_run(*args: str, **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(list(args), 1, stdout, stderr)

    monkeypatch.setenv("GIT_SSH_COMMAND", "ssh")
    monkeypatch.setattr(worktree, "git_run", git_run)
    with pytest.raises(SystemExit) as refused:
        worktree.claim(tmp_path, "feature/fresh")
    return str(refused.value)


def test_a_refused_claim_carries_the_hook_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.543: git keeps the pre-push hook's stdout apart, and the hook's reason is there."""
    said = _refused(tmp_path, monkeypatch, HOOK_SAID, GIT_SAID)
    assert "ERR_PUSH_ANCESTRY_UNKNOWN: fetch and merge first" in said, said


def test_a_refused_claim_carries_git_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.543: git's own stderr stays in the refusal beside the hook's stdout."""
    said = _refused(tmp_path, monkeypatch, SUMMARY, GIT_SAID)
    assert "failed to push some refs" in said, said


def test_a_refused_claim_names_each_failed_hook_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.543: every job lefthook's summary marks failed is named, and no other line."""
    import worktree_claim

    refusal = worktree_claim.observe("feature/fresh", 1, SUMMARY, GIT_SAID)
    assert refusal.failed_jobs == ("gate (offline)", "declared trailers"), refusal
    said = _refused(tmp_path, monkeypatch, SUMMARY, GIT_SAID)
    assert "hook jobs failed: gate (offline), declared trailers" in said, said


def test_a_refusal_with_neither_stream_is_denied() -> None:
    """D.543: a refused push that said nothing is refused as unexplained, never as a reason."""
    import worktree_claim

    decision = worktree_claim.judge(worktree_claim.observe("feature/fresh", 1, "", ""))
    assert decision.action == "refuse", decision
    assert decision.reason_code == "ERR_WORKTREE_CLAIM_UNEXPLAINED", decision
