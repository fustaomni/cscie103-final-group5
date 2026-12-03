# tests/test_idempotency_gate.py
"""Two-run idempotency is enforced before merge, not only proven (F.106, INT-002).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads its exit code, which reaches the quality gate, and its announced reason, checked against
the decision runs.idempotency gives the same record.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import idempotency
from check_all import GATES, selected
from idempotency import RECORDS

GATE = ("scripts/idempotency.py",)
HEADER = 'contract = "run-records/v1"\n'


def _pair(second_rows: int) -> str:
    return (
        "[[pairs]]\n"
        "[pairs.first]\n"
        'run_id = "first"\n'
        "[[pairs.first.tables]]\n"
        'table = "gold.fact_energy"\n'
        "row_count = 3\n"
        'content_hash = "sha256:aaa"\n'
        "[pairs.second]\n"
        'run_id = "second"\n'
        "[[pairs.second.tables]]\n"
        'table = "gold.fact_energy"\n'
        f"row_count = {second_rows}\n"
        'content_hash = "sha256:aaa"\n'
    )


KEPT = HEADER + _pair(3)
BROKEN = HEADER + _pair(4)
EMPTY = HEADER + "pairs = []\n"
MISSING = KEPT.replace('run_id = "second"\n', "", 1)
WRONG = KEPT.replace("row_count = 3\n", 'row_count = "three"\n', 1)


def _repo(root: Path, text: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if text is not None:
        (root / RECORDS).write_text(text, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = idempotency.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_int_002_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.106: a second run that changed a row count is refused, for runs.idempotency's reason."""
    code, said = _gated(_repo(tmp_path / "kept", KEPT), capsys)
    assert code == 0, said
    broken = _repo(tmp_path / "broken", BROKEN)
    code, said = _gated(broken, capsys)
    assert code != 0, said
    decision, why = idempotency.judge(idempotency.observe(broken).pairs[0])
    assert decision.reason_code.startswith("ERR_SECOND_RUN"), decision
    assert why in said, (why, said)


def test_no_recorded_runs_pass_and_say_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.106: before any job has run twice, the gate says so rather than inventing a record."""
    code, said = _gated(_repo(tmp_path, EMPTY), capsys)
    assert code == 0, said
    assert "0 two-run record(s)" in said, said


def test_the_idempotency_gate_runs_in_ci() -> None:
    """F.106: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_run_record_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.106: a run record that cannot be validated is refused, naming the file."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert RECORDS in said, said
