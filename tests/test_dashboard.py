# tests/test_dashboard.py
"""Dashboard queries are saved, parameterized SQL over report_published alone (D.3, BI-001).

contracts/dashboard-datasets.toml declares how every dataset reads: report_published only,
saved SQL, explicit columns, the date and county parameters, and batch_id and model_version
shown. Each saved query is held to that declaration here, so a dataset that reads another
table, selects *, drops a parameter or hides the batch or the model is refused before merge.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from nonvacuous import nonempty
from prosumers_pipeline.gold.report import REPORT_COLUMNS

ROOT = Path(__file__).resolve().parent.parent
QUERIES = ROOT / "src" / "prosumers_pipeline" / "dashboard" / "queries"
CONTRACT = ROOT / "contracts" / "dashboard-datasets.toml"
ITEM = re.compile(r"^(?P<column>[a-z_]+)(?:\s+as\s+(?P<alias>[a-z_]+))?$")
SOURCE = re.compile(r"\b(?:from|join)\s+([a-z_.`]+)")


def _statement(path: Path) -> str:
    """The query's SQL on one line, lowercased, its comment lines left out."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return " ".join(line for line in lines if not line.strip().startswith("--")).lower()


def test_every_dataset_reads_only_report_published_with_explicit_columns() -> None:
    """Each saved query reads report_published, names its columns and shows batch and model."""
    declared = tomllib.loads(CONTRACT.read_text(encoding="utf-8"))
    assert declared["reads"] == "REPORT_PUBLISHED_ONLY", declared
    assert declared["columns"] == "EXPLICIT", declared
    for query in nonempty(sorted(QUERIES.glob("*.sql"))):
        sql = _statement(query)
        assert SOURCE.findall(sql) == ["report_published"], (query.name, SOURCE.findall(sql))
        listed = sql.split("select", 1)[1].split(" from ", 1)[0]
        shown: set[str] = set()
        for item in nonempty(listed.split(",")):
            found = ITEM.match(item.strip())
            assert found is not None, (query.name, item)
            assert found["column"] in REPORT_COLUMNS, (query.name, found["column"])
            shown.add(found["alias"] or found["column"])
        assert set(declared["shows"]) <= shown, (query.name, shown)
        for parameter in nonempty(declared["parameters"]):
            assert f":{parameter}" in sql, (query.name, parameter)
