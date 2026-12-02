# tests/test_job_dag_gate.py
"""The declared job DAG is enforced before merge, not only proven (F.107, F.26, INT-003).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import job_dag
from check_all import GATES, selected
from job_dag import DAG, JOB

GATE = ("scripts/job_dag.py",)
ADMIT = '[[tasks]]\ntask = "admit"\nupstream = []\nreads = []\nwrites = ["bronze"]\n'
INGEST = (
    '[[tasks]]\ntask = "ingest"\nupstream = ["admit"]\nreads = ["bronze"]\nwrites = ["silver"]\n'
)
DECLARED = 'contract = "job-dag/v1"\n\n' + ADMIT + "\n" + INGEST
MISSING = 'contract = "job-dag/v1"\n\n[[tasks]]\ntask = "admit"\nupstream = []\nreads = []\n'
WRONG = MISSING + "writes = 7\n"
WIRED = "resources:\n  jobs:\n    daily:\n      tasks:\n        - task_key: admit\n"


def _job(*upstream: str) -> str:
    keys = "".join(f"            - task_key: {key}\n" for key in upstream)
    return WIRED + "        - task_key: ingest\n          depends_on:\n" + keys


def _repo(root: Path, dag: str | None, job: str) -> Path:
    (root / "resources").mkdir(parents=True)
    (root / JOB).write_text(job, encoding="utf-8")
    if dag is not None:
        (root / "contracts").mkdir()
        (root / DAG).write_text(dag, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = job_dag.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_int_003_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.107: the gate exits non-zero for a dependency the DAG does not declare, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED, _job("admit")), capsys)
    assert code == 0, said
    code, said = _gated(_repo(tmp_path / "broken", DECLARED, _job("admit", "report")), capsys)
    assert code != 0, said
    assert "ingest depends on tasks the declared DAG does not give it" in said, said


def test_the_job_dag_gate_runs_in_ci() -> None:
    """F.107: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("[[tasks]\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_dag_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.107: a DAG that cannot be validated is refused, naming it; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text, _job("admit")), capsys)
    assert code != 0, said
    assert DAG in said, said
