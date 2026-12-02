# tests/test_ops_009_pre.py
"""Code/data/model rollback distinction is gated before merge (F.40, OPS-009).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import rollback_distinction
from check_all import GATES, selected
from rollback_distinction import ROLLBACKS

GATE = ("scripts/rollback_distinction.py",)
DECLARED = (
    'contract = "rollback-distinction/v1"\n'
    'rollbacks = ["CODE", "DATA", "MODEL"]\n'
    'code_rollback = "PREVIOUS_RELEASE_TAG"\n'
    'data_rollback = "RESTORE_SILVER_THEN_GOLD_MERGE"\n'
    'model_rollback = "CHAMPION_TO_PREVIOUS_VERSION"\n'
    'model_rollback_scope = "FUTURE_SCORING_ONLY"\n'
    "retention_days = 30\n"
    'compatibility_test = "PREVIOUS_TAG_ON_CURRENT_SCHEMA"\n'
)
MISSING = DECLARED.replace('compatibility_test = "PREVIOUS_TAG_ON_CURRENT_SCHEMA"\n', "")
WRONG = DECLARED.replace("retention_days = 30", 'retention_days = "a month"')
BREACHES = [
    pytest.param(
        ', "MODEL"',
        "",
        "code, data and model rollbacks are kept apart",
        id="kinds",
    ),
    pytest.param(
        '"PREVIOUS_RELEASE_TAG"',
        '"LATEST_MAIN"',
        "a code rollback redeploys the previous release tag",
        id="code",
    ),
    pytest.param(
        '"RESTORE_SILVER_THEN_GOLD_MERGE"',
        '"RESTORE_GOLD"',
        "a data rollback restores silver, then the gold MERGE recomputes gold",
        id="data",
    ),
    pytest.param(
        '"CHAMPION_TO_PREVIOUS_VERSION"',
        '"RETRAIN"',
        "a model rollback moves the Champion alias to the previous version",
        id="model",
    ),
    pytest.param(
        '"FUTURE_SCORING_ONLY"',
        '"RESCORE_HISTORY"',
        "a model rollback affects future scoring only",
        id="scope",
    ),
    pytest.param(
        "retention_days = 30",
        "retention_days = 7",
        "silver keeps 30 days of history to restore from",
        id="retention",
    ),
    pytest.param(
        '"PREVIOUS_TAG_ON_CURRENT_SCHEMA"',
        '"NOT_TESTED"',
        "the previous release tag is tested against the current schema",
        id="compat",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / ROLLBACKS).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = rollback_distinction.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ops_009_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.40: the gate exits non-zero when a model rollback rescored history, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"FUTURE_SCORING_ONLY"', '"RESCORE_HISTORY"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a model rollback affects future scoring only" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ops_009_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.40: every rule of runs.rollback_distinction fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_rollback_distinction_gate_runs_in_ci() -> None:
    """F.40: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("contract = [\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_rollback_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.40: a rollback declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert ROLLBACKS in said, said
