# tests/test_ing_009_pre.py
"""Python and Spark parse every file alike, gated before merge (B.22, ING-009).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import parser_parity
from check_all import GATES, selected
from parser_parity import PARITY

GATE = ("scripts/parser_parity.py",)
DECLARED = (
    'contract = "parser-parity/v1"\n'
    'compared_by = "source_row_number"\n'
    "typed = true\n"
    "cases = [\n"
    '  "empty_fields", "quoted_commas", "embedded_quotes", "embedded_newlines",\n'
    '  "bom", "negative_decimals", "dst_times",\n'
    "]\n"
    "differences = []\n"
    "[dialect]\n"
    'delimiter = ","\n'
    "quote = '\"'\n"
    "escape = '\\'\n"
    "header = true\n"
    'encoding = "UTF-8"\n'
    "multiline = true\n"
    'null_value = ""\n'
    'timestamp_format = "yyyy-MM-dd HH:mm:ss"\n'
    'decimal = "."\n'
)
MISSING = DECLARED.replace('compared_by = "source_row_number"\n', "")
WRONG = DECLARED.replace("typed = true", 'typed = "yes"')
BREACHES = [
    pytest.param(
        'null_value = ""',
        'null_value = ""\nsampling_ratio = "0.5"',
        "the dialect option sampling_ratio is outside the supported list",
        id="option",
    ),
    pytest.param(
        "typed = true",
        "typed = false",
        "the parsers are compared as text, not as typed records",
        id="untyped",
    ),
    pytest.param(
        'compared_by = "source_row_number"',
        'compared_by = "line_number"',
        "the parsers are compared by line_number, not source_row_number",
        id="key",
    ),
    pytest.param(
        '"bom", ',
        "",
        "the shared fixture lacks the bom case",
        id="case",
    ),
]


def _repo(root: Path, parity: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if parity is not None:
        (root / PARITY).write_text(parity, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = parser_parity.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_ing_009_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.22: the gate exits non-zero when the two parsers differ on a row."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace("differences = []", "differences = [17]")
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the Python and Spark parsers differ on source row 17" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_ing_009_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.22: every rule of runs.parser_parity fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_parser_parity_gate_runs_in_ci() -> None:
    """B.22: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("contract = [\\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_parser_parity_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.22: a parity record that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert PARITY in said, said
