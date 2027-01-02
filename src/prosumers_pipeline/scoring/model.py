# src/prosumers_pipeline/scoring/model.py
"""The daily job's model task (F.215): the champion the score task loads exists before it runs.

The baseline contracts/model.toml names, SEASONAL_NAIVE_LATEST_ELIGIBLE_DAY, forecasts each target
hour with its value on the latest eligible day, which the features stage writes as target_lag_2d.
When the run's registered model holds no champion alias, the baseline is logged as a pyfunc whose
signature is that one input, registered under the run's Unity Catalog name, tagged BASELINE and
made champion: the first version registered becomes champion (E.5). A champion already held is
kept, so only promotion moves it later. Any registry error other than an absent alias is raised.
F.296: a held champion is kept only while its run holds the record log_run writes (LOGGED_TAGS and
the test MAE). The first champion was registered before E.35 logged that record, so its run holds no
split and the backtest can read no window from it; such a champion is published again through the
logged path as a new version and the alias moves to it. Versions are immutable, so the old run is
never tagged after the fact. promote() moves the alias only to a candidate its training run logged,
so a champion without its record can only be that first baseline.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from importlib.metadata import version as installed
from typing import Protocol

import mlflow
from delta.tables import DeltaTable
from mlflow.exceptions import MlflowException
from mlflow.models import ModelSignature
from mlflow.pyfunc.model import PythonModel
from mlflow.types import ColSpec, Schema
from pydantic import BaseModel, ConfigDict
from pyspark.sql import SparkSession, functions

from prosumers_pipeline.baseline import NAME, TAG
from prosumers_pipeline.promotion import CHAMPION
from prosumers_pipeline.runtime import Settings, log, session, settings
from prosumers_pipeline.sources import TRAIN
from prosumers_pipeline.training import MAE, ReproducibilityRecord, Tracker, log_run

INPUT = "target_lag_2d"
SIGNATURE = ModelSignature(
    inputs=Schema([ColSpec("double", INPUT)]), outputs=Schema([ColSpec("double")])
)
# The error code the registry answers with when the alias, or the model itself, does not exist.
ABSENT = "RESOURCE_DOES_NOT_EXIST"
EXPERIMENTS = "/Shared"
# The split and baseline contracts/model.toml declares (ML-003); a proof holds them equal.
BASELINE = "SEASONAL_NAIVE_LATEST_ELIGIBLE_DAY"
TEST_WEEKS = 8
VALIDATION_WEEKS = 4
# A forecast unit of silver train: the grain without its hour.
UNIT = ("county", "is_business", "product_type", "is_consumption")
# E.35: the baseline's MAE beside the model's, and what a run holds before a version registers.
BASELINE_MAE = "baseline_test_mae"
# F.296: split.validation_end too, since the backtest reads the window from both split tags.
LOGGED_TAGS = ("git_commit", "feature_table_version", "split.validation_end", "split.test_end")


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

    def get_run(self, run_id: str) -> _Run: ...


class HeldChampion(BaseModel):
    """F.296: the version the champion alias points at, as the registry answers it."""

    model_config = ConfigDict(frozen=True, from_attributes=True, extra="ignore")

    run_id: str | None = None


def _logged(reader: RunReader, held: object) -> bool:
    """Whether the held version's run holds the record log_run writes (F.296)."""
    run_id = HeldChampion.model_validate(held, from_attributes=True).run_id
    return run_id is not None and not _missing(reader, run_id)


def ensure_champion(registry: Registry, full: str, publish: Callable[[], str]) -> str | None:
    """Keep a logged held champion (None); otherwise publish the baseline and make it champion."""
    try:
        held = registry.get_model_version_by_alias(full, CHAMPION)
    except MlflowException as error:
        if error.error_code != ABSENT:
            raise
    else:
        if _logged(registry, held):
            return None
    version = publish()
    registry.set_registered_model_tag(full, TAG, "true")
    registry.set_model_version_tag(full, version, TAG, "true")
    registry.set_registered_model_alias(full, CHAMPION, version)
    return version


class _RunData(Protocol):
    @property
    def tags(self) -> dict[str, str]: ...

    @property
    def metrics(self) -> dict[str, float]: ...


class _Run(Protocol):
    @property
    def data(self) -> _RunData: ...


class RunReader(Protocol):
    """The part of mlflow.MlflowClient that reads a run back."""

    def get_run(self, run_id: str) -> _Run: ...


