# tests/test_load_bearing_order.py
"""F.18: every obligation is scheduled once, after what it needs, without gaps.

contracts/load-bearing-order.toml schedules the PRE, RUN and REL obligation of each registry
contract. scripts/load_bearing_order.py records each step with where every prerequisite is
first scheduled; runs.load_bearing_order refuses a prerequisite at or after its dependent, one
never scheduled, an obligation scheduled twice, a missing obligation and a numbering gap.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
Step = tuple[int, str, str, tuple[str, ...]]
WELL_ORDERED: tuple[Step, ...] = (
    (1, "A-001", "PRE", ()),
    (2, "B-001", "PRE", ("A-001:PRE",)),
    (3, "A-001", "RUN", ("A-001:PRE",)),
    (4, "B-001", "RUN", ("B-001:PRE", "A-001:RUN*")),
    (5, "A-001", "REL", ("A-001:RUN",)),
    (6, "B-001", "REL", ("B-001:RUN", "A-001:REL")),
)


def _order() -> ModuleType:
    """The observation module, asserted present so a missing order fails on behaviour."""
    found = importlib.util.find_spec("load_bearing_order")
    assert found is not None, "scripts/load_bearing_order.py observes the order F.18 declares"
    return importlib.import_module("load_bearing_order")


def _rendered(steps: tuple[Step, ...]) -> str:
    """A load-bearing-order/v1 document holding two contracts and the given steps."""
    lines = [
        'contract = "load-bearing-order/v1"',
        "stages = [",
        '  { name = "pre-merge", obligation = "PRE", first = 1, last = 2 },',
        '  { name = "runtime", obligation = "RUN", first = 3, last = 4 },',
        '  { name = "release", obligation = "REL", first = 5, last = 6 },',
        "]",
        "contracts = [",
        '  { id = "A-001", reg = 1, title = "first" },',
        '  { id = "B-001", reg = 2, title = "second" },',
        "]",
        "steps = [",
    ]
    for n, contract, obligation, needs in steps:
        pre = ", ".join(json.dumps(need) for need in needs)
        lines.append(f'  {{ n = {n}, c = "{contract}", o = "{obligation}", pre = [{pre}] }},')
    lines.append("]")
    return "\n".join(lines) + "\n"


def _repo(tmp_path: Path, steps: tuple[Step, ...]) -> Path:
    """A repository whose contracts/load-bearing-order.toml holds the given steps."""
    root = tmp_path / "repo"
    target = root / "contracts" / "load-bearing-order.toml"
    target.parent.mkdir(parents=True)
    target.write_text(_rendered(steps), encoding="utf-8")
    return root


def _judged(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = _order().main([], root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def _with(step: Step) -> tuple[Step, ...]:
    """The well-ordered schedule with the step of the same number replaced."""
    return tuple(step if one[0] == step[0] else one for one in WELL_ORDERED)


def test_a_well_ordered_schedule_passes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Each obligation after what it needs, once, numbered 1 to 6: nothing to refuse."""
    code, said = _judged(_repo(tmp_path, WELL_ORDERED), capsys)
    assert code == 0, said


def test_a_prerequisite_scheduled_after_its_dependent_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A step that needs an obligation scheduled later would run before it exists."""
    late = _with((2, "B-001", "PRE", ("A-001:RUN",)))
    code, said = _judged(_repo(tmp_path, late), capsys)
    assert code == 2, said
    assert "step 2 (B-001:PRE) needs A-001:RUN, scheduled at step 3" in said


def test_a_prerequisite_never_scheduled_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A step that needs an obligation no step schedules can never become load-bearing."""
    unknown = _with((2, "B-001", "PRE", ("C-001:PRE",)))
    code, said = _judged(_repo(tmp_path, unknown), capsys)
    assert code == 2, said
    assert "step 2 (B-001:PRE) needs C-001:PRE, which no step schedules" in said


def test_an_obligation_scheduled_twice_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An obligation scheduled twice leaves its dependents a choice of positions."""
    twice = _with((6, "A-001", "REL", ("A-001:RUN",)))
    code, said = _judged(_repo(tmp_path, twice), capsys)
    assert code == 2, said
    assert "A-001:REL is scheduled more than once" in said


def test_a_contract_missing_one_of_its_obligations_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A contract without its release verdict is never load-bearing at release."""
    code, said = _judged(_repo(tmp_path, WELL_ORDERED[:5]), capsys)
    assert code == 2, said
    assert "B-001 has no REL obligation scheduled" in said


def test_a_gap_in_the_step_numbers_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A missing step number hides a step that was dropped from the order."""
    gap = (*WELL_ORDERED[:5], (7, "B-001", "REL", ("B-001:RUN", "A-001:REL")))
    code, said = _judged(_repo(tmp_path, gap), capsys)
    assert code == 2, said
    assert "step 6 is missing from the numbering" in said


def test_the_declared_order_schedules_every_prerequisite_first(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The repository's own 279 steps pass the order."""
    observed = _order().observe(ROOT)
    assert len(nonempty(observed.steps)) == 279
    code, said = _judged(ROOT, capsys)
    assert code == 0, said
