# tests/test_ing_005_pre.py
"""Bronze is append-only and refuses rescued data, gated before merge (B.23, ING-005).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import bronze_contract
from bronze_contract import BRONZE
from check_all import GATES, selected

GATE = ("scripts/bronze_contract.py",)
DECLARED = (
    'contract = "bronze-contract/v1"\n'
    "append_only = true\n"
    'mode = "PERMISSIVE"\n'
    'rescued_data_column = "_rescued_data"\n'
    'schema_evolution = "failOnNewColumns"\n'
    'source = "monitored"\n'
    "rescued_must_be_null = true\n"
)
MISSING = DECLARED.replace('mode = "PERMISSIVE"\n', "")
WRONG = DECLARED.replace("append_only = true", 'append_only = "true"')
BREACHES = [
    pytest.param(
        "append_only = true",
        "append_only = false",
        "bronze accepts UPDATE and DELETE: delta.appendOnly is not true",
        id="mutable",
    ),
    pytest.param(
        'mode = "PERMISSIVE"',
        'mode = "DROPMALFORMED"',
        "bronze reads in DROPMALFORMED mode, not PERMISSIVE",
        id="mode",
    ),
    pytest.param(
        '"_rescued_data"',
        '"_corrupt_record"',
        "bronze rescues into _corrupt_record, not _rescued_data",
        id="rescue",
    ),
    pytest.param(
        '"failOnNewColumns"',
        '"addNewColumns"',
        "Auto Loader evolves the schema with addNewColumns, not failOnNewColumns",
        id="evolution",
    ),
    pytest.param(
        '"monitored"',
        '"landing"',
        "Auto Loader reads landing, not the monitored Volume",
        id="source",
    ),
]


def _repo(root: Path, bronze: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if bronze is not None:
        (root / BRONZE).write_text(bronze, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = bronze_contract.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ing_005_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.23: the gate exits non-zero when a batch with rescued data may be appended."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace("rescued_must_be_null = true", "rescued_must_be_null = false")
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a batch with rescued data is appended instead of refused" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ing_005_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.23: every rule of runs.bronze_contract fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_bronze_contract_gate_runs_in_ci() -> None:
    """B.23: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_bronze_contract_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.23: a bronze declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert BRONZE in said, said
