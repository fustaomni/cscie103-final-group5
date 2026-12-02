# tests/test_ml_004_pre.py
"""Registered MLflow reproducibility is gated before merge (E.14, ML-004).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import model_reproducibility
from check_all import GATES, selected
from model_reproducibility import DECLARATION

GATE = ("scripts/model_reproducibility.py",)
DECLARED = (
    'contract = "model-reproducibility/v1"\n'
    'logged = ["git_commit", "feature_version", "source_clone", "fingerprint", "splits", '
    '"parameters", "runtime", "run_id", "model_version"]\n'
    'signature = "REQUIRED"\n'
    'test_artifacts = "REQUIRED"\n'
    'recreation = "ONE_RUN_RECREATED"\n'
    'labels = ["EXACT", "LINEAGE_ONLY"]\n'
)
MISSING = DECLARED.replace('labels = ["EXACT", "LINEAGE_ONLY"]\n', "")
WRONG = DECLARED.replace('signature = "REQUIRED"', "signature = 1")
BREACHES = [
    pytest.param('"run_id", ', "", "a registered run logs its run_id", id="logged"),
    pytest.param(
        'signature = "REQUIRED"',
        'signature = "OPTIONAL"',
        "the model signature is validated before merge",
        id="signature",
    ),
    pytest.param(
        'test_artifacts = "REQUIRED"',
        'test_artifacts = "SKIPPED"',
        "the test artifacts are validated before merge",
        id="artifacts",
    ),
    pytest.param(
        'recreation = "ONE_RUN_RECREATED"',
        'recreation = "NONE"',
        "one run is recreated from its source clone and fingerprint",
        id="recreation",
    ),
    pytest.param(
        '["EXACT", "LINEAGE_ONLY"]',
        '["EXACT", "CLOSE_ENOUGH"]',
        "a recreated run is labelled EXACT or LINEAGE_ONLY",
        id="labels",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = model_reproducibility.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ml_004_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.14: the gate exits non-zero when a model could register without its signature."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('signature = "REQUIRED"', 'signature = "OPTIONAL"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the model signature is validated before merge" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ml_004_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """E.14: every rule of runs.model_reproducibility fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_model_reproducibility_gate_runs_in_ci() -> None:
    """E.14: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_reproducibility_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """E.14: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
