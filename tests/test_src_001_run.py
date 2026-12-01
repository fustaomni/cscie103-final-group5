# tests/test_src_001_run.py
"""Only approved sources reach a run (C.20, SRC-001 RUN).

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls main() on an approvals file and a raw
volume that answers as the workspace would, and reads both its exit code, which stops the run,
and the reason it announced, which names the source that was refused.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import source_approval_run
from library_errors import ToolOutputUnreadableError
from source_approval import APPROVALS, SOURCES, Approvals

RAW = "dbfs:/Volumes/c/dev_x_prosumers/raw"


def _approvals(root: Path, approved: tuple[str, ...]) -> Path:
    lines = [f'contract = "{Approvals.CONTRACT_ID}"']
    for source in SOURCES:
        state = "APPROVED" if source in approved else "PROFILED"
        lines += ["", "[[approvals]]", f'source = "{source}"', 'profile = "p"']
        lines += ['schema_hash = "h"', f'state = "{state}"']
    (root / "contracts").mkdir(parents=True)
    (root / APPROVALS).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return root


def _volume(monkeypatch: pytest.MonkeyPatch, path: str, names: tuple[str, ...]) -> None:
    monkeypatch.setattr(source_approval_run, "staged_root", lambda target, root: path)
    monkeypatch.setattr(source_approval_run, "listing", lambda where: names)


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = source_approval_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_src_001_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.20: approved staged sources pass; a staged source that is not approved stops the run."""
    root = _approvals(tmp_path, ("train",))
    _volume(monkeypatch, RAW, ("train.csv",))
    code, said = _ran(root, capsys)
    assert code == 0, said
    _volume(monkeypatch, RAW, ("train.csv", "client.csv"))
    code, said = _ran(root, capsys)
    assert code != 0, said
    assert "client" in said, said


@pytest.mark.parametrize("failure", ["unreadable", "unresolved"])
def test_a_run_whose_staged_sources_cannot_be_observed_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: str,
) -> None:
    """C.20: an unreadable listing or an unresolved volume path is refused; never passed."""
    root = _approvals(tmp_path, ("train",))
    if failure == "unresolved":
        _volume(monkeypatch, "dbfs:/Volumes/${var.catalog}/s/raw", ("train.csv",))
        expected = "unresolved"
    else:
        _volume(monkeypatch, RAW, ("train.csv",))

        def unreadable(where: str) -> tuple[str, ...]:
            raise ToolOutputUnreadableError("no shape", remediation="r", tool="databricks")

        monkeypatch.setattr(source_approval_run, "listing", unreadable)
        expected = "no shape"
    code, said = _ran(root, capsys)
    assert code != 0, said
    assert expected in said, said
