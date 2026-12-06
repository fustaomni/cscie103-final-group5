# tests/test_model_card.py
"""E.10: the champion alias moves only to a version with an approved model card."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from prosumers_pipeline.baseline import NAME
from prosumers_pipeline.promotion import CHAMPION, Candidate, ModelCard, promote

ROOT = Path(__file__).resolve().parent.parent
HOLDER = Candidate(version=1, validation_mae=10.0, test_mae=12.0)
CHALLENGER = Candidate(version=2, validation_mae=9.0, test_mae=11.0)
ROLE = "data-scientist-scoring"


@dataclass
class _Aliases:
    """Records every alias move, standing in for mlflow.MlflowClient."""

    moves: list[tuple[str, str, str]] = field(default_factory=list)

    def set_registered_model_alias(self, name: str, alias: str, version: str) -> object:
        self.moves.append((name, alias, version))
        return None


def _card(version: int, approver: str | None) -> ModelCard:
    """A complete card for version, approved when it names an approver."""
    return ModelCard(
        version=version,
        intended_use="Next-day hourly energy per county and segment",
        training_data="silver train through the validation cutoff",
        feature_table_version="1",
        mae_overall=9.0,
        mae_by_county={"0": 9.0},
        mae_by_segment={"business": 9.0},
        limitations="Estonian prosumers only",
        approver=approver,
    )


def _moves(card: ModelCard | None) -> list[tuple[str, str, str]]:
    """The alias moves promote makes for a challenger that wins on validation MAE."""
    aliases = _Aliases()
    promote(aliases, CHALLENGER, HOLDER, card)
    return aliases.moves


def test_champion_moves_only_to_a_version_with_an_approved_card() -> None:
    """E.10: no card, an unapproved card or another version's card keeps the champion."""
    assert _moves(None) == []
    assert _moves(_card(2, None)) == []
    assert _moves(_card(1, ROLE)) == []
    assert _moves(_card(2, ROLE)) == [(NAME, CHAMPION, "2")]


def test_the_card_holds_every_section_the_contract_names() -> None:
    """E.10: contracts/model-card.toml and ModelCard name the same sections."""
    text = (ROOT / "contracts" / "model-card.toml").read_text(encoding="utf-8")
    declared = set(tomllib.loads(text)["sections"])
    assert declared == set(ModelCard.model_fields) - {"version"}, declared
