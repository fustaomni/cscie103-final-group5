# tests/test_pub_002_pre.py
"""The current-snapshot report contract is gated before merge (B.42, PUB-002).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import report_snapshot
from check_all import GATES, selected
from report_snapshot import DECLARATION

GATE = ("scripts/report_snapshot.py",)
DECLARED = (
    'contract = "report-snapshot/v1"\n'
    'holds = "LATEST_COMMITTED_BATCH"\n'
    'verified = "BEFORE_COMMIT"\n'
    'security_state = "RECORDED_APART"\n'
    'publication_id = "BATCH_ID"\n'
    "publications_per_snapshot = 1\n"
    'null_model_version_only_for = "NO_FORECAST"\n'
    'session_time_zone = "UTC"\n'
)
MISSING = DECLARED.replace('publication_id = "BATCH_ID"\n', "")
WRONG = DECLARED.replace("publications_per_snapshot = 1", 'publications_per_snapshot = "one"')
BREACHES = [
    pytest.param(
        '"LATEST_COMMITTED_BATCH"',
        '"ALL_BATCHES"',
        "the report holds only the latest committed batch",
        id="holds",
    ),
    pytest.param(
        '"BEFORE_COMMIT"',
        '"AFTER_COMMIT"',
        "the snapshot is verified before it is committed",
        id="verified",
    ),
    pytest.param(
        '"RECORDED_APART"',
        '"MERGED"',
        "the snapshot's security state is recorded apart from it",
        id="security",
    ),
    pytest.param(
        '"BATCH_ID"',
        '"RUN_ID"',
        "each snapshot's publication_id equals its batch_id",
        id="publication",
    ),
    pytest.param(
        "publications_per_snapshot = 1",
        "publications_per_snapshot = 2",
        "a snapshot holds exactly one publication_id",
        id="count",
    ),
    pytest.param(
        '"NO_FORECAST"',
        '"MATCHED"',
        "a NULL origin_model_version marks only a NO_FORECAST row",
        id="model-version",
    ),
    pytest.param(
        '"UTC"',
        '"America/New_York"',
        "the session time zone is UTC",
        id="time-zone",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = report_snapshot.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_pub_002_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.42: the gate exits non-zero when a snapshot's publication_id is not its batch_id."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"BATCH_ID"', '"RUN_ID"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "each snapshot's publication_id equals its batch_id" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_pub_002_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.42: every rule of runs.report_snapshot fires on its own breach, through the gate."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_report_snapshot_gate_runs_in_ci() -> None:
    """B.42: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_report_snapshot_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.42: a snapshot declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
