# src/prosumers_pipeline/gold/classification.py
"""The classification audit (F.17): every class.* detection is covered or reviewed.

Data Classification writes its detections to system.data_classification.results. The
report reads the detections on this run's catalog and schema. Each class.* detection
must carry a class tag a declared ABAC policy acts on, or be recorded in
contracts/classification-reviews.toml as a reviewed false positive, with its reason and
step. A detection that is neither stops the audit, naming it. An empty result stops it
too (F.289): the results table holds no row until Data Classification has scanned the
catalog, so finding nothing is never read as there being nothing to find.

The query is constant: the catalog and schema are bound as named parameters, never
written into the SQL text.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from pyspark.sql import SparkSession

from prosumers_pipeline.runtime import Names

CONTRACT = "classification-reviews/v1"
CLASS_PREFIX = "class."
NOT_SCANNED = (
    "no classification detection was read for the catalog and schema: Data Classification "
    "has not scanned them, and an unread state is never assumed"
)
RESULTS_SQL = (
    "SELECT table_name, column_name, class_tag "
    "FROM system.data_classification.results "
    "WHERE catalog_name = :catalog AND schema_name = :schema "
    "AND class_tag LIKE 'class.%'"
)


class ClassificationError(Exception):
    """Nothing was scanned, a detection is left unreviewed, or the record cannot be read."""


@dataclass(frozen=True, order=True)
class Detection:
    """One class tag detected on one column of one table."""

    table: str
    column: str
    class_tag: str

    def label(self) -> str:
        """The detection as the audit names it."""
        return f"{self.table}.{self.column} {self.class_tag}"


@dataclass(frozen=True)
class Reviews:
    """The class tags a policy covers, and the detections reviewed as false positives."""

    covered: frozenset[str]
    excluded: frozenset[tuple[str, str, str]]


def _entries(document: Mapping[str, object], key: str) -> list[Mapping[str, object]]:
    """One list of tables of the record, refused unless every entry is a table."""
    found = document.get(key)
    if not isinstance(found, list) or not all(isinstance(one, dict) for one in found):
        reason = f"{key} is not a list of tables"
        raise ClassificationError(f"the review record cannot be read: {reason}")
    return found


def _field(entry: Mapping[str, object], key: str) -> str:
    """One text field of an entry, refused unless it is text."""
    value = entry.get(key)
    if not isinstance(value, str):
        raise ClassificationError(f"the review record cannot be read: {key} is not text")
    return value


def reviews(document: Mapping[str, object]) -> Reviews:
    """The committed review record, refused unless every entry carries what it must."""
    if document.get("contract") != CONTRACT:
        named = document.get("contract")
        raise ClassificationError(f"the review record is not {CONTRACT}: {named!r}")
    covered: set[str] = set()
    for one in _entries(document, "covered"):
        if not _field(one, "policy").strip():
            raise ClassificationError(f"a covered class tag names no policy: {dict(one)}")
        covered.add(_field(one, "class_tag"))
    excluded: set[tuple[str, str, str]] = set()
    for one in _entries(document, "reviews"):
        if not _field(one, "reason").strip() or not _field(one, "step").strip():
            missing = f"a reviewed detection needs a reason and a step: {dict(one)}"
            raise ClassificationError(missing)
        excluded.add((_field(one, "table"), _field(one, "column"), _field(one, "class_tag")))
    return Reviews(frozenset(covered), frozenset(excluded))


def detections(spark: SparkSession, names: Names) -> tuple[Detection, ...]:
    """The class.* detections on this run's catalog and schema."""
    if names.catalog is None:
        raise ClassificationError("the classification results need a catalog")
    bound = {"catalog": names.catalog, "schema": names.schema}
    rows = spark.sql(RESULTS_SQL, args=bound).collect()
    found = {
        Detection(str(row["table_name"]), str(row["column_name"]), str(row["class_tag"]))
        for row in rows
    }
    return tuple(sorted(found))


def unreviewed(found: Iterable[Detection], record: Reviews) -> tuple[Detection, ...]:
    """The class.* detections neither covered by a policy nor reviewed."""
    return tuple(
        sorted(
            one
            for one in found
            if one.class_tag.startswith(CLASS_PREFIX)
            and one.class_tag not in record.covered
            and (one.table, one.column, one.class_tag) not in record.excluded
        )
    )


def audit(found: Iterable[Detection], record: Reviews) -> None:
    """Stop when nothing was scanned, or when a detection is left unreviewed, naming each."""
    found = tuple(found)
    if not found:
        raise ClassificationError(NOT_SCANNED)
    left = unreviewed(found, record)
    if left:
        named = "; ".join(one.label() for one in left)
        raise ClassificationError(f"unreviewed classification detections: {named}")
