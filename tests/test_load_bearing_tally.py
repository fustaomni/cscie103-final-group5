# tests/test_load_bearing_tally.py
"""F.121: the load-bearing tally is counted from plan:status's own decision.

THE GATE ITSELF IS DRIVEN: each proof calls the tally's entry point on a fixture repository,
handing it the step states plan:status would decide, and reads both its exit code and the reason
it announced, so a count or a refusal is shown to come from runs.load_bearing_tally.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Mapping
from pathlib import Path

import pytest

import load_bearing_tally
import obligation_plan

ORDER = """
[[steps]]
n = 1
c = "SRC-001"
o = "PRE"

[[steps]]
n = 2
c = "SRC-001"
o = "RUN"
"""

PLAN = """
contract = "project-plan/v1"

[[threads]]
id = "C"
title = "Source approvals"

[[steps]]
id = "C.10"
title = "Gate the source approvals before merge"
thread = "C"
done_when = [{ kind = "path", path = "contracts/mutations/c10.toml" }]

[[steps]]
id = "C.20"
title = "Hold the source approvals where the run executes"
thread = "C"
done_when = [{ kind = "path", path = "contracts/mutations/c20.toml" }]
"""

ROOT = Path(__file__).resolve().parent.parent
PRE = "tests/test_src_001_pre.py"
RUN = "tests/test_src_001_run.py"
PRE_TESTS = (
    "test_the_source_gate_runs_in_ci",
    "test_a_malformed_declaration_fails_closed",
    "test_a_change_breaking_src_001_is_refused",
)
RUN_TESTS = (
    "test_a_run_breaking_src_001_is_refused",
    "test_a_run_whose_declaration_cannot_be_observed_fails_closed",
)
KILLER = f"{PRE}::test_a_change_breaking_src_001_is_refused"
POINTS = (
    'contract = "enforcement-points/v1"\n'
    'points = [{ package = "runs.source_approval", kind = "gate", name = "source approval" }]\n'
)
BOTH_DONE = {"C.10": "done", "C.20": "done"}


def _spec(killer: str) -> str:
    return (
        "[[mutants]]\n"
        'id = "deny-removed"\n'
        'file = "policies/runs/source_approval/source_approval.rego"\n'
        "before = 'deny'\n"
        "after = 'allow'\n"
        f'killers = ["{killer}"]\n'
    )


def _module(names: tuple[str, ...]) -> str:
    return "".join(f"def {name}() -> None:\n    pass\n\n\n" for name in names)


def _repo(
    root: Path,
    mapped: Mapping[int, str],
    *,
    pre: tuple[str, ...] = PRE_TESTS,
    run: tuple[str, ...] = RUN_TESTS,
    killer: str = KILLER,
    points: str = POINTS,
) -> Path:
    rows = "".join(f'\n[[obligations]]\nn = {n}\nstep = "{step}"\n' for n, step in mapped.items())
    files = {
        obligation_plan.DECLARATION: f'contract = "obligation-plan/v1"\n{rows}',
        obligation_plan.ORDER: ORDER,
        obligation_plan.PLAN: PLAN,
        "contracts/mutations/c10.toml": _spec(killer),
        "contracts/mutations/c20.toml": _spec(f"{RUN}::test_a_run_breaking_src_001_is_refused"),
        load_bearing_tally.POINTS: points,
    }
    if pre:
        files[PRE] = _module(pre)
    if run:
        files[RUN] = _module(run)
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    return root


def _tallied(
    root: Path, states: Mapping[str, str], capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    code = load_bearing_tally.main(root=root, states=lambda _: states, changed=lambda _: ())
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_the_tally_counts_each_obligation_from_the_plan_status_decision(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.121: an obligation counts only when plan:status decided every step of it done."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})
    code, said = _tallied(root, {"C.10": "done", "C.20": "in_progress"}, capsys)
    assert code == 0, said
    assert said.startswith("1 of 2 "), said
    code, said = _tallied(root, {"C.10": "done", "C.20": "done"}, capsys)
    assert code == 0, said
    assert said.startswith("2 of 2 "), said


def test_an_obligation_with_no_step_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.121: an obligation the mapping gives no step is refused, never counted or skipped."""
    root = _repo(tmp_path, {1: "C.10"})
    code, said = _tallied(root, {"C.10": "done", "C.20": "done"}, capsys)
    assert code != 0, said
    assert "obligation 2 (SRC-001 RUN) is named by no plan step" in said, said


def test_a_step_plan_status_did_not_decide_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.121: a mapped step missing from plan:status's decision is refused, never counted."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})
    code, said = _tallied(root, {"C.10": "done"}, capsys)
    assert code != 0, said
    assert "obligation 2 maps to a step plan:status did not decide" in said, said


