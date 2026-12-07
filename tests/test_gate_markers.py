# tests/test_gate_markers.py
"""Every pytest marker the default run deselects has a gate that runs it (F.138).

pyproject.toml's addopts deselects markers from the hermetic run (`-m "not integration and not
spark"`). A deselected marker no gate selects is a set of proofs that exist and never execute:
worse than none, because they look like coverage. check:ci's gates must select each one.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Sequence
from pathlib import Path

import yaml

from check_all import GATES, JOBS, run_check, selected
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent


def _deselected() -> set[str]:
    """The markers the default run's `-m` expression excludes."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    addopts = tomllib.loads(text)["tool"]["pytest"]["ini_options"]["addopts"]
    expression = addopts[addopts.index("-m") + 1]
    return set(re.findall(r"not (\w+)", expression))


def _unrun(markers: Iterable[str], commands: Iterable[Sequence[str]]) -> set[str]:
    """The markers no gate command selects with `-m <marker>`."""
    selected = {
        command[at + 1]
        for command in commands
        for at, part in enumerate(command[:-1])
        if part == "-m"
    }
    return set(markers) - selected


def test_every_deselected_marker_runs_in_a_gate() -> None:
    """F.138: integration and spark are each selected by a check:ci gate."""
    markers = nonempty(sorted(_deselected()))
    assert {"integration", "spark"} <= set(markers), markers
    missing = _unrun(markers, (gate.command for gate in GATES))
    assert missing == set(), missing


def test_a_marker_no_gate_runs_is_refused() -> None:
    """F.138: a deselected marker without a gate is named, not passed over."""
    commands = [("uv", "run", "pytest", "-m", "integration"), ("uv", "run", "pytest")]
    assert _unrun(["integration", "spark"], commands) == {"spark"}


def _ci_legs() -> set[str]:
    """The job names ci.yml's gate matrix starts a leg for."""
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    return set(yaml.safe_load(text)["jobs"]["check"]["strategy"]["matrix"]["job"])


def _ci_gates(job: str | None = None) -> list[str]:
    """The names of the gates check:ci runs, in one leg when a job is named."""
    return [gate.name for gate in selected(GATES, hooks=False, ci=True, toolchain="nix", job=job)]


def test_every_gate_job_has_a_ci_leg() -> None:
    """F.138: a gate declared into a job ci.yml starts no leg for would never run."""
    assert _ci_legs() == set(JOBS), (_ci_legs(), JOBS)
    assert {gate.job for gate in GATES} <= set(JOBS)


def test_the_ci_legs_partition_the_ci_gates() -> None:
    """F.138: each CI gate runs in exactly one leg, and the spark proofs run in their own."""
    legs = [name for job in JOBS for name in _ci_gates(job)]
    assert sorted(legs) == sorted(_ci_gates()), legs
    assert _ci_gates("spark") == ["test (spark)"], _ci_gates("spark")


def test_every_spark_shard_runs_its_own_share_of_the_proofs() -> None:
    """F.157: the spark leg runs as numbered shards, each naming its group to pytest-split."""
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    check = yaml.safe_load(text)["jobs"]["check"]
    matrix = check["strategy"]["matrix"]
    excluded = matrix.get("exclude", [])
    legs = [
        (job, shard)
        for job in matrix["job"]
        for shard in matrix["shard"]
        if {"job": job, "shard": shard} not in excluded
    ]
    spark = sorted(shard for job, shard in legs if job == "spark")
    assert len(spark) > 1 and spark == list(range(1, len(spark) + 1)), legs
    assert [shard for job, shard in legs if job == "gate"] == [1], legs
    gate = next(step for step in check["steps"] if step.get("name") == "mise run check:ci")
    addopts = gate["env"]["PYTEST_ADDOPTS"]
    assert f"--splits {len(spark)} --group" in addopts, addopts
    assert "matrix.shard" in addopts and "matrix.job == 'spark'" in addopts, addopts


def test_an_unknown_job_is_refused_before_any_gate_runs() -> None:
    """F.138: a misspelt --job would select no gate and pass; it is refused instead."""
    assert run_check(["check_all.py", "--ci", "--job", "sparks"], GATES) == 2
