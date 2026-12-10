# tests/test_merged_prs.py
"""merged_prs_from_github reads past GitHub's gateway errors and nothing else (F.204)."""

from __future__ import annotations

import subprocess
from collections.abc import Callable

import pytest

from plan_status import ATTEMPTS, merged_prs_from_github

Gh = Callable[[list[str]], "subprocess.CompletedProcess[str]"]
BAD_GATEWAY = "HTTP 502: 502 Bad Gateway (https://api.github.com/graphql)"


def _answers(*replies: tuple[int, str, str]) -> tuple[Gh, list[list[str]]]:
    asked: list[list[str]] = []
    queue = list(replies)

    def gh(args: list[str]) -> subprocess.CompletedProcess[str]:
        asked.append(args)
        code, out, err = queue.pop(0)
        return subprocess.CompletedProcess(["gh", *args], code, out, err)

    return gh, asked


def test_a_gateway_error_is_read_again() -> None:
    """A 502, as run 48584165063's tally met, is waited out and the second read is used."""
    gh, asked = _answers((1, "", BAD_GATEWAY), (0, '[{"number": 7}]', ""))
    waits: list[float] = []
    assert merged_prs_from_github(gh, waits.append) == frozenset({7})
    assert len(asked) == 2 and len(waits) == 1, (asked, waits)


def test_a_failure_github_did_not_call_transient_is_refused_at_once() -> None:
    """A 401 is no gateway error: it is never read again, and the read stops."""
    gh, asked = _answers((1, "", "HTTP 401: Bad credentials"))
    with pytest.raises(SystemExit, match="401"):
        merged_prs_from_github(gh, lambda _: None)
    assert len(asked) == 1, asked


def test_a_gateway_error_that_persists_is_refused() -> None:
    """Retries are bounded: after ATTEMPTS reads the last error stops the read."""
    gh, asked = _answers(*[(1, "", "HTTP 503: Service Unavailable")] * ATTEMPTS)
    with pytest.raises(SystemExit, match="503"):
        merged_prs_from_github(gh, lambda _: None)
    assert len(asked) == ATTEMPTS, asked
