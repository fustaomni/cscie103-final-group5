# tests/test_src_010_pre.py
"""Source evidence chain is gated before merge (C.18, SRC-010).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import source_evidence
from check_all import GATES, selected
from source_evidence import CHAIN, EVIDENCE

GATE = ("scripts/source_evidence.py",)
DECLARED = (
    'contract = "source-evidence/v1"\n'
    'sources = ["train.csv", "client.csv"]\n'
    'links = ["profile", "contract", "joins", "availability", "tests"]\n'
)
MISSING = DECLARED.replace('sources = ["train.csv", "client.csv"]\n', "")
WRONG = DECLARED.replace('["train.csv", "client.csv"]', '"train.csv"')
CLIENT = "client.csv,p/client.sql,r1:9c1d,j/client.json,a/client.json,t/client.py\n"
ROWS = (
    "source,profile,contract,joins,availability,tests\n"
    "train.csv,p/train.sql,r1:5f2a,j/train.json,a/train.json,t/train.py\n" + CLIENT
)
BREACHES = [
    pytest.param("p/train.sql", "", "train.csv has no profile link", id="profile"),
    pytest.param("j/train.json", "", "train.csv has no joins link", id="joins"),
    pytest.param("a/train.json", "", "train.csv has no availability link", id="availability"),
    pytest.param("t/train.py", "", "train.csv has no tests link", id="tests"),
    pytest.param(CLIENT, "", "client.csv has no evidence row", id="no-row"),
]


def _repo(root: Path, chain: str | None, rows: str) -> Path:
    (root / "docs" / "evidence").mkdir(parents=True)
    (root / EVIDENCE).write_text(rows, encoding="utf-8")
    if chain is not None:
        (root / "contracts").mkdir()
        (root / CHAIN).write_text(chain, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = source_evidence.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_src_010_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.18: the gate exits non-zero when a source loses its approved contract link, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED, ROWS), capsys)
    assert code == 0, said
    broken = ROWS.replace("r1:5f2a", "")
    code, said = _gated(_repo(tmp_path / "broken", DECLARED, broken), capsys)
    assert code != 0, said
    assert "train.csv has no contract link" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_src_010_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """C.18: every rule of runs.source_evidence fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED, ROWS.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_source_evidence_gate_runs_in_ci() -> None:
    """C.18: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_evidence_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """C.18: a chain declaration that cannot be validated is refused, naming it; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text, ROWS), capsys)
    assert code != 0, said
    assert CHAIN in said, said
