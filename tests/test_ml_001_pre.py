# tests/test_ml_001_pre.py
"""Forecast eligibility is gated before merge (E.11, ML-001).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import forecast_eligibility
from check_all import GATES, selected
from forecast_eligibility import DECLARATION

GATE = ("scripts/forecast_eligibility.py",)
DECLARED = (
    'contract = "forecast-eligibility/v1"\n'
    'forecast_time = "11:00_EUROPE_TALLINN_ON_DAY_D"\n'
    'issued = "ONCE_PER_DATA_BLOCK_ID"\n'
    'horizon = "EVERY_TARGET_HOUR_OF_LOCAL_DAY_D_PLUS_1"\n'
    "horizon_hours = [23, 24, 25]\n"
    'grain = ["county", "is_business", "product_type", "is_consumption"]\n'
    'feature_cutoff = "DATA_BLOCK_ID_AT_OR_BEFORE_FORECAST_BLOCK"\n'
    'block_per_source = "VERIFIED_PER_FILE"\n'
    'day_d_plus_1 = "NEVER_OBSERVED"\n'
    'late_feature = "FAILS_AS_OF_REPLAY"\n'
)
MISSING = DECLARED.replace('late_feature = "FAILS_AS_OF_REPLAY"\n', "")
WRONG = DECLARED.replace("horizon_hours = [23, 24, 25]", 'horizon_hours = "twenty-four"')
BREACHES = [
    pytest.param(
        '"11:00_EUROPE_TALLINN_ON_DAY_D"',
        '"18:00_UTC"',
        "the forecast is made at 11:00 Europe/Tallinn on day D",
        id="time",
    ),
    pytest.param(
        '"ONCE_PER_DATA_BLOCK_ID"',
        '"HOURLY"',
        "one forecast is issued per data_block_id",
        id="issued",
    ),
    pytest.param(
        '"EVERY_TARGET_HOUR_OF_LOCAL_DAY_D_PLUS_1"',
        '"FIRST_12_HOURS"',
        "the forecast covers every target hour of local day D+1",
        id="horizon",
    ),
    pytest.param(
        "horizon_hours = [23, 24, 25]",
        "horizon_hours = [24]",
        "day D+1 has 23, 24 or 25 hours across DST",
        id="hours",
    ),
    pytest.param(
        'grain = ["county", "is_business", "product_type", "is_consumption"]',
        'grain = ["county"]',
        "the grain is county, is_business, product_type, is_consumption",
        id="grain",
    ),
    pytest.param(
        '"DATA_BLOCK_ID_AT_OR_BEFORE_FORECAST_BLOCK"',
        '"LATEST_AVAILABLE"',
        "features use only blocks at or before the forecast's block",
        id="cutoff",
    ),
    pytest.param(
        '"VERIFIED_PER_FILE"',
        '"ASSUMED"',
        "the data_block_id is verified for each source file",
        id="block",
    ),
    pytest.param(
        '"NEVER_OBSERVED"',
        '"OBSERVED"',
        "no day D+1 observation is used as a feature",
        id="no-future",
    ),
    pytest.param(
        '"FAILS_AS_OF_REPLAY"',
        '"IGNORED"',
        "a late feature fails the as-of replay",
        id="late",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = forecast_eligibility.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ml_001_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.11: the gate exits non-zero when features could come from the latest available block."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"DATA_BLOCK_ID_AT_OR_BEFORE_FORECAST_BLOCK"', '"LATEST_AVAILABLE"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "features use only blocks at or before the forecast's block" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ml_001_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """E.11: every rule of runs.forecast_eligibility fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_forecast_eligibility_gate_runs_in_ci() -> None:
    """E.11: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_eligibility_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """E.11: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
