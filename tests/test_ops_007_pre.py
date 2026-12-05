# tests/test_ops_007_pre.py
"""Model reconstruction equivalence is gated before merge (F.38, OPS-007).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import model_reconstruction
from check_all import GATES, selected
from model_reconstruction import RECONSTRUCTION

GATE = ("scripts/model_reconstruction.py",)
DECLARED = (
    'contract = "model-reconstruction/v1"\n'
    "same_commit = true\n"
    "same_seed = true\n"
    "mae_relative_tolerance = 0.005\n"
    "prediction_tolerance = 1e-6\n"
    'equivalent_label = "NUMERICALLY EQUIVALENT"\n'
    'failing_label = "NOT EQUIVALENT"\n'
)
MISSING = DECLARED.replace("mae_relative_tolerance = 0.005\n", "")
WRONG = DECLARED.replace("same_seed = true", 'same_seed = "yes"')
BREACHES = [
    pytest.param(
        "same_commit = true",
        "same_commit = false",
        "the rebuild does not use the same commit",
        id="commit",
    ),
    pytest.param(
        "same_seed = true",
        "same_seed = false",
        "the rebuild does not use the same seed",
        id="seed",
    ),
    pytest.param(
        "prediction_tolerance = 1e-6",
        "prediction_tolerance = 1e-3",
        "the prediction tolerance is looser than 1e-6",
        id="prediction",
    ),
    pytest.param(
        'equivalent_label = "NUMERICALLY EQUIVALENT"',
        'equivalent_label = "IDENTICAL"',
        "a passing rebuild is not labelled NUMERICALLY EQUIVALENT",
        id="equivalent",
    ),
    pytest.param(
        'failing_label = "NOT EQUIVALENT"',
        'failing_label = "FAILED"',
        "a failing rebuild is not labelled NOT EQUIVALENT",
        id="not-equivalent",
    ),
]


def _repo(root: Path, reconstruction: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if reconstruction is not None:
        (root / RECONSTRUCTION).write_text(reconstruction, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = model_reconstruction.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ops_007_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.38: the gate exits non-zero when the MAE tolerance is loosened, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace("mae_relative_tolerance = 0.005", "mae_relative_tolerance = 0.05")
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the MAE tolerance is looser than 0.5%" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ops_007_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.38: every rule of runs.model_reconstruction fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_model_reconstruction_gate_runs_in_ci() -> None:
    """F.38: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_reconstruction_rule_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.38: a reconstruction rule that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert RECONSTRUCTION in said, said
