# tests/test_source_contracts.py
"""Check the declared train.csv source contract against the B.2 profile (C.2)."""

from __future__ import annotations

import hashlib
import tomllib
from pathlib import Path
from typing import Literal

from contract_base import Contract, from_document
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
TRAIN_CONTRACT = ROOT / "contracts" / "sources" / "train.toml"
TRAIN_PROFILE = Path("docs/evidence/profiles/train.toml")
COLUMN_TYPES = {
    "county": "INT",
    "is_business": "INT",
    "product_type": "INT",
    "target": "DOUBLE",
    "is_consumption": "INT",
    "datetime": "TIMESTAMP_NTZ",
    "data_block_id": "INT",
    "row_id": "BIGINT",
    "prediction_unit_id": "INT",
}


class _Column(Contract):
    type: Literal["INT", "BIGINT", "DOUBLE", "TIMESTAMP_NTZ"]
    nullable: bool
    allowed_values: tuple[int, ...] = ()


class _Time(Contract):
    column: Literal["datetime"]
    source_format: Literal["yyyy-MM-dd HH:mm:ss"]
    local_zone: Literal["Europe/Tallinn"]
    meaning: Literal["observation_hour_start"]
    convert_timezone: Literal[False]


class _TargetNulls(Contract):
    expected_hours: tuple[str, ...]
    silver: Literal["keep_and_flag"]
    gold: Literal["preserve_null"]
    training: Literal["exclude"]
    mae: Literal["exclude"]
    unexpected: Literal["quarantine"]


class _Fixes(Contract):
    version_column: Literal["data_block_id"]
    winner: Literal["highest_block"]
    on_same_block_tie: Literal["quarantine"]


class _TrainContract(Contract):
    contract: Literal["source-contract/v1"]
    source: Literal["train.csv"]
    profile: str
    grain: tuple[str, ...]
    column_order: tuple[str, ...]
    columns: dict[str, _Column]
    time: _Time
    target_nulls: _TargetNulls
    fixes: _Fixes


def test_the_train_contract_declares_keys_time_and_schema() -> None:
    """Check the schema, evidence-backed key and clock-change exceptions, and fixes."""
    assert TRAIN_CONTRACT.is_file(), TRAIN_CONTRACT
    contract = from_document(
        _TrainContract, tomllib.loads(TRAIN_CONTRACT.read_text(encoding="utf-8"))
    )
    assert contract.profile == TRAIN_PROFILE.as_posix(), contract.profile
    profile = tomllib.loads((ROOT / TRAIN_PROFILE).read_text(encoding="utf-8"))

    assert contract.grain == tuple(profile["grain"]["key"]), contract.grain
    assert contract.column_order == tuple(profile["header"]), contract.column_order
    assert tuple(contract.columns) == contract.column_order, tuple(contract.columns)
    assert {name: column.type for name, column in contract.columns.items()} == COLUMN_TYPES
    assert {name for name, column in contract.columns.items() if column.nullable} == {"target"}
    for flag in ("is_business", "is_consumption"):
        assert contract.columns[flag].allowed_values == (0, 1), flag
    assert contract.time.column in contract.grain
    assert contract.fixes.version_column not in contract.grain

    profiled_hours = profile["nulls"]["target_hours"]
    expected = tuple(hour["hour"] for hour in profiled_hours)
    assert len(expected) == len(set(expected)) == 4, expected
    assert contract.target_nulls.expected_hours == expected, contract.target_nulls
    assert all(hour["null_target"] == hour["rows"] for hour in nonempty(profiled_hours))
    assert sum(hour["null_target"] for hour in profiled_hours) == 528


def test_every_source_declares_grain_join_cardinality_and_eligibility() -> None:
    """Bind the approval records to the observed profiles and exact source contracts."""
    approvals = tomllib.loads(
        (ROOT / "contracts/source-approvals.toml").read_text(encoding="utf-8")
    )["approvals"]
    assert len(approvals) == len({approval["source"] for approval in approvals}) == 7

    for approval in nonempty(approvals):
        name = approval["source"]
        path = TRAIN_CONTRACT.with_name(f"{name}.toml")
        raw = path.read_bytes()
        contract = tomllib.loads(raw.decode())
        profile = tomllib.loads((ROOT / approval["profile"]).read_text(encoding="utf-8"))
        assert approval["schema_hash"] == hashlib.sha256(raw).hexdigest()
        assert contract["profile"] == approval["profile"]
        assert contract["column_order"] == profile["header"] == list(contract["columns"])
        assert contract["grain"] == profile["grain"]["key"]

        if name == "train":
            continue
        join = contract["join"]
        eligibility = contract["eligibility"]
        source_key = nonempty(join["source_key"])
        assert len(source_key) == len(join.get("train_key", join.get("weather_key", [])))
        assert join["cardinality"] == "many_to_one"
        assert contract["time"]["meaning"]
        assert eligibility["issue_time"] == "11:00"
        assert eligibility["issue_zone"] == "Europe/Tallinn"
        assert eligibility["rule"]
