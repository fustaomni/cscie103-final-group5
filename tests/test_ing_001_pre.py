# tests/test_ing_001_pre.py
"""File identity, content alias and replacement are gated before merge (B.17, ING-001).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import file_identity
from check_all import GATES, selected
from file_identity import IDENTITY

GATE = ("scripts/file_identity.py",)
DECLARED = (
    'contract = "file-identity/v1"\n'
    'identity = ["source", "content_sha256"]\n'
    'states = ["VALIDATED", "ADMITTED", "MATERIALIZED", "INGESTED"]\n'
    "alias_expected_rows = 0\n"
    'replaced = "REJECTED"\n'
    "allow_overwrites = false\n"
)
MISSING = DECLARED.replace('replaced = "REJECTED"\n', "")
WRONG = DECLARED.replace("alias_expected_rows = 0", 'alias_expected_rows = "zero"')
BREACHES = [
    pytest.param(
        '["source", "content_sha256"]',
        '["source", "path"]',
        "a file's identity must be its source and content SHA-256",
        id="key",
    ),
    pytest.param(
        '"MATERIALIZED", ',
        "",
        "file states must run VALIDATED > ADMITTED > MATERIALIZED > INGESTED",
        id="states",
    ),
    pytest.param(
        "alias_expected_rows = 0",
        "alias_expected_rows = 1",
        "an alias of admitted bytes must expect 0 rows",
        id="alias",
    ),
    pytest.param(
        'replaced = "REJECTED"',
        'replaced = "REPLACED"',
        "changed bytes at a known path must be REJECTED",
        id="replaced",
    ),
    pytest.param(
        "allow_overwrites = false",
        "allow_overwrites = true",
        "a materialized copy is never overwritten",
        id="overwrite",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / IDENTITY).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = file_identity.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ing_001_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.17: the gate exits non-zero when a materialized copy may be overwritten, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace("allow_overwrites = false", "allow_overwrites = true")
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "a materialized copy is never overwritten" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ing_001_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.17: every rule of runs.file_identity fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_file_identity_gate_runs_in_ci() -> None:
    """B.17: wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == GATE]
    assert len(gates) == 1, GATES
    (gate,) = gates
    assert gate.runs_in_ci, gate
    for toolchain in ("nix", "mise"):
        ran = selected(GATES, hooks=False, ci=True, toolchain=toolchain)
        assert gate in ran, (toolchain, [spec.name for spec in ran])


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_identity_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.17: an identity declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert IDENTITY in said, said
