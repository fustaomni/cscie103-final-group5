# tests/test_security_credentials.py
"""A leaked credential is found and revoked, never only noted, and no secret is recorded (D.354).

PORTED FROM cs1090a-recsys's security:credentials (RS.28). Three credentials were carried as a
to-do across sessions and none was revoked: a note is not a revocation. Only what the declaration
names retired is judged, so a working laptop's keys are never a finding. A credential is named by
what GitHub reports, never by its value. 200 is live, a missing key is gone, and a question
GitHub did not answer is unverifiable, which is never clean.

ADAPTED. --revoke is a dry run naming what each deletion may disturb, the repository's last push
included; --revoke --yes deletes, then asks GitHub again for the verdict. These answer as GitHub
would through an injected reader, so nothing here touches a real account.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import security_credentials
from command_outcome import CommandOutcome

ROOT = Path(__file__).resolve().parent.parent
# ONE SEARCH OVER THE WHOLE TEXT, so no assertion can pass by iterating over nothing.
LEAK = re.compile(r"ghp_|gho_|github_pat_|ssh-rsa |ssh-ed25519 ")
KEY = "laptop-2026-05"
REPO = "owner/dormant"


class _GitHub:
    """Answers the calls security:credentials makes, and records every one of them."""

    def __init__(
        self, keys: list[dict[str, object]], deploy: list[dict[str, object]], *, fail: bool = False
    ) -> None:
        self.keys = keys
        self.deploy = deploy
        self.fail = fail
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> tuple[int, str]:
        self.calls.append(args)
        if self.fail:
            return 1, ""
        if args[:3] == ["api", "-X", "DELETE"]:
            gone = args[3].rsplit("/", 1)[1]
            if args[3].startswith("user/keys/"):
                self.keys = [key for key in self.keys if str(key["id"]) != gone]
            else:
                self.deploy = [key for key in self.deploy if str(key["id"]) != gone]
            return 0, ""
        if args == ["api", "user/keys"]:
            return 0, json.dumps(self.keys)
        if args == ["api", f"repos/{REPO}/keys"]:
            return 0, json.dumps(self.deploy)
        if args == ["api", f"repos/{REPO}", "--jq", ".pushed_at"]:
            return 0, "2026-04-06T09:00:00Z"
        return 1, ""


def _declare(tmp_path: Path, *kinds: str) -> Path:
    """A declaration naming one retired credential of each kind given."""
    identities = {"ssh-key": KEY, "deploy-key": REPO, "token": "the token in the notes"}
    lines = ['contract = "retired-credentials/v1"', ""]
    for kind in kinds:
        lines += [
            "[[retired]]",
            f'kind = "{kind}"',
            f'identity = "{identities[kind]}"',
            'reason = "disclosed in plain text"',
            "",
        ]
    (tmp_path / "contracts").mkdir()
    (tmp_path / "contracts" / "retired-credentials.toml").write_text(
        "\n".join(lines), encoding="utf-8"
    )
    return tmp_path


def _audit(
    root: Path, github: _GitHub, capsys: pytest.CaptureFixture[str], *argv: str
) -> tuple[int, CommandOutcome]:
    code = security_credentials.main(list(argv), root=root, gh=github)
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out)


def test_a_retired_key_still_on_the_account_is_refused_as_live(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The state the task exists to find: a leaked credential that still authenticates."""
    github = _GitHub([{"id": 7, "title": KEY}], [])
    code, outcome = _audit(_declare(tmp_path, "ssh-key"), github, capsys)
    assert code == 2, outcome
    assert "ERR_CREDENTIALS_LIVE" in outcome.message, outcome
    assert KEY in outcome.message, outcome


def test_a_retired_key_gone_from_the_account_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Revoked is not a finding; only the declared key is judged, not the account's others."""
    github = _GitHub([{"id": 9, "title": "the working laptop"}], [])
    code, outcome = _audit(_declare(tmp_path, "ssh-key"), github, capsys)
    assert code == 0, outcome


def test_a_question_github_did_not_answer_is_never_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A check that could not see has not passed."""
    github = _GitHub([], [], fail=True)
    code, outcome = _audit(_declare(tmp_path, "ssh-key"), github, capsys)
    assert code == 2, outcome
    assert "ERR_CREDENTIALS_UNVERIFIABLE" in outcome.message, outcome


def test_a_token_is_never_reported_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its value is not held, so nothing can ask GitHub: a person revokes it, and says so here."""
    code, outcome = _audit(_declare(tmp_path, "token"), _GitHub([], []), capsys)
    assert code == 2, outcome
    assert "ERR_CREDENTIALS_UNVERIFIABLE" in outcome.message, outcome
    assert "settings/tokens" in outcome.message, outcome


def test_a_deploy_key_left_on_its_repository_is_live(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A deploy key is asked of the repository that carries it."""
    github = _GitHub([], [{"id": 3, "title": "deploy"}])
    code, outcome = _audit(_declare(tmp_path, "deploy-key"), github, capsys)
    assert code == 2, outcome
    assert "ERR_CREDENTIALS_LIVE" in outcome.message, outcome
    assert REPO in outcome.message, outcome


def test_revoke_without_yes_deletes_nothing_and_says_what_it_would_disturb(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The order is the safeguard: what a deletion may break is said before anything goes."""
    github = _GitHub([], [{"id": 3, "title": "deploy"}])
    code, outcome = _audit(_declare(tmp_path, "deploy-key"), github, capsys, "--revoke")
    assert code == 2, outcome
    assert ["api", "-X", "DELETE", f"repos/{REPO}/keys/3"] not in github.calls, github.calls
    assert "2026-04-06" in json.dumps(outcome.data), outcome


def test_revoke_with_yes_deletes_then_looks_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An intent is not an outcome: the verdict comes from asking GitHub a second time."""
    github = _GitHub([{"id": 7, "title": KEY}], [])
    root = _declare(tmp_path, "ssh-key")
    code, outcome = _audit(root, github, capsys, "--revoke", "--yes")
    assert code == 0, outcome
    deleted = github.calls.index(["api", "-X", "DELETE", "user/keys/7"])
    assert ["api", "user/keys"] in github.calls[deleted + 1 :], github.calls


def test_no_credential_value_is_recorded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A report naming a live key's material in plain text is a second leak."""
    material = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIprobe"
    github = _GitHub([{"id": 7, "title": KEY, "key": material}], [])
    _, outcome = _audit(_declare(tmp_path, "ssh-key"), github, capsys)
    recorded = outcome.model_dump_json()
    assert LEAK.search(recorded) is None, recorded


def test_the_declaration_carries_no_secret_and_every_entry_a_reason() -> None:
    """The hub's own file: identities and reasons, never a value a reader could reuse."""
    declared = (ROOT / "contracts" / "retired-credentials.toml").read_text(encoding="utf-8")
    assert LEAK.search(declared) is None, declared
    entries = security_credentials.retired(ROOT).retired
    assert len(entries) == 3, entries
    assert [item.identity for item in entries if not item.reason] == [], entries
