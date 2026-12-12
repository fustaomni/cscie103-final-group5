# tests/test_src_stage_run.py
"""C.20 reads the folders landing:fetch fills (F.194): landing/<source>/, never the volume root.

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls the run check with a raw volume that answers
as the workspace would, and reads both its exit code and the reason it announced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import BaseModel

import source_approval_run
from source_approval import APPROVALS, SOURCES, Approvals

RAW = "dbfs:/Volumes/c/dev_x_prosumers/raw"
LANDING = f"{RAW}/landing"
ANSWERS: dict[str, list[dict[str, str | bool]]] = {
    LANDING: [
        {"name": "train", "is_directory": True},
        {"name": "client", "is_directory": True},
        {"name": "stray.csv", "is_directory": False},
    ],
    f"{LANDING}/train": [{"name": "train.csv", "is_directory": False}],
    f"{LANDING}/client": [],
}


def _approvals(root: Path) -> Path:
    lines = [f'contract = "{Approvals.CONTRACT_ID}"']
    for source in SOURCES:
        lines += ["", "[[approvals]]", f'source = "{source}"', 'profile = "p"']
        lines += ['schema_hash = "h"', 'state = "APPROVED"']
    (root / "contracts").mkdir(parents=True)
    (root / APPROVALS).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return root


def _ran(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = source_approval_run.main("dev", root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_an_empty_stage_refuses_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.194: a run with no source staged under landing is refused, never approved as zero."""
    monkeypatch.setattr(source_approval_run, "staged_root", lambda target, root: RAW)
    monkeypatch.setattr(source_approval_run, "listing", lambda where: ())
    code, said = _ran(_approvals(tmp_path), capsys)
    assert code != 0, said
    assert "stages no source under landing" in said, said


def test_only_source_folders_holding_a_file_are_staged(monkeypatch: pytest.MonkeyPatch) -> None:
    """F.194: an empty source folder and a loose file stage nothing; a filled folder stages."""

    def workspace(model: type[BaseModel], *args: str, **_: object) -> BaseModel:
        return model.model_validate(ANSWERS[args[2]])

    monkeypatch.setattr(source_approval_run, "cli", workspace)
    assert source_approval_run.listing(LANDING) == ("train",)


def test_the_run_lists_the_landing_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.194: the run check lists raw/landing, where landing:fetch puts each source."""
    listed: list[str] = []
    monkeypatch.setattr(source_approval_run, "staged_root", lambda target, root: RAW)

    def landing(where: str) -> tuple[str, ...]:
        listed.append(where)
        return ("train",)

    monkeypatch.setattr(source_approval_run, "listing", landing)
    code, said = _ran(_approvals(tmp_path), capsys)
    assert code == 0, said
    assert listed == [LANDING], listed