@pytest.mark.parametrize(
    "failure", [OSError("gone"), ValueError("bad"), KeyError("absent"), RuntimeError("gh")]
)
def test_a_tally_whose_plan_status_cannot_be_read_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    """F.121: a plan status the tally cannot read is refused, never counted as zero."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})

    def unreadable(_: Path) -> Mapping[str, str]:
        raise failure

    code = load_bearing_tally.main(root=root, states=unreadable, changed=lambda _: ())
    said = str(json.loads(capsys.readouterr().out or "{}").get("message", ""))
    assert code != 0, said
    assert "cannot be read" in said, said


def test_a_malformed_mapping_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.121: a mapping missing its contract field is refused at the boundary."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})
    malformed = '[[obligations]]\nn = 1\nstep = "C.10"\n'
    (root / obligation_plan.DECLARATION).write_text(malformed, encoding="utf-8")
    code, said = _tallied(root, {"C.10": "done", "C.20": "done"}, capsys)
    assert code != 0, said
    assert "cannot be read" in said, said


def _refused(
    root: Path, states: Mapping[str, str], check: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code, said = _tallied(root, states, capsys)
    assert code != 0, said
    assert f"fails check {check} in " in said, said


def test_an_obligation_without_a_fails_closed_test_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: proofs on the branch hold an obligation to Checks 1-5 before it is done."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"}, pre=PRE_TESTS[::2])
    _refused(root, {"C.10": "in_progress", "C.20": "done"}, "fails_closed", capsys)


def test_an_obligation_whose_mutants_its_proofs_do_not_kill_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: a mutant whose named killer is no test that exists kills nothing."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"}, killer=f"{PRE}::test_nobody_wrote")
    _refused(root, BOTH_DONE, "mutants", capsys)


def test_an_obligation_whose_policy_has_no_enforcement_point_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: the package an obligation's mutants touch must be a declared enforcement point."""
    empty = 'contract = "enforcement-points/v1"\npoints = []\n'
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"}, points=empty)
    _refused(root, BOTH_DONE, "enforcement", capsys)


def test_an_obligation_whose_gate_is_not_proven_in_ci_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: a done obligation with no proofs CI runs is refused, never counted as checked."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"}, run=())
    _refused(root, BOTH_DONE, "in_ci", capsys)


def test_an_obligation_without_a_canary_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: an obligation needs a proof that a known-bad input is refused."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"}, pre=PRE_TESTS[:2])
    _refused(root, BOTH_DONE, "canary", capsys)


def test_check_evidence_the_tally_cannot_read_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: a proof file that does not parse is refused, never read as no checks."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})
    (root / PRE).write_text("def (\n", encoding="utf-8")
    code, said = _tallied(root, BOTH_DONE, capsys)
    assert code != 0, said
    assert "cannot be read" in said, said


def test_an_open_obligation_whose_mutation_spec_is_not_written_yet_is_counted_unchecked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: an open step's unwritten spec leaves its obligation unchecked, never unreadable."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"}, run=())
    (root / "contracts/mutations/c20.toml").unlink()
    code, said = _tallied(root, {"C.10": "done", "C.20": "in_progress"}, capsys)
    assert code == 0, said
    assert "; 1 meet checks 1-5" in said, said


def test_a_held_obligation_whose_mutation_spec_is_missing_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: a done obligation whose spec is absent fails its mutants check."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})
    (root / "contracts/mutations/c20.toml").unlink()
    _refused(root, BOTH_DONE, "mutants", capsys)


GATE = "tests/test_source_gate.py"
SCRIPT = "scripts/source_approval.py"
ELSEWHERE = "# runs.undeclared_elsewhere is another gate's package, named only in prose\n"


def _link(root: Path, tests: tuple[str, ...]) -> None:
    linked = ", ".join(f'{{ kind = "proof", test = "{GATE}::{name}" }}' for name in tests)
    plan = PLAN.replace(
        'path = "contracts/mutations/c10.toml" }]',
        f'path = "contracts/mutations/c10.toml" }}, {linked}]',
    )
    (root / obligation_plan.PLAN).write_text(plan, encoding="utf-8")


def test_a_gate_obligation_is_judged_by_the_proofs_its_step_links(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: a gate's proofs are the tests its plan step links, wherever they live."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"}, pre=(), killer=f"{GATE}::{PRE_TESTS[2]}")
    (root / GATE).write_text(_module(PRE_TESTS), encoding="utf-8")
    _link(root, PRE_TESTS)
    code, said = _tallied(root, BOTH_DONE, capsys)
    assert code == 0, said
    assert "; 2 meet checks 1-5" in said, said


def test_a_linked_proof_that_is_not_written_is_no_evidence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: a link to a test that does not exist proves nothing."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"}, pre=())
    _link(root, PRE_TESTS)
    _refused(root, BOTH_DONE, "fails_closed", capsys)


def _script_policy(
    tmp_path: Path, declaration: str, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})
    (root / "scripts").mkdir(exist_ok=True)
    (root / SCRIPT).write_text(f"{ELSEWHERE}{declaration}\n", encoding="utf-8")
    spec = _spec(KILLER).replace(
        'file = "policies/runs/source_approval/source_approval.rego"', f'file = "{SCRIPT}"'
    )
    (root / "contracts/mutations/c10.toml").write_text(spec, encoding="utf-8")
    return _tallied(root, BOTH_DONE, capsys)


