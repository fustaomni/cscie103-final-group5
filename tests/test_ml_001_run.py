# tests/test_ml_001_run.py
"""ML-001 is proven where the run executes (E.19).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point on a fixture tree and
reads both its exit code and the reason it announced, so a refusal is shown to come from the
ML-001 rule that fired, not from the run merely stopping.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import forecast_eligibility_run
from forecast_eligibility import DECLARATION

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


def _tree(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = forecast_eligibility_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_ml_001_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.19: a run whose features could observe day D+1 is refused, naming the rule."""
    code, said = _ran(_tree(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NEVER_OBSERVED"', '"OBSERVED"')
    code, said = _ran(_tree(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "no day D+1 observation is used as a feature" in said, said


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\\n", id="not-toml"),
    ],
)
def test_a_run_whose_eligibility_cannot_be_observed_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """E.19: a run that cannot read its eligibility declaration is refused, naming it."""
    code, said = _ran(_tree(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
