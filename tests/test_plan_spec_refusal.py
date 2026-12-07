# tests/test_plan_spec_refusal.py
"""An invalid or missing spec is refused as data by every plan writer (D.132).

plan:add, plan:amend, plan:record, plan:retract and plan:retire each read one spec. A spec
that is missing, unreadable as TOML, or given with the wrong number of arguments ends in a
refusal with exit 2 and the plan files untouched, never in a traceback.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

from nonvacuous import nonempty
from plan_edit import add, amend, record, retire, retract

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "plan"
FILES = ("context/plan.toml", "context/plan-ids.toml", "context/plan-trace.toml")
WRITERS: tuple[Callable[..., int], ...] = (add, amend, record, retract, retire)


def _copy(root: Path) -> Path:
    for relative in FILES:
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURE / relative, root / relative)
    return root


def _bytes(root: Path) -> dict[str, bytes]:
    return {relative: (root / relative).read_bytes() for relative in FILES}


def test_a_missing_spec_file_is_refused(tmp_path: Path) -> None:
    """D.132: a spec path that names no file is refused, and nothing is written."""
    root = _copy(tmp_path / "repo")
    before = _bytes(root)
    assert add([str(tmp_path / "absent.toml")], root=root) == 2
    assert _bytes(root) == before


def test_a_wrong_argument_count_is_refused(tmp_path: Path) -> None:
    """D.132: no spec, or two, is refused as data, never a usage exit."""
    root = _copy(tmp_path / "repo")
    assert add([], root=root) == 2
    assert add(["a.toml", "b.toml"], root=root) == 2


def test_malformed_toml_is_refused(tmp_path: Path) -> None:
    """D.132: a spec that is not TOML is refused, and nothing is written."""
    root = _copy(tmp_path / "repo")
    before = _bytes(root)
    spec = tmp_path / "broken.toml"
    spec.write_text("[[steps]\\nid = \\n", encoding="utf-8")
    assert add([str(spec)], root=root) == 2
    assert _bytes(root) == before


def test_every_plan_writer_refuses_the_same_way(tmp_path: Path) -> None:
    """D.132: all five writers refuse a missing spec alike: exit 2, the plan untouched."""
    root = _copy(tmp_path / "repo")
    before = _bytes(root)
    missing = str(tmp_path / "absent.toml")
    for writer in nonempty(WRITERS):
        assert writer([missing], root=root) == 2, writer.__name__
    assert _bytes(root) == before
