# src/prosumers_pipeline/runtime.py
"""What every entry point of the pipeline reads before it does its work.

Each entry point takes its catalog and schema as --catalog=... and --schema=.... Nothing in
the package writes a catalog or a schema name: every table name and every volume path is
built here from those two values.

resources/daily_job.yml declares catalog and schema as parameters of the job and gives its
tasks no parameters of their own. Whether a task started that way receives the two values
has not been run. The parameters of each task, and the checkpoints volume the two streams
write to, are not declared in resources/ yet: that wiring is a later change.

The three group names are parameters as well. Their defaults are the plan's account groups.
A run that passes other names is a stand-in run: the same statements, issued for other groups.
"""

from __future__ import annotations

import argparse
import re
from collections.abc import Sequence
from dataclasses import dataclass

from pyspark.sql import SparkSession

HARJU_READERS = "harju_readers"
OTHER_COUNTIES_READERS = "other_counties_readers"
PIPELINE_OPERATORS = "pipeline_operators"
# A path that starts like a URI: file:/..., dbfs:/..., s3://...
_SCHEME = re.compile(r"\s*[A-Za-z][A-Za-z0-9+.-]+:/")


@dataclass(frozen=True)
class Names:
    """The catalog and schema of one run. A local run has a schema and no catalog."""

    catalog: str | None
    schema: str

    def table(self, name: str) -> str:
        """The quoted, fully qualified name of a table of this run."""
        parts = (self.catalog, self.schema, name) if self.catalog else (self.schema, name)
        return ".".join(f"`{part}`" for part in parts)

    def volume(self, name: str) -> str:
        """The path of a volume of this run's schema."""
        return f"/Volumes/{self.catalog}/{self.schema}/{name}"


@dataclass(frozen=True)
class Groups:
    """The three groups the row filter names."""

    harju: str = HARJU_READERS
    other: str = OTHER_COUNTIES_READERS
    operators: str = PIPELINE_OPERATORS

    @property
    def readers(self) -> tuple[str, str]:
        """The two reader groups, Harju's first."""
        return (self.harju, self.other)


@dataclass(frozen=True)
class Settings:
    """Everything a task is told from outside."""

    names: Names
    landing: str
    checkpoints: str
    county_map: str
    manifests: tuple[str, ...]
    groups: Groups
    auto_loader: bool
    run_id: str


def settings(argv: Sequence[str] | None = None) -> Settings:
    """The settings of this task, read from its keyword arguments.

    An argument this function does not know is left alone: the job may pass a task more than
    the package reads.
    """
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--schema", required=True)
    parser.add_argument("--landing")
    parser.add_argument("--checkpoints")
    parser.add_argument("--county_map")
    parser.add_argument("--manifest", action="append", default=[])
    parser.add_argument("--harju_group", default=HARJU_READERS)
    parser.add_argument("--other_group", default=OTHER_COUNTIES_READERS)
    parser.add_argument("--operators_group", default=PIPELINE_OPERATORS)
    parser.add_argument("--run_id", default="manual")
    parser.add_argument("--file_stream", choices=("auto_loader", "plain"), default="auto_loader")
    known, _ = parser.parse_known_args(argv)
    # The landing folder, the checkpoints, the county map and the manifests are opened as
    # files, so each is a plain path. One --manifest may carry several paths, separated by
    # commas: a wheel task's keyword arguments are a map, so the job can pass it only once.
    manifests = tuple(path for given in known.manifest for path in given.split(",") if path)
    for given in (known.landing, known.checkpoints, known.county_map, *manifests):
        if given and _SCHEME.match(given):
            parser.error(f"{given} carries a scheme; give the path as the driver opens it")
    defaults_needed = not (known.landing and known.checkpoints and known.county_map)
    if not known.catalog and defaults_needed:
        parser.error("without a catalog, --landing, --checkpoints and --county_map are required")
    names = Names(known.catalog or None, known.schema)
    raw = names.volume("raw")
    return Settings(
        names=names,
        landing=known.landing or f"{raw}/landing",
        checkpoints=known.checkpoints or names.volume("checkpoints"),
        county_map=known.county_map or f"{raw}/reference/county_id_to_name_map.json",
        manifests=manifests,
        groups=Groups(known.harju_group, known.other_group, known.operators_group),
        auto_loader=known.file_stream == "auto_loader",
        run_id=known.run_id,
    )


def session() -> SparkSession:
    """The Spark session of this task, with UTC as its time zone.

    UTC is set so that no function shifts an hour label (B3): the labels are TIMESTAMP_NTZ
    and nothing converts them.
    """
    spark = SparkSession.builder.getOrCreate()
    spark.conf.set("spark.sql.session.timeZone", "UTC")
    return spark


def log(message: str) -> None:
    """Write one line to the run log of the task."""
    print(message, flush=True)
