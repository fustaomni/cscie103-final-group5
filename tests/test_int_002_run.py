# tests/test_int_002_run.py
"""INT-002 is proven where the run executes (F.54).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point on a copy of the committed
run records and reads both its exit code and the reason it announced, checked against the
decision runs.idempotency gives the same record, so a refusal is shown to come from INT-002.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import idempotency
import idempotency_run
from idempotency import RECORDS

ROOT = Path(__file__).resolve().parent.parent
CHANGED = (
    'contract = "run-records/v1"\n'
    "[[pairs]]\n"
    "[pairs.first]\n"
    'run_id = "first"\n'
    "[[pairs.first.tables]]\n"
    'table = "gold.fact_energy_hourly"\n'
    "row_count = 3\n"
    'content_hash = "sha256:aaa"\n'
    "[pairs.second]\n"
    'run_id = "second"\n'
    "[[pairs.second.tables]]\n"
    'table = "gold.fact_energy_hourly"\n'
    "row_count = 4\n"
    'content_hash = "sha256:aaa"\n'
)


HELD = CHANGED.replace("row_count = 4", "row_count = 3")


def _tree(root: Path) -> Path:
    (root / "contracts").mkdir(parents=True)
    shutil.copyfile(ROOT / RECORDS, root / RECORDS)
    return root


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = idempotency_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_int_002_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.54: a run whose second pass changed a row count is refused, for INT-002's reason."""
    kept = _tree(tmp_path / "kept")
    (kept / RECORDS).write_text(HELD, encoding="utf-8")
    code, said = _ran(kept, capsys)
    assert code == 0, said
    broken = _tree(tmp_path / "broken")
    (broken / RECORDS).write_text(CHANGED, encoding="utf-8")
    code, said = _ran(broken, capsys)
    assert code != 0, said
    decision, why = idempotency.judge(idempotency.observe(broken).pairs[0])
    assert decision.reason_code.startswith("ERR_SECOND_RUN"), decision
    assert why in said, (why, said)


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\n", id="not-toml"),
        pytest.param('contract = "run-records/v1"\npairs = []\n', id="empty"),
    ],
)
def test_a_run_whose_records_cannot_be_observed_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.54: a run that cannot read its two-run records is refused, naming the file."""
    root = _tree(tmp_path / "repo")
    if text is None:
        (root / RECORDS).unlink()
    else:
        (root / RECORDS).write_text(text, encoding="utf-8")
    code, said = _ran(root, capsys)
    assert code != 0, said
    assert RECORDS in said, said
