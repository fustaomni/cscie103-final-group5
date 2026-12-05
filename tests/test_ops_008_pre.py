# tests/test_ops_008_pre.py
"""RPO/RTO and full recovery objectives are gated before merge (F.39, OPS-008).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import recovery_objectives
from check_all import GATES, selected
from recovery_objectives import OBJECTIVES

GATE = ("scripts/recovery_objectives.py",)
DECLARED = (
    'contract = "recovery-objectives/v1"\n'
    "rpo_hours = 24\n"
    "rto_hours = 4\n"
    "steps = [\n"
    '  "kaggle_download",\n'
    '  "schemas_grants_row_filters",\n'
    '  "bronze_to_gold",\n'
    '  "model_retrain_register",\n'
    '  "champion_alias",\n'
    '  "scoring",\n'
    '  "jobs",\n'
    '  "dashboard_publish_schedule",\n'
    "]\n"
    "timed_separately = true\n"
    'partial_label = "PARTIAL RECOVERY"\n'
)
MISSING = DECLARED.replace("rto_hours = 4\n", "")
WRONG = DECLARED.replace("timed_separately = true", 'timed_separately = "yes"')
BREACHES = [
    pytest.param(
        "rpo_hours = 24",
        "rpo_hours = 48",
        "the RPO loses more than one daily batch",
        id="rpo",
    ),
    pytest.param(
        '  "scoring",\n',
        "",
        "recovery does not include scoring",
        id="steps",
    ),
    pytest.param(
        "timed_separately = true",
        "timed_separately = false",
        "recovery steps are not timed separately",
        id="timed",
    ),
    pytest.param(
        'partial_label = "PARTIAL RECOVERY"',
        'partial_label = "RECOVERED"',
        "a skipped or reused step is not labelled PARTIAL RECOVERY",
        id="partial",
    ),
]


def _repo(root: Path, objectives: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if objectives is not None:
        (root / OBJECTIVES).write_text(objectives, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = recovery_objectives.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ops_008_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.39: the gate exits non-zero when the RTO is relaxed past 4 hours, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace("rto_hours = 4\n", "rto_hours = 6\n")
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the RTO exceeds 4 hours" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ops_008_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.39: every rule of runs.recovery_objectives fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_recovery_objectives_gate_runs_in_ci() -> None:
    """F.39: wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == GATE]
    assert len(gates) == 1, GATES
    (gate,) = gates
    assert gate.runs_in_ci, gate
    for toolchain in ("nix", "mise"):
        ran = selected(GATES, hooks=False, ci=True, toolchain=toolchain)
        assert gate in ran, (toolchain, [spec.name for spec in ran])


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_recovery_objective_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.39: recovery objectives that cannot be validated are refused, naming them."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert OBJECTIVES in said, said
