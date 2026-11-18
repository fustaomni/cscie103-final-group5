# tests/test_plan_read.py
"""plan:read reads a plan step from the plan on GitHub, never from the checkout (D.505).

Each project reads its steps back from its own GitHub repository; plan:step reads only this
checkout. A recording fake stands in for gh at the bounded runner, so no proof reaches GitHub,
and the scratch checkout holds a plan that differs from the remote one, so an answer read
from the checkout can never pass.
"""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
from collections.abc import Sequence
from pathlib import Path

import pytest

import plan_read
from bounded import BoundedResult, Exited, TimedOut
from nonvacuous import nonempty
from project_identity import load

REPO = Path(__file__).resolve().parent.parent
IDENTITY = Path("contracts/project-identity.toml")
REPOSITORY = load(REPO).repository.removeprefix("https://github.com/")
LOCAL_TITLE = "the step as this checkout holds it"
REMOTE_TITLE = "the step as GitHub holds it"


def _plan(title: str) -> str:
    return "\n".join(
        (
            'contract = "project-plan/v1"',
            "",
            'threads = [{ id = "D", title = "Platform" }]',
            "",
            "[[steps]]",
            'id = "D.9"',
            f'title = "{title}"',
            'thread = "D"',
            'done_when = [{ kind = "task", name = "plan:read" }]',
            "",
        )
    )


def _blob(body: bytes) -> str:
    """Git's blob identity: SHA-1 of "blob <size>\\\\0" and the bytes, as git hash-object."""
    header = b"blob " + str(len(body)).encode("ascii") + bytes(1)
    return hashlib.sha1(header + body, usedforsecurity=False).hexdigest()


def _ended(command: tuple[str, ...], out: str) -> BoundedResult:
    return BoundedResult(
        argv=command, termination=Exited(code=0), stdout=out, stderr="", duration_seconds=0.01
    )


class FakeGh:
    """gh at the bounded runner: every call recorded, any call it does not know refused."""

    def __init__(
        self, body: str, *, version: str = "2.101.0", sha: str = "", reachable: bool = True
    ) -> None:
        self.body = body.encode("utf-8")
        self.version = version
        self.sha = sha or _blob(self.body)
        self.reachable = reachable
        self.calls: list[tuple[str, ...]] = []

    def run(self, argv: Sequence[str], **_: object) -> BoundedResult:
        command = tuple(argv)
        self.calls.append(command)
        if command[:2] == ("gh", "--version"):
            return _ended(command, f"gh version {self.version} (2026-10-01)\n")
        if command[:2] == ("gh", "api") and not self.reachable:
            timed = TimedOut(deadline_seconds=60.0, escalated=False)
            return BoundedResult(
                argv=command, termination=timed, stdout="", stderr="", duration_seconds=60.0
            )
        if command[:2] == ("gh", "api"):
            document = {
                "type": "file",
                "encoding": "base64",
                "size": len(self.body),
                "path": "context/plan.toml",
                "sha": self.sha,
                "content": base64.b64encode(self.body).decode("ascii"),
            }
            return _ended(command, json.dumps(document))
        raise AssertionError(f"the fake gh does not recognise {command}")


def _checkout(tmp_path: Path) -> Path:
    """A checkout whose own plan differs from GitHub's, beside this repository's identity."""
    (tmp_path / "context").mkdir()
    (tmp_path / "context" / "plan.toml").write_text(_plan(LOCAL_TITLE), encoding="utf-8")
    (tmp_path / IDENTITY).parent.mkdir()
    shutil.copyfile(REPO / IDENTITY, tmp_path / IDENTITY)
    return tmp_path


def _read(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    fake: FakeGh,
    step: str = "D.9",
) -> tuple[int, str]:
    monkeypatch.setattr(plan_read, "run", fake.run)
    code = plan_read.main([step], root=_checkout(tmp_path))
    out = capsys.readouterr().out
    assert out, f"plan:read printed nothing and exited {code}"
    return code, out


def _api_calls(fake: FakeGh) -> list[tuple[str, ...]]:
    return [call for call in nonempty(fake.calls) if call[:2] == ("gh", "api")]


def test_a_step_is_read_from_the_remote_plan_not_the_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.505: the step is the one GitHub holds, though the checkout holds a different one."""
    code, out = _read(monkeypatch, capsys, tmp_path, FakeGh(_plan(REMOTE_TITLE)))
    assert code == 0, out
    assert json.loads(out)["data"]["step"]["title"] == REMOTE_TITLE, out


def test_the_repository_ref_and_blob_read_are_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.505: the identity's repository, develop, and the blob the step came from."""
    fake = FakeGh(_plan(REMOTE_TITLE))
    code, out = _read(monkeypatch, capsys, tmp_path, fake)
    assert code == 0, out
    data = json.loads(out)["data"]
    assert (data["repository"], data["ref"], data["blob_sha"]) == (REPOSITORY, "develop", fake.sha)
    wanted = f"repos/{REPOSITORY}/contents/context/plan.toml"
    assert any(wanted in " ".join(call) for call in nonempty(_api_calls(fake))), fake.calls


def test_an_unreachable_remote_is_refused_not_read_locally(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.505: a GitHub that does not answer is a refusal, never the checkout's answer."""
    fake = FakeGh(_plan(REMOTE_TITLE), reachable=False)
    code, out = _read(monkeypatch, capsys, tmp_path, fake)
    assert code != 0, out
    assert json.loads(out)["outcome"] == "refused" and LOCAL_TITLE not in out, out


def test_an_unknown_step_on_the_remote_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.505: a step GitHub's plan does not hold is refused by name."""
    fake = FakeGh(_plan(REMOTE_TITLE))
    code, out = _read(monkeypatch, capsys, tmp_path, fake, step="D.77")
    assert code != 0, out
    assert json.loads(out)["code"] == "step_unknown", out


def test_a_gh_below_its_floor_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.505: a gh too old to be trusted is refused before anything is asked of GitHub."""
    fake = FakeGh(_plan(REMOTE_TITLE), version="2.80.0")
    code, out = _read(monkeypatch, capsys, tmp_path, fake)
    assert code != 0, out
    assert json.loads(out)["outcome"] == "refused", out
    assert [call for call in nonempty(fake.calls) if call[:2] == ("gh", "api")] == [], fake.calls


def test_a_body_that_does_not_hash_to_its_blob_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.505: bytes whose Git blob hash is not the sha GitHub named are never read as the plan."""
    fake = FakeGh(_plan(REMOTE_TITLE), sha=_blob(b"some other file"))
    code, out = _read(monkeypatch, capsys, tmp_path, fake)
    assert code != 0, out
    assert json.loads(out)["outcome"] == "refused" and REMOTE_TITLE not in out, out
