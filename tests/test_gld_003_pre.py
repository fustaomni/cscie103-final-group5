# tests/test_gld_003_pre.py
"""The non-additive price policy is gated before merge (B.38, GLD-003).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import price_policy
from check_all import GATES, selected
from price_policy import DECLARATION

GATE = ("scripts/price_policy.py",)
DECLARED = (
    'contract = "price-policy/v1"\n'
    'hourly_electricity_price = "ONE_VALUE_PER_HOUR"\n'
    'across_segments = "NEVER_SUMMED_OR_AVERAGED"\n'
    'daily_electricity_price = "AVG_OF_ONE_PRICE_PER_HOUR"\n'
    'gas_price = "ITS_OWN_DAY_NEVER_BY_ROW_COUNT"\n'
    'doubled_segments = "PRICE_UNCHANGED"\n'
)
MISSING = DECLARED.replace('doubled_segments = "PRICE_UNCHANGED"\n', "")
WRONG = DECLARED.replace('gas_price = "ITS_OWN_DAY_NEVER_BY_ROW_COUNT"', "gas_price = 1")
BREACHES = [
    pytest.param(
        'hourly_electricity_price = "ONE_VALUE_PER_HOUR"',
        'hourly_electricity_price = "SUM_OF_SEGMENTS"',
        "an hourly electricity price is one value per hour",
        id="hourly",
    ),
    pytest.param(
        'across_segments = "NEVER_SUMMED_OR_AVERAGED"',
        'across_segments = "SUMMED"',
        "a price is never summed or averaged across segment rows",
        id="segments",
    ),
    pytest.param(
        'daily_electricity_price = "AVG_OF_ONE_PRICE_PER_HOUR"',
        'daily_electricity_price = "AVG_OF_FACT_ROWS"',
        "a daily price averages one price per hour of the day",
        id="daily",
    ),
    pytest.param(
        'gas_price = "ITS_OWN_DAY_NEVER_BY_ROW_COUNT"',
        'gas_price = "WEIGHTED_BY_ROW_COUNT"',
        "a gas price is taken on its own day, never by fact-row count",
        id="gas",
    ),
    pytest.param(
        'doubled_segments = "PRICE_UNCHANGED"',
        'doubled_segments = "PRICE_DOUBLES"',
        "doubling the segments leaves the reported price unchanged",
        id="doubled",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = price_policy.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_gld_003_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.38: the gate exits non-zero when a price would be summed across segment rows."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NEVER_SUMMED_OR_AVERAGED"', '"SUMMED"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a price is never summed or averaged across segment rows" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_gld_003_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.38: every rule of runs.price_policy fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_price_policy_gate_runs_in_ci() -> None:
    """B.38: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_price_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.38: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
