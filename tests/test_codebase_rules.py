# tests/test_codebase_rules.py
"""The codebase rules are read from disk and parsed at the boundary (F.142).

The proofs hold the two things that make the file safe to rely on: each standing rule is in it,
and a file that is absent, is not TOML or names a rule twice raises instead of being taken as held.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from codebase_rules import RULES, observe
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
REQUIRED = frozenset(
    {
        "zero-tolerance",
        "schema-first",
        "evidence-over-declaration",
        "release-from-main",
        "commits",
        "security",
    }
)
TWICE = (
    'contract = "codebase-rules/v1"\n'
    "[[rules]]\n"
    'id = "schema-first"\n'
    'statement = "one"\n'
    "[[rules]]\n"
    'id = "schema-first"\n'
    'statement = "two"\n'
)


def test_the_codebase_rules_are_read_from_disk() -> None:
    """F.142: each standing rule is in contracts/codebase-rules.toml, parsed by its model."""
    ids = frozenset(rule.id for rule in nonempty(observe(ROOT).rules))
    assert ids >= REQUIRED, sorted(REQUIRED - ids)


@pytest.mark.parametrize(
    ("text", "error"),
    [
        pytest.param(None, OSError, id="absent"),
        pytest.param("contract = [\n", ValueError, id="not-toml"),
        pytest.param(TWICE, ValueError, id="id-twice"),
    ],
)
def test_a_rules_file_that_cannot_be_read_fails_closed(
    tmp_path: Path, text: str | None, error: type[Exception]
) -> None:
    """F.142: an absent, unparseable or self-contradicting rules file raises; nothing is held."""
    (tmp_path / "contracts").mkdir()
    if text is not None:
        (tmp_path / RULES).write_text(text, encoding="utf-8")
    with pytest.raises(error):
        observe(tmp_path)
