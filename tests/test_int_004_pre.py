# tests/test_int_004_pre.py
"""The cross-source snapshot manifest is gated before merge (F.30, INT-004).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import snapshot_manifest
from check_all import GATES, selected
from snapshot_manifest import DECLARATION

GATE = ("scripts/snapshot_manifest.py",)
DECLARED = (
    'contract = "snapshot-manifest/v1"\n'
    'order = ["ingest_silver", "manifest", "dispositions", "gold_merge"]\n'
    'records = ["bronze", "silver", "quarantine"]\n'
    'readers = ["dispositions", "gold_merge", "features"]\n'
    'read_mode = "VERSION_AS_OF"\n'
    'verify_scope = "ONE_MANIFEST"\n'
    'mismatch = "REJECTED"\n'
    'foreign_snapshot = "REJECTED"\n'
    'stale_publish = "REJECTED"\n'
)
MISSING = DECLARED.replace('stale_publish = "REJECTED"\n', "")
WRONG = DECLARED.replace(
    'records = ["bronze", "silver", "quarantine"]',
    'records = "bronze"',
)
BREACHES = [
    pytest.param(
        '"ingest_silver", "manifest"',
        '"manifest", "ingest_silver"',
        "the manifest is written after ingest_silver, before its readers",
        id="order",
    ),
    pytest.param(
        '"silver", "quarantine"]',
        '"silver"]',
        "the manifest records the bronze, silver and quarantine versions",
        id="records",
    ),
    pytest.param(
        '"gold_merge", "features"]',
        '"gold_merge"]',
        "dispositions, gold_merge and features read only the manifest's versions",
        id="readers",
    ),
    pytest.param(
        '"VERSION_AS_OF"',
        '"LATEST"',
        "every reader pins its table with VERSION AS OF",
        id="read-mode",
    ),
    pytest.param(
        '"ONE_MANIFEST"',
        '"PER_TABLE"',
        "the verifier checks exactly one manifest per batch",
        id="scope",
    ),
    pytest.param(
        'mismatch = "REJECTED"',
        'mismatch = "WARNED"',
        "a version that does not match the manifest is rejected",
        id="mismatch",
    ),
    pytest.param(
        'foreign_snapshot = "REJECTED"',
        'foreign_snapshot = "ACCEPTED"',
        "a snapshot from another batch is rejected",
        id="foreign",
    ),
    pytest.param(
        'stale_publish = "REJECTED"',
        'stale_publish = "ALLOWED"',
        "a stale snapshot is never published",
        id="stale",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = snapshot_manifest.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_int_004_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.30: the gate exits non-zero when a stale snapshot would be published, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('stale_publish = "REJECTED"', 'stale_publish = "ALLOWED"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a stale snapshot is never published" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_int_004_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.30: every rule of runs.snapshot_manifest fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_snapshot_manifest_gate_runs_in_ci() -> None:
    """F.30: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_manifest_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.30: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
