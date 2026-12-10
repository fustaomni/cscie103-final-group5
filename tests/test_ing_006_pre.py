# tests/test_ing_006_pre.py
"""The frozen candidate listing is gated before merge (B.19, ING-006).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import candidate_listing
from candidate_listing import LISTING
from check_all import GATES, selected

GATE = ("scripts/candidate_listing.py",)
DECLARED = (
    'contract = "candidate-listing/v1"\n'
    "listings_per_run = 1\n"
    'listing_time = "RUN_START"\n'
    'candidates = ["ADMITTED", "REJECTED", "ALIAS"]\n'
    'pending_recovery = "RECONCILED_SEPARATELY"\n'
    'late_arrivals = "POST_CUTOFF_NEXT_RUN"\n'
    'decision_binding = "CONTRACT_REVISION"\n'
    'migration = "REVALIDATION_ROW"\n'
    "publish_when_incomplete = false\n"
)
MISSING = DECLARED.replace('migration = "REVALIDATION_ROW"\n', "")
WRONG = DECLARED.replace("listings_per_run = 1", 'listings_per_run = "once"')
BREACHES = [
    pytest.param(
        "listings_per_run = 1",
        "listings_per_run = 2",
        "admit_files lists landing/<source> once per run",
        id="listings",
    ),
    pytest.param(
        '"RUN_START"',
        '"EACH_FILE"',
        "the listing is taken at the start of the run",
        id="time",
    ),
    pytest.param(
        '"REJECTED", "ALIAS"',
        '"REJECTED"',
        "selected candidates equal admitted plus rejected plus aliases",
        id="candidates",
    ),
    pytest.param(
        '"RECONCILED_SEPARATELY"',
        '"COUNTED"',
        "a pending-recovery payload is reconciled separately",
        id="pending",
    ),
    pytest.param(
        '"POST_CUTOFF_NEXT_RUN"',
        '"SAME_RUN"',
        "a file landing after the listing is logged post-cutoff",
        id="late",
    ),
    pytest.param(
        '"CONTRACT_REVISION"',
        '"LATEST"',
        "each decision stays bound to its contract revision",
        id="binding",
    ),
    pytest.param(
        '"REVALIDATION_ROW"',
        '"EDIT_DECISION"',
        "a migration adds a revalidation row and never edits a decision",
        id="migration",
    ),
    pytest.param(
        "publish_when_incomplete = false",
        "publish_when_incomplete = true",
        "an incomplete admission is never published",
        id="incomplete",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / LISTING).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = candidate_listing.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ing_006_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.19: the gate exits non-zero when a migration may edit a decision, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"REVALIDATION_ROW"', '"EDIT_DECISION"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a migration adds a revalidation row and never edits a decision" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ing_006_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.19: every rule of runs.candidate_listing fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_candidate_listing_gate_runs_in_ci() -> None:
    """B.19: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_candidate_listing_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.19: a candidate listing that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert LISTING in said, said
