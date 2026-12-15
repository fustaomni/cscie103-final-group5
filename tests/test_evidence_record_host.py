# tests/test_evidence_record_host.py
"""evidence:record keeps a run's page without the workspace host (F.234, D.52).

The run is scripted, so nothing reaches Databricks; the record written under tmp_path is read back.
"""

from __future__ import annotations

import json
from pathlib import Path

from evidence_record import JOB, main

RUN_ID = 7
HOST = "https://workspace.example.cloud.databricks.com"


def _run() -> str:
    return json.dumps(
        {
            "run_id": RUN_ID,
            "job_id": 3,
            "run_name": JOB,
            "state": {"life_cycle_state": "TERMINATED", "result_state": "SUCCESS"},
            "run_page_url": f"{HOST}/?o=1#job/3/run/{RUN_ID}",
        }
    )


def test_a_recorded_run_holds_no_workspace_host(tmp_path: Path) -> None:
    """F.234: the committed record names its run's page by path, so no host is copied into it."""
    assert main([str(RUN_ID)], get=lambda _: (0, _run()), root=tmp_path) == 0
    text = (tmp_path / "evidence" / "runs" / f"{RUN_ID}.json").read_text(encoding="utf-8")
    assert HOST not in text, text
    assert json.loads(text)["run_page_url"] == f"/?o=1#job/3/run/{RUN_ID}", text
