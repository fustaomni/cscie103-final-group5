# src/prosumers_pipeline/gold/job.py
"""The daily job's gold_merge task: the gold DDL, the fact MERGE and the dimensions (B.8).

The county names are read from county_id_to_name_map.json, which the task expects in the raw
volume at reference/county_id_to_name_map.json unless --county_map names another place. The
file is read before any row is written, so a missing map stops the task with no row of gold
changed and no table created.

The task reads the latest silver. Reading the versions the batch manifest records for the
run is not built here: it comes with the manifest task.
"""

from __future__ import annotations

from prosumers_pipeline.gold.fact import county_names, merge_fact, write_dimensions
from prosumers_pipeline.gold.tables import create_gold, create_predictions
from prosumers_pipeline.gold.tags import apply_tags
from prosumers_pipeline.runtime import checkpoint, log, session, settings


def main() -> None:
    """Run the gold layer of the daily job."""
    spark, known = session(), settings()
    counties = county_names(known.county_map)
    create_gold(spark, known.names, keys=known.names.catalog is not None)
    create_predictions(spark, known.names)
    if known.names.catalog is not None:
        # GOVERNED TAGS WHERE THE CATALOG KEEPS THEM (D.11): a local Delta table carries none.
        apply_tags(spark, known.names)
    checkpoint(known, "gold", "before")
    counts = merge_fact(spark, known.names, known.run_id)
    write_dimensions(spark, known.names, counties)
    checkpoint(known, "gold", "after")
    log(
        f"fact_energy_hourly: inserted {counts.inserted}, updated {counts.updated}, "
        f"deleted {counts.deleted}"
    )
