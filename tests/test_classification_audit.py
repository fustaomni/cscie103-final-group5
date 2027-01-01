# tests/test_classification_audit.py
"""Every class.* detection is covered by a policy or reviewed as a false positive (F.17).

The results table exists only in Unity Catalog, so a stand-in session answers the
report's query with made-up detections and records what was asked. Each proof reads the
committed review record, changed by its text where a case needs it, so an unreviewed
detection, a review without its reason, or a cover without its policy is refused.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import cast

import pytest
from pyspark.sql import SparkSession

from nonvacuous import nonempty
from prosumers_pipeline.gold.classification import (
    RESULTS_SQL,
    ClassificationError,
    Reviews,
    audit,
    detections,
    reviews,
)
from prosumers_pipeline.runtime import Names

ROOT = Path(__file__).resolve().parent.parent
NAMES = Names("cscie103_final_group5", "prosumers")
LOCATION = {"column_name": "county_name", "class_tag": "class.location"}
ROWS = [
    {"table_name": "report_published", **LOCATION},
    {"table_name": "dim_county", **LOCATION},
]
REASON = "an Estonian county name is a public region, not the location of a person"
NO_REVIEWS = "reviews = []"
NO_COVER = "covered = []"


class _Answer:
    def __init__(self, rows: list[dict[str, str]]) -> None:
        self._rows = rows

    def collect(self) -> list[dict[str, str]]:
        return self._rows


class _Results:
    """A stand-in session: it answers the results query and keeps what it was asked."""

    def __init__(self, rows: list[dict[str, str]]) -> None:
        self.rows = rows
        self.issued: list[tuple[str, dict[str, str] | None]] = []

    def sql(self, statement: str, args: dict[str, str] | None = None) -> _Answer:
        self.issued.append((statement, args))
        return _Answer(self.rows)


def _review(table: str, reason: str = REASON) -> str:
    return (
        f'{{ table = "{table}", column = "county_name", class_tag = "class.location", '
        f'reason = "{reason}", step = "F.17" }}'
    )


def _record(old: str = "", new: str = "") -> Reviews:
    """The committed review record, with one declared line changed when one is named."""
    text = (ROOT / "contracts" / "classification-reviews.toml").read_text(encoding="utf-8")
    if old:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    return reviews(tomllib.loads(text))


def test_an_unreviewed_classification_detection_is_refused() -> None:
    """F.17: a detection neither covered nor reviewed stops the audit, naming each one."""
    found = detections(cast(SparkSession, _Results(ROWS)), NAMES)
    assert len(nonempty(found)) == 2, found
    with pytest.raises(ClassificationError, match="unreviewed") as refused:
        audit(found, _record())
    for one in nonempty(found):
        assert one.label() in str(refused.value), (one, refused.value)
    partly = _record(NO_REVIEWS, f"reviews = [{_review('report_published')}]")
    with pytest.raises(ClassificationError, match=r"dim_county\.county_name"):
        audit(found, partly)
    both = f"{_review('report_published')}, {_review('dim_county')}"
    audit(found, _record(NO_REVIEWS, f"reviews = [{both}]"))
    cover = '{ class_tag = "class.location", policy = "location_mask" }'
    audit(found, _record(NO_COVER, f"covered = [{cover}]"))


def test_the_report_reads_the_results_of_its_own_catalog_and_schema_by_parameter() -> None:
    """F.17: one constant query, the catalog and schema bound as parameters."""
    session = _Results(ROWS)
    detections(cast(SparkSession, session), NAMES)
    bound = {"catalog": "cscie103_final_group5", "schema": "prosumers"}
    assert session.issued == [(RESULTS_SQL, bound)], session.issued
    assert "system.data_classification.results" in RESULTS_SQL
    with pytest.raises(ClassificationError, match="catalog"):
        detections(cast(SparkSession, _Results(ROWS)), Names(None, "local"))


def test_a_review_without_its_reason_or_a_cover_without_its_policy_is_refused() -> None:
    """F.17: each entry carries what makes it a decision; a tag outside class.* is not judged."""
    with pytest.raises(ClassificationError, match="reason and a step"):
        _record(NO_REVIEWS, f"reviews = [{_review('dim_county', ' ')}]")
    unowned = '{ class_tag = "class.location", policy = "" }'
    with pytest.raises(ClassificationError, match="names no policy"):
        _record(NO_COVER, f"covered = [{unowned}]")
    with pytest.raises(ClassificationError, match="classification-reviews/v1"):
        reviews({"contract": "classification-reviews/v0"})
    with pytest.raises(ClassificationError, match="cannot be read"):
        reviews({"contract": "classification-reviews/v1", "covered": [], "reviews": [{}]})
    custom = {"table_name": "dim_county", "column_name": "county", "class_tag": "pii: internal"}
    audit(detections(cast(SparkSession, _Results([custom])), NAMES), _record())


def test_an_empty_classification_scan_is_refused() -> None:
    """F.289: a scan that returned no detection stops the audit instead of passing it."""
    found = detections(cast(SparkSession, _Results([])), NAMES)
    assert found == (), found
    with pytest.raises(ClassificationError, match="has not scanned"):
        audit(found, _record())
    one = detections(cast(SparkSession, _Results(ROWS[:1])), NAMES)
    assert len(nonempty(one)) == 1, one
    audit(one, _record(NO_REVIEWS, f"reviews = [{_review('report_published')}]"))


def test_the_plan_states_the_classification_scan_as_declined() -> None:
    """F.290: F.17 claims no scan the catalog never ran, and X.8 records why it is declined."""
    entries: dict[str, dict[str, object]] = {}
    for path in nonempty(sorted((ROOT / "context").glob("*.toml"))):
        for value in tomllib.loads(path.read_text(encoding="utf-8")).values():
            if isinstance(value, list):
                for one in value:
                    if isinstance(one, dict) and "id" in one:
                        entries[str(one["id"])] = one
    assert "runs on the project catalog" not in str(entries["F.17"]["title"]), entries["F.17"]
    assert "refused (F.289)" in str(entries["F.17"]["title"]), entries["F.17"]
    declined = entries["X.8"]
    assert "Data Classification" in str(declined["title"]), declined
    assert "owner" in str(declined["reason"]), declined
