# tests/test_cli_boundary.py
"""Every Databricks CLI invocation outside databricks_cli.py is declared, with its reason (D.454).

The detector is proven on synthetic sources, the register's own rule on a document, and the
whole repository on its real scripts and register, so a detector that finds nothing, a register
that accepts an empty reason, or an entry left behind each fails a proof.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cli_boundary import BOUNDARY, Register, invocations, load, observe, stale, undeclared
from contract_base import from_document
from nonvacuous import nonempty

STRAY = "scripts/stray.py"
ARGV_FOR_A_RUNNER = 'PLAN = ("databricks", "bundle", "plan", "-o", "json")\n'


def test_an_undeclared_direct_cli_call_is_found() -> None:
    """D.454: argv handed to any runner is an invocation, not only a subprocess call."""
    found = invocations(STRAY, ARGV_FOR_A_RUNNER)
    assert [(each.module, each.line) for each in found] == [(STRAY, 1)]
    empty = from_document(Register, {"contract": "cli-boundary/v1", "callers": []})
    assert undeclared(found, empty) == found


def test_a_declared_caller_without_a_reason_is_refused() -> None:
    """D.454: a caller is declared only with the reason the boundary cannot serve it."""
    document = {"contract": "cli-boundary/v1", "callers": [{"module": STRAY, "reason": ""}]}
    with pytest.raises(ValidationError):
        from_document(Register, document)


def test_the_scripts_call_the_cli_only_through_the_boundary_or_a_declared_reason() -> None:
    """D.454: every invocation is the boundary's or declared, and no declaration is stale."""
    found = observe()
    register = load()
    assert found, "precondition: the scripts build Databricks CLI invocations"
    assert register.callers, "precondition: the register declares callers"
    assert all(each.module != BOUNDARY for each in nonempty(found))
    assert undeclared(found, register) == ()
    assert stale(found, register) == ()


def test_a_declared_module_that_invokes_nothing_is_stale() -> None:
    """D.454: an entry outlives its reason once its module stops invoking the CLI."""
    found = invocations(STRAY, ARGV_FOR_A_RUNNER)
    callers = [
        {"module": STRAY, "reason": "streams its output to the console"},
        {"module": "scripts/moved.py", "reason": "moved onto the boundary since"},
    ]
    register = from_document(Register, {"contract": "cli-boundary/v1", "callers": callers})
    assert undeclared(found, register) == ()
    assert stale(found, register) == ("scripts/moved.py",)
