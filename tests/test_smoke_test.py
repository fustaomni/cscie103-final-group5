# tests/test_smoke_test.py
"""The integration smoke test is recorded as data, and a decided check names its evidence (A.16).

Each check names who runs it, who backs them up and the fallback a FAIL switches to. An outcome
is PASS, FAIL or NOT_RUN; a PASS or FAIL is a claim about a run, so it must cite the run id or
the log that shows it, and a check not yet run says so instead of claiming either.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from contract_base import Reading, from_document
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "contracts" / "smoke-test.toml"


class _Check(Reading):
    name: str
    owner: str
    backup: str
    fallback: str
    outcome: Literal["PASS", "FAIL", "NOT_RUN"]
    run_id: str = ""
    log: str = ""


class _Record(Reading):
    checks: tuple[_Check, ...] = ()


def test_every_decided_check_names_its_evidence() -> None:
    """Every check is owned, backed up and has a fallback; a PASS or FAIL cites a run or log."""
    assert RECORD.is_file(), RECORD
    document = tomllib.loads(RECORD.read_text(encoding="utf-8"))
    record = from_document(_Record, document)
    checks = nonempty(record.checks)
    unproven = [
        one.name for one in checks if one.outcome != "NOT_RUN" and not (one.run_id or one.log)
    ]
    assert unproven == [], unproven
