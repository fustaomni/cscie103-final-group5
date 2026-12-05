# tests/test_pub_004_pre.py
"""Atomic single-table publish and retry is gated before merge (B.45, PUB-004).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import atomic_publish
from atomic_publish import DECLARATION
from check_all import GATES, selected

GATE = ("scripts/atomic_publish.py",)
DECLARED = (
    'contract = "atomic-publish/v1"\n'
    'commit = "ONE_ATOMIC_DELTA_COMMIT"\n'
    'recheck = "BOUND_INPUTS_UNCHANGED"\n'
    'primary = "CREATE_OR_REPLACE_AS_SELECT"\n'
    'fallback = "MERGE_ON_GRAIN_KEY"\n'
    'forbidden = ["DROP_THEN_CREATE", "FILTER_REMOVAL"]\n'
    'retry = "NO_OP"\n'
)
MISSING = DECLARED.replace('retry = "NO_OP"\n', "")
WRONG = DECLARED.replace(
    'forbidden = ["DROP_THEN_CREATE", "FILTER_REMOVAL"]', 'forbidden = "DROP_THEN_CREATE"'
)
BREACHES = [
    pytest.param(
        '"ONE_ATOMIC_DELTA_COMMIT"',
        '"TWO_COMMITS"',
        "the report is published in one atomic Delta commit",
        id="commit",
    ),
    pytest.param(
        '"BOUND_INPUTS_UNCHANGED"',
        '"NO_RECHECK"',
        "a re-check just before the commit finds every bound input unchanged",
        id="recheck",
    ),
    pytest.param(
        '"CREATE_OR_REPLACE_AS_SELECT"',
        '"INSERT_OVERWRITE"',
        "the primary publish is CREATE OR REPLACE TABLE AS SELECT",
        id="primary",
    ),
    pytest.param(
        '"MERGE_ON_GRAIN_KEY"',
        '"APPEND"',
        "the fallback is a MERGE on the grain key",
        id="fallback",
    ),
    pytest.param(
        '"DROP_THEN_CREATE", ',
        "",
        "a publish never drops then creates, and never removes the filter",
        id="forbidden",
    ),
    pytest.param(
        '"NO_OP"', '"REPUBLISH"', "a retry of the same publication is a no-op", id="retry"
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = atomic_publish.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_pub_004_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.45: the gate exits non-zero when the publish spans two commits."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"ONE_ATOMIC_DELTA_COMMIT"', '"TWO_COMMITS"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the report is published in one atomic Delta commit" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_pub_004_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.45: every rule of runs.atomic_publish fires on its own breach, through the gate."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_atomic_publish_gate_runs_in_ci() -> None:
    """B.45: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_atomic_publish_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.45: a publish declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
