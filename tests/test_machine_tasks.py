# tests/test_machine_tasks.py
"""The trust gate and the trust of a checkout are one operation (D.293).

Ported from cs1090a-recsys A.27 and A.122: a mise.toml is gated before mise trusts it, a linked
worktree is trusted by its own path, and machine:trust <checkout> judges that checkout's own file.
"""

from __future__ import annotations

import hashlib
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

import machine_trust
from machine_trust import TrustDecision, trust

TEXT = '[tasks.probe]\nrun = "true"\n'


class _Recorder:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []

    def __call__(
        self, command: list[str], cwd: Path, stdin: str | None
    ) -> subprocess.CompletedProcess[str]:
        self.commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")


def test_the_trust_task_gates_before_it_trusts(tmp_path: Path) -> None:
    events = tmp_path / "events.tsv"
    denied = _Recorder()
    refused = trust(tmp_path, TEXT, allows=lambda _: False, run=denied, events=events)
    assert (refused.committed, refused.trusted, denied.commands) == (False, False, [])
    assert not events.exists()
    allowed = _Recorder()
    done = trust(tmp_path, TEXT, allows=lambda _: True, run=allowed, events=events)
    assert (done.committed, done.trusted) == (True, True)
    assert allowed.commands == [["mise", "trust", str((tmp_path / "mise.toml").resolve())]]
    assert done.sha256 in events.read_text(encoding="utf-8")


def test_a_linked_worktree_is_not_trusted_by_inheritance_under_paranoid(tmp_path: Path) -> None:
    main, linked = tmp_path / "main", tmp_path / "linked"
    recorder = _Recorder()
    trust(linked, TEXT, allows=lambda _: True, run=recorder, events=tmp_path / "events.tsv")
    assert recorder.commands == [["mise", "trust", str((linked / "mise.toml").resolve())]]
    assert str(main) not in recorder.commands[0][2]


LISTED = "mise.ood.toml\x00mise.local.toml\x00"


class _Git:
    """git as machine_trust reads it: two tracked environment configs, and a chosen diff."""

    def __init__(self, modified: frozenset[str] = frozenset()) -> None:
        self.modified = modified

    def __call__(self, *args: str, cwd: object = None) -> subprocess.CompletedProcess[str]:
        if args[:2] == ("ls-files", "-z"):
            return subprocess.CompletedProcess(list(args), 0, LISTED, "")
        code = 1 if args[0] == "diff" and args[-1] in self.modified else 0
        return subprocess.CompletedProcess(list(args), code, "", "")


def test_a_tracked_environment_config_is_gated_and_trusted_by_its_own_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("mise.toml", "mise.ood.toml", "mise.local.toml"):
        (tmp_path / name).write_text(TEXT, encoding="utf-8")
    monkeypatch.setattr(machine_trust, "git", _Git())
    recorder = _Recorder()
    events = tmp_path / "events.tsv"
    decisions = machine_trust.trust_environments(tmp_path, run=recorder, events=events)
    config = str((tmp_path / "mise.ood.toml").resolve())
    assert [(d.config, d.committed, d.trusted) for d in decisions] == [(config, True, True)]
    assert recorder.commands == [["mise", "trust", config]]


def test_a_modified_environment_config_is_refused_and_left_untrusted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "mise.ood.toml").write_text(TEXT, encoding="utf-8")
    monkeypatch.setattr(machine_trust, "git", _Git(frozenset({"mise.ood.toml"})))
    recorder = _Recorder()
    events = tmp_path / "events.tsv"
    decisions = machine_trust.trust_environments(tmp_path, run=recorder, events=events)
    assert [(d.committed, d.trusted) for d in decisions] == [(False, False)]
    assert recorder.commands == []
    assert not events.exists()


def test_machine_trust_refuses_a_checkout_whose_environment_config_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("mise.toml", "mise.ood.toml"):
        (tmp_path / name).write_text(TEXT, encoding="utf-8")

    def judged(checkout: Path, text: str, *, name: str = "mise.toml", **_: object) -> TrustDecision:
        allowed = name == "mise.toml"
        config = str(checkout / name)
        return TrustDecision(config=config, sha256="0", committed=allowed, trusted=allowed)

    monkeypatch.setattr(machine_trust, "git", _Git())
    monkeypatch.setattr(machine_trust, "trust", judged)
    assert machine_trust.main([str(tmp_path)]) != 0


def test_a_named_checkout_is_trusted_by_its_own_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """machine:trust <checkout> gates that checkout's own mise.toml, never this one's (A.122)."""
    (tmp_path / "mise.toml").write_text(TEXT, encoding="utf-8")
    seen: list[tuple[Path, str]] = []

    def recorded(checkout: Path, text: str, **_: object) -> TrustDecision:
        seen.append((checkout, text))
        config = str(checkout / "mise.toml")
        return TrustDecision(config=config, sha256="0", committed=True, trusted=True)

    monkeypatch.setattr(machine_trust, "trust", recorded)
    assert machine_trust.main([str(tmp_path)]) == 0
    assert seen == [(tmp_path.resolve(), TEXT)], seen


CHANGE = "+[tasks.added]\n"


