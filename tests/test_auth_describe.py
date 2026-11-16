# tests/test_auth_describe.py
"""auth:describe reports how the CLI authenticates, on the spine, and never a secret (D.90).

The task ran databricks auth describe and printed whatever it said. Here its JSON answer is read
into a model that declares only what may be reported: the status, the user, the auth type, the
host, each attribute's name with the kind of source it came from, and where tokens are kept. No
attribute's value is reported, so even a CLI that unmasked a secret could not print it; and an
unauthenticated configuration is refused without echoing the CLI's error, which carries values.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

import pytest
from test_lockfile_drift import bodies

from auth_describe import Runner, main

SENTINEL = "Lp4Wq9Zx2Rk7Tn5Vb8Jm3Hc6Fd1Gs0YaEu4Io7Pw"
PIECES = tuple(SENTINEL[at : at + 8] for at in range(len(SENTINEL) - 7))
HOST = "https://example.cloud.databricks.com"
# COMPOSED ON THE RESERVED .invalid DOMAIN, as the suite's other addresses are: no address
# literal for the PII scanner, and none a real mailbox could ever receive.
ADDRESS = "user" + "@" + "example.invalid"
# ONE FACT, USED WHERE THE FIXTURE BUILDS THE ATTRIBUTE AND WHERE THE PROOF CHECKS IT.
ENVIRONMENT = "environment variable"


def _attribute(value: str, kind: str) -> dict[str, object]:
    return {"value": value, "source": {"type": kind}, "auth_type_mismatch": False}


def _described(status: str, error: str | None) -> str:
    configuration = {
        "auth_type": _attribute("databricks-cli", "config file"),
        "host": _attribute(HOST, "config file"),
        "token": _attribute(SENTINEL, ENVIRONMENT),
    }
    details = {"auth_type": "databricks-cli", "host": HOST, "configuration": configuration}
    answer: dict[str, object] = {
        "status": status,
        "username": ADDRESS,
        "details": details,
        "token_storage": {"mode": "secure", "location": "OS keyring", "source": "default"},
    }
    if error is not None:
        answer["error"] = error
    return json.dumps(answer)


def _runner(answer: str, calls: list[tuple[str, ...]]) -> Runner:
    def run(args: Sequence[str]) -> str | None:
        calls.append(tuple(args))
        return answer

    return run


def _shown(capsys: pytest.CaptureFixture[str]) -> str:
    """Everything printed to stdout and stderr since the last read, as one text."""
    captured = capsys.readouterr()
    return captured.out + captured.err


def _leaked(text: str) -> list[str]:
    """Every eight-character piece of the secret the text holds: a partial leak is a leak."""
    return [piece for piece in PIECES if piece in text]


def test_a_description_reports_sources_never_values(capsys: pytest.CaptureFixture[str]) -> None:
    """Each attribute's name and source kind are reported; no value ever is."""
    calls: list[tuple[str, ...]] = []
    assert main(run=_runner(_described("success", None), calls)) == 0
    shown = _shown(capsys)
    outcome = json.loads(shown)
    assert outcome["data"]["sources"]["token"] == ENVIRONMENT, outcome
    assert len(PIECES) == len(SENTINEL) - 7, PIECES
    assert _leaked(shown) == [], shown
    assert ("--sensitive" in calls[0], "--host" in calls[0]) == (False, False), calls


def test_an_unauthenticated_configuration_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A failed authentication refuses, and the CLI's error, which carries values, is not shown."""
    calls: list[tuple[str, ...]] = []
    failed = _described("error", f"Unable to authenticate. Config: token={SENTINEL}")
    assert main(run=_runner(failed, calls)) == 2
    shown = _shown(capsys)
    outcome = json.loads(shown)
    reason = outcome["data"]["decision"]["reason_code"]
    assert reason == "ERR_AUTH_DESCRIBE_UNAUTHENTICATED", outcome
    assert _leaked(shown) == [], shown


def test_the_describe_task_runs_the_governed_module() -> None:
    """The bare CLI call is gone: the task is the module, on the spine (D.89, D.90)."""
    body = bodies()["auth:describe"]
    assert body == "uv run --no-sync python scripts/auth_describe.py", body
