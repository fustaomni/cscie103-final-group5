# tests/test_ml_002_run.py
"""ML-002 is proven where the run executes (E.25).

THE RUN CHECK ITSELF IS DRIVEN: each proof calls the run's entry point on a fixture tree and
reads both its exit code and the reason it announced, so a refusal is shown to come from the
ML-002 rule that fired, not from the run merely stopping.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import as_of_features_run
from as_of_features import DECLARATION

DECLARED = (
    'contract = "as-of-features/v1"\n'
    'source_layer = "APPEND_ONLY_BRONZE"\n'
    'eligible_rows = "DATA_BLOCK_ID_LE_FEATURE_CUTOFF_BLOCK"\n'
    'winner = "HIGHEST_ELIGIBLE_BLOCK_PER_KEY"\n'
    'snapshot = "WRITTEN_ONCE_PER_BATCH_KEYED_BY_MANIFEST_ID"\n'
    'silver_use = "GOLD_REPORTING_ONLY"\n'
    'block_check = "PER_SOURCE_NEVER_ASSUMED_EQUAL"\n'
)


def _tree(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = as_of_features_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_ml_002_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.25: a run building features from latest-wins silver is refused, naming the rule."""
    code, said = _ran(_tree(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"APPEND_ONLY_BRONZE"', '"LATEST_WINS_SILVER"')
    code, said = _ran(_tree(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "historical features are rebuilt from append-only bronze" in said, said


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\n", id="not-toml"),
    ],
)
def test_a_run_whose_features_cannot_be_observed_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """E.25: a run that cannot read its feature declaration is refused, naming it."""
    code, said = _ran(_tree(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
