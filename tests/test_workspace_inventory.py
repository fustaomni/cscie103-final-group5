# tests/test_workspace_inventory.py
"""workspace:inventory reads every aspect of the shared workspace read-only (F.177).

The CLI is replaced by a runner the proof scripts, so no proof reaches a workspace. Typed CLI
list commands paginate for the caller; raw api get does not, so every kind is a typed command.
"""

from __future__ import annotations

import json
import re

import pytest

import workspace_inventory
from command_outcome import CommandOutcome
from workspace_inventory import Kind

A = "a@example.invalid"
B = "b@example.invalid"
READ_VERB = re.compile(r"^(list|get)(-|$)")


def _dirs(*paths: str) -> str:
    """A workspace list answer naming each path as a directory."""
    return json.dumps([{"path": path, "object_type": "DIRECTORY"} for path in paths])


def _runner(
    answers: dict[tuple[str, ...], str],
) -> tuple[list[tuple[str, ...]], workspace_inventory.Runner]:
    calls: list[tuple[str, ...]] = []

    def run(argv: tuple[str, ...]) -> str:
        calls.append(argv)
        for prefix, answer in answers.items():
            if argv[: len(prefix)] == prefix:
                return answer
        return "[]"

    return calls, run


def _main(
    capsys: pytest.CaptureFixture[str], run: workspace_inventory.Runner
) -> tuple[int, CommandOutcome]:
    code = workspace_inventory.main([], run=run)
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out)


def test_every_declared_kind_is_listed_read_only(capsys: pytest.CaptureFixture[str]) -> None:
    """Every declared kind is listed with its count, and every call is a list or get verb."""
    calls, run = _runner({})
    code, outcome = _main(capsys, run)
    assert code == 0, outcome
    kinds = outcome.data["kinds"]
    assert isinstance(kinds, dict), outcome
    assert sorted(kinds) == sorted(kind.name for kind in workspace_inventory.KINDS), outcome
    assert len(workspace_inventory.KINDS) >= 20, workspace_inventory.KINDS
    listed = {kind.argv for kind in workspace_inventory.KINDS if kind.scope == "workspace"}
    assert listed <= set(calls), calls
    assert [argv for argv in calls if not READ_VERB.match(argv[1])] == [], calls


def test_a_verb_outside_the_read_allowlist_is_refused_before_any_call(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A declared kind whose verb writes is refused by policy, and nothing is called."""
    writes = (Kind(name="jobs", argv=("jobs", "delete", "1")),)
    monkeypatch.setattr(workspace_inventory, "KINDS", writes)
    calls, run = _runner({})
    code, outcome = _main(capsys, run)
    assert code != 0, outcome
    assert outcome.code == "verb_refused", outcome
    assert "jobs delete" in outcome.message, outcome
    assert calls == [], calls


def test_every_teammate_bundle_deployment_is_listed(capsys: pytest.CaptureFixture[str]) -> None:
    """Each home holding a .bundle folder is walked, so every teammate's deployment is listed."""
    home_a, home_b = f"/Users/{A}", f"/Users/{B}"
    _, run = _runner(
        {
            ("workspace", "list", "/Users"): _dirs(home_a, home_b),
            ("workspace", "list", home_a): _dirs(f"{home_a}/.bundle"),
            ("workspace", "list", home_b): _dirs(f"{home_b}/.bundle"),
            ("workspace", "list", f"{home_a}/.bundle"): _dirs(f"{home_a}/.bundle/sales"),
            ("workspace", "list", f"{home_b}/.bundle"): _dirs(f"{home_b}/.bundle/meters"),
        }
    )
    code, outcome = _main(capsys, run)
    assert code == 0, outcome
    assert outcome.data["bundles"] == [
        f"{home_a}/.bundle/sales",
        f"{home_b}/.bundle/meters",
    ], outcome


def test_a_shared_prod_deployment_is_listed(capsys: pytest.CaptureFixture[str]) -> None:
    """A bundle deployed to /Shared/.bundle, where a production root_path points, is listed."""
    _, run = _runner(
        {
            ("workspace", "list", "/Shared"): _dirs("/Shared/.bundle"),
            ("workspace", "list", "/Shared/.bundle"): _dirs("/Shared/.bundle/sales"),
        }
    )
    code, outcome = _main(capsys, run)
    assert code == 0, outcome
    assert outcome.data["bundles"] == ["/Shared/.bundle/sales"], outcome


def test_an_unreadable_listing_is_refused_naming_the_command(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An answer that is not the listing shape refuses as unreadable, never as empty."""
    _, run = _runner({("jobs", "list"): "not json"})
    code, outcome = _main(capsys, run)
    assert code != 0, outcome
    assert outcome.code == "evidence_unreadable", outcome
    assert "databricks jobs list" in outcome.message, outcome
