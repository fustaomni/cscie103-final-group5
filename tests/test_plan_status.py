"""Status is decided by policy over facts observed on the integration branch (G.3).

THE PAIR. The observer records what holds on origin/develop as plan-facts/v1;
policies/plan decides each step's state; plan-status/v1 validates the decision
coming back from OPA. These tests only prove the policy decides.

UNOBSERVABLE IS NOT DONE. Evidence of a kind this observation could not see --
a merged pull request with GitHub unreachable -- leaves a step unknown, never
done and never failed.

A PROOF HOLDS ONLY WHEN THE TEST EXISTS. The source this is ported from checked
that the test FILE was in the tree, though its comment promised the named
function; a renamed test read as proof. Here the function must be defined.
"""

from __future__ import annotations

import pathlib
import subprocess

import pytest
from pydantic import JsonValue

import plan_status
from contract_base import from_document
from evaluate_policies import evaluate
from gitenv import git as run_git
from nonvacuous import nonempty
from plan_files import load
from plan_models import PlanFacts
from plan_status import decide, defined_tests, gather

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_a_branch_deleted_after_listing_is_counted_from_its_listed_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D.283: a branch gone after the listing is counted from the object id it was listed at."""
    tip = "1" * 40

    def git(*args: str, cwd: pathlib.Path) -> subprocess.CompletedProcess[str]:
        del cwd
        if args[0] == "for-each-ref":
            listed = f"{tip} feature/gone" if "%(objectname)" in args[1] else "feature/gone"
            return subprocess.CompletedProcess(args, 0, listed + "\n", "")
        if args[0] == "rev-list":
            known = args[-1].endswith(tip)
            return subprocess.CompletedProcess(args, 0 if known else 128, "1\n", "gone")
        return subprocess.CompletedProcess(args, 128 if args[0] == "show" else 0, "", "")

    monkeypatch.setattr(plan_status, "git", git)
    facts = gather(ROOT, "origin/develop", merged_prs=lambda: frozenset[int]()).facts
    assert facts.branches_with_work == ("feature/gone",), facts


def _facts(**overrides: JsonValue) -> dict[str, JsonValue]:
    base: dict[str, JsonValue] = {
        "ref": "origin/develop",
        "paths": ["scripts/a.py", "tests/test_a.py"],
        "tasks": ["a"],
        "merged_prs": [],
        "tags": [],
        "proofs": ["tests/test_a.py::test_a"],
        "branches_with_work": [],
        "blind": [],
    }
    return {**base, **overrides}


def _step(
    step_id: str, *evidence: dict[str, JsonValue], depends_on: tuple[str, ...] = ()
) -> dict[str, JsonValue]:
    listed: list[JsonValue] = [*evidence]
    after: list[JsonValue] = [*depends_on]
    return {
        "id": step_id,
        "title": step_id,
        "thread": "C",
        "depends_on": after,
        "done_when": listed,
    }


def _decide(
    *steps: dict[str, JsonValue], facts: dict[str, JsonValue] | None = None
) -> dict[str, str]:
    listed: list[JsonValue] = [*steps]
    observed = from_document(PlanFacts, {"facts": facts or _facts(), "steps": listed})
    return {step_id: entry.state for step_id, entry in decide(observed).steps.items()}


PATH: dict[str, JsonValue] = {"kind": "path", "path": "scripts/a.py"}
MISSING: dict[str, JsonValue] = {"kind": "path", "path": "scripts/absent.py"}
PROOF: dict[str, JsonValue] = {"kind": "proof", "test": "tests/test_a.py::test_a"}
RENAMED: dict[str, JsonValue] = {"kind": "proof", "test": "tests/test_a.py::test_gone"}
PR: dict[str, JsonValue] = {"kind": "pr", "number": 7}


def test_every_piece_holding_makes_a_step_done() -> None:
    """THE CONTROL: a policy that never said done would pass every test below."""
    assert _decide(_step("C.1", PATH, PROOF)) == {"C.1": "done"}


def test_one_missing_item_leaves_a_step_open() -> None:
    """THE RULE G.3 IS PROVED BY: one unmet item, and the step is not done."""
    observed = from_document(PlanFacts, {"facts": _facts(), "steps": [_step("C.1", PATH, MISSING)]})
    entry = decide(observed).steps["C.1"]
    assert entry.state == "in_progress"
    assert any("scripts/absent.py" in reason for reason in entry.unmet), entry.unmet


def test_a_renamed_test_is_no_proof() -> None:
    """The file survives a rename; the proof must not."""
    assert _decide(_step("C.1", RENAMED)) == {"C.1": "ready"}


def test_a_step_waiting_on_an_open_one_is_blocked() -> None:
    states = _decide(_step("C.1", MISSING), _step("C.2", MISSING, depends_on=("C.1",)))
    assert states == {"C.1": "ready", "C.2": "blocked"}


def test_evidence_that_could_not_be_seen_is_unknown_not_done() -> None:
    """GitHub unreachable: a pull request is unobserved, never merged and never not."""
    assert _decide(_step("C.1", PATH, PR), facts=_facts(blind=["pr"])) == {"C.1": "unknown"}


def test_an_unseen_kind_never_hides_a_failure() -> None:
    """Blindness to one kind does not excuse an item of a kind that WAS seen."""
    assert _decide(_step("C.1", MISSING, PR), facts=_facts(blind=["pr"])) == {"C.1": "ready"}


def test_absent_facts_are_a_denial_not_permission() -> None:
    """FAIL CLOSED: a plan with nothing observed must not read as consistent."""
    assert any(d.startswith("[ERR_PLAN_UNOBSERVED]") for d in evaluate("data.plan.deny", {}))


def test_a_step_done_before_its_dependency_is_denied() -> None:
    """Done while something it depends on is open: the plan or its evidence is wrong."""
    listed: list[JsonValue] = [_step("C.1", MISSING), _step("C.2", PATH, depends_on=("C.1",))]
    observed = from_document(PlanFacts, {"facts": _facts(), "steps": listed})
    denied = evaluate("data.plan.deny", {"plan_facts": observed.model_dump(mode="json")})
    assert any(d.startswith("[ERR_PLAN_DONE_BEFORE_DEPENDENCY]") for d in denied), denied


def test_the_observer_reads_which_tests_a_file_defines() -> None:
    source = (
        "def test_a() -> None: ...\n"
        "def helper() -> None: ...\n"
        "class T:\n"
        "    def test_b(self) -> None: ...\n"
    )
    assert defined_tests("tests/test_x.py", source) == {"tests/test_x.py::test_a"}


def test_this_repositorys_plan_is_decided_on_develop() -> None:
    """THE REAL PLAN, the real facts, the real policy -- invariants that hold forever.

    An earlier version asserted that G.3 was not done, which was true until the
    pull request carrying it merged. A test of a passing moment is not a test.
    """
    observed = gather(ROOT, "origin/develop")
    status = decide(observed)
    assert status.ref == "origin/develop"
    assert set(status.steps) == {step.id for step in observed.steps}
    for step_id, entry in nonempty(status.steps.items()):
        if entry.state not in {"done", "unknown"}:
            assert entry.unmet or entry.blocked_by, f"{step_id} is {entry.state} with no reason"


def test_status_ignores_an_untracked_file_in_a_scratch_repository(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D.678: facts come from the ref; the untracked file lives where no other test walks."""
    (tmp_path / "tracked.py").write_text("# committed\n", encoding="utf-8")
    identity = ("-c", "user.name=probe", "-c", "user.email=probe@example.invalid")
    unsigned = ("-c", "commit.gpgsign=false")
    for args in (
        ("init", "--initial-branch=develop"),
        ("add", "tracked.py"),
        (*unsigned, "commit", "-m", "chore: start"),
    ):
        done = run_git(*identity, *args, cwd=tmp_path)
        assert done.returncode == 0, done.stderr
    (tmp_path / "untracked.py").write_text("# never committed\n", encoding="utf-8")
    # PATCHED WHERE IT IS LOOKED UP: gather reads the plan through plan_status's own name.
    monkeypatch.setattr(plan_status, "load", lambda _root: load(ROOT))
    facts = gather(tmp_path, "develop", merged_prs=lambda: frozenset[int]()).facts
    assert "tracked.py" in facts.paths, facts.paths
    assert "untracked.py" not in facts.paths, facts.paths
