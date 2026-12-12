# src/prosumers_pipeline/scoring/model.py
"""The daily job's model task (F.215): the champion the score task loads exists before it runs.

The baseline contracts/model.toml names, SEASONAL_NAIVE_LATEST_ELIGIBLE_DAY, forecasts each target
hour with its value on the latest eligible day, which the features stage writes as target_lag_2d.
When the run's registered model holds no champion alias, the baseline is logged as a pyfunc whose
signature is that one input, registered under the run's Unity Catalog name, tagged BASELINE and
made champion: the first version registered becomes champion (E.5). A champion already held is
kept, so only promotion moves it later. Any registry error other than an absent alias is raised.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

import mlflow
from mlflow.exceptions import MlflowException
from mlflow.models import ModelSignature
from mlflow.pyfunc.model import PythonModel
from mlflow.types import ColSpec, Schema

from prosumers_pipeline.baseline import NAME, TAG
from prosumers_pipeline.promotion import CHAMPION
from prosumers_pipeline.runtime import log, settings

INPUT = "target_lag_2d"
SIGNATURE = ModelSignature(
    inputs=Schema([ColSpec("double", INPUT)]), outputs=Schema([ColSpec("double")])
)
# The error code the registry answers with when the alias, or the model itself, does not exist.
ABSENT = "RESOURCE_DOES_NOT_EXIST"
EXPERIMENTS = "/Shared"


class _Columns(Protocol):
    """The scoring input as the baseline reads it: one column by name."""

    def __getitem__(self, name: str, /) -> object: ...


class SeasonalNaive(PythonModel):
    """The baseline: each target hour forecast as its value on the latest eligible day."""

    def predict(
        self, context: object, model_input: _Columns, params: dict[str, object] | None = None
    ) -> object:
        return model_input[INPUT]


class Registry(Protocol):
    """The part of mlflow.MlflowClient the model task uses."""

    def get_model_version_by_alias(self, name: str, alias: str) -> object: ...

    def set_registered_model_tag(self, name: str, key: str, value: str) -> object: ...

    def set_model_version_tag(self, name: str, version: str, key: str, value: str) -> object: ...

    def set_registered_model_alias(self, name: str, alias: str, version: str) -> object: ...


def ensure_champion(registry: Registry, full: str, publish: Callable[[], str]) -> str | None:
    """Keep a held champion (None); otherwise publish the baseline and make it champion."""
    try:
        registry.get_model_version_by_alias(full, CHAMPION)
    except MlflowException as error:
        if error.error_code != ABSENT:
            raise
    else:
        return None
    version = publish()
    registry.set_registered_model_tag(full, TAG, "true")
    registry.set_model_version_tag(full, version, TAG, "true")
    registry.set_registered_model_alias(full, CHAMPION, version)
    return version


def _publisher(full: str) -> Callable[[], str]:
    """Log the baseline in the run's experiment and register it under full; return its version."""

    def publish() -> str:
        mlflow.set_experiment(f"{EXPERIMENTS}/{full}")
        with mlflow.start_run():
            logged = mlflow.pyfunc.log_model(
                name="model", python_model=SeasonalNaive(), signature=SIGNATURE, pip_requirements=[]
            )
        return str(mlflow.register_model(logged.model_uri, full).version)

    return publish


def main() -> None:
    """Run the model task of the daily job: a champion is held before score loads it."""
    known = settings()
    mlflow.set_tracking_uri("databricks")
    mlflow.set_registry_uri("databricks-uc")
    full = known.names.model(NAME)
    added = ensure_champion(mlflow.MlflowClient(), full, _publisher(full))
    held = "kept" if added is None else f"is the baseline, version {added}"
    log(f"model: the champion of {full} {held}")
