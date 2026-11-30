# tests/test_source_approval_gate.py
"""Source approval is enforced before merge, not only proven (F.103, C.16, SRC-001 to SRC-007).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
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
WRONG = '[[approvals]]\nsource = "train"\nprofile = ""\nschema_hash = 7\nstate = "APPROVED"\n'


def _row(source: str, approved: bool) -> str:
    state = "APPROVED" if approved else "PROFILED"
    fields = f'source = "{source}"\nprofile = ""\nschema_hash = "{HASH}"\nstate = "{state}"\n'
    return "[[approvals]]\n" + fields


def _approvals(*, train_approved: bool) -> str:
    rows = (_row(source, train_approved or source != "train") for source in SOURCES)
    return 'contract = "source-approvals/v2"\n\n' + "\n".join(rows)


def _repo(root: Path, text: str | None) -> Path:
    root.mkdir()
    if text is not None:
        (root / "contracts").mkdir()
        (root / APPROVALS).write_text(text, encoding="utf-8")
    return root


def _gated(root: Path, path: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = source_approval_gate.main(root=root, paths=(path,))
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_an_ingestion_change_for_an_unapproved_source_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.103: the gate exits non-zero for ingestion code of an unapproved source, by name."""
    approved = _repo(tmp_path / "approved", _approvals(train_approved=True))
    code, said = _gated(approved, TRAIN, capsys)
    assert code == 0, said
    pending = _repo(tmp_path / "pending", _approvals(train_approved=False))
    code, said = _gated(pending, TRAIN, capsys)
    assert code != 0, said
    assert "train" in said, said
    code, said = _gated(pending, GENERIC, capsys)
    assert code != 0 and "train" in said, ("a path naming no source touches all seven", said)
    code, said = _gated(pending, "README.md", capsys)
    assert code == 0, ("a path outside ingestion touches none", said)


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
def test_a_malformed_approvals_file_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.103: an approvals file that cannot be validated is refused, naming it; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text), TRAIN, capsys)
    assert code != 0, said
    assert APPROVALS in said, said
