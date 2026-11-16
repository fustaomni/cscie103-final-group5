# tests/test_credentials_capability.py
"""auth:rotate-ci-secret rotates CI's secret on the spine, and the secret is never shown (D.90).

The shell task parsed with python -c json.load, matched the principal by a display name written
as a literal, and piped the secret through a pipeline any failure could print. Here the principal
is found by the declared client id, every answer is read into a model, the secret is held as a
SecretStr and handed to gh on stdin, and a malformed answer reports field locations only: the
house runner databricks_cli.cli renders the whole validation error, which would carry the secret.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from test_lockfile_drift import bodies

from ci_secret import STORED_AS, Api, main
from project_identity import load as load_identity

ROOT = Path(__file__).resolve().parent.parent
# RANDOM AND LONG, SO A LEAK IS ALSO SEEN IN PART: pydantic shortens a long input in its message,
# keeping both ends, so a whole-string check would pass while half the secret was printed.
SENTINEL = "zQ7k2LmX9vRt4WpY8nBcHd3FsJ6aGe1TuV5yNo0P"
PIECES = tuple(SENTINEL[at : at + 8] for at in range(len(SENTINEL) - 7))


def _shown(capsys: pytest.CaptureFixture[str]) -> str:
    """Everything printed to stdout and stderr since the last read, as one text."""
    captured = capsys.readouterr()
    return captured.out + captured.err


def _leaked(text: str) -> list[str]:
    """Every eight-character piece of the secret the text holds: a partial leak is a leak."""
    return [piece for piece in PIECES if piece in text]


def _api(created: dict[str, str]) -> tuple[list[tuple[str, ...]], Api]:
    calls: list[tuple[str, ...]] = []
    client = load_identity(ROOT).ci_client_id
    listing = {"Resources": [{"id": "42", "displayName": "ci", "applicationId": client}]}

    def api(args: Sequence[str]) -> str | None:
        calls.append(tuple(args))
        return json.dumps(listing if args[1] == "get" else created)

    return calls, api


def test_a_secret_never_reaches_output_or_a_parse_outside_a_model(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A good rotation stores the secret and shows it nowhere; a malformed answer, the same."""
    stored: dict[str, str] = {}

    def store(name: str, value: str) -> bool:
        stored[name] = value
        return True

    good = {"id": "s1", "secret": SENTINEL, "expire_time": "2027-01-21T00:00:00Z"}
    _, api = _api(good)
    assert main(root=ROOT, api=api, store=store) == 0
    shown = _shown(capsys)
    assert stored == {STORED_AS: SENTINEL}, stored
    assert len(PIECES) == len(SENTINEL) - 7, PIECES
    assert _leaked(shown) == [], shown

    stored.clear()
    _, api = _api({"id": "s2", "secret": SENTINEL})
    assert main(root=ROOT, api=api, store=store) == 1
    shown = _shown(capsys)
    assert stored == {}, stored
    assert _leaked(shown) == [], shown


def test_the_rotate_task_runs_the_governed_module() -> None:
    """The shell pipeline is gone: the task is the module, on the spine (D.89, D.90).

    Equal, not containing: a body that ran the module and kept the old databricks to python to
    gh pipeline would still pass a secret through a shell.
    """
    body = bodies()["auth:rotate-ci-secret"]
    assert body == "uv run --no-sync python scripts/ci_secret.py", body
