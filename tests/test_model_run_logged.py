# tests/test_model_run_logged.py
"""E.35: the model task knows the commit its bundle was deployed from.

The job declares git_commit once, defaulting to ${bundle.git.commit}, which the CLI reads from git
and never takes from config. Job parameters reach every keyword-configured wheel task, and
settings() keeps it, so the run the model task logs can name the code that trained it.
"""

from __future__ import annotations

from pathlib import Path

from prosumers_pipeline.runtime import settings

ROOT = Path(__file__).resolve().parents[1]
SHA = "0123456789abcdef0123456789abcdef01234567"
BASE = ["--catalog", "c", "--schema", "s"]


def test_the_deploy_commit_reaches_the_task_as_a_setting() -> None:
    assert settings([*BASE, f"--git_commit={SHA}"]).git_commit == SHA


def test_a_task_run_by_hand_carries_no_commit() -> None:
    assert settings(BASE).git_commit == ""


def test_the_job_passes_the_commit_the_bundle_was_deployed_from() -> None:
    job = (ROOT / "resources" / "daily_job.yml").read_text(encoding="utf-8")
    assert "        - name: git_commit\n          default: ${bundle.git.commit}\n" in job
