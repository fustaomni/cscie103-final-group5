# src/prosumers_pipeline/gold/job.py
"""The daily job's gold_merge task: the gold DDL, the fact MERGE and the dimensions (B.8).

The county names are read from county_id_to_name_map.json, which the task expects in the raw
volume at reference/county_id_to_name_map.json unless --county_map names another place. The
file is read before any row is written, so a missing map stops the task with no row of gold
changed and no table created.

Each read of silver train and of the two price tables that the task reaches requests the
version held by the manifest selected by the configured run_id in that namespace (INT-004).
The manifest is looked up by the settings' run_id after the county map is read and before
silver is read or a table is created, so a run whose lookup is refused stops with no row of
gold changed.
"""

from __future__ import annotations

from prosumers_pipeline.bronze.manifest import pinned
from prosumers_pipeline.gold.fact import county_names, merge_fact, write_dimensions
from prosumers_pipeline.gold.tables import create_gold, create_predictions
from prosumers_pipeline.gold.tags import apply_tags
from prosumers_pipeline.runtime import checkpoint, log, session, settings


def main() -> None:
    """Run the gold layer of the daily job."""
    spark, known = session(), settings()
    counties = county_names(known.county_map)
    versions = pinned(spark, known.names, known.run_id)
    create_gold(spark, known.names, keys=known.names.catalog is not None)
    create_predictions(spark, known.names)
    if known.names.catalog is not None:
        # GOVERNED TAGS WHERE THE CATALOG KEEPS THEM (D.11): a local Delta table carries none.
        apply_tags(spark, known.names)
    checkpoint(known, "gold", "before")
    counts = merge_fact(spark, known.names, known.run_id, versions)
    write_dimensions(spark, known.names, counties)
    checkpoint(known, "gold", "after")
    log(
        f"fact_energy_hourly: inserted {counts.inserted}, updated {counts.updated}, "
        f"deleted {counts.deleted}"
    )
