# tests/test_source_approval_gate.py
"""Source approval is enforced before merge, not only proven (F.103, C.16, SRC-001 to SRC-007).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads its exit code, the number that reaches the quality gate, not only judge()'s decision.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import source_approval_gate
from check_all import GATES, selected
from source_approval import APPROVALS, SOURCES

HASH = "0" * 64
TRAIN = "src/prosumers_pipeline/bronze/train.py"
GENERIC = "src/prosumers_pipeline/bronze/job.py"
GATE = ("scripts/source_approval_gate.py",)
MISSING = '[[approvals]]\nsource = "train"\nprofile = ""\nschema_hash = "x"\n'
WRONG = '[[approvals]]\nsource = "train"\nprofile = ""\nschema_hash = 7\napproved = true\n'


def _row(source: str, approved: bool) -> str:
    flag = "true" if approved else "false"
    fields = f'source = "{source}"\nprofile = ""\nschema_hash = "{HASH}"\napproved = {flag}\n'
    return "[[approvals]]\n" + fields


def _approvals(*, train_approved: bool) -> str:
    rows = (_row(source, train_approved or source != "train") for source in SOURCES)
    return 'contract = "source-approvals/v1"\n\n' + "\n".join(rows)


def _repo(root: Path, text: str | None) -> Path:
    root.mkdir()
    if text is not None:
        (root / "contracts").mkdir()
        (root / APPROVALS).write_text(text, encoding="utf-8")
    return root


def test_an_ingestion_change_for_an_unapproved_source_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.103: the gate exits non-zero for ingestion code of an unapproved source, by name."""
    approved = _repo(tmp_path / "approved", _approvals(train_approved=True))
    assert source_approval_gate.main(root=approved, paths=(TRAIN,)) == 0, capsys.readouterr()
    pending = _repo(tmp_path / "pending", _approvals(train_approved=False))
    assert source_approval_gate.main(root=pending, paths=(TRAIN,)) == 1
    assert "train" in capsys.readouterr().err
    assert source_approval_gate.main(root=pending, paths=(GENERIC,)) == 1, "no name: all"
    assert source_approval_gate.main(root=pending, paths=("README.md",)) == 0, "not ingestion"


def test_the_source_approval_gate_runs_in_ci() -> None:
    """F.103: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("[[approvals]\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_approvals_file_fails_closed(tmp_path: Path, text: str | None) -> None:
    """F.103: an approvals file that cannot be validated refuses with 2; it never proceeds."""
    root = _repo(tmp_path / "repo", text)
    assert source_approval_gate.main(root=root, paths=(TRAIN,)) == 2
