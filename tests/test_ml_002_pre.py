# tests/test_ml_002_pre.py
"""As-of feature snapshots from bronze are gated before merge (E.12, ML-002).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import as_of_features
from as_of_features import DECLARATION
from check_all import GATES, selected

GATE = ("scripts/as_of_features.py",)
DECLARED = (
    'contract = "as-of-features/v1"\n'
    'source_layer = "APPEND_ONLY_BRONZE"\n'
    'eligible_rows = "DATA_BLOCK_ID_LE_FEATURE_CUTOFF_BLOCK"\n'
    'winner = "HIGHEST_ELIGIBLE_BLOCK_PER_KEY"\n'
    'snapshot = "WRITTEN_ONCE_PER_BATCH_KEYED_BY_MANIFEST_ID"\n'
    'silver_use = "GOLD_REPORTING_ONLY"\n'
    'block_check = "PER_SOURCE_NEVER_ASSUMED_EQUAL"\n'
)
MISSING = DECLARED.replace('block_check = "PER_SOURCE_NEVER_ASSUMED_EQUAL"\n', "")
WRONG = DECLARED.replace('source_layer = "APPEND_ONLY_BRONZE"', "source_layer = 1")
BREACHES = [
    pytest.param(
        '"APPEND_ONLY_BRONZE"',
        '"LATEST_WINS_SILVER"',
        "historical features are rebuilt from append-only bronze",
        id="source",
    ),
    pytest.param(
        '"DATA_BLOCK_ID_LE_FEATURE_CUTOFF_BLOCK"',
        '"ALL_ROWS"',
        "only rows at or before the feature cutoff block are eligible",
        id="eligible",
    ),
    pytest.param(
        '"HIGHEST_ELIGIBLE_BLOCK_PER_KEY"',
        '"LATEST_ARRIVAL"',
        "the winner per key is the highest eligible block",
        id="winner",
    ),
    pytest.param(
        '"WRITTEN_ONCE_PER_BATCH_KEYED_BY_MANIFEST_ID"',
        '"OVERWRITTEN_EACH_RUN"',
        "each batch's feature snapshot is written once, keyed by manifest_id",
        id="snapshot",
    ),
    pytest.param(
        '"GOLD_REPORTING_ONLY"',
        '"FEATURES_AND_REPORTING"',
        "silver feeds only gold reporting, never features",
        id="silver",
    ),
    pytest.param(
        '"PER_SOURCE_NEVER_ASSUMED_EQUAL"',
        '"ASSUMED_EQUAL"',
        "data_block_id is verified per source, never assumed equal",
        id="block",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = as_of_features.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ml_002_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.12: the gate exits non-zero when features would be rebuilt from latest-wins silver."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"APPEND_ONLY_BRONZE"', '"LATEST_WINS_SILVER"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "historical features are rebuilt from append-only bronze" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ml_002_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """E.12: every rule of runs.as_of_features fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_as_of_features_gate_runs_in_ci() -> None:
    """E.12: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_feature_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """E.12: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
