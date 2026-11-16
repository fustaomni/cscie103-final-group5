# tests/test_pr_read_retry.py
"""pr asks GitHub again when a read fails for a transient reason (D.383).

A 503 from GitHub's API ended a publication after its gate had passed: the open-PR lookup went
through gh(), which gives up at the first failure. A read is safe to ask again, so a transient
failure is re-asked up to POLL_FAILURE_THRESHOLD, as D.104 does for polls, and a lasting one is
refused at once. A write is never asked twice.
"""

from __future__ import annotations

import importlib
import subprocess
from types import ModuleType

import pytest

UNAVAILABLE = "HTTP 503: 503 Service Unavailable (https://api.github.com/graphql)"
NOT_FOUND = "HTTP 404: Not Found (https://api.github.com/repos/o/r/pulls)"


def _replies(
    monkeypatch: pytest.MonkeyPatch, replies: list[tuple[int, str, str]]
) -> tuple[ModuleType, list[list[str]]]:
    """pr with gh answering from replies in turn, the last one repeated, and no waiting."""
    subject = importlib.import_module("pr")
    calls: list[list[str]] = []

    def run(argv: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        code, out, err = replies[min(len(calls), len(replies)) - 1]
        return subprocess.CompletedProcess(argv, code, out, err)

    monkeypatch.setattr(subject.subprocess, "run", run)
    monkeypatch.setattr(subject.time, "sleep", lambda _seconds: None)
    return subject, calls


def test_a_read_failing_once_with_a_503_is_asked_again_and_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One transient failure is absorbed: the read is asked again and its answer returned."""
    subject, calls = _replies(monkeypatch, [(1, "", UNAVAILABLE), (0, "242\n", "")])
    assert hasattr(subject, "gh_read"), "pr has no read path that asks again"
    assert subject.gh_read("pr", "list") == "242\n"
    assert len(calls) == 2, calls


def test_a_read_failing_every_time_is_refused_naming_every_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A standing failure is refused after the threshold, every attempt's reason named."""
    subject, calls = _replies(monkeypatch, [(1, "", UNAVAILABLE)])
    assert hasattr(subject, "gh_read"), "pr has no read path that asks again"
    with pytest.raises(SystemExit) as refused:
        subject.gh_read("pr", "list")
    assert len(calls) == subject.POLL_FAILURE_THRESHOLD, calls
    assert str(refused.value).count(UNAVAILABLE) == subject.POLL_FAILURE_THRESHOLD, refused.value


def test_a_read_refused_for_a_lasting_reason_is_not_asked_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 404 is a mistake, not a blip: it is refused at once."""
    subject, calls = _replies(monkeypatch, [(1, "", NOT_FOUND)])
    assert hasattr(subject, "gh_read"), "pr has no read path that asks again"
    with pytest.raises(SystemExit, match="404"):
        subject.gh_read("pr", "list")
    assert len(calls) == 1, calls


def test_a_write_is_called_once_even_when_it_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """Creating a pull request is never asked twice: a retried write can act twice."""
    subject, calls = _replies(monkeypatch, [(1, "", UNAVAILABLE)])
    with pytest.raises(SystemExit):
        subject.gh("pr", "create", "--base", "develop")
    assert len(calls) == 1, calls


def test_a_read_goes_through_the_gh_seam(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every gh call passes through gh(), so a proof that replaces it keeps any read off GitHub."""
    subject = importlib.import_module("pr")

    def reached(argv: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"a read reached GitHub: {argv}")

    monkeypatch.setattr(subject.subprocess, "run", reached)
    monkeypatch.setattr(subject, "gh", lambda *args, check=True: "7\n")
    assert subject.gh_read("pr", "list") == "7\n"
