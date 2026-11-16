# tests/test_centralization_record.py
"""A sibling records its hub's capabilities as data, for an offline classification proof (D.453).

cs1090a-recsys A.277: a private hub can be read neither by CI's token nor inside a hermetic gate,
so centralization:record writes the hub's capabilities at its resolved tip, and the sibling's
proof reads that record alone. A stale record only makes the proof stricter.
"""

from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path
from types import ModuleType

SOURCE = "https://github.com/fustaomni/cscie103-data-engineering"


def _centralization() -> ModuleType:
    found = importlib.util.find_spec("centralization")
    assert found is not None, "no centralization module records an upstream yet"
    module = importlib.import_module("centralization")
    assert hasattr(module, "write_record"), "centralization records no upstream yet"
    return module


def test_a_recorded_upstream_is_read_back_as_written(tmp_path: Path) -> None:
    """Every capability written is read back, and nothing else."""
    centralization = _centralization()
    record = tmp_path / "centralization-upstream.toml"
    names = ("script:scripts/shared.py", "task:shared")
    written = centralization.write_record(record, SOURCE, "0" * 40, names)
    assert written == 2, written
    assert centralization.recorded(record) == frozenset(names)


def test_a_capability_the_record_lacks_must_be_classified(tmp_path: Path) -> None:
    """A capability here that the recorded upstream lacks is named until it is classified."""
    centralization = _centralization()
    record = tmp_path / "centralization-upstream.toml"
    centralization.write_record(record, SOURCE, "0" * 40, ("task:shared",))
    ours = frozenset({"task:shared", "task:born:here"})
    listed = tuple(sorted(ours - centralization.recorded(record)))
    register = tmp_path / "centralization.toml"
    register.write_text('contract = "centralization/v1"\n', encoding="utf-8")
    assert centralization.unclassified(listed, register) == ("task:born:here",)
    entry = '[[capabilities]]\nid = "task:born:here"\nclass = "project"\nreason = "its own"\n'
    register.write_text(entry, encoding="utf-8")
    assert centralization.unclassified(listed, register) == ()
