# tests/test_src_007_pre.py
"""The station-to-county mapping is approved before ingestion code merges (C.16, SRC-007 PRE).

THE GATE ITSELF IS DRIVEN: each proof calls source_approval_gate.main on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import source_approval_gate
from check_all import GATES, selected
from source_approval import APPROVALS, SOURCES, Approvals

GATE = ("scripts/source_approval_gate.py",)
SOURCE = "weather_station_to_county_mapping"


def _approvals(root: Path, approved: tuple[str, ...]) -> Path:
    lines = [f'contract = "{Approvals.CONTRACT_ID}"']
    for source in SOURCES:
        state = "APPROVED" if source in approved else "PROFILED"
        lines += ["", "[[approvals]]", f'source = "{source}"', 'profile = "p"']
        lines += ['schema_hash = "h"', f'state = "{state}"']
    (root / "contracts").mkdir(parents=True)
    (root / APPROVALS).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    changed = (f"src/prosumers_pipeline/bronze/{SOURCE}.py",)
    code = source_approval_gate.main(root=root, paths=changed)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_src_007_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.16: approved, the change passes; unapproved, the same change is refused by name."""
    assert SOURCE in SOURCES, SOURCES
    code, said = _gated(_approvals(tmp_path / "kept", SOURCES), capsys)
    assert code == 0, said
    others = tuple(source for source in SOURCES if source != SOURCE)
    code, said = _gated(_approvals(tmp_path / "broken", others), capsys)
    assert code != 0, said
    assert SOURCE in said, said


@pytest.mark.parametrize(
    "text", [pytest.param(None, id="absent"), pytest.param("contract = [\n", id="not-toml")]
)
def test_an_unreadable_approvals_file_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.130: approvals the gate cannot read are refused, naming the file."""
    root = tmp_path / "repo"
    (root / "contracts").mkdir(parents=True)
    if text is not None:
        (root / APPROVALS).write_text(text, encoding="utf-8")
    code, said = _gated(root, capsys)
    assert code != 0, said
    assert APPROVALS in said, said


def test_the_source_approval_gate_runs_in_ci() -> None:
    """C.16: wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == GATE]
    assert len(gates) == 1, GATES
    (gate,) = gates
    assert gate.runs_in_ci, gate
    for toolchain in ("nix", "mise"):
        ran = selected(GATES, hooks=False, ci=True, toolchain=toolchain)
        assert gate in ran, (toolchain, [spec.name for spec in ran])
