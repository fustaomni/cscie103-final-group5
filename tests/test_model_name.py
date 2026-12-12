# tests/test_model_name.py
"""F.214: the score task loads the champion by the run's Unity Catalog name.

Unity Catalog registers a model as catalog.schema.model. Looked up by the bare name, the champion
resolves in the workspace's default catalog and schema, where prod found nothing
(RESOURCE_DOES_NOT_EXIST: workspace.default.prosumers_baseline).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

import pytest
from pyspark.sql import SparkSession

from prosumers_pipeline.runtime import Names
from prosumers_pipeline.scoring import job

FULL = "c.s.prosumers_baseline"
URI = f"models:/{FULL}@champion"


def test_a_run_names_its_model_by_catalog_and_schema() -> None:
    """The model of a run is catalog.schema.name, unquoted, as Unity Catalog names it."""
    assert Names("c", "s").model("prosumers_baseline") == FULL


def test_the_champion_is_loaded_by_the_runs_full_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """The alias, the model and the scoring UDF are each read under the three-level name."""
    seen: list[tuple[str, str]] = []

    class _Client:
        def get_model_version_by_alias(self, name: str, alias: str) -> object:
            seen.append(("alias", f"{name}@{alias}"))
            return SimpleNamespace(version="1", run_id="run-1")

    def load(uri: str) -> object:
        seen.append(("load", uri))
        inputs = SimpleNamespace(input_names=lambda: ["target_lag_2d"])
        return SimpleNamespace(signature=SimpleNamespace(inputs=inputs))

    def udf(spark: object, uri: str, result_type: str) -> object:
        seen.append(("udf", uri))
        return lambda column: column

    monkeypatch.setattr(job, "MlflowClient", _Client)
    monkeypatch.setattr(job, "MlflowModel", SimpleNamespace(load=load))
    monkeypatch.setattr(job, "spark_udf", udf)
    chosen = job.champion(cast(SparkSession, object()), Names("c", "s"))
    assert seen == [("alias", f"{FULL}@champion"), ("load", URI), ("udf", URI)], seen
    assert (chosen.inputs, chosen.version, chosen.run_id) == (("target_lag_2d",), "1", "run-1")
