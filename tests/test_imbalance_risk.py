# tests/test_imbalance_risk.py
"""E.7: the imbalance risk is predicted production minus predicted consumption, by county-day.

County 0 forecasts 8 kWh of production and 3 of consumption on its target day, so it exports 5;
county 1 forecasts 1 and 4, so it imports 3; county 2 has production only, so it has no
imbalance to report and is left out rather than read as 7.
"""

from __future__ import annotations

from datetime import date, datetime

import lakehouse
import pytest
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.gold.imbalance import imbalance_risk

pytestmark = pytest.mark.spark

SCHEMA = "county INT, is_consumption BOOLEAN, datetime TIMESTAMP_NTZ, forecast_kwh DOUBLE"
TEN, ELEVEN = datetime(2024, 1, 2, 10), datetime(2024, 1, 2, 11)


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def test_the_imbalance_risk_is_predicted_production_minus_consumption(spark: SparkSession) -> None:
    """Production minus consumption per county-day; a one-sided county-day is left out."""
    rows = [
        (0, False, TEN, 5.0),
        (0, False, ELEVEN, 3.0),
        (0, True, TEN, 2.0),
        (0, True, ELEVEN, 1.0),
        (1, False, TEN, 1.0),
        (1, True, TEN, 4.0),
        (2, False, TEN, 7.0),
    ]
    risk = imbalance_risk(spark.createDataFrame(rows, SCHEMA)).collect()
    found = {(row["county"], row["target_date"], row["imbalance_kwh"]) for row in nonempty(risk)}
    assert found == {(0, date(2024, 1, 2), 5.0), (1, date(2024, 1, 2), -3.0)}, found