def test_a_policy_a_script_declares_as_a_path_is_its_enforcement_point(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: POLICY = ROOT / "policies" / "runs" / <name> is the package runs.<name>."""
    declaration = 'POLICY = ROOT / "policies" / "runs" / "source_approval"'
    code, said = _script_policy(tmp_path, declaration, capsys)
    assert code == 0, said
    assert "; 2 meet checks 1-5" in said, said


def test_a_policy_a_script_declares_as_a_package_is_its_enforcement_point(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: POLICY_PACKAGE = "runs.<name>" is the package; a mention in prose is not."""
    declaration = 'POLICY_PACKAGE = "runs.source_approval"'
    code, said = _script_policy(tmp_path, declaration, capsys)
    assert code == 0, said
    assert "; 2 meet checks 1-5" in said, said


def test_a_policy_a_script_declares_as_a_directory_is_its_enforcement_point(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: POLICY_DIR = "policies/runs/<name>" is the package runs.<name>."""
    declaration = 'POLICY_DIR = "policies/runs/source_approval"'
    code, said = _script_policy(tmp_path, declaration, capsys)
    assert code == 0, said
    assert "; 2 meet checks 1-5" in said, said


def test_a_policy_a_script_names_as_its_entrypoint_is_its_enforcement_point(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: ENTRYPOINT = "data.runs.<name>.deny" is the package runs.<name>."""
    declaration = 'ENTRYPOINT = "data.runs.source_approval.deny"'
    code, said = _script_policy(tmp_path, declaration, capsys)
    assert code == 0, said
    assert "; 2 meet checks 1-5" in said, said


RUN_SCRIPT = "scripts/source_approval_run.py"
DECLARES = 'POLICY = ROOT / "policies" / "runs" / "source_approval"\n'


def _run_script(
    tmp_path: Path, imported: str, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str]:
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})
    (root / "scripts").mkdir(exist_ok=True)
    (root / SCRIPT).write_text(DECLARES, encoding="utf-8")
    (root / RUN_SCRIPT).write_text(f"from source_approval import {imported}\n", encoding="utf-8")
    spec = _spec(KILLER).replace(
        'file = "policies/runs/source_approval/source_approval.rego"', f'file = "{RUN_SCRIPT}"'
    )
    (root / "contracts/mutations/c10.toml").write_text(spec, encoding="utf-8")
    return _tallied(root, BOTH_DONE, capsys)


def test_a_run_script_judged_by_its_gate_module_is_that_gates_enforcement_point(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: a run script importing its gate's judge is enforced by that gate's policy."""
    code, said = _run_script(tmp_path, "SUBJECT, judge", capsys)
    assert code == 0, said
    assert "; 2 meet checks 1-5" in said, said


def test_a_run_script_importing_its_gate_modules_policy_is_that_gates_enforcement_point(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: a run script handing its gate module's POLICY to the spine is enforced by it."""
    code, said = _run_script(tmp_path, "POLICY, ENTRYPOINT, SUBJECT", capsys)
    assert code == 0, said
    assert "; 2 meet checks 1-5" in said, said


def test_a_run_script_importing_no_judge_has_no_enforcement_point(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: importing a gate module's names is not being judged by its policy."""
    code, said = _run_script(tmp_path, "SUBJECT", capsys)
    assert code != 0, said
    assert "fails check enforcement in " in said, said


def test_the_tally_is_a_declared_task() -> None:
    """F.128: load-bearing:tally runs on demand, not only inside check."""
    tasks = tomllib.loads((ROOT / "mise.toml").read_text(encoding="utf-8"))["tasks"]
    run = str(tasks["load-bearing:tally"]["run"])
    assert run.endswith("python scripts/load_bearing_tally.py"), run


def test_a_changed_mutation_spec_is_run_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: a changed spec is run, and one its killers do not kill is refused."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})
    changed = ("contracts/mutations/c10.toml",)
    ran: list[str] = []

    def survives(_: Path, spec: str) -> bool:
        ran.append(spec)
        return False

    code = load_bearing_tally.main(
        root=root, states=lambda _: BOTH_DONE, changed=lambda _: changed, kills=survives
    )
    said = str(json.loads(capsys.readouterr().out or "{}").get("message", ""))
    assert code != 0, said
    assert ran == ["contracts/mutations/c10.toml"], ran
    assert "the changed mutation spec contracts/mutations/c10.toml is not killed" in said, said
    code = load_bearing_tally.main(
        root=root, states=lambda _: BOTH_DONE, changed=lambda _: changed, kills=lambda _, __: True
    )
    said = str(json.loads(capsys.readouterr().out or "{}").get("message", ""))
    assert code == 0, said
    assert said.endswith("; 1 changed mutation spec(s) run and killed"), said


def test_a_range_the_tally_cannot_find_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.128: a range with no merge base to start from is refused, never taken as empty."""
    root = _repo(tmp_path, {1: "C.10", 2: "C.20"})
    code = load_bearing_tally.main(root=root, states=lambda _: BOTH_DONE)
    said = str(json.loads(capsys.readouterr().out or "{}").get("message", ""))
    assert code != 0, said
    assert "cannot find where HEAD left origin/develop" in said, said
