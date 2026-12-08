# tests/test_plan_spec_refusal.py
"""F.171: every plan writer refuses an invalid spec as data, never as a Python traceback.

plan:retire and plan:retract already end in a spec_invalid refusal; plan:add and plan:amend read
their spec before any refusal could happen. Each proof runs the writer on a bad spec and asserts
on the typed command-outcome it prints, so an exception escaping is a failure, not a crash.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

import plan_edit
from nonvacuous import nonempty

Writer = Callable[..., int]

# maps_to IS DERIVED, NEVER DECLARED: plan:add's trace contract forbids it.
ADD_UNDECLARED = '[trace]\nsource = "TEAM"\nref = "r"\ntext = "t"\nmaps_to = ["F.1"]\n'
AMEND_UNDECLARED = 'id = "F.1"\nundeclared = true\n\n[set]\ntitle = "t"\n'
UNPARSEABLE = 'id = "F.1\n[set\n'

WRITERS: Sequence[tuple[Writer, str, str]] = (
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
    for writer, text, field in nonempty(WRITERS):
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
    for writer, _, _ in nonempty(WRITERS):
        spec = tmp_path / f"{writer.__name__}.toml"
        spec.write_text(UNPARSEABLE, encoding="utf-8")
        code, outcome = _run(writer, spec, tmp_path, capsys)
        assert code == 2, outcome
        assert outcome["code"] == "spec_unparseable", outcome
        assert "line" in str(outcome["message"]), outcome
