# tests/test_model_contract.py
"""The model contract is leakage-safe and agrees with the enforced ML contracts (E.8)."""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _text(name: str) -> str:
    return (ROOT / "contracts" / name).read_text(encoding="utf-8")


def test_no_feature_is_later_than_the_forecast_time() -> None:
    """E.8: every feature reads blocks at or before the forecast's block, at its 11:00 cutoff."""
    model = tomllib.loads(_text("model.toml"))
    eligibility = tomllib.loads(_text("forecast-eligibility.toml"))
    late = [feature["name"] for feature in model["features"] if feature["block_offset"] > 0]
    assert model["features"], "the model declares no feature"
    assert late == [], late
    assert model["feature_cutoff"] == eligibility["feature_cutoff"]
    assert model["forecast_time"] == eligibility["forecast_time"]
    assert model["horizon"] == eligibility["horizon"]


def test_the_model_agrees_with_the_split_and_reproducibility_contracts() -> None:
    """E.8: the split, baseline and carried run identity are the ones ML-003 and ML-004 hold."""
    model = tomllib.loads(_text("model.toml"))
    split = tomllib.loads(_text("temporal-split.toml"))
    logged = set(tomllib.loads(_text("model-reproducibility.toml"))["logged"])
    assert model["split"] == split["split"]
    assert model["validation_weeks"] == split["validation_weeks"]
    assert model["test_weeks"] == split["test_weeks"]
    assert model["baseline"] == split["baseline"]
    assert set(model["results_carry"]) <= logged, model["results_carry"]
