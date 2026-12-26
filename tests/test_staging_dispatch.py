# tests/test_staging_dispatch.py
"""deploy.yml deploys the target it is dispatched with (F.255).

The deploy step's own script runs here under bash with mise replaced by a recorder, so each proof
reads the exact commands a dispatch would run, and nothing reaches GitHub or Databricks.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "deploy.yml"
STEP = "deploy the prod target"
# F.255 part 2: what job:dispatch's fake GitHub and Databricks answer.
DEPLOY = ".github/workflows/deploy.yml"
HEAD = "e" * 40
RUN = 12
DATABRICKS_RUN = 7
STAGED = "prosumers-daily_staging_gh"


class _Input(BaseModel):
    default: str = ""
    options: tuple[str, ...] = ()


class _Dispatch(BaseModel):
    inputs: dict[str, _Input]


class _Triggers(BaseModel):
    workflow_dispatch: _Dispatch


class _Step(BaseModel):
    name: str = ""
    run: str = ""


class _Job(BaseModel):
    steps: tuple[_Step, ...]


class _Workflow(BaseModel):
    """deploy.yml as these proofs read it: its dispatch inputs and its jobs' steps."""

    on: _Triggers
    jobs: dict[str, _Job]


def _workflow() -> _Workflow:
    loaded = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    # YAML 1.1 reads the bare key on as true, so it is named back before validation.
    named = {("on" if key is True else key): value for key, value in loaded.items()}
    return _Workflow.model_validate(named)


def _inputs() -> dict[str, _Input]:
    return _workflow().on.workflow_dispatch.inputs


def _script() -> str:
    steps = _workflow().jobs["deploy"].steps
    return next(step.run for step in steps if step.name == STEP)


