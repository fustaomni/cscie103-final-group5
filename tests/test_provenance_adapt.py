"""A change to a ported file is planned as its recorded, reversible patch (A.85).

provenance:adapt checks the upstream copy against the digest provenance records, builds the patch
from upstream to the working file, proves it reverses, and plans both writes as one spec.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from pathlib import Path

import pytest

import provenance_adapt
from library_errors import PreconditionError
from nonvacuous import nonempty

UPSTREAM = "def answer() -> int:\n    return 41\n"
LOCAL = "def answer() -> int:\n    return 42\n"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _setup(tmp_path: Path, upstream_text: str) -> tuple[Path, Path]:
    root, upstream = tmp_path / "root", tmp_path / "upstream"
    for base, text in ((root, LOCAL), (upstream, upstream_text)):
        (base / "scripts").mkdir(parents=True)
        (base / "scripts" / "answer.py").write_text(text, encoding="utf-8")
    record = (
        'contract = "provenance/v1"\n\n[[files]]\npath = "scripts/answer.py"\n'
        f'sha256 = "{_digest(UPSTREAM)}"\n'
    )
    (root / "contracts").mkdir()
    (root / "contracts" / "provenance.toml").write_text(record, encoding="utf-8")
    return root, upstream


def test_an_adaptation_is_planned_as_a_reversible_patch(tmp_path: Path) -> None:
    root, upstream = _setup(tmp_path, UPSTREAM)
    spec = tomllib.loads(provenance_adapt.plan(root, upstream, "scripts/answer.py", "why"))
    operations = spec["operations"]
    assert [op["path"] for op in operations] == [
        "contracts/vendor-patches/scripts/answer.py.patch",
        "contracts/provenance.toml",
    ]
    patch = operations[0]["content"]
    assert provenance_adapt.reverses_to_upstream(
        "scripts/answer.py", patch, LOCAL.encode("utf-8"), _digest(UPSTREAM)
    )
    assert f'sha256 = "{_digest(LOCAL)}"' in operations[1]["replacement"]


def test_an_upstream_copy_that_differs_from_the_record_is_refused(tmp_path: Path) -> None:
    root, upstream = _setup(tmp_path, "def answer() -> int:\n    return 0\n")
    with pytest.raises(PreconditionError, match="does not match the recorded upstream digest"):
        provenance_adapt.plan(root, upstream, "scripts/answer.py", "why")


def _stale(sha: str) -> str:
    return f'[[adapted]]\npath = "scripts/answer.py"\npatch = "a.patch"\nsha256 = "{sha}"\n'


def test_an_adaptation_recorded_twice_is_consolidated_into_one(tmp_path: Path) -> None:
    root, upstream = _setup(tmp_path, UPSTREAM)
    record = root / "contracts" / "provenance.toml"
    other = '[[adapted]]\npath = "scripts/other.py"\npatch = "o.patch"\nsha256 = "o"\n'
    blocks = _stale("one") + other + _stale("two")
    record.write_text(record.read_text(encoding="utf-8") + "\n" + blocks, encoding="utf-8")
    text = record.read_text(encoding="utf-8")
    spec = tomllib.loads(provenance_adapt.plan(root, upstream, "scripts/answer.py", "why"))
    for op in nonempty(spec["operations"]):
        if op["path"] == "contracts/provenance.toml":
            assert text.count(op["anchor"]) == 1
            text = text.replace(op["anchor"], op["replacement"])
    adapted = tomllib.loads(text)["adapted"]
    mine = [entry for entry in adapted if entry["path"] == "scripts/answer.py"]
    assert [entry["sha256"] for entry in mine] == [_digest(LOCAL)]
    assert [entry["path"] for entry in adapted].count("scripts/other.py") == 1


def test_a_patch_holding_a_triple_single_quote_is_planned(tmp_path: Path) -> None:
    """A patch is text, and text may hold any delimiter, three single quotes included (A.124)."""
    quote = "'" * 3
    upstream_text = f"value = {quote}old{quote}\n"
    local_text = f"value = {quote}new{quote}\n"
    root, upstream = tmp_path / "root", tmp_path / "upstream"
    for base, text in ((root, local_text), (upstream, upstream_text)):
        (base / "scripts").mkdir(parents=True)
        (base / "scripts" / "answer.py").write_text(text, encoding="utf-8")
    record = (
        'contract = "provenance/v1"\n\n[[files]]\npath = "scripts/answer.py"\n'
        f'sha256 = "{_digest(upstream_text)}"\n'
    )
    (root / "contracts").mkdir()
    (root / "contracts" / "provenance.toml").write_text(record, encoding="utf-8")
    spec = tomllib.loads(provenance_adapt.plan(root, upstream, "scripts/answer.py", "why"))
    patch = spec["operations"][0]["content"]
    assert quote in patch
    local = local_text.encode("utf-8")
    assert provenance_adapt.reverses_to_upstream(
        "scripts/answer.py", patch, local, _digest(upstream_text)
    )


def test_a_missing_upstream_file_is_refused_not_raised(tmp_path: Path) -> None:
    """A checkout without the file is refused by name, never as a traceback (A.125)."""
    root, upstream = _setup(tmp_path, UPSTREAM)
    (upstream / "scripts" / "answer.py").unlink()
    with pytest.raises(PreconditionError, match=re.escape("answer.py cannot be read")):
        provenance_adapt.plan(root, upstream, "scripts/answer.py", "why")


def test_a_missing_working_file_is_refused_not_raised(tmp_path: Path) -> None:
    """The working file the patch is built from is refused the same way (A.125)."""
    root, upstream = _setup(tmp_path, UPSTREAM)
    (root / "scripts" / "answer.py").unlink()
    with pytest.raises(PreconditionError, match=re.escape("answer.py cannot be read")):
        provenance_adapt.plan(root, upstream, "scripts/answer.py", "why")
