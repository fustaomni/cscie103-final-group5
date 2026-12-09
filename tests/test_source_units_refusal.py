# tests/test_source_units_refusal.py
"""F.174: source:units refuses a path it cannot read as typed data, never as a traceback.

source:units tests/test_bundle_names.py on a branch without that file ended in a
FileNotFoundError traceback from read_units. A path that cannot be read is an outcome like
an unknown unit name: a command-outcome/v1 refusal that names the path.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import source_units


def test_a_missing_file_is_refused_naming_its_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "absent.py"
    code = source_units.main([str(missing)])
    envelope = json.loads(capsys.readouterr().out)
    assert code != 0
    assert envelope["command"] == "source:units"
    assert envelope["outcome"] == "refused"
    assert envelope["code"] == "file_unreadable"
    assert envelope["data"]["file"] == str(missing)
    assert str(missing) in envelope["message"]
