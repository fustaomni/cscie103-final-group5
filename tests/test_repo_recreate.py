# tests/test_repo_recreate.py
"""repo:recreate replaces the hosted repository only once its history is clean (D.636).

A host's read-only pull-request refs keep old commits no push can remove, so the repository is
deleted and created again under its own name, given only its branches and tags, and every
setting it declares is applied again. A branch or tag still holding a refused line is refused
before the host is touched. The host here is a fake: no proof reaches a real service.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import history_scrub
import repo_recreate
from gitenv import git

TIP = "1" * 40
TREE = "2" * 40
REFUSED = "3" * 40
HIDDEN = "4" * 40
REFS = ("refs/heads/develop", "refs/tags/v1")
DECLARED = repo_recreate.Declared(
    rulesets=("develop-and-main", "every-branch"),
    collaborators=(repo_recreate.Collaborator(login="teammate", permission="push"),),
    secrets=("DATABRICKS_HOST", "DATABRICKS_TOKEN"),
)


class _Host:
    """Records every call a recreation makes, and lets each one succeed."""

    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []
        self.said = ""

    def scopes(self) -> tuple[str, ...]:
        return ("repo", "delete_repo")

    def delete(self) -> bool:
        self.calls.append(("delete",))
        return True

    def create(self) -> bool:
        self.calls.append(("create",))
        return True

    def push(self, refs: tuple[str, ...]) -> bool:
        self.calls.append(("push", refs))
        return True

    def ruleset(self, name: str) -> bool:
        self.calls.append(("ruleset", name))
        return True

    def collaborator(self, login: str, permission: str) -> bool:
        self.calls.append(("collaborator", login, permission))
        return True

    def secret(self, name: str, value: str) -> bool:
        self.calls.append(("secret", name, value))
        return True


def _plan(*, affected: tuple[str, ...], residue: tuple[str, ...] = ()) -> history_scrub.Scrub:
    refs = tuple(
        history_scrub.RefChange(name=name, before=TIP, after=TIP, tree_before=TREE, tree_after=TREE)
        for name in REFS
    )
    return history_scrub.Scrub(
        refs=refs,
        affected=affected,
        expected=affected,
        rewritten=(),
        remaining=(),
        lost_signatures=(),
        residue=residue,
    )


def _outcome(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    return dict(json.loads(capsys.readouterr().out or "{}"))


def test_a_branch_with_a_refused_line_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """While a branch or tag holds a refused line, nothing on the host is touched (D.636)."""
    host = _Host()
    code = repo_recreate.main(
        ["--yes"],
        host=host,
        plan=lambda: _plan(affected=(REFUSED,)),
        declared=lambda: DECLARED,
        secret=lambda name: f"value-of-{name}",
    )
    said = str(_outcome(capsys).get("message", ""))
    assert code == 2, said
    assert f"{REFUSED} still holds a refused line on a branch or tag" in said, said
    assert host.calls == []


def test_every_declared_setting_is_reapplied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A clean history is pushed as branches and tags only, and every setting comes back."""
    sent = tmp_path / "recreate.toml"
    sent.write_text('contract = "recreate/v1"\ninvitations = "sent"\n', encoding="utf-8")
    monkeypatch.setattr(repo_recreate, "INVITATIONS", sent)
    # ITS OWN CHECKOUT (D.649): the origin is the test's own, never this checkout's.
    checkout = _checkout(tmp_path, origin=True)
    host = _Host()
    code = repo_recreate.main(
        ["--yes", "--repo", str(checkout)],
        host=host,
        plan=lambda: _plan(affected=(), residue=(HIDDEN,)),
        declared=lambda: DECLARED,
        secret=lambda name: f"value-of-{name}",
    )
    assert code == 0, _outcome(capsys)
    assert host.calls[:3] == [("delete",), ("create",), ("push", REFS)], host.calls
    assert set(host.calls[3:]) == {
        ("ruleset", "develop-and-main"),
        ("ruleset", "every-branch"),
        ("collaborator", "teammate", "push"),
        ("secret", "DATABRICKS_HOST", "value-of-DATABRICKS_HOST"),
        ("secret", "DATABRICKS_TOKEN", "value-of-DATABRICKS_TOKEN"),
    }, host.calls


def _held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The hub declares its invitations held, as contracts/recreate.toml does (D.670)."""
    declared = tmp_path / "recreate.toml"
    declared.write_text('contract = "recreate/v1"\ninvitations = "held"\n', encoding="utf-8")
    monkeypatch.setattr(repo_recreate, "INVITATIONS", declared, raising=False)


def test_held_invitations_make_no_collaborator_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """While invitations are held, the repository comes back with no one invited (D.670)."""
    _held(tmp_path, monkeypatch)
    # ITS OWN CHECKOUT (D.649): the origin is the test's own, never this checkout's.
    checkout = _checkout(tmp_path, origin=True)
    host = _Host()
    code = repo_recreate.main(
        ["--yes", "--repo", str(checkout)],
        host=host,
        plan=lambda: _plan(affected=(), residue=(HIDDEN,)),
        declared=lambda: DECLARED,
        secret=lambda name: f"value-of-{name}",
    )
    assert code == 0, _outcome(capsys)
    assert host.calls[:3] == [("delete",), ("create",), ("push", REFS)], host.calls
    assert [call for call in host.calls if call[0] == "collaborator"] == [], host.calls


def test_a_recreation_inviting_while_held_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An invitation planned while they are held stops the recreation before the host (D.670)."""
    _held(tmp_path, monkeypatch)
    monkeypatch.setattr(
        repo_recreate,
        "_invites",
        lambda declared, _invitations: declared.collaborators,
        raising=False,
    )
    # ITS OWN CHECKOUT (D.649): the origin is the test's own, never this checkout's.
    checkout = _checkout(tmp_path, origin=True)
    host = _Host()
    code = repo_recreate.main(
        ["--yes", "--repo", str(checkout)],
        host=host,
        plan=lambda: _plan(affected=(), residue=(HIDDEN,)),
        declared=lambda: DECLARED,
        secret=lambda name: f"value-of-{name}",
    )
    said = str(_outcome(capsys).get("message", ""))
    assert code == 2, said
    assert "teammate would be invited while invitations are held" in said, said
    assert host.calls == []


