# tests/test_sec_008_pre.py
"""Allowlisted shared evidence is gated before merge (D.23, SEC-008).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import shared_evidence
from check_all import GATES, selected
from shared_evidence import DECLARATION

GATE = ("scripts/shared_evidence.py",)
DECLARED = (
    'contract = "shared-evidence/v1"\n'
    'export_mode = "ALLOWLIST_ONLY"\n'
    'other_fields = "DROPPED"\n'
    'raw_probe = "RESTRICTED"\n'
    'county_values = "NEVER_SHARED"\n'
    'commitment = "SALTED_SHA256"\n'
    'recompute = "REVIEWER_BY_STATEMENT_ID"\n'
    'schema_diff = "ZERO"\n'
)
MISSING = DECLARED.replace('schema_diff = "ZERO"\n', "")
WRONG = DECLARED.replace('commitment = "SALTED_SHA256"', "commitment = 256")
BREACHES = [
    pytest.param(
        '"ALLOWLIST_ONLY"',
        '"FULL_TABLE"',
        "the exporter writes only the allowlisted fields",
        id="allowlist",
    ),
    pytest.param(
        '"DROPPED"',
        '"KEPT"',
        "every field outside the allowlist is dropped",
        id="other-fields",
    ),
    pytest.param(
        '"RESTRICTED"',
        '"SHARED"',
        "raw probe rows and per-county counts stay at the restricted level",
        id="raw-probe",
    ),
    pytest.param(
        '"NEVER_SHARED"',
        '"SHARED_BY_COUNTY"',
        "no county identifier or value reaches the shared level",
        id="county",
    ),
    pytest.param(
        '"SALTED_SHA256"',
        '"PLAIN_RESULT"',
        "each result is shared as a salted SHA-256 commitment",
        id="commitment",
    ),
    pytest.param(
        '"REVIEWER_BY_STATEMENT_ID"',
        '"ANYONE"',
        "an authorized reviewer recomputes the commitment from its statement_id",
        id="recompute",
    ),
    pytest.param(
        '"ZERO"',
        '"ANY"',
        "the shared file's schema differs from the allowlist by nothing",
        id="schema",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = shared_evidence.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_sec_008_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.23: the gate exits non-zero when a county value may reach the shared level."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NEVER_SHARED"', '"SHARED_BY_COUNTY"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "no county identifier or value reaches the shared level" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_sec_008_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.23: every rule of runs.shared_evidence fires on its own breach, through the gate."""
    assert DECLARED.count(before) == 1, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_shared_evidence_gate_runs_in_ci() -> None:
    """D.23: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_shared_evidence_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.23: an evidence declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
