# tests/test_ing_003_pre.py
"""Numbered materialization and crash recovery is gated before merge (B.20, ING-003).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import numbered_materialization
from check_all import GATES, selected
from numbered_materialization import MATERIALIZATION

GATE = ("scripts/numbered_materialization.py",)
DECLARED = (
    'contract = "numbered-materialization/v1"\n'
    'row_number_column = "source_row_number"\n'
    'built_in = "UNMONITORED_STAGING_VOLUME"\n'
    'copy_checks = ["row_count", "sha256"]\n'
    'final_path = "monitored/<source>/<content_sha256>.csv"\n'
    "max_concurrent_runs = 1\n"
    'ingested_when = "BRONZE_HOLDS_EXACTLY_N_ROWS"\n'
    'retry_compares = ["staged_checksum", "final_checksum", "bronze_count"]\n'
    'unlisted_mismatch = "DELETE_AND_REWRITE"\n'
    'listed_mismatch = "FAIL_AND_ALERT"\n'
    "allow_overwrites = false\n"
)
MISSING = DECLARED.replace('listed_mismatch = "FAIL_AND_ALERT"\n', "")
WRONG = DECLARED.replace("max_concurrent_runs = 1", 'max_concurrent_runs = "one"')
BREACHES = [
    pytest.param(
        'row_number_column = "source_row_number"',
        'row_number_column = "line"',
        "each physical record is numbered 1..n in source_row_number",
        id="numbering",
    ),
    pytest.param(
        '"UNMONITORED_STAGING_VOLUME"',
        '"MONITORED_PATH"',
        "the numbered copy is built in a staging volume no reader monitors",
        id="staging",
    ),
    pytest.param(
        '["row_count", "sha256"]',
        '["row_count"]',
        "the staged copy is checked by row count and SHA-256 before it is copied",
        id="checks",
    ),
    pytest.param(
        '"monitored/<source>/<content_sha256>.csv"',
        '"monitored/<source>/<file_name>.csv"',
        "the final copy lands at monitored/<source>/<content_sha256>.csv",
        id="path",
    ),
    pytest.param(
        "max_concurrent_runs = 1",
        "max_concurrent_runs = 2",
        "admit_files and ingest_silver run in one job with at most 1 concurrent run",
        id="concurrency",
    ),
    pytest.param(
        '"BRONZE_HOLDS_EXACTLY_N_ROWS"',
        '"BRONZE_WRITE_STARTED"',
        "a payload is ingested only when bronze holds exactly its n rows",
        id="ingested",
    ),
    pytest.param(
        '"final_checksum", "bronze_count"]',
        '"final_checksum"]',
        "a retry compares the staged checksum, the final checksum and the bronze count",
        id="retry",
    ),
    pytest.param(
        '"DELETE_AND_REWRITE"',
        '"KEEP"',
        "a mismatched final copy never listed is deleted and rewritten",
        id="unlisted",
    ),
    pytest.param(
        '"FAIL_AND_ALERT"',
        '"OVERWRITE"',
        "a mismatched final copy already listed fails with an alert",
        id="listed",
    ),
    pytest.param(
        "allow_overwrites = false",
        "allow_overwrites = true",
        "a monitored file is never overwritten",
        id="overwrite",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / MATERIALIZATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = numbered_materialization.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ing_003_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.20: the gate exits non-zero when a listed copy may be overwritten, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"FAIL_AND_ALERT"', '"OVERWRITE"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a mismatched final copy already listed fails with an alert" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ing_003_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.20: every rule of runs.numbered_materialization fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_numbered_materialization_gate_runs_in_ci() -> None:
    """B.20: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("contract = [\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_materialization_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.20: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert MATERIALIZATION in said, said
