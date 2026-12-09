# scripts/safeguards.py
"""safeguards:prove -- every listed safeguard is proven by a test that kills its mutant (D.292).

PORTED FROM cs1090a-recsys A.52 at 771684dd. A GUARD IS PROVEN BY WHAT BREAKS WITHOUT IT. Each
safeguard names its engine and guard, one mutation that disables exactly that guard (an anchor
found once, and its replacement), and the proof that must fail when the mutation is applied. A
trial runs the proof three times: on the repository as it is and on an unmutated scratch copy of
its committable files, both of which must pass, since mutation testing on a failing baseline
measures nothing; then on the copy with the mutation applied. Only a proof that fails there kills
the mutant. A proof that still passes lets it survive; an error or a missing node is inconclusive
and never counted as killed; a missing proof or an anchor not found exactly once is refused before
anything runs.

A TRIAL'S OUTCOME IS AN OBSERVATION (D.142): what happened to the mutant, which runs.safeguards
judges. recsys named the field verdict, a conclusion the evidence audit refuses.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from command_outcome import announce
from contract_base import Contract, from_document
from gitenv import git
from junit_report import ReportError, filesystem_now, load, node_of, outcome_of
from library_errors import PreconditionError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
REGISTER = ROOT / "contracts" / "safeguards.toml"
COMMAND = "safeguards:prove"
SUBJECT = "safeguards"
POLICY = ROOT / "policies" / "runs" / "safeguards"
ENTRYPOINT = "data.runs.safeguards.deny"
USAGE = "usage: mise run run safeguards:prove (no arguments)"
TIMEOUT = 300

Outcome = Literal[
    "killed",
    "survived",
    "inconclusive",
    "baseline_failed",
    "mutation_invalid",
    "proof_missing",
]
RunProof = Callable[[Path, str], str]
Copy = Callable[[Path, Path], None]


class Safeguard(Contract):
    """One guard, the mutation that disables it, and the proof that must kill that mutation."""

    id: str
    engine: str
    guard: str
    path: str
    anchor: str
    mutant: str
    proof: str


class SafeguardsRegister(Contract):
    """safeguards-register/v1: every listed safeguard of the engines on this branch."""

    contract: Literal["safeguards-register/v1"] = "safeguards-register/v1"
    safeguards: tuple[Safeguard, ...] = ()


class Trial(Contract):
    """What happened to one safeguard's mutant."""

    id: str
    outcome: Outcome
    detail: str


class TrialReport(Contract):
    """safeguards-trials/v1: every trial; only a report in which all are killed passes."""

    contract: Literal["safeguards-trials/v1"] = "safeguards-trials/v1"
    trials: tuple[Trial, ...]


def copy_committable(root: Path, destination: Path) -> None:
    """Copy into destination every file a commit of root could contain, never an ignored one.

    A trial runs before its commit, as a gate, so a new proof is still untracked: the copy is
    git's index plus untracked files outside the standard exclusions, and a tracked file deleted
    from the working tree is not copied.
    """
    listed = git("ls-files", "-z", "--cached", "--others", "--exclude-standard", cwd=root)
    if listed.returncode != 0:
        message = f"git ls-files failed in {root}: {listed.stderr.strip()}"
        raise PreconditionError(message, remediation="Run it in a git checkout.", tool="git")
    for name in filter(None, listed.stdout.split("\0")):
        source = root / name
        if not source.is_file():
            continue
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def run_proof(base: Path, node: str) -> str:
    """How the named proof ended when run in base, from the JUnit report that run wrote.

    RUN AS mutation:check RUNS A KILLER (D.75, D.80): no bytecode is written, so a mutant of the
    same length cannot run stale code; it leads its own session with an empty stdin, so it can
    never wait on a terminal; and a run that outlasts the timeout is an error, never a pass.
    """
    with tempfile.TemporaryDirectory() as reports:
        report = Path(reports) / "proof.xml"
        started = filesystem_now(Path(reports))
        argv = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        argv += ["--junitxml", str(report), node]
        environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "GIT_TERMINAL_PROMPT": "0"}
        try:
            ran = subprocess.run(
                argv,
                cwd=base,
                env=environment,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
                check=False,
                capture_output=True,
                text=True,
                timeout=TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            return f"error: timed out after {TIMEOUT}s"
        try:
            cases = load(report, started)
        except ReportError as problem:
            output = (ran.stdout + ran.stderr).strip().splitlines()
            last = output[-1] if output else "no output"
            return f"error: {problem.detail} (exit {ran.returncode}: {last})"
        found = [outcome_of(case) for case in cases if node_of(case) == node]
        return found[0] if found else "missing"


def trial(
    safeguard: Safeguard, root: Path, run: RunProof = run_proof, copy: Copy = copy_committable
) -> Trial:
    """Baseline and control pass, then the mutant: killed only if the proof then fails."""

    def outcome(code: Outcome, detail: str) -> Trial:
        return Trial(id=safeguard.id, outcome=code, detail=detail)

    if not safeguard.proof:
        return outcome("proof_missing", "no proof is named")
    target = root / safeguard.path
    text = target.read_text(encoding="utf-8") if target.is_file() else ""
    if text.count(safeguard.anchor) != 1:
        return outcome("mutation_invalid", f"anchor found {text.count(safeguard.anchor)} times")
    baseline = run(root, safeguard.proof)
    if baseline != "passed":
        return outcome("baseline_failed", f"the proof is {baseline} before any mutation")
    with tempfile.TemporaryDirectory() as scratch:
        base = Path(scratch)
        copy(root, base)
        control = run(base, safeguard.proof)
        mutated = text.replace(safeguard.anchor, safeguard.mutant)
        (base / safeguard.path).write_text(mutated, encoding="utf-8")
        tried = run(base, safeguard.proof)
    if control != "passed":
        return outcome("inconclusive", f"the unmutated copy gives {control}, so nothing is shown")
    if tried == "passed":
        return outcome("survived", "the proof still passes with the guard disabled")
    if tried != "failed":
        return outcome("inconclusive", f"the proof is {tried} with the guard disabled")
    return outcome("killed", "the proof fails with the guard disabled")


def load_register(path: Path = REGISTER) -> SafeguardsRegister:
    """The register, validated."""
    return from_document(SafeguardsRegister, tomllib.loads(path.read_text(encoding="utf-8")))


def _report(register: SafeguardsRegister) -> TrialReport:
    """Every listed safeguard tried against the repository as it stands."""
    return TrialReport(trials=tuple(trial(safeguard, ROOT) for safeguard in register.safeguards))


def main(argv: Sequence[str] | None = None) -> int:
    """safeguards:prove -- every listed guard killed by its proof, judged by runs.safeguards."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage_invalid", USAGE, {}))
    try:
        report = _report(load_register())
    except PreconditionError as refused:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, str(refused))
        return enforce(announce(COMMAND, stopped, "safeguards_untried", str(refused), {}))
    data: dict[str, object] = report.model_dump(mode="json")
    found = evaluate(report, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "safeguards_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"{len(report.trials)} safeguard(s), each killed by its proof"
    return enforce(announce(COMMAND, decision, "safeguards_proven", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
