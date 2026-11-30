# tests/test_ing_010_pre.py
"""Approved source lifecycle is gated before merge (B.16, ING-010).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import source_lifecycle
from check_all import GATES, selected
from source_lifecycle import APPROVALS, LIFECYCLE

GATE = ("scripts/source_lifecycle.py",)
SOURCES = (
    "train",
    "client",
    "electricity_prices",
    "gas_prices",
    "forecast_weather",
    "historical_weather",
    "weather_station_to_county_mapping",
)
HASH = "a" * 64
UNEVIDENCED = 'profile = ""\nschema_hash = ""\nstate = "UNPROFILED"'
DECLARED = (
    'contract = "source-lifecycle/v1"\n'
    'states = ["UNPROFILED", "PROFILED", "APPROVED", "REVOKED"]\n'
    "sources = " + json.dumps(list(SOURCES)) + "\n"
    'refusal = "SOURCE_NOT_APPROVED"\n'
)
COMMITTED = 'contract = "source-approvals/v1"\n' + "".join(
    f'\n[[approvals]]\nsource = "{source}"\n{UNEVIDENCED}\n' for source in SOURCES
)
MISSING = DECLARED.replace('refusal = "SOURCE_NOT_APPROVED"\n', "")
WRONG = DECLARED.replace('refusal = "SOURCE_NOT_APPROVED"', "refusal = 7")
BREACHES = [
    pytest.param(
        '"REVOKED"]',
        "]",
        "the lifecycle does not declare UNPROFILED > PROFILED > APPROVED > REVOKED",
        id="states",
    ),
    pytest.param(
        '"SOURCE_NOT_APPROVED"',
        '"SKIPPED"',
        "a source without approval must fail with SOURCE_NOT_APPROVED",
        id="refusal",
    ),
    pytest.param(
        'source = "train"',
        'source = "prices"',
        "prices is approved but not a declared source",
        id="undeclared",
    ),
    pytest.param(
        'source = "train"',
        'source = "prices"',
        "train has no approval record",
        id="missing",
    ),
    pytest.param(
        'source = "client"',
        'source = "train"',
        "train has more than one approval record",
        id="duplicate",
    ),
    pytest.param(
        UNEVIDENCED,
        'profile = "docs/evidence/sources.csv"\nschema_hash = "abc"\nstate = "APPROVED"',
        "train is approved without its profile and schema hash",
        id="no-hash",
    ),
    pytest.param(
        UNEVIDENCED,
        f'profile = ""\nschema_hash = "{HASH}"\nstate = "APPROVED"',
        "train is approved without its profile and schema hash",
        id="no-profile",
    ),
]


def _repo(root: Path, lifecycle: str | None, approvals: str) -> Path:
    (root / "contracts").mkdir(parents=True)
    (root / APPROVALS).write_text(approvals, encoding="utf-8")
    if lifecycle is not None:
        (root / LIFECYCLE).write_text(lifecycle, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = source_lifecycle.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ing_010_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.16: the gate exits non-zero when a source is approved without evidence, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED, COMMITTED), capsys)
    assert code == 0, said
    train = 'source = "train"\n'
    evidenced = COMMITTED.replace(
        train + UNEVIDENCED,
        train
        + f'profile = "docs/evidence/sources.csv"\nschema_hash = "{HASH}"\nstate = "APPROVED"',
    )
    code, said = _gated(_repo(tmp_path / "evidenced", DECLARED, evidenced), capsys)
    assert code == 0, said
    broken = COMMITTED.replace(
        train + UNEVIDENCED, train + 'profile = ""\nschema_hash = ""\nstate = "APPROVED"'
    )
    code, said = _gated(_repo(tmp_path / "broken", DECLARED, broken), capsys)
    assert code != 0, said
    assert "train is approved without its profile and schema hash" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ing_010_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.16: every rule of runs.source_lifecycle fires on its own breach, through the gate."""
    declared, committed = DECLARED.replace(before, after), COMMITTED.replace(before, after)
    code, said = _gated(_repo(tmp_path, declared, committed), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_source_lifecycle_gate_runs_in_ci() -> None:
    """B.16: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_lifecycle_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.16: a lifecycle declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text, COMMITTED), capsys)
    assert code != 0, said
    assert LIFECYCLE in said, said
