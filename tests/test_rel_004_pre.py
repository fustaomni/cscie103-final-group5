# tests/test_rel_004_pre.py
"""The new insight and its innovation are gated before merge (F.44, REL-004).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import new_insight
from check_all import GATES, selected
from new_insight import DECLARATION

GATE = ("scripts/new_insight.py",)
DECLARED = (
    'contract = "new-insight/v1"\n'
    'statistic = "SPEARMAN_WITHIN_HOUR"\n'
    'framing = "DESCRIPTIVE"\n'
    'interval = "DAY_BLOCK_BOOTSTRAP_95"\n'
    'reproduced_by = ["saved_query", "batch_id"]\n'
    'extension = "NEXT_DAY_IMBALANCE_RISK"\n'
    "new_gold_tables = 1\n"
)
MISSING = DECLARED.replace('framing = "DESCRIPTIVE"\n', "")
WRONG = DECLARED.replace("new_gold_tables = 1", 'new_gold_tables = "one"')
BREACHES = [
    pytest.param(
        '"SPEARMAN_WITHIN_HOUR"',
        '"PEARSON_DAILY"',
        "the insight is a within-hour Spearman correlation",
        id="statistic",
    ),
    pytest.param(
        '"DESCRIPTIVE"',
        '"CAUSAL"',
        "the insight is framed as descriptive, never causal",
        id="framing",
    ),
    pytest.param(
        '"DAY_BLOCK_BOOTSTRAP_95"',
        '"NORMAL_95"',
        "its interval is a 95% day-block bootstrap",
        id="interval",
    ),
    pytest.param(
        '"batch_id"',
        '"run_id"',
        "the insight is reproduced from its saved query and batch_id",
        id="reproduced",
    ),
    pytest.param(
        '"NEXT_DAY_IMBALANCE_RISK"',
        '"PRICE_FORECAST"',
        "the extension is the next-day imbalance risk",
        id="extension",
    ),
    pytest.param(
        "new_gold_tables = 1",
        "new_gold_tables = 3",
        "the extension adds exactly one gold table",
        id="gold-tables",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = new_insight.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_rel_004_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.44: the gate exits non-zero when the insight is framed as causal."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"DESCRIPTIVE"', '"CAUSAL"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the insight is framed as descriptive, never causal" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_rel_004_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.44: every rule of runs.new_insight fires on its own breach, through the gate."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_new_insight_gate_runs_in_ci() -> None:
    """F.44: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_new_insight_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.44: an insight declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
