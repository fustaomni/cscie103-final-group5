# tests/test_bi_005_pre.py
"""Four independent publication/viewer IDs are gated before merge (D.29, BI-005).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import viewer_ids
from check_all import GATES, selected
from viewer_ids import DECLARATION

GATE = ("scripts/viewer_ids.py",)
DECLARED = (
    'contract = "viewer-ids/v1"\n'
    'batch_ids = "FOUR_NEVER_MERGED"\n'
    'held_batch = "NOTHING_SERVED"\n'
    'queryable_under_hold = "NONE"\n'
    'viewer_currency = "JUDGED_AGAINST_CURRENTLY_QUERYABLE"\n'
    'none_status = "UNAVAILABLE"\n'
    'hold_acceptance = "SECURITY_HOLD_FAILS_ACCEPTANCE"\n'
    'viewer_evidence = "SCHEDULE_HISTORY_AND_SESSION_PUBLICATION_ID"\n'
    'rollback = "NEW_PUBLICATION_WITH_OWN_VERIFICATION"\n'
)
MISSING = DECLARED.replace('rollback = "NEW_PUBLICATION_WITH_OWN_VERIFICATION"\n', "")
WRONG = DECLARED.replace('none_status = "UNAVAILABLE"', "none_status = 0")
BREACHES = [
    pytest.param(
        '"FOUR_NEVER_MERGED"',
        '"ONE_BATCH_ID"',
        "the four batch IDs are kept apart and never merged",
        id="merged",
    ),
    pytest.param(
        '"NOTHING_SERVED"',
        '"LAST_VERIFIED_SERVED"',
        "while a batch is held nothing is served",
        id="held",
    ),
    pytest.param(
        '"NONE"',
        '"LATEST_COMMITTED"',
        "under a security hold nothing is currently queryable",
        id="queryable",
    ),
    pytest.param(
        '"JUDGED_AGAINST_CURRENTLY_QUERYABLE"',
        '"JUDGED_AGAINST_CACHE"',
        "viewer currency is judged against the currently queryable batch",
        id="currency",
    ),
    pytest.param(
        '"UNAVAILABLE"',
        '"CURRENT"',
        "no queryable batch shows UNAVAILABLE, never current or verified",
        id="unavailable",
    ),
    pytest.param(
        '"SECURITY_HOLD_FAILS_ACCEPTANCE"',
        '"CACHE_DECIDES"',
        "any security hold fails security acceptance whatever a cache shows",
        id="hold",
    ),
    pytest.param(
        '"SCHEDULE_HISTORY_AND_SESSION_PUBLICATION_ID"',
        '"SCHEDULE_ONLY"',
        "viewer evidence is the schedule run history and the session publication_id",
        id="evidence",
    ),
    pytest.param(
        '"NEW_PUBLICATION_WITH_OWN_VERIFICATION"',
        '"REUSE_OLD_VERIFICATION"',
        "a rollback is a new publication with its own verification",
        id="rollback",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = viewer_ids.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_bi_005_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.29: the gate exits non-zero when no queryable batch may show as current."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('none_status = "UNAVAILABLE"', 'none_status = "CURRENT"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "no queryable batch shows UNAVAILABLE, never current or verified" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_bi_005_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """D.29: every rule of runs.viewer_ids fires on its own breach, through the gate."""
    assert DECLARED.count(before) == 1, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_viewer_ids_gate_runs_in_ci() -> None:
    """D.29: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_viewer_ids_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """D.29: a viewer-ID declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
