# tests/test_slv_005_pre.py
"""The as-of correction winner is gated before merge (B.29, SLV-005).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import correction_winner
from check_all import GATES, selected
from correction_winner import DECLARATION

GATE = ("scripts/correction_winner.py",)
DECLARED = (
    'contract = "correction-winner/v2"\n'
    'winner = "HIGHEST_DATA_BLOCK_ID"\n'
    'same_block = "CONFLICTED_NEVER_PICKED"\n'
    'late_rows = "NEVER_OVERWRITE_NEWER"\n'
    'correction = "REPLACES_VALUE"\n'
    'as_of = "HIGHEST_BLOCK_AT_OR_BEFORE_CUTOFF"\n'
    'apply = "MERGE_WHEN_NEWER_BLOCK"\n'
)
MISSING = DECLARED.replace('apply = "MERGE_WHEN_NEWER_BLOCK"\n', "")
WRONG = DECLARED.replace('correction = "REPLACES_VALUE"', "correction = 1")
BREACHES = [
    pytest.param(
        '"HIGHEST_DATA_BLOCK_ID"',
        '"FIRST_ARRIVED"',
        "the winner is the row with the highest data_block_id",
        id="block",
    ),
    pytest.param(
        '"CONFLICTED_NEVER_PICKED"',
        '"FIRST_ROW_PICKED"',
        "rows of one key in one block that disagree are all conflicted, none picked",
        id="same-block",
    ),
    pytest.param(
        '"NEVER_OVERWRITE_NEWER"',
        '"LAST_WRITE_WINS"',
        "a late or replayed row never overwrites a newer winner",
        id="late",
    ),
    pytest.param(
        '"REPLACES_VALUE"',
        '"SUMMED"',
        "a correction replaces the value it corrects, never adds to it",
        id="correction",
    ),
    pytest.param(
        '"HIGHEST_BLOCK_AT_OR_BEFORE_CUTOFF"',
        '"LATEST_ALWAYS"',
        "an as-of read returns the winner among blocks at or before its cutoff",
        id="as-of",
    ),
    pytest.param(
        '"MERGE_WHEN_NEWER_BLOCK"',
        '"APPEND"',
        "silver applies the winner with a MERGE only when the incoming block is newer",
        id="apply",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = correction_winner.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_slv_005_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.29: the gate exits non-zero when a correction would add to the value it corrects."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"REPLACES_VALUE"', '"SUMMED"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a correction replaces the value it corrects, never adds to it" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_slv_005_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.29: every rule of runs.correction_winner fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_correction_winner_gate_runs_in_ci() -> None:
    """B.29: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_winner_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.29: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
