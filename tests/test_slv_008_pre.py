# tests/test_slv_008_pre.py
"""Current-state conservation is gated before merge (B.31, SLV-008).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import current_state_conservation
from check_all import GATES, selected
from current_state_conservation import DECLARATION

GATE = ("scripts/current_state_conservation.py",)
DECLARED = (
    'contract = "current-state-conservation/v1"\n'
    'identities = "DISTINCT_IDS_EQUAL_DISPOSITION_SUM"\n'
    'dispositions_per_id = "EXACTLY_ONE"\n'
    'aggregates = "THROUGH_CONTRIBUTING_IDS"\n'
    'quarantined = "COUNTED_AS_A_DISPOSITION"\n'
    'checked = "PER_PAYLOAD"\n'
    'tolerance = "ZERO"\n'
)
MISSING = DECLARED.replace('quarantined = "COUNTED_AS_A_DISPOSITION"\n', "")
WRONG = DECLARED.replace('tolerance = "ZERO"', "tolerance = 1")
BREACHES = [
    pytest.param(
        '"DISTINCT_IDS_EQUAL_DISPOSITION_SUM"',
        '"UNCHECKED"',
        "distinct ids equal the sum over dispositions",
        id="identities",
    ),
    pytest.param(
        '"EXACTLY_ONE"',
        '"AT_LEAST_ONE"',
        "every source_record_id holds exactly one disposition, never zero or two",
        id="one-each",
    ),
    pytest.param(
        '"THROUGH_CONTRIBUTING_IDS"',
        '"RAW_ROW_COUNTS"',
        "aggregates reconcile through contributing ids, never raw row counts",
        id="aggregates",
    ),
    pytest.param(
        '"COUNTED_AS_A_DISPOSITION"',
        '"DROPPED"',
        "quarantined records are counted as a disposition, never dropped",
        id="quarantined",
    ),
    pytest.param(
        '"PER_PAYLOAD"',
        '"PER_DAY"',
        "conservation is checked for every payload",
        id="per-payload",
    ),
    pytest.param(
        '"ZERO"',
        '"ONE_PERCENT"',
        "conservation allows zero tolerance",
        id="tolerance",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = current_state_conservation.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_slv_008_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.31: the gate exits non-zero when ids would no longer equal the disposition sum."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"DISTINCT_IDS_EQUAL_DISPOSITION_SUM"', '"UNCHECKED"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "distinct ids equal the sum over dispositions" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_slv_008_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.31: every rule of runs.current_state_conservation fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_current_state_conservation_gate_runs_in_ci() -> None:
    """B.31: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_conservation_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.31: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
