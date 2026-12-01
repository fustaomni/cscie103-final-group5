# tests/test_int_005_pre.py
"""Source-time and availability cutoffs are gated before merge (F.31, INT-005).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import availability_cutoffs
from availability_cutoffs import DECLARATION
from check_all import GATES, selected

GATE = ("scripts/availability_cutoffs.py",)
DECLARED = (
    'contract = "availability-cutoffs/v1"\n'
    'cutoffs = ["feature_cutoff_block", "reporting_cutoff_block"]\n'
    'features = "AS_OF_BRONZE_TO_FEATURE_CUTOFF"\n'
    'feature_rule = "SOURCE_OWN_RULE"\n'
    'arrival_time = "NEVER_USED"\n'
    'gold_read = "SILVER_VERSION_AS_OF_MANIFEST"\n'
    'reporting_filter = "REPORTING_CUTOFF_BLOCK"\n'
    'corrections = "LAND_IN_GOLD"\n'
    'admission = "PER_SOURCE"\n'
    'eligibility = "MANIFEST_SILVER_VERSION_AND_FEATURE_CUTOFF"\n'
)
MISSING = DECLARED.replace('admission = "PER_SOURCE"\n', "")
WRONG = DECLARED.replace('arrival_time = "NEVER_USED"', "arrival_time = 1")
BREACHES = [
    pytest.param(
        '"feature_cutoff_block", "reporting_cutoff_block"]',
        '"feature_cutoff_block"]',
        "each batch manifest declares feature_cutoff_block and reporting_cutoff_block",
        id="declared",
    ),
    pytest.param(
        '"AS_OF_BRONZE_TO_FEATURE_CUTOFF"',
        '"LATEST_SILVER"',
        "features are rebuilt as of append-only bronze up to feature_cutoff_block",
        id="features",
    ),
    pytest.param(
        '"SOURCE_OWN_RULE"',
        '"ONE_RULE_FOR_ALL"',
        "each source's own availability rule sets its feature cutoff",
        id="rule",
    ),
    pytest.param(
        '"NEVER_USED"',
        '"USED"',
        "file arrival time never sets a cutoff",
        id="arrival",
    ),
    pytest.param(
        '"SILVER_VERSION_AS_OF_MANIFEST"',
        '"STREAM_FROM_SILVER"',
        "gold merges from silver VERSION AS OF the manifest, never a stream",
        id="gold",
    ),
    pytest.param(
        '"REPORTING_CUTOFF_BLOCK"',
        '"UNFILTERED"',
        "gold is filtered by reporting_cutoff_block",
        id="reporting",
    ),
    pytest.param(
        '"LAND_IN_GOLD"',
        '"DROPPED"',
        "corrections to old dates still land in gold",
        id="corrections",
    ),
    pytest.param(
        '"PER_SOURCE"',
        '"GLOBAL"',
        "admission is per source, never one global cutoff",
        id="admission",
    ),
    pytest.param(
        '"MANIFEST_SILVER_VERSION_AND_FEATURE_CUTOFF"',
        '"FILE_ARRIVAL"',
        "eligibility comes from the manifest's per-source silver version and feature cutoff",
        id="eligibility",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = availability_cutoffs.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_int_005_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.31: the gate exits non-zero when file arrival time would set a cutoff."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NEVER_USED"', '"USED"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "file arrival time never sets a cutoff" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_int_005_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.31: every rule of runs.availability_cutoffs fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_availability_cutoffs_gate_runs_in_ci() -> None:
    """F.31: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_cutoffs_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.31: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
