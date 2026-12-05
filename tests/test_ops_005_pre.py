# tests/test_ops_005_pre.py
"""Benchmark correctness before speed is gated before merge (F.36, OPS-005).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import benchmark_correctness
from benchmark_correctness import DECLARATION
from check_all import GATES, selected

GATE = ("scripts/benchmark_correctness.py",)
DECLARED = (
    'contract = "benchmark-correctness/v1"\n'
    "layouts = 4\n"
    'order = "CORRECTNESS_GATE_THEN_TIMING"\n'
    'exact_compare = "KEYS_MULTIPLICITIES_INTEGERS_DECIMALS"\n'
    'double_tolerance = "RELATIVE_1E-9_OF_MAX_ABS_A_ABS_B_1_KWH"\n'
    'failed_layout = "MARKED_FAILED_NEVER_RANKED"\n'
    'runs = "ONE_COLD_FIVE_WARM_MEDIAN"\n'
    'result_cache = "OFF"\n'
    'copies = "FINGERPRINT_EQUAL_TO_SOURCE"\n'
    'projections = "LABELLED_NEVER_CLAIMED"\n'
)
MISSING = DECLARED.replace('projections = "LABELLED_NEVER_CLAIMED"\n', "")
WRONG = DECLARED.replace("layouts = 4", 'layouts = "four"')
BREACHES = [
    pytest.param(
        "layouts = 4",
        "layouts = 2",
        "four layouts are benchmarked",
        id="layouts",
    ),
    pytest.param(
        '"CORRECTNESS_GATE_THEN_TIMING"',
        '"TIMING_ONLY"',
        "correctness is gated before any timing",
        id="order",
    ),
    pytest.param(
        '"KEYS_MULTIPLICITIES_INTEGERS_DECIMALS"',
        '"KEYS_ONLY"',
        "keys, multiplicities, integers and decimals compare exactly",
        id="exact",
    ),
    pytest.param(
        '"RELATIVE_1E-9_OF_MAX_ABS_A_ABS_B_1_KWH"',
        '"ANY"',
        "doubles compare within a declared relative tolerance",
        id="tolerance",
    ),
    pytest.param(
        '"MARKED_FAILED_NEVER_RANKED"',
        '"RANKED_ANYWAY"',
        "a layout whose result differs is failed and never ranked",
        id="failed",
    ),
    pytest.param(
        '"ONE_COLD_FIVE_WARM_MEDIAN"',
        '"ONE_RUN"',
        "one cold and five warm runs, median reported",
        id="runs",
    ),
    pytest.param(
        'result_cache = "OFF"',
        'result_cache = "ON"',
        "the result cache is off",
        id="cache",
    ),
    pytest.param(
        '"FINGERPRINT_EQUAL_TO_SOURCE"',
        '"ASSUMED"',
        "each layout copy is fingerprint-equal to its source",
        id="copies",
    ),
    pytest.param(
        '"LABELLED_NEVER_CLAIMED"',
        '"CLAIMED"',
        "scale projections are labelled, never claimed",
        id="projections",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = benchmark_correctness.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ops_005_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.36: the gate exits non-zero when timing would run without the correctness gate."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"CORRECTNESS_GATE_THEN_TIMING"', '"TIMING_ONLY"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "correctness is gated before any timing" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ops_005_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.36: every rule of runs.benchmark_correctness fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_benchmark_correctness_gate_runs_in_ci() -> None:
    """F.36: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_benchmark_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.36: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
