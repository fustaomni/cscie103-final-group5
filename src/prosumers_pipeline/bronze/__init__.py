# src/prosumers_pipeline/bronze/__init__.py
"""Bronze: staged source files admitted as Delta rows that carry their lineage (A.15)."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class StagedFile:
    """One staged source file: its path, its modification time and its rows."""

    path: str
    modified_at: datetime
    rows: Sequence[Mapping[str, str]]


@dataclass(frozen=True)
class BronzeRow:
    """One admitted row, with the lineage that traces it to one file and one run."""

    values: Mapping[str, str]
    source_file: str
    source_modified_at: datetime
    loaded_at: datetime
    source_sha256: str = ""
    rescued_data: Mapping[str, str] | None = None


# THE SEVEN ENEFIT SOURCES (B.3). Each staged file lands in its own bronze table, named for the
# file; every row carries the file, its SHA-256 and the load time; a row off its declared types
# is kept whole in rescued_data, never dropped, so bronze rows equal the admitted file's rows.
SOURCES: Mapping[str, str] = {
    "train.csv": "bronze_train",
    "client.csv": "bronze_client",
    "electricity_prices.csv": "bronze_electricity_prices",
    "gas_prices.csv": "bronze_gas_prices",
    "forecast_weather.csv": "bronze_forecast_weather",
    "historical_weather.csv": "bronze_historical_weather",
    "weather_station_to_county_mapping.csv": "bronze_weather_station_to_county_mapping",
}
PARSERS: Mapping[str, Callable[[str], object]] = {"INT": int, "BIGINT": int, "DOUBLE": float}


@dataclass(frozen=True)
class SourceFile:
    """One staged Enefit file, its content digest and its declared column types."""

    staged: StagedFile
    sha256: str
    columns: Mapping[str, str]


def table_for(path: str) -> str:
    """The bronze table a staged file lands in; a file that is not an Enefit source is refused."""
    name = path.rsplit("/", 1)[-1]
    if name not in SOURCES:
        raise ValueError(f"{name} is not one of the seven Enefit sources")
    return SOURCES[name]


def _parses(text: str, kind: str) -> bool:
    parser = PARSERS.get(kind)
    if not text or parser is None:
        return True
    try:
        parser(text)
    except ValueError:
        return False
    return True


def _conforms(raw: Mapping[str, str], columns: Mapping[str, str]) -> bool:
    known = set(raw) <= set(columns)
    return known and all(_parses(raw.get(name, ""), kind) for name, kind in columns.items())


def ingest(source: SourceFile, *, when: datetime) -> tuple[str, tuple[BronzeRow, ...]]:
    """The source's bronze table and rows, each loaded at `when`; a malformed row is rescued."""
    table = table_for(source.staged.path)
    rows: list[BronzeRow] = []
    for raw in source.staged.rows:
        malformed = not _conforms(raw, source.columns)
        rows.append(
            BronzeRow(
                values={} if malformed else dict(raw),
                source_file=source.staged.path,
                source_modified_at=source.staged.modified_at,
                loaded_at=when,
                source_sha256=source.sha256,
                rescued_data=dict(raw) if malformed else None,
            )
        )
    return table, tuple(rows)


def admit(staged: StagedFile, *, loaded_at: datetime) -> tuple[BronzeRow, ...]:
    """Every row of the staged file, each carrying its file, that file's time and the load time."""
    return tuple(
        BronzeRow(
            values=dict(row),
            source_file=staged.path,
            source_modified_at=staged.modified_at,
            loaded_at=loaded_at,
        )
        for row in staged.rows
    )


# APPEND-ONLY, TWICE OVER (B.13). The table property makes Delta itself reject an UPDATE or a
# DELETE on bronze, and refused() turns away the same rewrites before one is ever sent. A source
# correction therefore arrives as a new bronze row, and silver resolves which row wins.
APPEND_ONLY: Mapping[str, str] = {"delta.appendOnly": "true"}
REWRITES: frozenset[str] = frozenset({"UPDATE", "DELETE", "MERGE", "TRUNCATE"})


class AppendOnlyError(ValueError):
    """A statement that would rewrite bronze rather than append to it."""


def refused(statement: str) -> str:
    """The statement unchanged when it only appends; a rewrite of bronze raises."""
    words = statement.split()
    verb = words[0].upper() if words else ""
    if verb in REWRITES:
        raise AppendOnlyError(f"bronze is append-only: {verb} is refused")
    return statement