class _EditedGit:
    """git for a config edited since its commit: diff --quiet reports it, diff shows it."""

    def __call__(self, *args: str, cwd: object = None) -> subprocess.CompletedProcess[str]:
        if args[:2] == ("diff", "--quiet"):
            return subprocess.CompletedProcess(list(args), 1, "", "")
        if args[0] == "diff":
            return subprocess.CompletedProcess(list(args), 1, CHANGE, "")
        return subprocess.CompletedProcess(list(args), 0, "", "")


def test_an_edited_config_is_shown_against_its_commit_with_its_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An edited config is refused showing its change and digest, trusting nothing (D.436)."""
    (tmp_path / "mise.toml").write_text(TEXT, encoding="utf-8")
    monkeypatch.setattr(machine_trust, "git", _EditedGit())
    recorder = _Recorder()
    digest = hashlib.sha256(TEXT.encode("utf-8")).hexdigest()
    with pytest.raises(machine_trust.ReviewRequiredError) as shown:
        machine_trust.review(tmp_path, None, run=recorder, events=tmp_path / "events.tsv")
    assert CHANGE in str(shown.value), shown.value
    assert digest in str(shown.value), shown.value
    assert recorder.commands == []


def test_an_edited_config_is_trusted_only_at_its_reviewed_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another digest trusts nothing; the reviewed one trusts that file by its path (D.436)."""
    (tmp_path / "mise.toml").write_text(TEXT, encoding="utf-8")
    monkeypatch.setattr(machine_trust, "git", _EditedGit())
    digest = hashlib.sha256(TEXT.encode("utf-8")).hexdigest()
    events = tmp_path / "events.tsv"
    wrong = _Recorder()
    refused = machine_trust.review(tmp_path, "0" * 64, run=wrong, events=events)
    assert (refused.trusted, wrong.commands) == (False, [])
    right = _Recorder()
    done = machine_trust.review(tmp_path, digest, run=right, events=events)
    assert done.trusted, done
    assert right.commands == [["mise", "trust", str((tmp_path / "mise.toml").resolve())]]
    assert (done.committed, getattr(done, "reviewed", None)) == (False, True), done


def test_machine_trust_admits_an_edited_config_at_its_reviewed_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """runs.machine_trust admits a config trusted at its reviewed digest (D.436)."""
    (tmp_path / "mise.toml").write_text(TEXT, encoding="utf-8")
    monkeypatch.setattr(machine_trust, "git", _EditedGit())

    def gated(
        checkout: Path, text: str, *, allows: Callable[[str], bool] | None = None, **_: object
    ) -> TrustDecision:
        allowed = allows is not None and allows(text)
        config = str(checkout / "mise.toml")
        return TrustDecision(config=config, sha256="0", committed=allowed, trusted=allowed)

    monkeypatch.setattr(machine_trust, "trust", gated)
    digest = hashlib.sha256(TEXT.encode("utf-8")).hexdigest()
    assert machine_trust.main([str(tmp_path), digest]) == 0


EDITED = frozenset({"mise.ood.toml"})


def _gated(seen: list[tuple[str, bool]]) -> Callable[..., TrustDecision]:
    """A gate as trust applies it: unmodified passes, edited needs the reviewer's allows."""

    def gated(
        checkout: Path,
        text: str,
        *,
        name: str = "mise.toml",
        allows: Callable[[str], bool] | None = None,
        **_: object,
    ) -> TrustDecision:
        allowed = allows(text) if allows is not None else name not in EDITED
        seen.append((name, allowed))
        config = str(checkout / name)
        return TrustDecision(config=config, sha256="0", committed=allowed, trusted=allowed)

    return gated


def test_machine_trust_admits_an_edited_environment_config_at_its_reviewed_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An edited mise.ood.toml is trusted at the digest its reviewer names (D.448)."""
    for name in ("mise.toml", "mise.ood.toml"):
        (tmp_path / name).write_text(TEXT, encoding="utf-8")
    seen: list[tuple[str, bool]] = []
    monkeypatch.setattr(machine_trust, "git", _Git(EDITED))
    monkeypatch.setattr(machine_trust, "trust", _gated(seen))
    digest = hashlib.sha256(TEXT.encode("utf-8")).hexdigest()
    assert machine_trust.main([str(tmp_path), digest]) == 0, seen
    assert ("mise.ood.toml", True) in seen, seen


def test_machine_trust_refuses_an_edited_environment_config_at_another_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Any other digest trusts nothing, so a stale review never admits a config (D.448)."""
    for name in ("mise.toml", "mise.ood.toml"):
        (tmp_path / name).write_text(TEXT, encoding="utf-8")
    seen: list[tuple[str, bool]] = []
    monkeypatch.setattr(machine_trust, "git", _Git(EDITED))
    monkeypatch.setattr(machine_trust, "trust", _gated(seen))
    assert machine_trust.main([str(tmp_path), "0" * 64]) != 0, seen
    assert ("mise.ood.toml", True) not in seen, seen


def test_a_config_its_gate_refused_is_never_reported_trusted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """runs.machine_trust refuses a decision whose gate did not allow the config (D.293)."""
    (tmp_path / "mise.toml").write_text(TEXT, encoding="utf-8")

    def refused(checkout: Path, text: str, **_: object) -> TrustDecision:
        config = str(checkout / "mise.toml")
        return TrustDecision(config=config, sha256="0", committed=False, trusted=False)

    monkeypatch.setattr(machine_trust, "trust", refused)
    assert machine_trust.main([str(tmp_path)]) != 0
