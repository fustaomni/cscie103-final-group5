# tests/test_source_apply_refusal.py
"""F.172: source:apply names every refused field, not only how many there were.

source:apply refused group-f166-red.toml with "1 validation error for ApplySpec" and nothing
else, so the missing contract field had to be found elsewhere. Pydantic already reports each
error's location, type and message as data; the refusal carries them as the plan writers do
(F.171): one entry per error, each with its field, type and message.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import source_apply
from contract_base import Reading
from nonvacuous import nonempty

MISSING_CONTRACT = """
[[operations]]
op = "create"
path = "notes.txt"
content = "x"
"""

TWO_BAD_FIELDS = """
contract = "source-apply/v9"

[[operations]]
op = "replace"
path = "notes.txt"
replacement = "y"
"""


class _Error(Reading):
    field: str
    type: str
    message: str


class _Errors(Reading):
    errors: tuple[_Error, ...]


class _Refusal(Reading):
    """The spec_invalid envelope as source:apply prints it: only what these proofs read."""

    code: str
    data: _Errors


def _refusal(spec: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, _Refusal]:
    path = tmp_path / "spec.toml"
    path.write_text(spec, encoding="utf-8")
    code = source_apply.main([str(path)], root=tmp_path)
    printed = capsys.readouterr().out.strip()
    _, end = json.JSONDecoder().raw_decode(printed)
    return code, _Refusal.model_validate_json(printed[:end])


def test_a_spec_missing_the_contract_is_refused_naming_the_field(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, refusal = _refusal(MISSING_CONTRACT, tmp_path, capsys)
    assert code != 0
    assert refusal.code == "spec_invalid"
    named = [(error.field, error.type) for error in refusal.data.errors]
    assert ("contract", "missing") in named
    assert not (tmp_path / "notes.txt").exists()


def test_every_validation_error_is_reported_with_its_location(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, refusal = _refusal(TWO_BAD_FIELDS, tmp_path, capsys)
    assert code != 0
    assert refusal.code == "spec_invalid"
    errors = refusal.data.errors
    assert all(error.field and error.type and error.message for error in nonempty(errors))
    named = {(error.field, error.type) for error in errors}
    assert ("contract", "literal_error") in named
    assert any(field.endswith("anchor") and kind == "missing" for field, kind in named)
