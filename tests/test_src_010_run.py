# tests/test_src_010_run.py
"""Only sources with their whole evidence chain reach a run (C.28, SRC-010 RUN).

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls main() on a declaration, an evidence
file and a raw volume that answers as the workspace would, and reads both its exit code,
which stops the run, and the reason it announced, which names the source refused.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import source_evidence_run
from library_errors import ToolOutputUnreadableError
from source_evidence import CHAIN, EVIDENCE, SourceEvidence

RAW = "dbfs:/Volumes/c/dev_x_prosumers/raw"
LINKS = '["profile", "contract", "joins", "availability", "tests"]'


def _repo(root: Path, admitted: tuple[str, ...], rows: tuple[str, ...]) -> Path:
    (root / "contracts").mkdir(parents=True)
    (root / "docs" / "evidence").mkdir(parents=True)
    names = ", ".join(f'"{name}"' for name in admitted)
    lines = [f'contract = "{SourceEvidence.CONTRACT_ID}"', f"sources = [{names}]"]
    lines.append(f"links = {LINKS}")
    (root / CHAIN).write_text("\n".join(lines) + "\n", encoding="utf-8")
    table = ["source,profile,contract,joins,availability,tests", *rows]
    (root / EVIDENCE).write_text("\n".join(table) + "\n", encoding="utf-8")
    return root


def _volume(monkeypatch: pytest.MonkeyPatch, path: str, names: tuple[str, ...]) -> None:
    monkeypatch.setattr(source_evidence_run, "staged_root", lambda target, root: path)
    monkeypatch.setattr(source_evidence_run, "listing", lambda where: names)


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = source_evidence_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_src_010_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.28: an admitted, evidenced source passes; a staged source not admitted stops the run."""
    root = _repo(tmp_path, ("train",), ("train,p,c,j,a,t",))
    _volume(monkeypatch, RAW, ("train.csv",))
    code, said = _ran(root, capsys)
    assert code == 0, said
    _volume(monkeypatch, RAW, ("train.csv", "client.csv"))
    code, said = _ran(root, capsys)
    assert code != 0, said
    assert "client" in said, said


def test_a_staged_source_missing_a_link_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """C.28: an admitted source whose evidence row lacks a link stops the run."""
    root = _repo(tmp_path, ("train",), ("train,p,c,,a,t",))
    _volume(monkeypatch, RAW, ("train.csv",))
    code, said = _ran(root, capsys)
    assert code != 0, said
    assert "joins" in said, said


@pytest.mark.parametrize("failure", ["unreadable", "unresolved"])
def test_a_run_whose_staged_sources_cannot_be_observed_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: str,
) -> None:
    """C.28: an unreadable listing or an unresolved volume path is refused; never passed."""
    root = _repo(tmp_path, ("train",), ("train,p,c,j,a,t",))
    if failure == "unresolved":
        _volume(monkeypatch, "dbfs:/Volumes/${var.catalog}/s/raw", ("train.csv",))
        expected = "unresolved"
    else:
        _volume(monkeypatch, RAW, ("train.csv",))

        def unreadable(where: str) -> tuple[str, ...]:
            raise ToolOutputUnreadableError("no shape", remediation="r", tool="databricks")

        monkeypatch.setattr(source_evidence_run, "listing", unreadable)
        expected = "no shape"
    code, said = _ran(root, capsys)
    assert code != 0, said
    assert expected in said, said
