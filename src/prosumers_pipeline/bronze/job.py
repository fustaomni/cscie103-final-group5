# src/prosumers_pipeline/bronze/job.py
"""The daily job's admit_files task: the bronze stream of each of the 7 sources (B.3).

Each source has its own landing folder, its own bronze table and its own checkpoint. A file
that brings rows is checked against the manifests the task is given before anything of its
batch is appended (bronze/stream.py).
"""

from __future__ import annotations

from prosumers_pipeline.bronze.stream import listed_files, run_bronze_stream
from prosumers_pipeline.runtime import checkpoint, log, session, settings
from prosumers_pipeline.sources import SOURCES


def main() -> None:
    """Run the bronze layer of the daily job."""
    spark, known = session(), settings()
    listed = listed_files(known.manifests)
    checkpoint(known, "bronze", "before")
    for source in SOURCES:
        table = known.names.table(source.bronze)
        run_bronze_stream(
            spark,
            source,
            landing=f"{known.landing}/{source.name}",
            table=table,
            checkpoint=f"{known.checkpoints}/bronze_{source.name}",
            listed=listed,
            auto_loader=known.auto_loader,
        )
        log(f"{source.bronze}: {spark.table(table).count()} rows")
    checkpoint(known, "bronze", "after")
