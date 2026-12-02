# scripts/profile_source_csv.py
"""Profile one of the six Enefit CSVs covered by C.3."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import tomllib
from collections import Counter
from pathlib import Path
from sys import intern

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "contracts" / "source-manifest.toml"
KEYS = {
    "client": ("county", "is_business", "product_type", "date"),
    "electricity_prices": ("forecast_date",),
    "gas_prices": ("forecast_date",),
    "forecast_weather": ("latitude", "longitude", "origin_datetime", "hours_ahead"),
    "historical_weather": ("latitude", "longitude", "datetime"),
    "weather_station_to_county_mapping": ("latitude", "longitude"),
}
TIME_COLUMNS = {
    "client": ("date",),
    "electricity_prices": ("forecast_date", "origin_date"),
    "gas_prices": ("forecast_date", "origin_date"),
    "forecast_weather": ("forecast_datetime", "origin_datetime"),
    "historical_weather": ("datetime",),
    "weather_station_to_county_mapping": (),
}
CLOCK_CHANGE_DATES = ("2021-10-31", "2022-03-27", "2022-10-30", "2023-03-26")
OFFSET = re.compile(r"(?:Z|[+-][0-9]{2}:[0-9]{2})$")


def profile(path: Path) -> dict[str, object]:
    """Validate the staged file's identity before reporting observations."""
    source = path.stem
    if source not in KEYS or path.suffix != ".csv":
        raise ValueError(f"{path.name} is outside the six CSVs covered by C.3")
    entries = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))["files"]
    entry = next(item for item in entries if item["name"] == path.name)
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != entry["sha256"] or path.stat().st_size != entry["size_bytes"]:
        raise ValueError(f"{path.name} does not match the source manifest")

    key = KEYS[source]
    time_columns = TIME_COLUMNS[source]
    seen: set[tuple[str, ...]] = set()
    duplicates: Counter[tuple[str, ...]] = Counter()
    blanks: Counter[str] = Counter()
    first: dict[str, str] = {}
    last: dict[str, str] = {}
    offsets: Counter[str] = Counter()
    days: dict[str, set[str]] = {day: set() for day in CLOCK_CHANGE_DATES}

    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        key_indices = tuple(header.index(column) for column in key)
        timestamp_indices = tuple((column, header.index(column)) for column in time_columns)
        rows = 0
        for row in reader:
            rows += 1
            if len(row) != len(header):
                raise ValueError(f"Wrong number of fields at {path.name} line {reader.line_num}")
            identity = tuple(intern(row[index]) for index in key_indices)
            if identity in seen:
                duplicates[identity] += 1
            seen.add(identity)
            blanks.update(column for column, value in zip(header, row, strict=True) if not value)
            for column, index in timestamp_indices:
                value = row[index]
                if value:
                    first[column] = min(first.get(column, value), value)
                    last[column] = max(last.get(column, value), value)
                    if OFFSET.search(value):
                        offsets[column] += 1
            if timestamp_indices:
                value = row[timestamp_indices[0][1]]
                if len(value) >= 19 and value[:10] in days:
                    days[value[:10]].add(value[11:13])

    if rows != entry["rows"]:
        raise ValueError(f"{path.name} has {rows} data rows, expected {entry['rows']}")
    return {
        "source": path.name,
        "sha256": digest,
        "header": header,
        "grain": {
            "key": key,
            "rows": rows,
            "distinct_keys": len(seen),
            "duplicate_keys": len(duplicates),
            "duplicate_rows": sum(duplicates.values()),
            "keys_with_blanks": sum("" in identity for identity in seen),
        },
        "nulls": {column: blanks[column] for column in header},
        "time": {
            "first": first,
            "last": last,
            "offset_rows": {column: offsets[column] for column in time_columns},
            "clock_change_hours": {day: len(hours) for day, hours in days.items() if hours},
        },
    }


def main() -> None:
    """Print one JSON profile for review and comparison."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    print(json.dumps(profile(args.csv), indent=2))


if __name__ == "__main__":
    main()
