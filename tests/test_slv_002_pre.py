# tests/test_slv_002_pre.py
"""Idempotent violation quarantine is gated before merge (B.26, SLV-002).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import violation_quarantine
from check_all import GATES, selected
from violation_quarantine import DECLARATION

GATE = ("scripts/violation_quarantine.py",)
DECLARED = (
    'contract = "violation-quarantine/v1"\n'
    'violation_key = ["source_record_id", "rule_id"]\n'
    'quarantine_write = "MERGE_INSERT_UNMATCHED"\n'
    'order = ["quarantine_merge", "silver_merge"]\n'
    'silver_key = "BUSINESS_KEY"\n'
    'replay = "NO_CHANGE"\n'
    'idempotency_from = "KEYS"\n'
    'partitions = "INVARIANT"\n'
    'admission_bypass = "RUN_FAILS_BRONZE_UNCHANGED"\n'
)
MISSING = DECLARED.replace('admission_bypass = "RUN_FAILS_BRONZE_UNCHANGED"\n', "")
WRONG = DECLARED.replace(
    'violation_key = ["source_record_id", "rule_id"]',
    'violation_key = "source_record_id"',
)
BREACHES = [
    pytest.param(
        '"source_record_id", "rule_id"]',
        '"source_record_id"]',
        "one violation row per source_record_id and rule_id",
        id="key",
    ),
    pytest.param(
        '"MERGE_INSERT_UNMATCHED"',
        '"APPEND"',
        "the quarantine MERGE inserts only keys not yet matched",
        id="write",
    ),
    pytest.param(
        '"quarantine_merge", "silver_merge"]',
        '"silver_merge", "quarantine_merge"]',
        "the quarantine MERGE runs before the silver MERGE",
        id="order",
    ),
    pytest.param(
        '"BUSINESS_KEY"',
        '"SOURCE_RECORD_ID"',
        "silver merges on the business key",
        id="silver-key",
    ),
    pytest.param(
        '"NO_CHANGE"',
        '"APPENDS_AGAIN"',
        "a replay changes nothing",
        id="replay",
    ),
    pytest.param(
        '"KEYS"',
        '"TXN_APP_ID"',
        "the keys make the write idempotent, never a txnAppId",
        id="idempotency",
    ),
    pytest.param(
        '"INVARIANT"',
        '"PER_PARTITION"',
        "violation ids are the same for any shuffle partition count",
        id="partitions",
    ),
    pytest.param(
        '"RUN_FAILS_BRONZE_UNCHANGED"',
        '"RUN_PASSES"',
        "a file that bypasses admission fails the run, bronze unchanged",
        id="bypass",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = violation_quarantine.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_slv_002_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.26: the gate exits non-zero when a replay would change the quarantine, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NO_CHANGE"', '"APPENDS_AGAIN"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a replay changes nothing" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_slv_002_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.26: every rule of runs.violation_quarantine fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_violation_quarantine_gate_runs_in_ci() -> None:
    """B.26: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_quarantine_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.26: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
