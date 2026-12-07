# src/prosumers_pipeline/scoring/job.py
"""The daily job's scoring task (A.14, E.6): the entry point the wheel's metadata names.

It loads the model the Champion alias names from the registry (ML-006), reads the features the
features task wrote (contracts/job-dag.toml: score reads features and writes predictions), and
writes one forecast per target hour through score.write_forecasts. The batch is the job run:
batch_id and origin_manifest_id are its run id, as the gold task's manifest id is.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import mlflow
import pandas as pd
from mlflow import MlflowClient
from mlflow.pyfunc import PyFuncModel

from prosumers_pipeline.baseline import NAME
from prosumers_pipeline.promotion import CHAMPION
from prosumers_pipeline.runtime import log, session, settings
from prosumers_pipeline.scoring.features import FEATURES
from prosumers_pipeline.scoring.score import Champion, SignatureError, forecasts, write_forecasts


@dataclass(frozen=True)
class _Registered:
    """A loaded pyfunc model, answering one float per input row whatever shape it returns."""

    model: PyFuncModel

    def predict(self, frame: pd.DataFrame) -> list[float]:
        answered = pd.DataFrame(self.model.predict(frame))
        return [float(value) for value in answered.iloc[:, 0]]


def champion() -> Champion:
    """The model the Champion alias names, its signature's inputs, version and training run."""
    held = MlflowClient().get_model_version_by_alias(NAME, CHAMPION)
    model = mlflow.pyfunc.load_model(f"models:/{NAME}@{CHAMPION}")
    schema = model.metadata.get_input_schema()
    if schema is None:
        raise SignatureError(f"{NAME}@{CHAMPION} carries no input signature to score against")
    inputs = tuple(schema.input_names())
    version, run_id = str(held.version), str(held.run_id)
    return Champion(model=_Registered(model), inputs=inputs, version=version, run_id=run_id)


def main() -> None:
    """Run the scoring layer of the daily job."""
    spark, known = session(), settings()
    chosen = champion()
    features = spark.table(known.names.table(FEATURES))
    scored = forecasts(
        features,
        chosen,
        batch_id=known.run_id,
        origin_manifest_id=known.run_id,
        accepted_at=datetime.now(UTC),
    )
    write_forecasts(spark, known.names, scored)
    log(f"predictions: batch {known.run_id} scored by {NAME} version {chosen.version}")
