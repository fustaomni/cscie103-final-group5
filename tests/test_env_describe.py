# tests/test_env_describe.py
"""env:describe reports which declared variables are set, and never a value (D.358, OO.13).

Ported from cscie103-olap-oltp's environment.describe, onto this hub's own settings model. A
diagnostic that prints a secret is the leak it was written to prevent, and it is exactly the
output someone pastes into an issue, so nothing is printed but names: each declared variable as
set or not, each undeclared variable in a namespace this project owns, each git routing
variable. It reports state and never judges it, so a malformed value still reads as set.

Each proof clears every variable it could see, then sets only what it is about.
"""

from __future__ import annotations

import os

import pytest
from pydantic import JsonValue

import env_describe
from command_outcome import CommandOutcome
from environment import GIT_ROUTING_VARIABLES, OWNED_PREFIXES, declared_aliases

# ASSEMBLED, NOT A LITERAL: a marker no real environment holds, searched for in the output.
MARKER = "proof-" + "marker"


def _isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    """No declared, owned or routing variable from the machine running the proof."""
    for name in list(os.environ):
        owned = name.startswith(OWNED_PREFIXES) or name in declared_aliases()
        if owned or name in GIT_ROUTING_VARIABLES:
            monkeypatch.delenv(name)


def _described(capsys: pytest.CaptureFixture[str]) -> tuple[CommandOutcome, str]:
    assert env_describe.main() == 0
    printed = capsys.readouterr().out
    return CommandOutcome.model_validate_json(printed), printed


def _declared(outcome: CommandOutcome) -> dict[str, dict[str, JsonValue]]:
    entries = outcome.data["declared"]
    assert isinstance(entries, list), entries
    return {str(entry["name"]): entry for entry in entries if isinstance(entry, dict)}


def test_the_mode_selecting_variables_are_declared() -> None:
    """D.429: whether the FAS mode is selected is read as data, MISE_ENV first."""
    names = [presence.name for presence in env_describe.observe().declared]
    assert names[:1] == ["MISE_ENV"], names


def test_env_describe_reports_every_declared_variable_set_or_not(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every declared alias appears once, set or not, and a secret is marked as one."""
    _isolated(monkeypatch)
    monkeypatch.setenv("DATABRICKS_HOST", "https://workspace.invalid")
    monkeypatch.setenv("CI", "true")
    outcome, _ = _described(capsys)
    declared = _declared(outcome)
    assert set(declared) == declared_aliases()
    assert declared["DATABRICKS_HOST"]["set"] is True
    assert declared["CI"]["set"] is True
    assert declared["DATABRICKS_CLIENT_SECRET"]["set"] is False
    assert declared["DATABRICKS_CLIENT_SECRET"]["secret"] is True
    assert declared["DATABRICKS_HOST"]["secret"] is False


def test_env_describe_never_prints_a_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every declared variable and an owned typo hold the marker; it is printed nowhere."""
    _isolated(monkeypatch)
    for alias in declared_aliases():
        monkeypatch.setenv(alias, f"https://{MARKER}.invalid")
    monkeypatch.setenv("DATABRICKS_HOSTT", MARKER)
    outcome, printed = _described(capsys)
    # AN EQUALITY, NOT all(): every declared name reads set, and the set is never empty.
    reported = {name for name, entry in _declared(outcome).items() if entry["set"] is True}
    assert reported == declared_aliases()
    assert MARKER not in printed


def test_an_undeclared_owned_variable_is_named_not_shown(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A typo in an owned namespace is indistinguishable from unset at its use: it is named."""
    _isolated(monkeypatch)
    monkeypatch.setenv("BUNDLE_VAR_owner_mail", MARKER)
    outcome, printed = _described(capsys)
    assert outcome.data["undeclared_owned"] == ["BUNDLE_VAR_owner_mail"]
    assert MARKER not in printed


def test_a_malformed_declared_value_is_still_reported_as_set(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The model refuses an http host; the diagnostic still says it is set, and succeeds."""
    _isolated(monkeypatch)
    monkeypatch.setenv("DATABRICKS_HOST", "http://workspace.invalid")
    outcome, _ = _described(capsys)
    assert _declared(outcome)["DATABRICKS_HOST"]["set"] is True