class UnloggedRunError(RuntimeError):
    """A version would register from a run that holds no logged record (E.35)."""


def _missing(reader: RunReader, run_id: str) -> list[str]:
    """What of the record log_run writes the run lacks: LOGGED_TAGS, then the test MAE."""
    data = reader.get_run(run_id).data
    missing = [tag for tag in LOGGED_TAGS if tag not in data.tags]
    if MAE not in data.metrics:
        missing.append(MAE)
    return missing


def register_logged(reader: RunReader, run_id: str, register: Callable[[], str]) -> str:
    """Register only from a run holding its reproducibility tags and test MAE; refuse any other."""
    missing = _missing(reader, run_id)
    if missing:
        raise UnloggedRunError(f"run {run_id} lacks {missing}, so no version registers from it")
    return register()


def log_measured(tracker: Tracker, run_id: str, record: ReproducibilityRecord, mae: float) -> None:
    """Log the run through training.log_run, and the target_lag_2d baseline's MAE beside it."""
    log_run(tracker, run_id, record, mae)
    tracker.log_metric(run_id, BASELINE_MAE, mae)


def measure(spark: SparkSession, known: Settings) -> tuple[ReproducibilityRecord, float]:
    """The baseline's MAE over the last TEST_WEEKS of silver train, and the record reproducing it.

    The baseline forecasts each target hour with the same unit's value two days earlier
    (target_lag_2d), so its error is measured on silver train alone, each row paired with the
    row 48 hours before it.
    """
    train = known.names.table(TRAIN.silver)
    rows = (
        spark.table(train)
        .where(functions.col("target").isNotNull())
        .select(*UNIT, "datetime", "target")
    )
    end = rows.agg(functions.max("datetime").cast("date").alias("test_end")).first()
    if end is None or end["test_end"] is None:
        raise ValueError(f"{train} holds no target, so the baseline cannot be measured")
    test_end: date = end["test_end"]
    validation_end = test_end - timedelta(weeks=TEST_WEEKS)
    earlier = rows.select(
        *UNIT,
        (functions.col("datetime") + functions.expr("INTERVAL 2 DAYS")).alias("datetime"),
        functions.col("target").alias("earlier"),
    )
    scored = (
        rows.where(functions.col("datetime") > functions.lit(validation_end).cast("timestamp_ntz"))
        .join(earlier, [*UNIT, "datetime"])
        .select(functions.abs(functions.col("target") - functions.col("earlier")).alias("error"))
        .agg(functions.avg("error").alias("mae"))
        .first()
    )
    if scored is None or scored["mae"] is None:
        raise ValueError(f"{train} holds no pair two days apart in its last {TEST_WEEKS} weeks")
    history = DeltaTable.forName(spark, train).history(1).first()
    record = ReproducibilityRecord(
        git_commit=known.git_commit,
        feature_table_version=0 if history is None else int(history["version"]),
        train_end=validation_end - timedelta(weeks=VALIDATION_WEEKS),
        validation_end=validation_end,
        test_end=test_end,
        parameters={
            "baseline": BASELINE,
            "test_weeks": str(TEST_WEEKS),
            "validation_weeks": str(VALIDATION_WEEKS),
        },
        packages={"mlflow": installed("mlflow")},
    )
    return record, float(scored["mae"])


def _publisher(full: str, known: Settings) -> Callable[[], str]:
    """Log the baseline and its measured run, then register it under full; return its version."""

    def publish() -> str:
        mlflow.set_experiment(f"{EXPERIMENTS}/{full}")
        client = mlflow.MlflowClient()
        with mlflow.start_run() as run:
            logged = mlflow.pyfunc.log_model(
                name="model", python_model=SeasonalNaive(), signature=SIGNATURE, pip_requirements=[]
            )
            record, mae = measure(session(), known)
            log_measured(client, run.info.run_id, record, mae)
        return register_logged(
            client,
            run.info.run_id,
            lambda: str(mlflow.register_model(logged.model_uri, full).version),
        )

    return publish


def main() -> None:
    """Run the model task of the daily job: a champion is held before score loads it."""
    known = settings()
    mlflow.set_tracking_uri("databricks")
    mlflow.set_registry_uri("databricks-uc")
    full = known.names.model(NAME)
    added = ensure_champion(mlflow.MlflowClient(), full, _publisher(full, known))
    held = "kept" if added is None else f"is the baseline, version {added}"
    log(f"model: the champion of {full} {held}")
