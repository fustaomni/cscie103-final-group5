# tests/test_ops_006_pre.py
"""Disaster recovery data reconstruction is gated before merge (F.37, OPS-006).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import dr_reconstruction
from check_all import GATES, selected
from dr_reconstruction import RECONSTRUCTION

GATE = ("scripts/dr_reconstruction.py",)
DECLARED = (
    'contract = "dr-reconstruction/v1"\n'
    'production = "prosumers"\n'
    'rebuilt_into = "prosumers_dr"\n'
    'claimed = "FUNCTIONAL"\n'
    "[checks]\n"
    "source_manifest = false\n"
    "training_fingerprint = false\n"
    "layer_fingerprints = false\n"
    "gold_rule = false\n"
)
MISSING = DECLARED.replace('rebuilt_into = "prosumers_dr"\n', "")
WRONG = DECLARED.replace("gold_rule = false", 'gold_rule = "no"')
BREACHES = [
    pytest.param(
        'claimed = "FUNCTIONAL"',
        'claimed = "exact historical recovery"',
        "the reconstruction is called exact historical recovery, not EXACT or FUNCTIONAL",
        id="naming",
    ),
    pytest.param(
        'claimed = "FUNCTIONAL"',
        'claimed = "EXACT"',
        "the reconstruction claims EXACT but its source_manifest check failed",
        id="overclaimed",
    ),
    pytest.param(
        "= false",
        "= true",
        "the reconstruction claims FUNCTIONAL but its checks give EXACT",
        id="underclaimed",
    ),
    pytest.param(
        'rebuilt_into = "prosumers_dr"',
        'rebuilt_into = "prosumers"',
        "the reconstruction was rebuilt into prosumers, the production namespace",
        id="namespace",
    ),
]


def _repo(root: Path, reconstruction: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if reconstruction is not None:
        (root / RECONSTRUCTION).write_text(reconstruction, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = dr_reconstruction.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ops_006_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.37: the gate exits non-zero when a reconstruction claims EXACT over a failed check."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = (
        DECLARED.replace("= false", "= true")
        .replace("gold_rule = true", "gold_rule = false")
        .replace('claimed = "FUNCTIONAL"', 'claimed = "EXACT"')
    )
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the reconstruction claims EXACT but its gold_rule check failed" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ops_006_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.37: every rule of runs.dr_reconstruction fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_dr_reconstruction_gate_runs_in_ci() -> None:
    """F.37: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_dr_reconstruction_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.37: a reconstruction record that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert RECONSTRUCTION in said, said
