# tests/test_pub_003_pre.py
"""The staging-validation contract is gated before merge (B.43, PUB-003).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import staging_validation
from check_all import GATES, selected
from staging_validation import DECLARATION

GATE = ("scripts/staging_validation.py",)
DECLARED = (
    'contract = "staging-validation/v1"\n'
    'stager = "JOB_IDENTITY_ONLY"\n'
    'bound_to = ["manifest_id", "gold_fingerprint", "predictions_fingerprint", '
    '"security_contract_hash"]\n'
    'checks = ["grain_unique", "gold_fp_match", "predictions_fp_match", "result_equivalent", '
    '"lineage_consistent", "dispositions_current", "admission_complete", "access_intact"]\n'
    'publish_when = "EVERY_VERDICT_TRUE"\n'
    'otherwise = "REJECTED"\n'
)
MISSING = DECLARED.replace('otherwise = "REJECTED"\n', "")
WRONG = DECLARED.replace('stager = "JOB_IDENTITY_ONLY"', "stager = 7")
BREACHES = [
    pytest.param(
        '"JOB_IDENTITY_ONLY"',
        '"ANY_DEVELOPER"',
        "only the job identity writes report_staging",
        id="stager",
    ),
    pytest.param(
        ', "security_contract_hash"',
        "",
        "each attempt is bound to its manifest, fingerprints and security hash",
        id="binding",
    ),
    pytest.param(
        ', "access_intact"',
        "",
        "the verdict row holds all eight checks",
        id="verdict",
    ),
    pytest.param(
        '"EVERY_VERDICT_TRUE"',
        '"MAJORITY_TRUE"',
        "only an all-true verdict is published",
        id="publish",
    ),
    pytest.param(
        '"REJECTED"',
        '"PUBLISHED_WITH_WARNING"',
        "any false check rejects the attempt",
        id="otherwise",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = staging_validation.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_pub_003_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.43: the gate exits non-zero when anything short of an all-true verdict publishes."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"EVERY_VERDICT_TRUE"', '"MAJORITY_TRUE"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "only an all-true verdict is published" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_pub_003_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.43: every rule of runs.staging_validation fires on its own breach, through the gate."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_staging_validation_gate_runs_in_ci() -> None:
    """B.43: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_staging_validation_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.43: a staging-validation declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
