# tests/test_src_007_run.py
"""weather_station_to_county_mapping.csv reaches a run only when approved (C.27, SRC-007 RUN).

THE RUNTIME CHECK ITSELF IS DRIVEN, as C.20 drives it: main() judges an approvals file and a raw
volume that answers as the workspace would, and its exit code is what stops the run.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import source_approval_run
from source_approval import APPROVALS, SOURCES, Approvals

RAW = "dbfs:/Volumes/c/dev_x_prosumers/raw"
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


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = source_approval_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_src_007_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.27: approved, the source passes; unapproved, the same staged file stops the run."""
    assert SOURCE in SOURCES, SOURCES
    monkeypatch.setattr(source_approval_run, "staged_root", lambda target, root: RAW)
    monkeypatch.setattr(source_approval_run, "listing", lambda where: (f"{SOURCE}.csv",))
    code, said = _ran(_approvals(tmp_path / "kept", SOURCES), capsys)
    assert code == 0, said
    others = tuple(source for source in SOURCES if source != SOURCE)
    code, said = _ran(_approvals(tmp_path / "broken", others), capsys)
    assert code != 0, said
    assert SOURCE in said, said


@pytest.mark.parametrize(
    "text", [pytest.param(None, id="absent"), pytest.param("contract = [\n", id="not-toml")]
)
def test_a_run_whose_approvals_cannot_be_read_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    text: str | None,
) -> None:
    """F.129: approvals the run cannot read stop it with a reason, never let it pass unjudged."""
    monkeypatch.setattr(source_approval_run, "staged_root", lambda target, root: RAW)
    monkeypatch.setattr(source_approval_run, "listing", lambda where: (f"{SOURCE}.csv",))
    (tmp_path / "contracts").mkdir()
    if text is not None:
        (tmp_path / APPROVALS).write_text(text, encoding="utf-8")
    code, said = _ran(tmp_path, capsys)
    assert code != 0, said
    assert "cannot be observed" in said, said
