# tests/test_workspace_inventory_ids.py
"""F.181: workspace:inventory --ids names the deploy's inputs by id, read-only.

The runner is faked with the CLI's own list answers; the real runs.workspace_inventory policy
judges the proposal first, as it does for the plain inventory.
"""

from __future__ import annotations

import json

import pytest

from workspace_inventory import main

ANSWERS: dict[tuple[str, ...], list[dict[str, object]]] = {
    ("warehouses", "list"): [{"id": "wh123", "name": "Serverless Starter", "state": "RUNNING"}],
    ("service-principals", "list"): [
        {"id": "7", "applicationId": "app-48f0", "displayName": "ci", "active": True}
    ],
    ("notification-destinations", "list"): [
        {"id": "nd9", "display_name": "slack-alerts", "destination_type": "SLACK"}
    ],
}


def _fake(argv: tuple[str, ...]) -> str:
    return json.dumps(ANSWERS.get(argv[:2], []))


def test_ids_names_each_deploy_input_by_id(capsys: pytest.CaptureFixture[str]) -> None:
    """The warehouse, the principal's application id and the Slack destination are listed."""
    assert main(["--ids"], run=_fake) == 0
    out = capsys.readouterr().out
    for shown in ('"wh123"', '"app-48f0"', '"nd9"', '"SLACK"'):
        assert shown in out, out
    assert "RUNNING" not in out, out
