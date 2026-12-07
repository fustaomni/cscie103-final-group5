# tests/test_job_robustness.py
"""Check robustness proofs 5 and 6 at the job level (F.5).

The daily job's writes on the data layers run in order: bronze, silver, the fact and the
extension. A failure is injected before and after each of them, and the job is repaired by
running it again. Bronze is landed once, as admission admits a file once; every later write runs
again and must be idempotent. Each repaired run ends equal to a clean run, table for table and
hour for hour, and the totals reconcile from silver through the fact (OPS-004, F.35).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import lakehouse
import pytest
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.gold.extension import check_totals, merge_extension
from prosumers_pipeline.gold.fact import merge_fact
from prosumers_pipeline.gold.tables import EXTENSION, FACT
from prosumers_pipeline.runtime import Names
from prosumers_pipeline.silver.delta_stream import run_silver_stream
from prosumers_pipeline.sources import QUARANTINE, TRAIN

# These tests start a local Spark session and write Delta tables, which takes minutes. The
# default run leaves them out, as it leaves out the integration tests: uv run pytest -m spark
pytestmark = pytest.mark.spark

Stage = Callable[[], object]
State = tuple[tuple[int, ...], list[tuple[object, ...]]]
WRITES = ("bronze", "silver", "fact", "extension")
TABLES = (TRAIN.bronze, TRAIN.silver, QUARANTINE, FACT, EXTENSION)


class InjectedFailureError(RuntimeError):
    """The failure this test injects at one write."""


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    """The local Spark session the data-layer tests share."""
    return lakehouse.session()


def _stages(
    spark: SparkSession, names: Names, rows: list[dict[str, str]], checkpoint: str
) -> dict[str, Stage]:
    """Each write of the job on the data layers, by name."""
    return {
        "bronze": lambda: lakehouse.append_bronze(spark, TRAIN, names.table(TRAIN.bronze), rows),
        "silver": lambda: run_silver_stream(
            spark,
            TRAIN,
            bronze=names.table(TRAIN.bronze),
            silver=names.table(TRAIN.silver),
            quarantine=names.table(QUARANTINE),
            checkpoint=checkpoint,
        ),
        "fact": lambda: merge_fact(spark, names, "run"),
        "extension": lambda: merge_extension(spark, names),
    }


def _job(
    stages: dict[str, Stage],
    written: set[str],
    *,
    fail_at: str | None = None,
    after: bool = False,
) -> None:
    """Run the writes in order, failing before or after one of them when asked."""
    for name in WRITES:
        if name == "bronze" and name in written:
            continue
        if name == fail_at and not after:
            raise InjectedFailureError(f"before {name}")
        stages[name]()
        written.add(name)
        if name == fail_at and after:
            raise InjectedFailureError(f"after {name}")


def _state(spark: SparkSession, names: Names) -> State:
    """Every layer's row count and the fact's energy per hour."""
    counts = tuple(spark.table(names.table(table)).count() for table in TABLES)
    fact = spark.table(names.table(FACT)).orderBy("hour_local")
    energy = [tuple(row) for row in fact.select("hour_local", "energy_kwh").collect()]
    return counts, energy


def _reconciles(spark: SparkSession, names: Names) -> None:
    """The extension agrees with the fact, and the fact's energy totals silver's targets."""
    check_totals(spark, names)
    silver = spark.table(names.table(TRAIN.silver)).agg({"target": "sum"}).collect()[0][0]
    fact = spark.table(names.table(FACT)).agg({"energy_kwh": "sum"}).collect()[0][0]
    assert silver == pytest.approx(fact), (silver, fact)


def test_a_repaired_run_ends_equal_to_a_clean_run(spark: SparkSession, tmp_path: Path) -> None:
    """A failure before and after each write, then a rerun, ends equal to a clean run."""
    rows = [lakehouse.sample(TRAIN, n, block=1, value=10.0 + n) for n in range(3)]
    with lakehouse.schema(spark) as names:
        lakehouse.prepare_gold(spark, names)
        _job(_stages(spark, names, rows, str(tmp_path / "clean")), set())
        clean = _state(spark, names)
        _reconciles(spark, names)
    assert clean[0][1:2] == (3,) and len(clean[1]) == 3, clean
    repaired: list[tuple[str, bool]] = []
    for fail_at in nonempty(WRITES):
        for after in (False, True):
            with lakehouse.schema(spark) as names:
                lakehouse.prepare_gold(spark, names)
                checkpoint = str(tmp_path / f"{fail_at}-{'after' if after else 'before'}")
                stages = _stages(spark, names, rows, checkpoint)
                written: set[str] = set()
                with pytest.raises(InjectedFailureError):
                    _job(stages, written, fail_at=fail_at, after=after)
                _job(stages, written)
                assert _state(spark, names) == clean, (fail_at, after)
                _reconciles(spark, names)
            repaired.append((fail_at, after))
    assert len(nonempty(repaired)) == 2 * len(WRITES), repaired
