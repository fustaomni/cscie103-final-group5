# tests/test_ing_008_pre.py
"""Admission completeness and recovery are gated before merge (B.33, ING-008).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import admission_completeness
from admission_completeness import DECLARATION
from check_all import GATES, selected

GATE = ("scripts/admission_completeness.py",)
DECLARED = (
    'contract = "admission-completeness/v1"\n'
    'listing = "ONCE_AT_START"\n'
    'candidates_are = ["admitted", "rejected", "aliases"]\n'
    'pending_recovery = "RECONCILED_APART"\n'
    'late_arrival = "NEXT_RUN"\n'
    'decision_bound_to = "CONTRACT_REVISION"\n'
    'complete_requires = ["materialized", "checksum_match", "ingested", "one_disposition"]\n'
    'incomplete_batch = "NEVER_PUBLISHED"\n'
    'forced_publish = "REJECTED"\n'
)
MISSING = DECLARED.replace('forced_publish = "REJECTED"\n', "")
WRONG = DECLARED.replace(
    'candidates_are = ["admitted", "rejected", "aliases"]',
    'candidates_are = "admitted"',
)
BREACHES = [
    pytest.param(
        '"ONCE_AT_START"',
        '"EVERY_TASK"',
        "admit_files lists landing/incoming once, at its start",
        id="listing",
    ),
    pytest.param(
        '"rejected", "aliases"]',
        '"rejected"]',
        "the selected candidates are exactly the admitted, rejected and aliases",
        id="candidates",
    ),
    pytest.param(
        '"RECONCILED_APART"',
        '"COUNTED_AS_CANDIDATES"',
        "payloads pending recovery are reconciled apart, never counted as candidates",
        id="pending",
    ),
    pytest.param(
        '"NEXT_RUN"',
        '"SAME_RUN"',
        "a file landing after the listing is selected by the next run",
        id="late",
    ),
    pytest.param(
        '"CONTRACT_REVISION"',
        '"LATEST_CONTRACT"',
        "a decision stays bound to its contract revision",
        id="decision",
    ),
    pytest.param(
        '"ingested", "one_disposition"]',
        '"ingested"]',
        "admission completes only when each payload is materialized, matched and ingested once",
        id="complete",
    ),
    pytest.param(
        '"NEVER_PUBLISHED"',
        '"PUBLISHED_WITH_WARNING"',
        "an admission-incomplete batch is never published",
        id="incomplete",
    ),
    pytest.param(
        '"REJECTED"',
        '"ALLOWED"',
        "a forced publish after a crash is rejected",
        id="forced",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = admission_completeness.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ing_008_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.33: the gate exits non-zero when an incomplete batch would be published, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NEVER_PUBLISHED"', '"PUBLISHED_WITH_WARNING"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "an admission-incomplete batch is never published" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ing_008_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.33: every rule of runs.admission_completeness fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_admission_completeness_gate_runs_in_ci() -> None:
    """B.33: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_admission_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.33: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
