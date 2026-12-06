# src/prosumers_pipeline/promotion.py
"""E.5: the champion alias moves only to a challenger that beats it on validation MAE.

Validation picks the model; the test split is held out to report it. So a challenger that is
better on test but worse on validation is not promoted, and a tie keeps the champion. The first
version registered becomes champion. promote() is handed the part of mlflow.MlflowClient it
uses, as baseline.register() is.
"""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from prosumers_pipeline.baseline import NAME

CHAMPION = "champion"


class Candidate(BaseModel):
    """A registered version with the metrics its training run logged."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: int = Field(ge=1)
    validation_mae: float = Field(ge=0)
    test_mae: float = Field(ge=0)


class ModelCard(BaseModel):
    """E.10: one registered version's card, holding the sections contracts/model-card.toml names.

    Approved when it names its approver, a role; a card read back without one is not approved.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: int = Field(ge=1)
    intended_use: str = Field(min_length=1)
    training_data: str = Field(min_length=1)
    feature_table_version: str = Field(min_length=1)
    mae_overall: float = Field(ge=0)
    mae_by_county: dict[str, float] = Field(min_length=1)
    mae_by_segment: dict[str, float] = Field(min_length=1)
    limitations: str = Field(min_length=1)
    approver: str | None = Field(default=None, min_length=1)


class Aliases(Protocol):
    """The part of mlflow.MlflowClient that moves a registered model's alias."""

    def set_registered_model_alias(self, name: str, alias: str, version: str) -> object: ...


def promote(
    aliases: Aliases,
    challenger: Candidate,
    champion: Candidate | None,
    card: ModelCard | None,
) -> bool:
    """Move the champion alias to an approved, carded challenger that wins on validation MAE."""
    if card is None or card.version != challenger.version or card.approver is None:
        return False
    if champion is not None and challenger.validation_mae >= champion.validation_mae:
        return False
    aliases.set_registered_model_alias(NAME, CHAMPION, str(challenger.version))
    return True
