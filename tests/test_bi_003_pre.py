# tests/test_bi_003_pre.py
"""Individual data permissions and per-viewer caching are gated before merge (D.27, BI-003).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import dashboard_publish
from check_all import GATES, selected
from dashboard_publish import PUBLISH

GATE = ("scripts/dashboard_publish.py",)
DECLARED = (
    'contract = "dashboard-publish/v1"\n'
    'data_permissions = "individual"\n'
    "cache_hours = 24\n"
    'refresh_identity = "job"\n'
    'tile_fields = ["publication_id", "published_at", "query_executed_at"]\n'
    'checked_users = ["harju_reader", "other_counties_reader"]\n'
)
MISSING = DECLARED.replace('refresh_identity = "job"\n', "")
WRONG = DECLARED.replace("cache_hours = 24", 'cache_hours = "24"')
BREACHES = [
    pytest.param(
        "cache_hours = 24",
        "cache_hours = 48",
        "a viewer's cache may be 48 hours old, not at most 24",
        id="cache",
    ),
    pytest.param(
        'refresh_identity = "job"',
        'refresh_identity = "viewer"',
        "the refresh runs as viewer, not as the job identity",
        id="refresh",
    ),
    pytest.param(
        '"publication_id", "published_at", "query_executed_at"',
        '"publication_id", "published_at"',
        "the freshness tile does not show query_executed_at",
        id="tile",
    ),
    pytest.param(
        '["harju_reader", "other_counties_reader"]',
        '["harju_reader"]',
        "freshness and security are checked under 1 user, not both",
        id="users",
    ),
]


def _repo(root: Path, publish: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if publish is not None:
        (root / PUBLISH).write_text(publish, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = dashboard_publish.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_bi_003_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.27: the gate exits non-zero when the dashboard shares its publisher's data access."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('data_permissions = "individual"', 'data_permissions = "shared"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the dashboard publishes with shared data permissions, not individual" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_bi_003_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.27: every rule of runs.dashboard_publish fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_dashboard_publish_gate_runs_in_ci() -> None:
    """D.27: wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == GATE]
    assert len(gates) == 1, GATES
    (gate,) = gates
    assert gate.runs_in_ci, gate
    for toolchain in ("nix", "mise"):
        ran = selected(GATES, hooks=False, ci=True, toolchain=toolchain)
        assert gate in ran, (toolchain, [spec.name for spec in ran])


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_dashboard_publish_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.27: a publish declaration that cannot be validated is refused, naming it; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert PUBLISH in said, said
