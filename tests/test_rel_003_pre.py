# tests/test_rel_003_pre.py
"""The architecture diagram and ERD match the built system, gated before merge (F.43, REL-003).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import architecture_diagram
from architecture_diagram import DECLARATION
from check_all import GATES, selected

GATE = ("scripts/architecture_diagram.py",)
DECLARED = (
    'contract = "architecture-diagram/v1"\n'
    'flow = ["sources", "volume", "bronze", "silver", "gold", "feature_table", "model", '
    '"predictions", "dashboard"]\n'
    'drawn_from = "BUILT_SYSTEM"\n'
    'job_dag = "SHOWN_WITH_FAILURE_PATH"\n'
    'erd = "GOLD_STAR_ONE_FACT_THREE_DIMS_PK_FK"\n'
    'numbers = "MEASURED_PROJECTIONS_LABELLED"\n'
    'lineage_check = "UNITY_CATALOG_LINEAGE"\n'
    'reader_test = "OUTSIDE_TEAMMATE_EXPLAINS_FROM_SLIDE"\n'
)
MISSING = DECLARED.replace('reader_test = "OUTSIDE_TEAMMATE_EXPLAINS_FROM_SLIDE"\n', "")
WRONG = DECLARED.replace('drawn_from = "BUILT_SYSTEM"', "drawn_from = 1")
BREACHES = [
    pytest.param(
        '"predictions", "dashboard"]',
        '"predictions"]',
        "the diagram runs from sources to dashboard through every layer",
        id="flow",
    ),
    pytest.param(
        '"BUILT_SYSTEM"',
        '"DESIGNED_INTENT"',
        "the diagram is drawn from the built system",
        id="source",
    ),
    pytest.param(
        '"SHOWN_WITH_FAILURE_PATH"',
        '"HAPPY_PATH_ONLY"',
        "the Job DAG is shown with its failure path",
        id="dag",
    ),
    pytest.param(
        '"GOLD_STAR_ONE_FACT_THREE_DIMS_PK_FK"',
        '"TABLES_ONLY"',
        "the ERD inset is the gold star: one fact, three dims, PK and FK",
        id="erd",
    ),
    pytest.param(
        '"MEASURED_PROJECTIONS_LABELLED"',
        '"ESTIMATED"',
        "annotations are measured numbers, projections labelled",
        id="numbers",
    ),
    pytest.param(
        '"UNITY_CATALOG_LINEAGE"',
        '"UNCHECKED"',
        "the diagram is checked against Unity Catalog lineage",
        id="lineage",
    ),
    pytest.param(
        '"OUTSIDE_TEAMMATE_EXPLAINS_FROM_SLIDE"',
        '"AUTHOR_ONLY"',
        "a teammate outside data engineering explains the flow from the slide alone",
        id="reader",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = architecture_diagram.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_rel_003_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.43: the gate exits non-zero when the diagram would be drawn from intent, not the system."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"BUILT_SYSTEM"', '"DESIGNED_INTENT"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the diagram is drawn from the built system" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_rel_003_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """F.43: every rule of runs.architecture_diagram fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_architecture_diagram_gate_runs_in_ci() -> None:
    """F.43: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_diagram_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.43: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
