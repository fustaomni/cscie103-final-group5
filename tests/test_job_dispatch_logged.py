# tests/test_job_dispatch_logged.py
"""job:dispatch names the prod run from deploy.yml's own log, never a member's sign-in (F.246).

The CI principal starts the job in deploy.yml, and the Databricks CLI logs the run's page as it
starts; a laptop whose Databricks sign-in had expired named no run for a run that succeeded
(deploy.yml run 50415816808). These proofs script gh's answers and refuse any Databricks read,
so nothing here reaches GitHub or Databricks.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

import pytest

from job_dispatch import _logged, main

HEAD = "e" * 40
RUN_ID = 12
DATABRICKS_RUN = 455644833
WORKFLOW = ".github/workflows/deploy.yml"
GATE_PASSED = {"id": 2, "name": "quality gate", "status": "completed", "conclusion": "success"}
RUNNING = {"id": RUN_ID, "path": WORKFLOW, "head_sha": HEAD, "status": "in_progress"}
SUCCEEDED = {**RUNNING, "status": "completed", "conclusion": "success"}
HOST = "https://dbc-c7e8aa56-e393.cloud.databricks.com"
LEGACY_PAGE = f"Run URL: {HOST}/?o=1#job/77/run/{DATABRICKS_RUN}"
CURRENT_PAGE = f"Run URL: {HOST}/jobs/77/runs/{DATABRICKS_RUN + 1}"


class FakeGh:
    """gh as job_dispatch calls it, including the dispatched workflow run's log."""

    def __init__(self, log: str, *, logged: int = 0) -> None:
        self.calls: list[list[str]] = []
        self.log = log
        self.logged = logged
        self.runs: list[Mapping[str, object]] = [RUNNING, SUCCEEDED]
        self.checks: Sequence[Mapping[str, object]] = [GATE_PASSED]

    def __call__(self, args: list[str]) -> tuple[int, str]:
        self.calls.append(list(args))
        if args == ["run", "view", str(RUN_ID), "--log"]:
            return self.logged, self.log
        if args[:3] == ["api", "-X", "POST"]:
            return 0, json.dumps({"workflow_run_id": RUN_ID, "run_url": "u", "html_url": "h"})
        if args[-1].endswith("/commits/main"):
            return 0, json.dumps({"sha": HEAD})
        if args[-1].endswith("/check-runs"):
            payload = {"total_count": len(self.checks), "check_runs": list(self.checks)}
            return 0, json.dumps(payload)
        if args[-1].endswith("/status"):
            return 0, json.dumps({"state": "success", "statuses": []})
        if args[-1].endswith(f"/actions/runs/{RUN_ID}"):
            seen = self.runs.pop(0) if len(self.runs) > 1 else self.runs[0]
            return 0, json.dumps(seen)
        return 0, ""


def _never(_name: str, _since: int) -> int | None:
    raise AssertionError("a member's Databricks sign-in was read")


def _named(gh: FakeGh, capsys: pytest.CaptureFixture[str]) -> object:
    code = main(
        ["prosumers_daily"],
        gh=gh,
        resolve=lambda _job: "prosumers-daily_gh",
        read=_never,
        output=lambda _ran: (),
        sleep=lambda _: None,
    )
    printed = json.loads(capsys.readouterr().out)
    assert code == 0, printed
    assert printed["code"] == "job_ran", printed
    return printed["data"]["databricks_run"]


def test_the_run_is_named_from_the_workflow_log(capsys: pytest.CaptureFixture[str]) -> None:
    """F.246: the run page bundle:run logged names the run; Databricks is never read."""
    assert _named(FakeGh(f"deploy\t{LEGACY_PAGE}\n"), capsys) == DATABRICKS_RUN


def test_the_current_run_page_form_is_read(capsys: pytest.CaptureFixture[str]) -> None:
    """F.246: the CLI's /jobs/<job>/runs/<run> page form names the run as well."""
    assert _named(FakeGh(f"deploy\t{CURRENT_PAGE}\n"), capsys) == DATABRICKS_RUN + 1


def test_the_last_run_page_logged_is_named() -> None:
    """F.246: a log naming two pages names the later one, the run bundle:run last started."""
    gh = FakeGh(f"{LEGACY_PAGE}\nretrying\n{CURRENT_PAGE}\n")
    assert _logged(gh, RUN_ID) == DATABRICKS_RUN + 1


def test_an_unreadable_log_names_no_run() -> None:
    """F.246: gh failing to read the log names nothing, whatever text it printed."""
    assert _logged(FakeGh(CURRENT_PAGE, logged=1), RUN_ID) is None
