# scripts/check_deps.py
"""check:deps -- uv.lock against the known vulnerabilities, on the spine (D.356).

THE EXIT CODE IS NOT THE VERDICT. osv-scanner exits 1 on a finding, 127 when it failed and
128 when it found no packages; read as pass-or-fail, a broken scan or an empty inventory looks
like a finding, or like a clean result. Its JSON is the evidence instead: every package
scanned, and each vulnerable one with the advisories that name it.

A SCAN THAT SAW NOTHING HALTS. A failed scanner, no packages, or an exit code its own output
contradicts cannot verify anything, so none of them passes; only a finding is refused.

Ported from cscie103-olap-oltp and cs1090a-spec-driven-development.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import ValidationError

from command_outcome import announce
from contract_base import Contract, Reading
from nix_remediation import ActionableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "policies" / "runs" / "check_deps"
ENTRYPOINT = "data.runs.check_deps.deny"
SUBJECT = "check_deps"
COMMAND = "check:deps"
LOCKFILE = "uv.lock"
# --all-packages LISTS EVERY PACKAGE, not only vulnerable ones, so an empty scan is visible.
SCAN = (
    "osv-scanner",
    "scan",
    "source",
    f"--lockfile={LOCKFILE}",
    "--all-packages",
    "--format=json",
)
CLEAN = 0
FOUND = 1
UNSCANNED = {127: "the scanner failed", 128: "it found no packages"}
# WHAT TO DO, DECLARED WITH EACH WAY A SCAN CANNOT BE JUDGED.
RERUN = "run it in the Nix shell, with network access to osv.dev: mise run run check:deps"
RESHAPED = "osv-scanner's JSON changed shape; read its release notes, then update _Report"
EMPTY = "restore the committed uv.lock and scan again: mise run run source:restore uv.lock"

Scanner = Callable[[Sequence[str]], tuple[int, str]]


class ScanIncompleteError(ActionableError):
    """The scan cannot be judged: it failed, saw nothing, or contradicted itself."""

    code = "ERR_DEPS_UNSCANNED"


def _scan(args: Sequence[str]) -> tuple[int, str]:
    """osv-scanner's exit code and stdout; a binary that cannot start is 127, as it reports."""
    try:
        done = subprocess.run(list(args), cwd=ROOT, capture_output=True, text=True, check=False)
    except OSError:
        return 127, ""
    return done.returncode, done.stdout


class _Identity(Reading):
    """A package as OSV names it."""

    name: str
    version: str
    ecosystem: str = ""


class _Vulnerability(Reading):
    """One advisory, by its id."""

    id: str


class _Group(Reading):
    """One vulnerability under every id that names it."""

    ids: tuple[str, ...] = ()


class _Package(Reading):
    """A scanned package and what affects it."""

    package: _Identity
    vulnerabilities: tuple[_Vulnerability, ...] = ()
    groups: tuple[_Group, ...] = ()


class _Result(Reading):
    """One scanned source's packages."""

    packages: tuple[_Package, ...] = ()


class _Report(Reading):
    """osv-scanner's JSON report: only the fields this check reads are declared."""

    results: tuple[_Result, ...] = ()


class Finding(Contract):
    """One vulnerable package and every advisory that names it."""

    name: str
    version: str
    ecosystem: str
    ids: tuple[str, ...]


class DepsScan(Contract):
    """deps-scan/v1: the lockfile scanned, how many packages, and the vulnerable ones."""

    CONTRACT_ID: ClassVar[str] = "deps-scan/v1"

    contract: Literal["deps-scan/v1"] = "deps-scan/v1"
    lockfile: str
    packages: int
    findings: tuple[Finding, ...]


def _ids(package: _Package) -> tuple[str, ...]:
    """Every advisory id naming the package: its groups', else its vulnerabilities'."""
    grouped = {advisory for group in package.groups for advisory in group.ids}
    return tuple(sorted(grouped or {found.id for found in package.vulnerabilities}))


def observe(scan: Scanner) -> DepsScan:
    """The scan as evidence; a scan that cannot be judged is raised, never returned."""
    code, out = scan(SCAN)
    if code not in (CLEAN, FOUND):
        why = UNSCANNED.get(code, "an unexpected status")
        raise ScanIncompleteError(f"osv-scanner exited {code}: {why}", remediation=RERUN)
    try:
        report = _Report.model_validate_json(out)
    except ValidationError as error:
        first = str(error).splitlines()[0]
        shape = f"osv-scanner answered in another shape: {first}"
        raise ScanIncompleteError(shape, remediation=RESHAPED) from error
    packages = [package for result in report.results for package in result.packages]
    if not packages:
        empty = f"osv-scanner found no packages in {LOCKFILE}"
        raise ScanIncompleteError(empty, remediation=EMPTY)
    findings = tuple(
        Finding(
            name=package.package.name,
            version=package.package.version,
            ecosystem=package.package.ecosystem,
            ids=_ids(package),
        )
        for package in packages
        if _ids(package)
    )
    if (code == FOUND) != bool(findings):
        listed = f"listed {len(findings)} vulnerable package(s)"
        raise ScanIncompleteError(f"osv-scanner exited {code} but {listed}", remediation=RERUN)
    return DepsScan(lockfile=LOCKFILE, packages=len(packages), findings=findings)


def main(*, scan: Scanner = _scan) -> int:
    """Scan uv.lock, judge what it found, and exit from the decision alone."""
    try:
        state = observe(scan)
    except ScanIncompleteError as incomplete:
        # A SCAN THAT SAW NOTHING IS A HALT, NOT A PASS: an unscanned lockfile is not a clean one.
        reason = incomplete.message
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        detail = {"decision": stopped.model_dump(mode="json"), "error": incomplete.as_dict()}
        return enforce(announce(COMMAND, stopped, "deps_unscanned", reason, detail))
    found = evaluate(state, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = {**state.model_dump(mode="json"), "decision": decision.model_dump(mode="json")}
    if decision.action != "proceed":
        code = refusal_code(decision, "deps_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"{state.packages} package(s) in {LOCKFILE}, none with a known vulnerability"
    return enforce(announce(COMMAND, decision, "deps_verified", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