def _ran(tmp_path: Path, target: str, through: str = "", unbind: str = "") -> list[str]:
    """The mise commands the deploy step runs for a dispatch, in order."""
    log = tmp_path / "mise.log"
    recorder = tmp_path / "mise"
    recorder.write_text('#!/bin/sh\necho "$*" >> "$MISE_LOG"\n', encoding="utf-8")
    recorder.chmod(0o755)
    bash = shutil.which("bash") or "/bin/bash"
    env = {
        **os.environ,
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "MISE_LOG": str(log),
        "TARGET": target,
        "THROUGH": through,
        "JOB": "prosumers_daily",
        "INJECT": "",
        "UNBIND": unbind,
    }
    shell = [bash, "--noprofile", "--norc", "-eo", "pipefail", "-c", _script()]
    done = subprocess.run(shell, env=env, check=False, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return log.read_text(encoding="utf-8").splitlines()


def test_deploy_yml_deploys_the_target_it_is_dispatched_with(tmp_path: Path) -> None:
    """A staging dispatch deploys, lands through its block and runs on staging, never prod."""
    assert _inputs()["target"].options == ("prod", "staging")
    assert _ran(tmp_path, "staging", "5") == [
        "run run deploy:preflight staging",
        "run run bundle:deploy staging",
        "run run landing:fetch staging --through 5",
        "run run bundle:run prosumers_daily staging",
    ]


def test_a_staging_dispatch_unbinds_before_it_deploys(tmp_path: Path) -> None:
    """F.272: a staging replay lets go of what its plan recreates before it deploys anything."""
    keys = "schemas.prosumers volumes.prosumers_raw"
    assert _ran(tmp_path, "staging", "5", keys)[:2] == [
        "run run bundle:unbind staging schemas.prosumers volumes.prosumers_raw",
        "run run deploy:preflight staging",
    ]


def test_a_dispatch_without_a_target_deploys_prod(tmp_path: Path) -> None:
    """With no target named, a dispatch deploys and runs prod exactly as before F.255."""
    assert _inputs()["target"].default == "prod"
    assert _ran(tmp_path, "prod") == [
        "run run deploy:preflight prod",
        "run run bundle:deploy prod",
        "run run landing:fetch prod",
        "run run bundle:run prosumers_daily prod",
    ]


class _Gh:
    """gh as job_dispatch calls it: main's head, a passed gate, the dispatch and its run."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def dispatches(self) -> list[list[str]]:
        return [call for call in self.calls if call[:3] == ["api", "-X", "POST"]]

    def __call__(self, args: list[str]) -> tuple[int, str]:
        self.calls.append(list(args))
        if args[:3] == ["api", "-X", "POST"]:
            return 0, json.dumps({"workflow_run_id": RUN, "run_url": "u", "html_url": "h"})
        if args[-1].endswith("/commits/main"):
            return 0, json.dumps({"sha": HEAD})
        if args[-1].endswith("/check-runs"):
            passed = {"status": "completed", "conclusion": "success"}
            check = {"id": 2, "name": "quality gate", **passed}
            return 0, json.dumps({"total_count": 1, "check_runs": [check]})
        if args[-1].endswith("/status"):
            return 0, json.dumps({"state": "success", "statuses": []})
        if args[-1].endswith(f"/actions/runs/{RUN}"):
            done = {"id": RUN, "path": DEPLOY, "head_sha": HEAD, "status": "completed"}
            return 0, json.dumps({**done, "conclusion": "success"})
        return 0, ""


def _dispatched(argv: list[str], gh: _Gh, names: list[str]) -> int:
    from job_dispatch import main

    def read(name: str, _since: int) -> int:
        names.append(name)
        return DATABRICKS_RUN

    return main(
        argv,
        gh=gh,
        resolve=lambda _job: "prosumers-daily_gh",
        stage=lambda _job: STAGED,
        read=read,
        output=lambda _ran: (),
        sleep=lambda _: None,
        logged=lambda _gh, _made: None,
    )


def test_job_dispatch_names_the_target_and_block(capsys: pytest.CaptureFixture[str]) -> None:
    """F.255: a staging replay dispatches its target and block and reads its staging job."""
    gh = _Gh()
    names: list[str] = []
    argv = ["prosumers_daily", "--target", "staging", "--through", "5"]
    code = _dispatched(argv, gh, names)
    outcome: dict[str, object] = json.loads(capsys.readouterr().out)
    assert code == 0, outcome
    path = "repos/{owner}/{repo}/actions/workflows/deploy.yml/dispatches"
    sent = ["api", "-X", "POST", path, "-f", "ref=main", "-f", "inputs[job]=prosumers_daily"]
    sent += ["-f", "inputs[target]=staging", "-f", "inputs[through]=5"]
    assert gh.dispatches() == [[*sent, "-F", "return_run_details=true"]], gh.calls
    assert names == [STAGED], names
    ran = f"prosumers_daily ran on staging as Databricks run {DATABRICKS_RUN}"
    ran += f" after {DEPLOY} run {RUN}"
    assert outcome["message"] == ran, outcome


def test_job_dispatch_sends_the_keys_to_unbind(capsys: pytest.CaptureFixture[str]) -> None:
    """F.272: schemas.<name> and volumes.<name> words go as deploy.yml's one unbind input."""
    gh = _Gh()
    names: list[str] = []
    keys = ["schemas.prosumers", "volumes.prosumers_raw"]
    argv = ["prosumers_daily", *keys, "--target", "staging", "--through", "5"]
    code = _dispatched(argv, gh, names)
    outcome: dict[str, object] = json.loads(capsys.readouterr().out)
    assert code == 0, outcome
    (sent,) = gh.dispatches()
    assert sent[-4:-2] == ["-f", "inputs[unbind]=schemas.prosumers volumes.prosumers_raw"], sent
    assert "inputs[inject]" not in " ".join(sent), sent


@pytest.mark.parametrize(
    ("argv", "refused"),
    [
        (["prosumers_daily", "--target", "dev"], "ERR_JOB_DISPATCH_TARGET_UNDECLARED"),
        (["prosumers_daily", "--through", "5"], "ERR_JOB_DISPATCH_THROUGH_ON_PROD"),
        (["prosumers_daily", "schemas.prosumers"], "ERR_JOB_DISPATCH_UNBIND_ON_PROD"),
        (
            ["prosumers_daily", "--target", "staging", "--through", "five"],
            "ERR_JOB_DISPATCH_THROUGH_INVALID",
        ),
    ],
)
def test_a_target_or_block_deploy_yml_cannot_honour_is_refused(
    argv: list[str], refused: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.255: an unoffered target, or a block outside a staging replay, dispatches nothing."""
    gh = _Gh()
    names: list[str] = []
    code = _dispatched(argv, gh, names)
    outcome: dict[str, object] = json.loads(capsys.readouterr().out)
    assert code == 2, outcome
    assert refused in str(outcome["message"]), outcome
    assert gh.dispatches() == [], gh.calls
