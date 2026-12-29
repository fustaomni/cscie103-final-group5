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
# FAULT INJECTION (F.162): the writes contracts/retry-recovery.toml declares, each injectable before
# and after it. tests/test_fault_injection.py holds these equal to the contract, which the wheel
# does not carry. A point fires only while the run has not been repaired, so a repair passes it.
WRITES = ("bronze", "silver", "gold", "predictions", "run_record")
MOMENTS = ("before", "after")
INJECTION_POINTS = tuple(f"{write}:{moment}" for write in WRITES for moment in MOMENTS)
NO_FAULT = ""
# A path that starts like a URI: file:/..., dbfs:/..., s3://...
_SCHEME = re.compile(r"\s*[A-Za-z][A-Za-z0-9+.-]+:/")


class InjectedFailureError(RuntimeError):
    """The failure a run was asked to inject at one write, before the run's first repair."""


@dataclass(frozen=True)
class Names:
    """The catalog and schema of one run. A local run has a schema and no catalog."""

    catalog: str | None
    schema: str

    def table(self, name: str) -> str:
        """The quoted, fully qualified name of a table of this run."""
        parts = (self.catalog, self.schema, name) if self.catalog else (self.schema, name)
        return ".".join(f"`{part}`" for part in parts)

    def model(self, name: str) -> str:
        """The unquoted three-level name of a registered model of this run (F.214).

        Unity Catalog registers a model as catalog.schema.model; a bare name would resolve in the
        workspace's default catalog and schema instead of this run's.
        """
        parts = (self.catalog, self.schema, name) if self.catalog else (self.schema, name)
        return ".".join(parts)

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
    inject_failure: str = NO_FAULT
    repair_count: int = 0
    # E.35: the commit the bundle was deployed from; empty when a task is run by hand.
    git_commit: str = ""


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
    parser.add_argument("--inject_failure", choices=(NO_FAULT, *INJECTION_POINTS), default=NO_FAULT)
    parser.add_argument("--repair_count", type=int, default=0)
    parser.add_argument("--git_commit", default="")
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
        inject_failure=known.inject_failure,
        repair_count=known.repair_count,
        git_commit=known.git_commit,
    )


def checkpoint(known: Settings, write: str, moment: str) -> None:
    """Fail at this write when the run was asked to and has not been repaired yet (F.162).

    A point contracts/retry-recovery.toml does not declare is a wiring error, refused at once.
    """
    point = f"{write}:{moment}"
    if point not in INJECTION_POINTS:
        raise ValueError(f"{point} is not an injection point retry-recovery.toml declares")
    if known.inject_failure == point and known.repair_count == 0:
        raise InjectedFailureError(f"injected failure {point}, before the run's first repair")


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
