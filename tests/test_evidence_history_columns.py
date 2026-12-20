# tests/test_evidence_history_columns.py
"""evidence:compose reads DESCRIBE HISTORY by column name, never by position (F.248).

Prod's history answered a boolean where operationMetrics was expected, and release-candidate
failed to compose (deploy.yml run 50478123953). These proofs answer the Statement Execution API
from a script, with the history's columns in an order the documentation does not give.
"""

from __future__ import annotations

import json

import pytest

from evidence_compose import (
    JOB_COLUMN,
    METRICS,
    OPERATION,
    VERSION,
    DatabricksWorkspace,
    QueryFailedError,
    _Statement,
)

METRICS_JSON = json.dumps({"numOutputRows": "7"})
JOB_JSON = json.dumps({"jobRunId": "662211706668937"})
# A column served ahead of the documented ones, as prod's history did.
SERVED = (
    "version",
    "added",
    "timestamp",
    "userId",
    "userName",
    "operation",
    "operationParameters",
    "job",
    "notebook",
    "clusterId",
    "readVersion",
    "isolationLevel",
    "isBlindAppend",
    "operationMetrics",
)
ROW = ("3", "x", "t", "u", "n", "WRITE", "{}", JOB_JSON, None, "c", "2", "S", "false", METRICS_JSON)


class _Served(DatabricksWorkspace):
    def __init__(self, columns: tuple[str, ...], row: tuple[str | None, ...]) -> None:
        self.answer = _Statement.model_validate(
            {
                "status": {"state": "SUCCEEDED"},
                "manifest": {"schema": {"columns": [{"name": one} for one in columns]}},
                "result": {"data_array": [list(row)]},
            }
        )

    def declared(self) -> str | None:
        return "warehouse"

    def listed(self) -> tuple[str, ...]:
        return ("warehouse",)

    def posted(self, body: dict[str, object]) -> _Statement:
        return self.answer


def test_history_is_read_by_column_name() -> None:
    """F.248: each column composing reads is found by its name, wherever it is served."""
    rows = _Served(SERVED, ROW).rows("DESCRIBE HISTORY `c`.`s`.`t`")
    assert rows is not None
    assert rows[0][VERSION] == "3"
    assert rows[0][OPERATION] == "WRITE"
    assert rows[0][JOB_COLUMN] == JOB_JSON
    assert rows[0][METRICS] == METRICS_JSON


def test_a_history_lacking_a_read_column_is_refused() -> None:
    """F.248: a history with no operationMetrics halts composing, naming the column."""
    columns, row = SERVED[:-1], ROW[:-1]
    with pytest.raises(QueryFailedError, match="operationMetrics"):
        _Served(columns, row).rows("DESCRIBE HISTORY `c`.`s`.`t`")


def test_any_other_statement_is_returned_as_served() -> None:
    """F.248: only the history is laid out by name; a count keeps the columns it was served."""
    rows = _Served(("count(1)",), ("5",)).rows("SELECT count(*) FROM `c`.`s`.`t`")
    assert rows == (("5",),)
