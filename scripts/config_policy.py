# scripts/config_policy.py
"""check:config-policy -- the lint selection, exclusions and mypy's strictness still hold (D.341).

PORTED FROM cs1090a-data-science's check:config-policy (DS.4). The rules lived in one file and
nothing proved they were still there: delete a rule family, widen an exclusion or switch strict
off and every other gate still passes, silently. A rule that exists only as configuration holds
only while nobody edits the configuration; this is the other half.

DECLARED, THEN COMPARED. contracts/config-policy.toml says what pyproject.toml must still say;
this reads both and Rego names every difference: a family dropped from ruff's selection, a rule
ignored everywhere, an exclusion wider than declared, strict off, a fail-closed flag relaxed, an
error code dropped. Per-file ignores are the exemptions gate's, and the files mypy checks are
policies/typing's, so neither is declared twice.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field, JsonValue, ValidationError

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "check:config-policy"
SUBJECT = "config"
POLICY = ROOT / "policies" / "runs" / "config_policy"
ENTRYPOINT = "data.runs.config_policy.deny"
DECLARATION = Path("contracts") / "config-policy.toml"
PYPROJECT = Path("pyproject.toml")


class _RuffLint(Reading):
    select: tuple[str, ...] = ()
    extend_select: tuple[str, ...] = Field(default=(), alias="extend-select")
    ignore: tuple[str, ...] = ()
    extend_ignore: tuple[str, ...] = Field(default=(), alias="extend-ignore")


class _Ruff(Reading):
    exclude: tuple[str, ...] = ()
    extend_exclude: tuple[str, ...] = Field(default=(), alias="extend-exclude")
    lint: _RuffLint = _RuffLint()


class _Mypy(Reading):
    strict: bool = False
    warn_unused_configs: bool = False
    warn_unreachable: bool = False
    enable_error_code: tuple[str, ...] = ()
    exclude: str | tuple[str, ...] = ()


class _Tool(Reading):
    ruff: _Ruff = _Ruff()
    mypy: _Mypy = _Mypy()


class _Pyproject(Reading):
    tool: _Tool = _Tool()


class _RuffExpected(Contract):
    select: tuple[str, ...]
    ignore: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()


class _MypyExpected(Contract):
    strict: bool
    flags: tuple[str, ...]
    error_codes: tuple[str, ...]
    exclude: tuple[str, ...] = ()


class ConfigPolicy(Contract):
    """config-policy/v1: what pyproject.toml must still say."""

    CONTRACT_ID: ClassVar[str] = "config-policy/v1"

    contract: Literal["config-policy/v1"] = "config-policy/v1"
    ruff: _RuffExpected
    mypy: _MypyExpected


class ConfigObservation(Contract):
    """config-observation/v1: the configuration as written, beside what is declared."""

    CONTRACT_ID: ClassVar[str] = "config-observation/v1"

    contract: Literal["config-observation/v1"] = "config-observation/v1"
    readable: bool
    detail: str
    select: tuple[str, ...]
    ignore: tuple[str, ...]
    ruff_exclude: tuple[str, ...]
    strict: bool
    flags: dict[str, bool]
    error_codes: tuple[str, ...]
    mypy_exclude: tuple[str, ...]
    expected_select: tuple[str, ...]
    expected_ignore: tuple[str, ...]
    expected_ruff_exclude: tuple[str, ...]
    expected_strict: bool
    expected_flags: tuple[str, ...]
    expected_error_codes: tuple[str, ...]
    expected_mypy_exclude: tuple[str, ...]


def _unreadable(detail: str) -> ConfigObservation:
    return ConfigObservation(
        readable=False,
        detail=detail,
        select=(),
        ignore=(),
        ruff_exclude=(),
        strict=False,
        flags={},
        error_codes=(),
        mypy_exclude=(),
        expected_select=(),
        expected_ignore=(),
        expected_ruff_exclude=(),
        expected_strict=True,
        expected_flags=(),
        expected_error_codes=(),
        expected_mypy_exclude=(),
    )


def observe(root: Path) -> ConfigObservation:
    """pyproject.toml's ruff and mypy settings, beside the declaration they must match."""
    try:
        declared = from_document(
            ConfigPolicy, tomllib.loads((root / DECLARATION).read_text(encoding="utf-8"))
        )
        project = from_document(
            _Pyproject, tomllib.loads((root / PYPROJECT).read_text(encoding="utf-8"))
        )
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as error:
        first = " / ".join(str(error).splitlines()[:2])
        return _unreadable(f"{DECLARATION} or {PYPROJECT}: {first}")
    ruff, mypy = project.tool.ruff, project.tool.mypy
    mypy_exclude = (mypy.exclude,) if isinstance(mypy.exclude, str) else mypy.exclude
    return ConfigObservation(
        readable=True,
        detail="",
        select=ruff.lint.select + ruff.lint.extend_select,
        ignore=ruff.lint.ignore + ruff.lint.extend_ignore,
        ruff_exclude=ruff.exclude + ruff.extend_exclude,
        strict=mypy.strict,
        flags={
            "warn_unused_configs": mypy.warn_unused_configs,
            "warn_unreachable": mypy.warn_unreachable,
        },
        error_codes=mypy.enable_error_code,
        mypy_exclude=mypy_exclude,
        expected_select=declared.ruff.select,
        expected_ignore=declared.ruff.ignore,
        expected_ruff_exclude=declared.ruff.exclude,
        expected_strict=declared.mypy.strict,
        expected_flags=declared.mypy.flags,
        expected_error_codes=declared.mypy.error_codes,
        expected_mypy_exclude=declared.mypy.exclude,
    )


def main(root: Path = ROOT) -> int:
    """Refuse while pyproject.toml says less than the declaration, judged on the spine."""
    observed = observe(root)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "config_policy_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    data: dict[str, JsonValue] = {
        "select": list(observed.select),
        "error_codes": list(observed.error_codes),
    }
    message = (
        f"{PYPROJECT} holds what {DECLARATION} declares: {len(observed.expected_select)} rule "
        f"families, strict, {len(observed.expected_flags)} flags, "
        f"{len(observed.expected_error_codes)} error codes"
    )
    return enforce(announce(COMMAND, decision, "config_holds", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
