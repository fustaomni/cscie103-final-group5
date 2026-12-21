# tests/test_staging_dispatch.py
"""deploy.yml deploys the target it is dispatched with (F.255).

The deploy step's own script runs here under bash with mise replaced by a recorder, so each proof
reads the exact commands a dispatch would run, and nothing reaches GitHub or Databricks.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "deploy.yml"
STEP = "deploy the prod target"


def _at(value: object, *keys: object) -> object:
    """The value under each key in turn, failing loudly where a level is not a mapping."""
    for key in keys:
        assert isinstance(value, dict), value
        value = value[key]
    return value


def _workflow() -> object:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _inputs() -> object:
    workflow = _workflow()
    assert isinstance(workflow, dict)
    # YAML 1.1 reads the bare key on as true, so the triggers sit under either key.
    triggers = workflow["on"] if "on" in workflow else workflow[True]
    return _at(triggers, "workflow_dispatch", "inputs")


def _script() -> str:
    steps = _at(_workflow(), "jobs", "deploy", "steps")
    assert isinstance(steps, list)
    for step in steps:
        if isinstance(step, dict) and step.get("name") == STEP:
            script = step["run"]
            assert isinstance(script, str)
            return script
    raise AssertionError(STEP)


def _ran(tmp_path: Path, target: str, through: str = "") -> list[str]:
    """The mise commands the deploy step runs for a dispatch, in order."""
    log = tmp_path / "mise.log"
    recorder = tmp_path / "mise"
    recorder.write_text('#!/bin/sh\necho "$*" >> "$MISE_LOG"\n', encoding="utf-8")
    recorder.chmod(0o755)
    bash = shutil.which("bash")
    assert bash is not None
    env = {
        **os.environ,
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "MISE_LOG": str(log),
        "TARGET": target,
        "THROUGH": through,
        "JOB": "prosumers_daily",
        "INJECT": "",
        "UNBIND": "",
    }
    shell = [bash, "--noprofile", "--norc", "-eo", "pipefail", "-c", _script()]
    done = subprocess.run(shell, env=env, check=False, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return log.read_text(encoding="utf-8").splitlines()


def test_deploy_yml_deploys_the_target_it_is_dispatched_with(tmp_path: Path) -> None:
    """A staging dispatch deploys, lands through its block and runs on staging, never prod."""
    assert _at(_inputs(), "target", "options") == ["prod", "staging"]
    assert _ran(tmp_path, "staging", "5") == [
        "run run deploy:preflight staging",
        "run run bundle:deploy staging",
        "run run landing:fetch staging --through 5",
        "run run bundle:run prosumers_daily staging",
    ]


def test_a_dispatch_without_a_target_deploys_prod(tmp_path: Path) -> None:
    """With no target named, a dispatch deploys and runs prod exactly as before F.255."""
    assert _at(_inputs(), "target", "default") == "prod"
    assert _ran(tmp_path, "prod") == [
        "run run deploy:preflight prod",
        "run run bundle:deploy prod",
        "run run landing:fetch prod",
        "run run bundle:run prosumers_daily prod",
    ]
