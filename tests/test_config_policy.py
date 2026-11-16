# tests/test_config_policy.py
"""The lint selection, the exclusions and mypy's strictness are still configured (D.341).

PORTED FROM cs1090a-data-science's check:config-policy (DS.4). A rule that exists only as
configuration holds only while nobody edits the configuration: delete a rule family, widen an
exclusion or switch strict off and every other gate still passes, silently. This reads
pyproject.toml and judges it against contracts/config-policy.toml, which declares what must stay.

ADAPTED. Per-file ignores are the exemptions gate's, which registers them in both directions,
and the files mypy checks are policies/typing's, so neither is declared twice. These run on a
scratch pyproject.toml with its own declaration.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import config_policy
from command_outcome import CommandOutcome

DECLARED = """contract = "config-policy/v1"

[ruff]
select = ["E", "F", "S"]
ignore = []
exclude = []

[mypy]
strict = true
flags = ["warn_unused_configs", "warn_unreachable"]
error_codes = ["ignore-without-code", "redundant-expr"]
exclude = ["notebooks/.*"]
"""


def _pyproject(
    *,
    select: str = '["E", "F", "S"]',
    lint_extra: str = "",
    ruff_extra: str = "",
    strict: str = "true",
    unreachable: str = "true",
    codes: str = '["ignore-without-code", "redundant-expr"]',
    mypy_exclude: str = '["notebooks/.*"]',
) -> str:
    return (
        '[project]\nname = "probe"\n\n'
        f"[tool.ruff]\nline-length = 100\n{ruff_extra}\n\n"
        f"[tool.ruff.lint]\nselect = {select}\n{lint_extra}\n\n"
        f"[tool.mypy]\nstrict = {strict}\nwarn_unused_configs = true\n"
        f"warn_unreachable = {unreachable}\nenable_error_code = {codes}\n"
        f"exclude = {mypy_exclude}\n"
    )


def _judge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], pyproject: str
) -> tuple[int, CommandOutcome]:
    (tmp_path / "contracts").mkdir()
    (tmp_path / "contracts" / "config-policy.toml").write_text(DECLARED, encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    code = config_policy.main(root=tmp_path)
    return code, CommandOutcome.model_validate_json(capsys.readouterr().out)


def test_the_declared_configuration_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exactly what is declared, and nothing has moved."""
    code, outcome = _judge(tmp_path, capsys, _pyproject())
    assert code == 0, outcome


def test_a_dropped_rule_family_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Bandit removed from the selection: executed code would go unchecked again."""
    code, outcome = _judge(tmp_path, capsys, _pyproject(select='["E", "F"]'))
    assert code == 2, outcome
    assert "ERR_CONFIG_SELECTION_NARROWED" in outcome.message, outcome
    assert "S" in outcome.message, outcome


def test_a_rule_ignored_everywhere_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A global ignore switches a rule off for every file; exemptions are per file, with reasons."""
    code, outcome = _judge(tmp_path, capsys, _pyproject(lint_extra='ignore = ["E501"]'))
    assert code == 2, outcome
    assert "ERR_CONFIG_RULE_IGNORED" in outcome.message, outcome


def test_a_widened_lint_exclusion_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A path excluded from lint is a path no rule reaches."""
    widened = _pyproject(ruff_extra='extend-exclude = ["scripts/legacy"]')
    code, outcome = _judge(tmp_path, capsys, widened)
    assert code == 2, outcome
    assert "ERR_CONFIG_EXCLUSION_WIDENED" in outcome.message, outcome


def test_a_wider_type_check_exclusion_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only the declared notebooks are outside mypy's reach."""
    widened = _pyproject(mypy_exclude='["notebooks/.*", "scripts/.*"]')
    code, outcome = _judge(tmp_path, capsys, widened)
    assert code == 2, outcome
    assert "ERR_CONFIG_EXCLUSION_WIDENED" in outcome.message, outcome


def test_strict_switched_off_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """strict = false relaxes a dozen checks in one line."""
    code, outcome = _judge(tmp_path, capsys, _pyproject(strict="false"))
    assert code == 2, outcome
    assert "ERR_CONFIG_NOT_STRICT" in outcome.message, outcome


def test_a_relaxed_fail_closed_flag_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A flag that turns silence into failure, turned off, is silence again."""
    code, outcome = _judge(tmp_path, capsys, _pyproject(unreachable="false"))
    assert code == 2, outcome
    assert "ERR_CONFIG_FLAG_RELAXED" in outcome.message, outcome
    assert "warn_unreachable" in outcome.message, outcome


def test_a_dropped_error_code_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """redundant-expr is how a dead rule is caught; dropping it hides the next one."""
    code, outcome = _judge(tmp_path, capsys, _pyproject(codes='["ignore-without-code"]'))
    assert code == 2, outcome
    assert "ERR_CONFIG_ERROR_CODE_DROPPED" in outcome.message, outcome
    assert "redundant-expr" in outcome.message, outcome
