# tests/test_sec_003_pre.py
"""The secure first-publication bootstrap is gated before merge (D.18, SEC-003).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import first_publication
from check_all import GATES, selected
from first_publication import BOOTSTRAP

GATE = ("scripts/first_publication.py",)
DECLARED = (
    'contract = "first-publication/v1"\n'
    'table_created = "EMPTY_WITH_FILTER"\n'
    'binding_checks = ["row_filters", "udf_signature", "grants"]\n'
    'binding_failure = "FAIL_BEFORE_GRANT"\n'
    "probe_rows_after_grant = 0\n"
    'initial_state = "NOT_PROBED"\n'
    'security_states = ["AUTO_VERIFIED", "MANUAL_VERIFIED", '
    '"SECURITY_INCOMPLETE", "SECURITY_HOLD"]\n'
)
MISSING = DECLARED.replace('initial_state = "NOT_PROBED"\n', "")
WRONG = DECLARED.replace("probe_rows_after_grant = 0", 'probe_rows_after_grant = "zero"')
BREACHES = [
    pytest.param(
        'table_created = "EMPTY_WITH_FILTER"',
        'table_created = "FILTER_ADDED_LATER"',
        "report_published must be created empty with its row filter in the same DDL",
        id="create",
    ),
    pytest.param(
        '"udf_signature", ',
        "",
        "the bootstrap must check row_filters, the UDF signature and the grants",
        id="checks",
    ),
    pytest.param(
        'binding_failure = "FAIL_BEFORE_GRANT"',
        'binding_failure = "GRANT_ANYWAY"',
        "a missing or wrong binding must fail the bootstrap before any grant",
        id="binding",
    ),
    pytest.param(
        "probe_rows_after_grant = 0",
        "probe_rows_after_grant = 3",
        "both probe principals must read 0 rows right after the grant",
        id="probe",
    ),
    pytest.param(
        'initial_state = "NOT_PROBED"',
        'initial_state = "AUTO_VERIFIED"',
        "a new snapshot must start NOT_PROBED, never inferred from publication",
        id="initial",
    ),
    pytest.param(
        '"SECURITY_INCOMPLETE", ',
        "",
        "a probed batch must end in one of the four security states",
        id="states",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / BOOTSTRAP).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = first_publication.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_sec_003_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.18: the gate exits non-zero when a bad binding is granted anyway, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('binding_failure = "FAIL_BEFORE_GRANT"', 'binding_failure = "X"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a missing or wrong binding must fail the bootstrap before any grant" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_sec_003_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.18: every rule of runs.first_publication fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_first_publication_gate_runs_in_ci() -> None:
    """D.18: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_bootstrap_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.18: a bootstrap declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert BOOTSTRAP in said, said
