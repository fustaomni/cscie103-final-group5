# tests/test_check_deps.py
"""check:deps scans uv.lock for known vulnerabilities, on the spine (D.356).

Ported from cscie103-olap-oltp and cs1090a-spec-driven-development, whose task let
osv-scanner's exit code be the verdict. Exit 1 is a finding, 127 a broken scanner and 128 an
empty inventory, so only a parsed finding is refused, and a scan that saw nothing halts.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence

import pytest

Scanner = Callable[[Sequence[str]], tuple[int, str]]

LOCK = {"path": "uv.lock", "type": "lockfile"}
CLEAN = {"name": "pydantic", "version": "2.13.5", "ecosystem": "PyPI"}
VULNERABLE = {"name": "jinja2", "version": "3.1.0", "ecosystem": "PyPI"}
ADVISORY = "GHSA-aaaa-bbbb-cccc"


def _package(package: dict[str, str], ids: Sequence[str] = ()) -> dict[str, object]:
    """One package as osv-scanner reports it, with one group naming every alias."""
    vulnerabilities = [{"id": advisory} for advisory in ids]
    groups = [{"ids": list(ids)}] if ids else []
    return {"package": package, "vulnerabilities": vulnerabilities, "groups": groups}


def _report(*packages: dict[str, object]) -> str:
    results = [{"source": LOCK, "packages": list(packages)}] if packages else []
    return json.dumps({"results": results})


def _scanner(code: int, out: str, calls: list[tuple[str, ...]] | None = None) -> Scanner:
    """osv-scanner answering with an exit code and stdout, recording what it was asked."""

    def scan(args: Sequence[str]) -> tuple[int, str]:
        if calls is not None:
            calls.append(tuple(args))
        return code, out

    return scan


def test_a_clean_lockfile_is_verified(capsys: pytest.CaptureFixture[str]) -> None:
    from check_deps import main

    code = main(scan=_scanner(0, _report(_package(CLEAN))))
    outcome = json.loads(capsys.readouterr().out)
    assert code == 0, outcome
    assert outcome["code"] == "deps_verified", outcome


def test_a_vulnerable_package_is_refused_by_its_advisory(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from check_deps import main

    report = _report(_package(CLEAN), _package(VULNERABLE, (ADVISORY, "CVE-2026-0001")))
    code = main(scan=_scanner(1, report))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert outcome["code"] == "deps_refused", outcome
    assert "[ERR_DEPS_VULNERABLE]" in outcome["message"], outcome
    assert "jinja2" in outcome["message"], outcome
    assert ADVISORY in outcome["message"], outcome


def test_an_empty_inventory_halts_never_passes(capsys: pytest.CaptureFixture[str]) -> None:
    from check_deps import main

    code = main(scan=_scanner(128, ""))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert outcome["code"] == "deps_unscanned", outcome


def test_zero_packages_halt_even_when_the_scanner_exits_zero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from check_deps import main

    code = main(scan=_scanner(0, _report()))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert outcome["code"] == "deps_unscanned", outcome


def test_a_failed_scanner_halts(capsys: pytest.CaptureFixture[str]) -> None:
    from check_deps import main

    code = main(scan=_scanner(127, ""))
    outcome = json.loads(capsys.readouterr().out)
    assert code != 0, outcome
    assert outcome["code"] == "deps_unscanned", outcome


def test_the_scan_names_uv_lock_and_lists_every_package(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from check_deps import main

    calls: list[tuple[str, ...]] = []
    main(scan=_scanner(0, _report(_package(CLEAN)), calls))
    capsys.readouterr()
    assert len(calls) == 1, calls
    asked = calls[0]
    assert asked[:3] == ("osv-scanner", "scan", "source"), asked
    for flag in ("--lockfile=uv.lock", "--all-packages", "--format=json"):
        assert flag in asked, asked


def test_check_runs_the_deps_gate_online_only() -> None:
    """In check and CI, never in a hook: the database is online, and a hook that fails offline
    is a hook people bypass."""
    from check_all import GATES

    gates = [gate for gate in GATES if gate.name == "deps"]
    assert len(gates) == 1, [gate.name for gate in GATES]
    gate = gates[0]
    assert "scripts/check_deps.py" in gate.command, gate
    assert (gate.runs_in_hooks, gate.runs_in_ci, gate.toolchain) == (False, True, "any"), gate
