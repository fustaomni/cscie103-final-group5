# tests/test_source_profiles.py
"""Check the recorded train.csv profile against the source manifest (B.2).

The profile in docs/evidence/profiles/train.toml records the grain, null counts,
time span, and repeated keys. Each section includes its pandas queries.

This test reads the profile and manifest, compares their digests for train.csv,
and checks relationships among the recorded values. It runs without the raw CSV.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from contract_base import Contract, Reading, from_document
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "docs" / "evidence" / "profiles" / "train.toml"
MANIFEST = ROOT / "contracts" / "source-manifest.toml"


class _Grain(Contract):
    key: tuple[str, ...]
    rows: int
    distinct_keys: int
    prediction_units: int
    queries: tuple[str, ...]


class _NullHour(Contract):
    hour: str
    rows: int
    null_target: int


class _Nulls(Contract):
    key_columns: int
    target: int
    queries: tuple[str, ...]
    target_hours: tuple[_NullHour, ...] = ()


class _Time(Contract):
    first: str
    last: str
    first_block: int
    last_block: int
    blocks: int
    blocks_per_hour_max: int
    days_per_block_max: int
    hours_per_day_min: int
    hours_per_day_max: int
    queries: tuple[str, ...]


class _Duplicates(Contract):
    keys_in_more_than_one_block: int
    superseded: int
    duplicate: int
    conflicted: int
    accepted_current: int
    queries: tuple[str, ...]


class _Profile(Contract):
    contract: str
    source: str
    sha256: str
    profiled_on: str
    tool: str
    header: tuple[str, ...]
    grain: _Grain
    nulls: _Nulls
    time: _Time
    duplicates: _Duplicates


class _Listed(Reading):
    name: str
    sha256: str


class _Manifest(Reading):
    files: tuple[_Listed, ...] = ()


def test_the_train_profile_records_grain_nulls_time_span_and_duplicates() -> None:
    """Check the train.csv digest, query lists, count totals, and time bounds."""
    assert PROFILE.is_file(), PROFILE
    profile = from_document(_Profile, tomllib.loads(PROFILE.read_text(encoding="utf-8")))
    manifest = from_document(_Manifest, tomllib.loads(MANIFEST.read_text(encoding="utf-8")))
    listed = {one.name: one.sha256 for one in nonempty(manifest.files)}
    assert profile.source == "train.csv", profile.source
    assert profile.sha256 == listed["train.csv"], profile.sha256
    grain, nulls, time, duplicates = profile.grain, profile.nulls, profile.time, profile.duplicates
    header = nonempty(profile.header)
    assert len(set(header)) == len(header), header
    assert set(grain.key) <= set(header), grain.key
    for part in (grain, nulls, time, duplicates):
        nonempty(part.queries)
    nonempty(grain.key)
    assert 0 < grain.distinct_keys <= grain.rows, grain
    hours = nonempty(nulls.target_hours)
    assert sum(one.null_target for one in hours) == nulls.target, nulls.target
    outside = [one.hour for one in hours if not 0 < one.null_target <= one.rows]
    assert outside == [], outside
    assert time.first < time.last, time
    assert 0 < time.blocks <= time.last_block - time.first_block + 1, time
    assert 0 < time.hours_per_day_min <= time.hours_per_day_max, time
    counted = (
        duplicates.superseded
        + duplicates.duplicate
        + duplicates.conflicted
        + duplicates.accepted_current
    )
    assert counted == grain.rows, counted
