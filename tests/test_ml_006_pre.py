# tests/test_ml_006_pre.py
"""E.16: the scoring model-version binding (ML-006) is gated before merge.

Scoring loads the Champion alias, writes one forecast per target hour with its batch, model
version and run, merges, and logs a forecast for an accepted key. Every proof drives the
gate's real entry point.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import scoring_binding
from check_all import GATES, selected
from scoring_binding import DECLARATION

GATE = ("scripts/scoring_binding.py",)
DECLARED = (
    'contract = "scoring-binding/v1"\n'
    'model_alias = "Champion"\n'
    'grain = ["county", "is_business", "product_type", "is_consumption", "datetime"]\n'
    'lineage = ["batch_id", "model_version", "run_id"]\n'
    'write_mode = "MERGE"\n'
    'rejected_log = "ops_rejected_forecasts"\n'
)
MISSING = DECLARED.replace('rejected_log = "ops_rejected_forecasts"\n', "")
WRONG = DECLARED.replace('model_alias = "Champion"', "model_alias = 7")
BREACHES = [
    pytest.param(
        'model_alias = "Champion"',
        'model_alias = "latest"',
        "scoring loads the model through the Champion alias",
        id="alias",
    ),
    pytest.param(
        '"is_consumption", "datetime"]',
        '"is_consumption"]',
        "one forecast per target hour is keyed on datetime",
        id="grain",
    ),
    pytest.param(
        '"model_version", "run_id"]',
        '"model_version"]',
        "every forecast row carries run_id",
        id="lineage",
    ),
    pytest.param(
        'write_mode = "MERGE"',
        'write_mode = "OVERWRITE"',
        "forecasts are merged on the grain, never overwritten",
        id="write",
    ),
    pytest.param(
        'rejected_log = "ops_rejected_forecasts"',
        'rejected_log = "nowhere"',
        "a forecast for an accepted key is logged to ops_rejected_forecasts",
        id="log",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = scoring_binding.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ml_006_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.16: the gate exits non-zero when scoring would load a model outside the Champion."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('model_alias = "Champion"', 'model_alias = "latest"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "scoring loads the model through the Champion alias" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ml_006_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """E.16: every rule of runs.scoring_binding fires on its own breach."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_scoring_binding_gate_runs_in_ci() -> None:
    """E.16: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_scoring_binding_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """E.16: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
