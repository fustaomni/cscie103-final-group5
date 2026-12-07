# src/prosumers_pipeline/bronze/listing.py
"""The frozen candidate listing (B.15, ING-006): landing listed once, every candidate decided.

A run lists its landing folder once, at its start, and decides every file it found: an alias
when its bytes are a payload already found at another path (ING-001), admitted when it is the
file a manifest records with the columns its source declares, and rejected with the reason
otherwise. Selected candidates equal admitted plus rejected plus aliases, so no file is skipped
or decided twice; a file landing after the listing waits for the next run.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from prosumers_pipeline.bronze.states import identify_digests
from prosumers_pipeline.bronze.stream import RefusedFileError, check_file, sha256_of
from prosumers_pipeline.sources import Source


@dataclass(frozen=True)
class Admission:
    """One run's decision on every candidate of its frozen listing."""

    candidates: tuple[str, ...]
    admitted: Mapping[str, str]
    rejected: Mapping[str, str]
    aliases: Mapping[str, str]

    @property
    def decided(self) -> tuple[str, ...]:
        """Every candidate the run decided, in the listing's order."""
        return tuple(sorted([*self.admitted, *self.rejected, *self.aliases]))


def list_candidates(landing: Path) -> tuple[str, ...]:
    """The landing folder's files, listed once, by path, in a stable order."""
    return tuple(sorted(str(path) for path in landing.iterdir() if path.is_file()))


def admit_files(source: Source, landing: Path, listed: Mapping[str, str]) -> Admission:
    """Decide every file of one frozen listing: admitted, rejected or an alias."""
    candidates = list_candidates(landing)
    states = identify_digests([(path, sha256_of(Path(path))) for path in candidates])
    admitted: dict[str, str] = {}
    rejected: dict[str, str] = {}
    for path in states.payloads.values():
        try:
            admitted[path] = check_file(source, Path(path), listed)
        except RefusedFileError as refusal:
            rejected[path] = str(refusal)
    return Admission(candidates, admitted, rejected, dict(states.aliases))
