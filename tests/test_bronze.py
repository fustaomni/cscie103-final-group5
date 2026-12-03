# tests/test_bronze.py
"""Bronze admits a staged source file as rows that carry their lineage (A.15).

LINEAGE ON EVERY ROW. Each bronze row names the file it came from, that file's modification
time and the time it was loaded, so any row traces back to one staged file and one run.

NONE LOST, NONE ADDED. The rows admitted from a file are exactly the file's rows: the bronze
row count equals the admitted file's row count.
"""

from __future__ import annotations

from datetime import UTC, datetime

import prosumers_pipeline.bronze as bronze
from nonvacuous import nonempty

PATH = "/Volumes/catalog/schema/raw/train.csv"
MODIFIED = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)
LOADED = datetime(2026, 11, 27, 21, 0, tzinfo=UTC)
ROWS = ({"row_id": "0"}, {"row_id": "1"}, {"row_id": "2"})
COLUMNS = {"row_id": "BIGINT", "target": "DOUBLE"}


def _source(name: str, rows: tuple[dict[str, str], ...]) -> bronze.SourceFile:
    staged = bronze.StagedFile(
        path=f"/Volumes/catalog/schema/raw/{name}", modified_at=MODIFIED, rows=rows
    )
    return bronze.SourceFile(staged=staged, sha256=f"sha-of-{name}", columns=COLUMNS)


def test_every_source_lands_in_its_own_bronze_table_with_its_lineage() -> None:
    """B.3: each of the seven sources lands in its own table; each row names file, digest, load."""
    tables: set[str] = set()
    for name in nonempty(tuple(bronze.SOURCES)):
        table, rows = bronze.ingest(_source(name, ROWS), when=LOADED)
        tables.add(table)
        expected = (f"/Volumes/catalog/schema/raw/{name}", f"sha-of-{name}", LOADED)
        for row in nonempty(rows):
            assert (row.source_file, row.source_sha256, row.loaded_at) == expected, row
    assert len(tables) == len(bronze.SOURCES) == 7, tables


def test_bronze_rows_equal_the_admitted_file_rows_per_source() -> None:
    """B.3: for every source, the bronze rows are exactly as many as the admitted file holds."""
    for count, name in nonempty(tuple(enumerate(bronze.SOURCES, start=1))):
        staged = tuple({"row_id": str(index)} for index in range(count))
        _, rows = bronze.ingest(_source(name, staged), when=LOADED)
        assert len(rows) == count, name


def test_a_malformed_row_is_kept_in_rescued_data_with_its_file_metadata() -> None:
    """B.3: a row off its declared types is kept whole in rescued_data, with its file lineage."""
    bad = {"row_id": "not-a-number"}
    _, rows = bronze.ingest(_source("train.csv", (*ROWS, bad)), when=LOADED)
    assert len(rows) == len(ROWS) + 1, rows
    (kept,) = [row for row in rows if row.rescued_data is not None]
    assert kept.rescued_data == bad, kept
    assert (kept.source_file, kept.source_sha256) == (PATH, "sha-of-train.csv"), kept


def test_every_admitted_row_carries_its_source_file_and_load_time() -> None:
    """A.15: each row names its source file, that file's modification time and its load time."""
    assert hasattr(bronze, "admit"), "bronze admits nothing yet"
    staged = bronze.StagedFile(path=PATH, modified_at=MODIFIED, rows=ROWS)
    for row in nonempty(bronze.admit(staged, loaded_at=LOADED)):
        lineage = (row.source_file, row.source_modified_at, row.loaded_at)
        assert lineage == (PATH, MODIFIED, LOADED), row


def test_the_row_count_equals_the_admitted_file_rows() -> None:
    """A.15: the rows admitted from a file are exactly as many as the file holds."""
    assert hasattr(bronze, "admit"), "bronze admits nothing yet"
    staged = bronze.StagedFile(path=PATH, modified_at=MODIFIED, rows=ROWS)
    assert len(bronze.admit(staged, loaded_at=LOADED)) == len(ROWS)


def _refusal(statement: str) -> str:
    try:
        bronze.refused(statement)
    except bronze.AppendOnlyError as refusal:
        return str(refusal)
    return ""


def test_bronze_refuses_an_update_or_delete() -> None:
    """B.13: bronze is declared append-only, and an UPDATE or DELETE on it is refused."""
    assert bronze.APPEND_ONLY == {"delta.appendOnly": "true"}, bronze.APPEND_ONLY
    assert "append-only" in _refusal("UPDATE bronze_train SET target = 0")
    assert "append-only" in _refusal("  delete FROM bronze_train WHERE row_id = 0")
    kept = "INSERT INTO bronze_train SELECT * FROM staged"
    assert _refusal(kept) == "", kept
    assert bronze.refused(kept) == kept
