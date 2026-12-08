# tests/test_plan_spec_refusal.py
"""Every plan writer refuses a bad spec as data, never a traceback (D.132, F.171).

plan:add, plan:amend, plan:record, plan:retract and plan:retire each read one spec. A spec that
is missing, not TOML, given with the wrong number of arguments or carrying a field its contract
does not declare ends in a typed refusal with exit 2 and the plan files untouched, naming the
field that failed or the line where the TOML broke.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

import plan_edit
from nonvacuous import nonempty
from plan_edit import add, amend, record, retire, retract

Writer = Callable[..., int]
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "plan"
FILES = ("context/plan.toml", "context/plan-ids.toml", "context/plan-trace.toml")
WRITERS: tuple[Writer, ...] = (add, amend, record, retract, retire)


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


# maps_to IS DERIVED, NEVER DECLARED: plan:add's trace contract forbids it.
ADD_UNDECLARED = '[trace]\nsource = "TEAM"\nref = "r"\ntext = "t"\nmaps_to = ["F.1"]\n'
AMEND_UNDECLARED = 'id = "F.1"\nundeclared = true\n\n[set]\ntitle = "t"\n'
UNPARSEABLE = 'id = "F.1\n[set\n'

REFUSALS: Sequence[tuple[Writer, str, str]] = (
    (plan_edit.add, ADD_UNDECLARED, "maps_to"),
    (plan_edit.amend, AMEND_UNDECLARED, "undeclared"),
)


def _run(
    writer: Writer, spec: Path, root: Path, capsys: pytest.CaptureFixture[str]
) -> tuple[int, dict[str, object]]:
    """The writer's exit code and printed envelope; any exception escaping fails the proof."""
    escaped: BaseException | None = None
    code = -1
    try:
        code = writer([str(spec)], root=root)
    except (Exception, SystemExit) as error:
        escaped = error
    assert escaped is None, f"{writer.__name__} escaped as {type(escaped).__name__}: {escaped}"
    outcome = json.loads(capsys.readouterr().out)
    assert isinstance(outcome, dict), outcome
    return code, outcome


def test_a_spec_with_an_undeclared_field_is_refused_as_data(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A field the spec's contract does not declare is refused by name, as spec_invalid."""
    for writer, text, field in nonempty(REFUSALS):
        spec = tmp_path / f"{writer.__name__}.toml"
        spec.write_text(text, encoding="utf-8")
        code, outcome = _run(writer, spec, tmp_path, capsys)
        assert code == 2, outcome
        assert outcome["code"] == "spec_invalid", outcome
        assert field in json.dumps(outcome["data"]), outcome


def test_an_unparseable_spec_is_refused_as_data(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """TOML that does not parse is refused as spec_unparseable, naming where it broke."""
    for writer, _, _ in nonempty(REFUSALS):
        spec = tmp_path / f"{writer.__name__}.toml"
        spec.write_text(UNPARSEABLE, encoding="utf-8")
        code, outcome = _run(writer, spec, tmp_path, capsys)
        assert code == 2, outcome
        assert outcome["code"] == "spec_unparseable", outcome
        assert "line" in str(outcome["message"]), outcome
