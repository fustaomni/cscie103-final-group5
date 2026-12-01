# tests/test_gld_002_pre.py
"""Set-based gold MERGE correctness is gated before merge (B.37, GLD-002).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import merge_correctness
from check_all import GATES, selected
from merge_correctness import DECLARATION

GATE = ("scripts/merge_correctness.py",)
DECLARED = (
    'contract = "merge-correctness/v1"\n'
    'source = "SUM_VALID_SILVER_TO_REPORTING_CUTOFF_BLOCK"\n'
    'snapshot = "WHOLE_PINNED_SILVER_VERSION_AS_OF_MANIFEST"\n'
    'merge_on = "GRAIN"\n'
    'changed_total = "UPDATE"\n'
    'equal_total = "UNTOUCHED"\n'
    'new_key = "INSERT"\n'
    'not_matched_by_source = "DELETE"\n'
    'retry = "ZERO_CHANGES"\n'
)
MISSING = DECLARED.replace('retry = "ZERO_CHANGES"\n', "")
WRONG = DECLARED.replace('merge_on = "GRAIN"', "merge_on = 1")
BREACHES = [
    pytest.param(
        '"SUM_VALID_SILVER_TO_REPORTING_CUTOFF_BLOCK"',
        '"LATEST_SILVER_ROW"',
        "the source sums valid silver up to the reporting cutoff block",
        id="source",
    ),
    pytest.param(
        '"WHOLE_PINNED_SILVER_VERSION_AS_OF_MANIFEST"',
        '"CHANGE_FEED_SINCE_LAST_RUN"',
        "the source is the whole pinned silver snapshot",
        id="snapshot",
    ),
    pytest.param(
        'merge_on = "GRAIN"',
        'merge_on = "BATCH_ID"',
        "the MERGE matches on the grain",
        id="key",
    ),
    pytest.param(
        'changed_total = "UPDATE"',
        'changed_total = "KEEP_FIRST"',
        "a changed total is updated",
        id="changed",
    ),
    pytest.param(
        'equal_total = "UNTOUCHED"',
        'equal_total = "REWRITTEN"',
        "an equal total is left untouched",
        id="equal",
    ),
    pytest.param(
        'new_key = "INSERT"',
        'new_key = "IGNORE"',
        "a new key is inserted",
        id="new",
    ),
    pytest.param(
        'not_matched_by_source = "DELETE"',
        'not_matched_by_source = "KEEP"',
        "a key the source no longer holds is deleted",
        id="absent",
    ),
    pytest.param(
        'retry = "ZERO_CHANGES"',
        'retry = "APPENDS"',
        "a retry makes zero changes",
        id="retry",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = merge_correctness.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_gld_002_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.37: the gate exits non-zero when a key the source dropped would be kept in gold."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"DELETE"', '"KEEP"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a key the source no longer holds is deleted" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_gld_002_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.37: every rule of runs.merge_correctness fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_merge_correctness_gate_runs_in_ci() -> None:
    """B.37: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_merge_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.37: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
