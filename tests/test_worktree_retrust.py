# tests/test_worktree_retrust.py
"""A refresh that changes mise.toml re-trusts it, through its gate (D.293).

Ported from cs1090a-recsys A.122. mise binds trust to a config file's content, so a refresh that
rewrites mise.toml leaves the checkout untrusted, and every task in it is refused. A finished
refresh now re-trusts it, and only when mise.toml changed. Every boundary is faked, on the hub's
cmd_refresh(slug), so nothing is merged or trusted.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import env_sync
import machine_trust
import worktree
import worktree_request
from env_sync import EnvironmentSync
from spine import Decision

BEFORE, AFTER, TARGET = "a" * 40, "b" * 40, "c" * 40
UNCHANGED = EnvironmentSync(lock_changed=False, installed=False, install_exit_code=None)


def _done(code: int, out: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, out, "")


def _setup(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, changed: bool, trusted: bool
) -> list[Path]:
    """Fake every boundary refresh crosses; return the checkouts it re-trusts."""
    heads = iter([BEFORE, AFTER])
    trusts: list[Path] = []

    def git_run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        if args == ("rev-parse", "HEAD"):
            return _done(0, next(heads))
        if args == ("rev-parse", "origin/develop"):
            return _done(0, TARGET)
        if args[0] == "diff":
            return _done(1 if changed else 0)
        return _done(0)

    def retrust(path: Path) -> machine_trust.TrustDecision:
        trusts.append(path)
        config = str(path / "mise.toml")
        return machine_trust.TrustDecision(
            config=config, sha256="0", committed=trusted, trusted=trusted
        )

    def clean(*_: object, **__: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess([], 0, b"", b"")

    monkeypatch.setattr(worktree, "sibling_path", lambda slug: tmp_path)
    monkeypatch.setattr(worktree, "git_run", git_run)
    monkeypatch.setattr(worktree, "_git", lambda *args, **kwargs: "")
    monkeypatch.setattr(worktree, "merge_steps", lambda path, slug: ("A.1",))
    # RAISING, PYTEST'S DEFAULT: a renamed helper fails here, at the patch, by name. With
    # raising=False the no-trust guard below would pass with nothing called at all.
    monkeypatch.setattr(worktree, "_trust", retrust)
    monkeypatch.setattr(subprocess, "run", clean)
    monkeypatch.setattr(env_sync, "follow_lock", lambda path, before: UNCHANGED)
    # TRUST BEFORE THE MERGE COMMIT IS ITS OWN BOUNDARY (D.451), faked like every other.
    monkeypatch.setattr(machine_trust, "trust_merged", lambda path: ())
    return trusts


def test_a_refresh_that_changes_mise_toml_retrusts_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    trusts = _setup(monkeypatch, tmp_path, changed=True, trusted=True)
    assert worktree.cmd_refresh("probe") == 0
    assert trusts == [tmp_path], trusts


def test_a_refresh_that_leaves_mise_toml_alone_trusts_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    trusts = _setup(monkeypatch, tmp_path, changed=False, trusted=True)
    assert worktree.cmd_refresh("probe") == 0
    assert trusts == [], trusts


def test_a_new_worktree_trusts_each_of_its_environment_configs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    created = tmp_path / "new"
    gated: list[Path] = []
    environments: list[Path] = []

    def trusted(checkout: Path) -> machine_trust.TrustDecision:
        gated.append(checkout)
        config = str(checkout / "mise.toml")
        return machine_trust.TrustDecision(config=config, sha256="0", committed=True, trusted=True)

    def each(checkout: Path, **_: object) -> tuple[machine_trust.TrustDecision, ...]:
        environments.append(checkout)
        config = str(checkout / "mise.ood.toml")
        decision = machine_trust.TrustDecision(
            config=config, sha256="0", committed=True, trusted=True
        )
        return (decision,)

    def clean(*_: object, **__: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess([], 0, b"", b"")

    monkeypatch.setattr(worktree, "sibling_path", lambda slug: created)

    # THE REQUEST IS JUDGED FIRST (D.135); test_worktree_request.py proves its own refusals.
    proceed = Decision(action="proceed", reason_code="ALL_RULES_PASS", verdict_digest="0" * 64)
    monkeypatch.setattr(worktree_request, "verdict", lambda _request: (proceed, ""))
    # THE NAME cmd_add LOOKS UP (D.427): setup_environment asks OPA through subprocess.run,
    # which this proof fakes for the setup run, so the policy check is replaced at its own
    # boundary rather than fed an empty answer.
    monkeypatch.setattr(worktree, "setup_environment", lambda environ: dict(environ))
    monkeypatch.setattr(worktree, "_git", lambda *args, **kwargs: "")
    monkeypatch.setattr(worktree, "_trust", trusted)
    monkeypatch.setattr(machine_trust, "trust_environments", each)
    monkeypatch.setattr(subprocess, "run", clean)

    proceed = Decision(action="proceed", reason_code="ALL_RULES_PASS", verdict_digest="0" * 64)
    monkeypatch.setattr(worktree_request, "verdict", lambda _request: (proceed, ""))
    assert worktree.cmd_add("probe") == 0
    assert (gated, environments) == ([created], [created])


def test_a_new_worktree_whose_environment_config_is_untrusted_is_not_set_up(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    created = tmp_path / "new"
    ran: list[list[str]] = []

    def decision(config: str, trusted: bool) -> machine_trust.TrustDecision:
        return machine_trust.TrustDecision(
            config=config, sha256="0", committed=trusted, trusted=trusted
        )

    def record(command: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        ran.append(command)
        return subprocess.CompletedProcess(command, 0, b"", b"")

    refused = (decision("mise.ood.toml", False),)
    monkeypatch.setattr(worktree, "sibling_path", lambda slug: created)

    # THE REQUEST IS JUDGED FIRST (D.135); test_worktree_request.py proves its own refusals.
    proceed = Decision(action="proceed", reason_code="ALL_RULES_PASS", verdict_digest="0" * 64)
    monkeypatch.setattr(worktree_request, "verdict", lambda _request: (proceed, ""))
    monkeypatch.setattr(worktree, "setup_environment", lambda environ: dict(environ))
    monkeypatch.setattr(worktree, "_git", lambda *args, **kwargs: "")
    monkeypatch.setattr(worktree, "_trust", lambda path: decision("mise.toml", True))
    monkeypatch.setattr(machine_trust, "trust_environments", lambda checkout, **_: refused)
    monkeypatch.setattr(subprocess, "run", record)

    proceed = Decision(action="proceed", reason_code="ALL_RULES_PASS", verdict_digest="0" * 64)
    monkeypatch.setattr(worktree_request, "verdict", lambda _request: (proceed, ""))
    assert worktree.cmd_add("probe") != 0
    assert ["mise", "run", "setup"] not in ran


def test_a_refused_retrust_fails_the_refresh(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A checkout left untrusted refuses every task, so the refresh says so instead of passing."""
    trusts = _setup(monkeypatch, tmp_path, changed=True, trusted=False)
    with pytest.raises(SystemExit, match="not trusted"):
        worktree.cmd_refresh("probe")
    assert trusts == [tmp_path], trusts
