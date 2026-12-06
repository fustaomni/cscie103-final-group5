# tests/test_features.py
"""Every basic feature is what its source knew at the forecast's cutoff block, never later (E.2).

The proof follows contracts/as-of-features.toml: a value of 100 in block 12 is corrected to 120
in block 15. A forecast at block 12 sees 100 and one at block 15 sees 120, for every feature a
source carries; a key whose newest block disagrees with itself is refused, not picked from.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from lakehouse import append_bronze, sample, schema, session
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.features.as_of import (
    CALENDAR,
    SOURCED,
    VALUE,
    AsOfConflictError,
    as_of,
    feature_values,
)
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.sources import TRAIN

ROOT = Path(__file__).resolve().parent.parent
FORECAST = 12
CORRECTED = 15


def _values(spark: SparkSession, names: Names, name: str, cutoff: int) -> list[float]:
    """The values one feature has at the cutoff block."""
    return [row[VALUE] for row in feature_values(spark, names, name, cutoff).collect()]


def _declared(document: object) -> list[str]:
    """The names of the features contracts/model.toml declares, wherever its table puts them."""
    if isinstance(document, dict):
        found = document.get("features")
        if isinstance(found, list) and all(isinstance(one, dict) for one in found):
            return [one["name"] for one in found]
        return [name for value in document.values() for name in _declared(value)]
    return []


def test_every_declared_feature_has_one_way_to_be_built() -> None:
    """E.2: each feature model.toml declares is read from a source or computed from the hour."""
    model = tomllib.loads((ROOT / "contracts" / "model.toml").read_text(encoding="utf-8"))
    declared = _declared(model)
    built = {*SOURCED, *CALENDAR}
    assert sorted(nonempty(declared)) == sorted(built), (declared, sorted(built))
    assert not set(SOURCED) & set(CALENDAR)


@pytest.mark.spark
def test_every_feature_is_known_at_its_forecast_time() -> None:
    """E.2: at block 12 every sourced feature is 100; only from block 15 is it the 120."""
    spark = session()
    sources = {feature.source.name: feature.source for feature in SOURCED.values()}
    with schema(spark) as names:
        for source in nonempty(list(sources.values())):
            table = names.table(source.bronze)
            for block, value in nonempty([(FORECAST, 100.0), (CORRECTED, 120.0)]):
                append_bronze(spark, source, table, [sample(source, 1, block=block, value=value)])
        for name in nonempty(sorted(SOURCED)):
            seen = [_values(spark, names, name, cutoff) for cutoff in (FORECAST - 1, FORECAST)]
            seen.append(_values(spark, names, name, CORRECTED))
            assert seen == [[], [100.0], [120.0]], name


@pytest.mark.spark
def test_a_key_that_disagrees_within_its_newest_block_is_refused() -> None:
    """E.2: two targets for one key in one block leave no winner, so the read is refused."""
    spark = session()
    with schema(spark) as names:
        table = names.table(TRAIN.bronze)
        rows = [sample(TRAIN, 1, block=FORECAST, value=value) for value in (100.0, 120.0)]
        append_bronze(spark, TRAIN, table, rows)
        with pytest.raises(AsOfConflictError, match="train"):
            as_of(spark, table, TRAIN, FORECAST)
