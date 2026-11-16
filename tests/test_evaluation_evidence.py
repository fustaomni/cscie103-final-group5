# tests/test_evaluation_evidence.py
"""Every offline evaluation run's evidence is a validated data structure (D.494, from A.283).

PORTED FROM cs1090a-recsys at e4127026094d94fc6726777f500b0cec5b1af0ba, where A.283 built it.
The record names the data snapshot, the protocol, every seed, the commit, the lock and the
tuning budget; each metric names the model and the dataset it was measured on; and the schema
is committed, so a reader can validate a record without this code. ADAPTED: the module is
found before it is used, so its absence is a failed assertion, never a collection error.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parent.parent
# ADAPTED: the hub snapshots each versioned contract by module and class (D.147).
SNAPSHOTS = ROOT / "contracts" / "schemas" / "contracts"
SNAPSHOT = SNAPSHOTS / "evaluation_evidence.EvaluationEvidence.json"
TEST_DIGEST = "c" * 64


def _module() -> ModuleType:
    found = importlib.util.find_spec("evaluation_evidence")
    assert found is not None, "scripts/evaluation_evidence.py is not in the hub yet"
    return importlib.import_module("evaluation_evidence")


def _record(drop: str = "", metric_drop: str = "") -> str:
    """A complete record as JSON, less one top-level field or one metric field."""
    metric: dict[str, object] = {
        "name": "rmse",
        "value": 0.9,
        "low": 0.88,
        "high": 0.92,
        "model_id": "bias-baseline",
        "dataset_digest": TEST_DIGEST,
    }
    record: dict[str, object] = {
        "contract": "evaluation-evidence/v1",
        "run_id": "run-1",
        "data_snapshot": {
            "archive_sha256": "a" * 64,
            "train_sha256": "b" * 64,
            "test_sha256": TEST_DIGEST,
        },
        "protocol_digest": "d" * 64,
        "seeds": [7],
        "code_commit": "e" * 40,
        "environment_lock": "f" * 64,
        "tuning_budget": 20,
        "metrics": [{key: value for key, value in metric.items() if key != metric_drop}],
    }
    return json.dumps({key: value for key, value in record.items() if key != drop})


def test_an_evidence_record_missing_its_data_snapshot_is_refused() -> None:
    evidence = _module().EvaluationEvidence
    evidence.model_validate_json(_record())
    with pytest.raises(ValidationError, match="data_snapshot"):
        evidence.model_validate_json(_record(drop="data_snapshot"))


def test_an_evidence_record_round_trips_the_committed_schema() -> None:
    evidence = _module().EvaluationEvidence
    from schema_audit import observe

    assert SNAPSHOT.exists(), f"{SNAPSHOT.relative_to(ROOT)} is not committed"
    entries = {entry.entry: entry for entry in observe(ROOT).contracts}
    committed = entries.get("evaluation_evidence.EvaluationEvidence")
    assert committed is not None, "evaluation-evidence/v1 is not found as a versioned contract"
    assert committed.snapshot_digest == committed.digest, committed
    record = evidence.model_validate_json(_record())
    assert evidence.model_validate_json(record.model_dump_json()) == record


def test_a_metric_names_the_model_and_dataset_it_was_measured_on() -> None:
    evidence = _module().EvaluationEvidence
    metric = evidence.model_validate_json(_record()).metrics[0]
    assert (metric.model_id, metric.dataset_digest) == ("bias-baseline", TEST_DIGEST)
    with pytest.raises(ValidationError, match="model_id"):
        evidence.model_validate_json(_record(metric_drop="model_id"))
    with pytest.raises(ValidationError, match="dataset_digest"):
        evidence.model_validate_json(_record(metric_drop="dataset_digest"))
