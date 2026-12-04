# src/prosumers_pipeline/sources.py
"""The seven Enefit sources: each file's columns, its silver types, its business key and rules.

One declaration per source is read by bronze (the file's ordered columns, for the header
check), by the silver stream (the casts, the key, the rules) and by the tests.

The types and keys of the six sources other than train are declared here. Their source
contracts (C.4) are in contracts/sources/. This module has not been compared with them line
by line; where the two disagree, the contract is right and this module is to be corrected.
"""

from __future__ import annotations

from dataclasses import dataclass

BLOCK = "data_block_id"
CORRUPT = "_corrupt_record"
SOURCE_FILE = "source_file"
SOURCE_FILE_MODIFIED_AT = "source_file_modified_at"
SOURCE_FILE_SHA256 = "source_file_sha256"
LOADED_AT = "loaded_at"
BRONZE_LINEAGE = (SOURCE_FILE, SOURCE_FILE_MODIFIED_AT, SOURCE_FILE_SHA256, LOADED_AT)

MALFORMED_ROW = "malformed_row"
KEY_NOT_READABLE = "key_not_readable"
SAME_BLOCK_CONFLICT = "same_block_conflict"


@dataclass(frozen=True)
class Column:
    """One silver column: its name, its SQL type, and the expression that gives its value.

    The expression reads the bronze text columns through the struct raw, so a silver column
    may keep the name of the text column it is cast from.
    """

    name: str
    type: str
    expr: str


@dataclass(frozen=True)
class Rule:
    """One row rule: its name, and the SQL condition that is true when a row breaks it."""

    name: str
    breaks: str


@dataclass(frozen=True)
class Source:
    """One source file and what silver makes of it."""

    name: str
    header: tuple[str, ...]
    columns: tuple[Column, ...]
    key: tuple[str, ...]
    rules: tuple[Rule, ...] = ()
    checks: tuple[tuple[str, str], ...] = ()
    compared: tuple[str, ...] = ()

    @property
    def file(self) -> str:
        """The name of the source's full file in the manifest."""
        return f"{self.name}.csv"

    @property
    def bronze(self) -> str:
        """The name of the source's bronze table."""
        return f"bronze_{self.name}"

    @property
    def silver(self) -> str:
        """The name of the source's silver table."""
        return f"silver_{self.name}"

    @property
    def values(self) -> tuple[str, ...]:
        """The columns whose difference, at the same key and block, is a conflict."""
        if self.compared:
            return self.compared
        return tuple(one.name for one in self.columns if one.name not in (*self.key, BLOCK))


def _cast(name: str, sql_type: str, text: str | None = None) -> Column:
    """A column cast from the text column of the same name, or from the one given."""
    return Column(name, sql_type, f"try_cast(raw.`{text or name}` AS {sql_type})")


def _unreadable(*names: str) -> Rule:
    """The rule a row breaks when one of these columns had text and the cast gave NULL."""
    breaks = " OR ".join(f"(raw.`{name}` IS NOT NULL AND `{name}` IS NULL)" for name in names)
    return Rule("value_not_readable", breaks)


_FLAGS = "`is_business` NOT IN (0, 1) OR `is_consumption` NOT IN (0, 1)"
# historical_weather writes every block like 1.0. It is read as a number and kept only when
# it is a whole number that fits INT; anything else is NULL, which key_not_readable refuses.
_BLOCK_NUMBER = "try_cast(raw.`data_block_id` AS DOUBLE)"
_DECIMAL_BLOCK = (
    f"CASE WHEN NOT isnan({_BLOCK_NUMBER}) AND {_BLOCK_NUMBER} = floor({_BLOCK_NUMBER}) "
    f"AND abs({_BLOCK_NUMBER}) <= 2147483647 THEN CAST({_BLOCK_NUMBER} AS INT) END"
)

TRAIN = Source(
    name="train",
    header=(
        "county",
        "is_business",
        "product_type",
        "target",
        "is_consumption",
        "datetime",
        "data_block_id",
        "row_id",
        "prediction_unit_id",
    ),
    columns=(
        _cast("county", "INT"),
        _cast("is_business", "INT"),
        _cast("product_type", "INT"),
        _cast("is_consumption", "INT"),
        _cast("hour_local", "TIMESTAMP_NTZ", "datetime"),
        _cast("target", "DOUBLE"),
        _cast(BLOCK, "INT"),
        _cast("row_id", "BIGINT"),
        _cast("prediction_unit_id", "INT"),
    ),
    key=("county", "is_business", "product_type", "is_consumption", "hour_local"),
    rules=(
        Rule("flag_not_0_or_1", _FLAGS),
        Rule("target_not_a_number", "raw.`target` IS NOT NULL AND `target` IS NULL"),
        Rule("negative_target", "`target` < 0"),
    ),
    checks=(
        ("flags_are_0_or_1", "is_business IN (0, 1) AND is_consumption IN (0, 1)"),
        ("target_is_not_negative", "target IS NULL OR target >= 0"),
    ),
    # Rows equal in key, block and target are one record: row_id does not make a conflict.
    compared=("target",),
)

CLIENT = Source(
    name="client",
    header=(
        "product_type",
        "county",
        "eic_count",
        "installed_capacity",
        "is_business",
        "date",
        "data_block_id",
    ),
    columns=(
        _cast("product_type", "INT"),
        _cast("county", "INT"),
        _cast("eic_count", "INT"),
        _cast("installed_capacity", "DOUBLE"),
        _cast("is_business", "INT"),
        _cast("date", "DATE"),
        _cast(BLOCK, "INT"),
    ),
    key=("county", "is_business", "product_type", "date"),
    rules=(
        Rule("flag_not_0_or_1", "`is_business` NOT IN (0, 1)"),
        _unreadable("eic_count", "installed_capacity"),
    ),
)

