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
