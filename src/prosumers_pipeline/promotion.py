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


class Aliases(Protocol):
    """The part of mlflow.MlflowClient that moves a registered model's alias."""

    def set_registered_model_alias(self, name: str, alias: str, version: str) -> object: ...


def promote(aliases: Aliases, challenger: Candidate, champion: Candidate | None) -> bool:
    """Move the champion alias to the challenger when it wins on validation MAE."""
    if champion is not None and challenger.validation_mae >= champion.validation_mae:
        return False
    aliases.set_registered_model_alias(NAME, CHAMPION, str(challenger.version))
    return True
