# tests/test_ing_007_pre.py
"""The storage layout and its exclusive access are gated before merge (B.24, ING-007).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import storage_layout
from check_all import GATES, selected
from storage_layout import ARRIVAL, LAYOUT, ROOT

GATE = ("scripts/storage_layout.py",)
DECLARED = (
    'contract = "storage-layout/v1"\n'
    'watched = "landing"\n'
    'admitted_to = "archive"\n'
    'rejected_to = "rejected"\n'
    'volumes = ["staging", "monitored", "checkpoints"]\n'
    'holders = ["sp_daily_pipeline"]\n'
    'production_references = ["daily_job"]\n'
    'test_catalog = "prosumers_ci"\n'
)
ARRIVAL_JOB = (
    "resources:\n"
    "  jobs:\n"
    "    prosumers_arrival:\n"
    "      trigger:\n"
    "        file_arrival:\n"
    "          url: /Volumes/${var.catalog}/${var.schema}/raw/landing/\n"
)
MISSING = DECLARED.replace('watched = "landing"\n', "")
WRONG = DECLARED.replace('volumes = ["staging", "monitored", "checkpoints"]', 'volumes = "staging"')
BREACHES = [
    pytest.param(
        'watched = "landing"',
        'watched = "landing/incoming"',
        "the arrival trigger watches landing/incoming, not landing",
        id="watched",
    ),
    pytest.param(
        'rejected_to = "rejected"',
        'rejected_to = "archive"',
        "rejected files leave incoming to archive, not rejected",
        id="rejected",
    ),
    pytest.param(
        '"monitored", "checkpoints"]',
        '"monitored"]',
        "checkpoints is not a separate Volume",
        id="volumes",
    ),
    pytest.param(
        'holders = ["sp_daily_pipeline"]',
        'holders = ["sp_daily_pipeline", "data_engineers"]',
        "data_engineers holds the monitored and checkpoints Volumes; only sp_daily_pipeline may",
        id="holder",
    ),
    pytest.param(
        'production_references = ["daily_job"]',
        'production_references = ["daily_job", "ci_tests"]',
        "ci_tests references the production monitored path; only the daily job may",
        id="reference",
    ),
]


def _repo(root: Path, layout: str | None, arrival: str = ARRIVAL_JOB) -> Path:
    (root / "contracts").mkdir(parents=True)
    (root / "resources").mkdir()
    (root / ARRIVAL).write_text(arrival, encoding="utf-8")
    if layout is not None:
        (root / LAYOUT).write_text(layout, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = storage_layout.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ing_007_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.24: the gate exits non-zero when tests run against production paths."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('test_catalog = "prosumers_ci"', 'test_catalog = "prosumers"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "tests and CI use prosumers paths, not prosumers_ci" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ing_007_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.24: every rule of runs.storage_layout fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_storage_layout_gate_runs_in_ci() -> None:
    """B.24: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_storage_layout_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.24: a layout declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert LAYOUT in said, said


def test_a_trigger_watching_another_folder_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.193: an arrival trigger whose url does not end in the watched folder is refused."""
    elsewhere = ARRIVAL_JOB.replace("/landing/", "/")
    code, said = _gated(_repo(tmp_path, DECLARED, elsewhere), capsys)
    assert code != 0, said
    assert "does not end in the declared landing/ folder" in said, said


def test_the_committed_arrival_trigger_watches_the_declared_folder(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F.193: this repository's arrival job watches the folder its layout declares."""
    code, said = _gated(ROOT, capsys)
    assert code == 0, said


def test_an_unreadable_arrival_trigger_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.193: an arrival job that is not YAML is refused, naming it, never read as a pass."""
    code, said = _gated(_repo(tmp_path, DECLARED, "resources: [\n"), capsys)
    assert code != 0, said
    assert f"{ARRIVAL} is not YAML" in said, said
