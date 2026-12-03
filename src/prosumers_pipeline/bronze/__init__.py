# src/prosumers_pipeline/bronze/__init__.py
"""Bronze: staged source files admitted as Delta rows that carry their lineage (A.15)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class StagedFile:
    """One staged source file: its path, its modification time and its rows."""

    path: str
    modified_at: datetime
    rows: Sequence[Mapping[str, str]]


@dataclass(frozen=True)
class BronzeRow:
    """One admitted row, with the lineage that traces it to one file and one run."""

    values: Mapping[str, str]
    source_file: str
    source_modified_at: datetime
    loaded_at: datetime


def admit(staged: StagedFile, *, loaded_at: datetime) -> tuple[BronzeRow, ...]:
    """Every row of the staged file, each carrying its file, that file's time and the load time."""
    return tuple(
        BronzeRow(
            values=dict(row),
            source_file=staged.path,
            source_modified_at=staged.modified_at,
            loaded_at=loaded_at,
        )
        for row in staged.rows
    )
