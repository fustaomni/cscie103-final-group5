# tests/test_gld_005_pre.py
"""Gold robustness and replays is gated before merge (B.40, GLD-005).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import gold_robustness
from check_all import GATES, selected
from gold_robustness import DECLARATION

GATE = ("scripts/gold_robustness.py",)
DECLARED = (
    'contract = "gold-robustness/v1"\n'
    'rerun_same_day = "SAME_ROW_COUNTS"\n'
    'next_day = "ONLY_NEW_ROWS"\n'
    'duplicate_input = "DROPPED_ON_BUSINESS_KEY"\n'
    'changed_replay = "UPDATES_WITHOUT_DUPLICATE_KEYS"\n'
    'merge_twice = "UNCHANGED"\n'
    'merge_schema = "OFF"\n'
    'undeclared_column = "BRONZE_FAILS"\n'
    'correction_order = "IDENTICAL_SILVER"\n'
    'same_block_tie = "QUARANTINED"\n'
)
MISSING = DECLARED.replace('same_block_tie = "QUARANTINED"\n', "")
WRONG = DECLARED.replace('merge_schema = "OFF"', "merge_schema = 1")
BREACHES = [
    pytest.param(
        'rerun_same_day = "SAME_ROW_COUNTS"',
        'rerun_same_day = "DOUBLES"',
        "a re-run of day N gives the same row counts",
        id="rerun",
    ),
    pytest.param(
        'next_day = "ONLY_NEW_ROWS"',
        'next_day = "REWRITES_ALL"',
        "day N+1 adds only new rows",
        id="next-day",
    ),
    pytest.param(
        'duplicate_input = "DROPPED_ON_BUSINESS_KEY"',
        'duplicate_input = "KEPT"',
        "duplicate input rows are dropped on the business key",
        id="duplicate",
    ),
    pytest.param(
        'changed_replay = "UPDATES_WITHOUT_DUPLICATE_KEYS"',
        'changed_replay = "APPENDS"',
        "a changed replay updates gold with no duplicate keys",
        id="changed",
    ),
    pytest.param(
        'merge_twice = "UNCHANGED"',
        'merge_twice = "REWRITTEN"',
        "the gold MERGE run twice leaves gold unchanged",
        id="twice",
    ),
    pytest.param(
        'merge_schema = "OFF"',
        'merge_schema = "ON"',
        "mergeSchema is off on every write",
        id="schema",
    ),
    pytest.param(
        'undeclared_column = "BRONZE_FAILS"',
        'undeclared_column = "ADDED"',
        "an undeclared new column fails bronze",
        id="column",
    ),
    pytest.param(
        'correction_order = "IDENTICAL_SILVER"',
        'correction_order = "LAST_FILE_WINS"',
        "two corrections replayed in either file order give identical silver",
        id="order",
    ),
    pytest.param(
        'same_block_tie = "QUARANTINED"',
        'same_block_tie = "FIRST_WINS"',
        "a same-block tie with different values goes to silver_quarantine",
        id="tie",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = gold_robustness.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_gld_005_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.40: the gate exits non-zero when duplicate input rows would be kept."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"DROPPED_ON_BUSINESS_KEY"', '"KEPT"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "duplicate input rows are dropped on the business key" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_gld_005_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.40: every rule of runs.gold_robustness fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_gold_robustness_gate_runs_in_ci() -> None:
    """B.40: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_robustness_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.40: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