ELECTRICITY_PRICES = Source(
    name="electricity_prices",
    header=("forecast_date", "euros_per_mwh", "origin_date", "data_block_id"),
    columns=(
        _cast("forecast_date", "TIMESTAMP_NTZ"),
        _cast("euros_per_mwh", "DOUBLE"),
        _cast("origin_date", "TIMESTAMP_NTZ"),
        _cast(BLOCK, "INT"),
        # Equation (1) of the plan: the file labels a price on Central European time, one hour
        # behind the Estonian clock all year, so the Estonian hour is the label plus one hour.
        Column(
            "hour_local",
            "TIMESTAMP_NTZ",
            "try_cast(raw.`forecast_date` AS TIMESTAMP_NTZ) + INTERVAL 1 HOUR",
        ),
    ),
    key=("forecast_date",),
    # 29 prices of the real file are negative, so no rule refuses a negative price.
    rules=(_unreadable("euros_per_mwh", "origin_date"),),
)

GAS_PRICES = Source(
    name="gas_prices",
    header=(
        "forecast_date",
        "lowest_price_per_mwh",
        "highest_price_per_mwh",
        "origin_date",
        "data_block_id",
    ),
    columns=(
        _cast("forecast_date", "DATE"),
        _cast("lowest_price_per_mwh", "DOUBLE"),
        _cast("highest_price_per_mwh", "DOUBLE"),
        _cast("origin_date", "DATE"),
        _cast(BLOCK, "INT"),
    ),
    key=("forecast_date",),
    rules=(_unreadable("lowest_price_per_mwh", "highest_price_per_mwh", "origin_date"),),
)

_FORECAST_MEASURES = (
    "temperature",
    "dewpoint",
    "cloudcover_high",
    "cloudcover_low",
    "cloudcover_mid",
    "cloudcover_total",
    "10_metre_u_wind_component",
    "10_metre_v_wind_component",
)
_FORECAST_MEASURES_AFTER = (
    "direct_solar_radiation",
    "surface_solar_radiation_downwards",
    "snowfall",
    "total_precipitation",
)

FORECAST_WEATHER = Source(
    name="forecast_weather",
    header=(
        "latitude",
        "longitude",
        "origin_datetime",
        "hours_ahead",
        *_FORECAST_MEASURES,
        "data_block_id",
        "forecast_datetime",
        *_FORECAST_MEASURES_AFTER,
    ),
    columns=(
        _cast("latitude", "DOUBLE"),
        _cast("longitude", "DOUBLE"),
        # Neither time carries an offset in the file, so both are TIMESTAMP_NTZ.
        _cast("origin_datetime", "TIMESTAMP_NTZ"),
        _cast("hours_ahead", "INT"),
        *(_cast(name, "DOUBLE") for name in _FORECAST_MEASURES),
        _cast(BLOCK, "INT"),
        _cast("forecast_datetime", "TIMESTAMP_NTZ"),
        *(_cast(name, "DOUBLE") for name in _FORECAST_MEASURES_AFTER),
    ),
    key=("latitude", "longitude", "origin_datetime", "hours_ahead"),
    rules=(_unreadable(*_FORECAST_MEASURES, "forecast_datetime", *_FORECAST_MEASURES_AFTER),),
)

_HISTORICAL_MEASURES = (
    "temperature",
    "dewpoint",
    "rain",
    "snowfall",
    "surface_pressure",
    "cloudcover_total",
    "cloudcover_low",
    "cloudcover_mid",
    "cloudcover_high",
    "windspeed_10m",
    "winddirection_10m",
    "shortwave_radiation",
    "direct_solar_radiation",
    "diffuse_radiation",
)

HISTORICAL_WEATHER = Source(
    name="historical_weather",
    header=("datetime", *_HISTORICAL_MEASURES, "latitude", "longitude", "data_block_id"),
    columns=(
        _cast("datetime", "TIMESTAMP_NTZ"),
        *(_cast(name, "DOUBLE") for name in _HISTORICAL_MEASURES),
        _cast("latitude", "DOUBLE"),
        _cast("longitude", "DOUBLE"),
        Column(BLOCK, "INT", _DECIMAL_BLOCK),
    ),
    key=("latitude", "longitude", "datetime"),
    rules=(_unreadable(*_HISTORICAL_MEASURES),),
)

WEATHER_STATION_TO_COUNTY_MAPPING = Source(
    name="weather_station_to_county_mapping",
    header=("county_name", "longitude", "latitude", "county"),
    columns=(
        _cast("county_name", "STRING"),
        # Rounded to one decimal, all 112 points match the points of the two weather files.
        Column("longitude", "DOUBLE", "round(try_cast(raw.`longitude` AS DOUBLE), 1)"),
        Column("latitude", "DOUBLE", "round(try_cast(raw.`latitude` AS DOUBLE), 1)"),
        # 63 points of the real file have no county, so an empty county is kept as NULL.
        _cast("county", "INT"),
        # The map has no block: it is static (PDF p.6). Every row is given block 0, so two
        # rows for one point that differ are a conflict and two that agree are a duplicate.
        Column(BLOCK, "INT", "0"),
    ),
    key=("latitude", "longitude"),
    rules=(_unreadable("county"),),
)

SOURCES = (
    TRAIN,
    CLIENT,
    ELECTRICITY_PRICES,
    GAS_PRICES,
    FORECAST_WEATHER,
    HISTORICAL_WEATHER,
    WEATHER_STATION_TO_COUNTY_MAPPING,
)
BY_NAME = {one.name: one for one in SOURCES}
QUARANTINE = "silver_quarantine"
