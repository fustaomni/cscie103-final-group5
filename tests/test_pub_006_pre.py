# tests/test_pub_006_pre.py
"""Published result equivalence is gated before merge (B.44, PUB-006).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import result_equivalence
from check_all import GATES, selected
from result_equivalence import DECLARATION

GATE = ("scripts/result_equivalence.py",)
DECLARED = (
    'contract = "result-equivalence/v1"\n'
    'proof = "EXCEPT_ALL_BOTH_WAYS"\n'
    'compared_columns = ["key", "values", "status", "lineage"]\n'
    'metadata = "CHECKED_APART"\n'
    'fingerprint = "DIAGNOSTIC_ONLY"\n'
    'fingerprint_nulls = "KEPT"\n'
    'fingerprint_zone = "UTC"\n'
)
MISSING = DECLARED.replace('metadata = "CHECKED_APART"\n', "")
WRONG = DECLARED.replace(
    'compared_columns = ["key", "values", "status", "lineage"]',
    'compared_columns = "key"',
)
BREACHES = [
    pytest.param(
        '"EXCEPT_ALL_BOTH_WAYS"',
        '"EXCEPT_ONE_WAY"',
        "equality is proven by EXCEPT ALL in both directions",
        id="proof",
    ),
    pytest.param(
        '"status", "lineage"',
        '"status"',
        "the proof compares key, values, status and lineage",
        id="columns",
    ),
    pytest.param(
        '"CHECKED_APART"',
        '"COMPARED_WITH_ROWS"',
        "metadata is checked apart from the business columns",
        id="metadata",
    ),
    pytest.param(
        '"DIAGNOSTIC_ONLY"',
        '"PROOF"',
        "the fingerprint is a diagnostic, never the proof",
        id="fingerprint",
    ),
    pytest.param('"KEPT"', '"DROPPED"', "the fingerprint keeps nulls", id="nulls"),
    pytest.param('"UTC"', '"LOCAL"', "the fingerprint reads time in UTC", id="zone"),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = result_equivalence.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_pub_006_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.44: the gate exits non-zero when equality is checked in one direction only."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"EXCEPT_ALL_BOTH_WAYS"', '"EXCEPT_ONE_WAY"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "equality is proven by EXCEPT ALL in both directions" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_pub_006_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.44: every rule of runs.result_equivalence fires on its own breach, through the gate."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_result_equivalence_gate_runs_in_ci() -> None:
    """B.44: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_result_equivalence_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.44: an equivalence declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
