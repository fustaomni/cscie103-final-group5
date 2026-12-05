# tests/test_sec_005_pre.py
"""Post-publish probe identity contract is gated before merge (D.20, SEC-005).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import probe_identity
from check_all import GATES, selected
from probe_identity import DECLARATION

GATE = ("scripts/probe_identity.py",)
DECLARED = (
    'contract = "probe-identity/v1"\n'
    'timing = "AFTER_COMMIT_BEFORE_RECONCILE"\n'
    'identity = "ONE_PRINCIPAL_PER_REGION"\n'
    'query = "PUBLICATION_COUNTY_COUNT"\n'
    'isolation = "OWN_REGION_ONLY"\n'
    'counts = "EQUAL_STAGED_PER_GROUP"\n'
    'on_failure = "REVOKE_AND_SECURITY_HOLD"\n'
    'pending_manual = "NEVER_VERIFIED"\n'
)
MISSING = DECLARED.replace('pending_manual = "NEVER_VERIFIED"\n', "")
WRONG = DECLARED.replace(
    'on_failure = "REVOKE_AND_SECURITY_HOLD"', 'on_failure = ["REVOKE_AND_SECURITY_HOLD"]'
)
BREACHES = [
    pytest.param(
        '"AFTER_COMMIT_BEFORE_RECONCILE"',
        '"AFTER_RECONCILE"',
        "the probe runs right after the publish commit, before reconcile_run",
        id="timing",
    ),
    pytest.param(
        '"ONE_PRINCIPAL_PER_REGION"',
        '"WORKSPACE_ADMIN"',
        "each region's probe runs as its own service principal",
        id="principal",
    ),
    pytest.param(
        '"PUBLICATION_COUNTY_COUNT"',
        '"ROW_SAMPLE"',
        "both probes run the same publication_id, county, COUNT(*) query",
        id="query",
    ),
    pytest.param(
        '"OWN_REGION_ONLY"',
        '"ANY_REGION"',
        "the Harju probe sees only Harju and the other probe only the rest",
        id="isolation",
    ),
    pytest.param(
        '"EQUAL_STAGED_PER_GROUP"',
        '"NONZERO"',
        "each probe's counts equal the staged counts for its group",
        id="counts",
    ),
    pytest.param(
        '"REVOKE_AND_SECURITY_HOLD"',
        '"LOG_ONLY"',
        "a failed probe revokes SELECT from both groups and records SECURITY_HOLD",
        id="failure",
    ),
    pytest.param(
        '"NEVER_VERIFIED"',
        '"VERIFIED_ON_REQUEST"',
        "a pending manual check is never reported verified",
        id="manual",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = probe_identity.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_sec_005_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.20: the gate exits non-zero when a pending manual check may be reported verified."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"NEVER_VERIFIED"', '"VERIFIED_ON_REQUEST"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a pending manual check is never reported verified" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_sec_005_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.20: every rule of runs.probe_identity fires on its own breach, through the gate."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_probe_identity_gate_runs_in_ci() -> None:
    """D.20: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_probe_identity_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.20: a probe declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