GROUP = "owner/group"


class _Unscoped(_Host):
    """A host whose token lacks delete_repo, as the group recreation's did (D.673)."""

    def scopes(self) -> tuple[str, ...]:
        return ("repo", "read:org")


class _Refusing(_Host):
    """A host that refuses the delete and says why, as gh does on a 403 (D.673)."""

    def delete(self) -> bool:
        self.calls.append(("delete",))
        self.said = "HTTP 403: Must have admin rights to Repository."
        return False


def test_a_recreation_without_the_delete_scope_is_refused_before_any_host_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """No host call is made while the token lacks delete_repo (D.673)."""
    _held(tmp_path, monkeypatch)
    checkout = _checkout(tmp_path, origin=True)
    host = _Unscoped()
    code = repo_recreate.main(
        ["--yes", "--repo", str(checkout)],
        host=host,
        plan=lambda: _plan(affected=(), residue=(HIDDEN,)),
        declared=lambda: DECLARED,
        secret=lambda name: f"value-of-{name}",
    )
    said = str(_outcome(capsys).get("message", ""))
    assert code == 2, said
    assert "delete_repo" in said, said
    assert host.calls == [], host.calls


def test_a_failed_host_step_reports_what_gh_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A host step that fails carries gh's own words, not only the step's name (D.673)."""
    _held(tmp_path, monkeypatch)
    checkout = _checkout(tmp_path, origin=True)
    with pytest.raises(repo_recreate.RecreateError) as failed:
        repo_recreate.main(
            ["--yes", "--repo", str(checkout)],
            host=_Refusing(),
            plan=lambda: _plan(affected=(), residue=(HIDDEN,)),
            declared=lambda: DECLARED,
            secret=lambda name: f"value-of-{name}",
        )
    assert "HTTP 403" in str(failed.value), str(failed.value)


def _checkout(tmp_path: Path, *, origin: bool) -> Path:
    """A checkout of another repository, with or without an origin naming it."""
    checkout = tmp_path / "group"
    git("init", "-q", str(checkout), cwd=tmp_path)
    if origin:
        git("remote", "add", "origin", f"https://github.com/{GROUP}.git", cwd=checkout)
    return checkout


def test_another_checkouts_contracts_and_origin_are_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.649: --repo reads that checkout's contracts and mirrors that checkout's origin."""
    checkout = _checkout(tmp_path, origin=True)
    read: list[Path] = []
    mirrored: list[tuple[Path, str]] = []

    def settings(root: Path) -> repo_recreate.Declared:
        read.append(root.resolve())
        return DECLARED

    def mirror(root: Path, remote: str, target: Path) -> Path:
        mirrored.append((root.resolve(), remote))
        return target

    def planned(_mirrored: Path) -> history_scrub.Scrub:
        return _plan(affected=(), residue=(HIDDEN,))

    monkeypatch.setattr(repo_recreate, "declared_settings", settings)
    monkeypatch.setattr(history_scrub, "mirror", mirror)
    monkeypatch.setattr(history_scrub, "plan", planned)
    code = repo_recreate.main(["--repo", str(checkout)])
    assert code == 0, _outcome(capsys)
    assert read == [checkout.resolve()], read
    assert mirrored == [(checkout.resolve(), "origin")], mirrored


def test_every_gh_call_names_the_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.649: no gh call falls back to the directory it runs in; each names the repository."""
    checkout = _checkout(tmp_path, origin=True)
    calls: list[tuple[str, ...]] = []

    def gh(*args: str) -> tuple[bool, str]:
        calls.append(args)
        return True, "PRIVATE" if "visibility" in " ".join(args) else GROUP

    def store(name: str, _value: str, repository: str | None = None) -> bool:
        named = () if repository is None else ("--repo", repository)
        calls.append(("secret", "set", name, *named))
        return True

    monkeypatch.setattr(repo_recreate, "_gh", gh)
    monkeypatch.setattr(repo_recreate, "_store", store)
    host = repo_recreate.GhHost(checkout, checkout)
    assert host.delete() and host.create()
    assert host.collaborator("teammate", "push")
    assert host.secret("DATABRICKS_HOST", "value")
    from nonvacuous import nonempty

    unnamed = [call for call in nonempty(calls) if not any(GROUP in arg for arg in call)]
    assert unnamed == [], unnamed


def test_a_checkout_without_an_origin_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.649: a checkout with no origin names no repository, so no host is touched."""
    checkout = _checkout(tmp_path, origin=False)
    host = _Host()
    code = repo_recreate.main(
        ["--repo", str(checkout), "--yes"],
        host=host,
        plan=lambda: _plan(affected=(), residue=(HIDDEN,)),
        declared=lambda: DECLARED,
        secret=lambda name: f"value-of-{name}",
    )
    said = str(_outcome(capsys).get("message", ""))
    assert code == 2, said
    assert "has no origin" in said, said
    assert host.calls == []
