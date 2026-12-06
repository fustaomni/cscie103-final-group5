# tests/test_promotion.py
"""E.5: the champion alias moves only on a validation-MAE win."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from pydantic import ValidationError

from prosumers_pipeline.baseline import NAME
from prosumers_pipeline.promotion import CHAMPION, Candidate, ModelCard, promote


@dataclass
class _Aliases:
    """Records every alias move, standing in for mlflow.MlflowClient."""

    moves: list[tuple[str, str, str]] = field(default_factory=list)

    def set_registered_model_alias(self, name: str, alias: str, version: str) -> object:
        self.moves.append((name, alias, version))
        return None


HOLDER = Candidate(version=1, validation_mae=10.0, test_mae=12.0)


def _approved(version: int) -> ModelCard:
    """An approved card for version, so each proof here judges only the MAE rule (E.10)."""
    return ModelCard(
        version=version,
        intended_use="Next-day hourly energy per county and segment",
        training_data="silver train through the validation cutoff",
        feature_table_version="1",
        mae_overall=9.0,
        mae_by_county={"0": 9.0},
        mae_by_segment={"business": 9.0},
        limitations="Estonian prosumers only",
        approver="data-scientist-model",
    )


def test_a_challenger_better_on_test_but_worse_on_validation_is_not_promoted() -> None:
    """E.5: the test split reports a model; it never picks one."""
    aliases = _Aliases()
    challenger = Candidate(version=2, validation_mae=11.0, test_mae=9.0)
    assert promote(aliases, challenger, HOLDER, _approved(challenger.version)) is False
    assert aliases.moves == [], aliases.moves


def test_a_challenger_better_on_validation_takes_the_champion_alias() -> None:
    """A validation win moves the alias even when the challenger is worse on test."""
    aliases = _Aliases()
    challenger = Candidate(version=2, validation_mae=9.0, test_mae=13.0)
    assert promote(aliases, challenger, HOLDER, _approved(challenger.version)) is True
    assert aliases.moves == [(NAME, CHAMPION, "2")], aliases.moves


def test_a_tie_on_validation_keeps_the_champion() -> None:
    """Only a strict improvement moves the alias."""
    aliases = _Aliases()
    challenger = Candidate(version=2, validation_mae=10.0, test_mae=1.0)
    assert promote(aliases, challenger, HOLDER, _approved(challenger.version)) is False
    assert aliases.moves == [], aliases.moves


def test_the_first_version_becomes_champion() -> None:
    """With no champion yet, the first candidate takes the alias."""
    aliases = _Aliases()
    assert promote(aliases, HOLDER, None, _approved(HOLDER.version)) is True
    assert aliases.moves == [(NAME, CHAMPION, "1")], aliases.moves


def test_a_negative_validation_mae_is_refused() -> None:
    """Metrics read back from the tracking server are checked where they enter."""
    with pytest.raises(ValidationError):
        Candidate.model_validate({"version": 2, "validation_mae": -1.0, "test_mae": 1.0})
