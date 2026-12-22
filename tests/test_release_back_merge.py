# tests/test_release_back_merge.py
"""release:promote opens its back-merge pull request with its own title and body (F.259).

gh pr create without --title and --body computes them from the base...head range of the
checkout. After v27 and v28 that range named a branch the checkout did not hold, gh refused,
and develop was left without main. Naming both leaves gh nothing to compute.
"""

from __future__ import annotations

import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "scripts" / "release_promote.py"
FILLS = {"--fill", "--fill-first", "--fill-verbose"}


def _creates() -> list[list[ast.expr]]:
    """The elements of every gh argument tuple in release_promote.py that starts pr create."""
    found: list[list[ast.expr]] = []
    for node in ast.walk(ast.parse(SOURCE.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Tuple):
            head = [one.value for one in node.elts[:2] if isinstance(one, ast.Constant)]
            if head == ["pr", "create"]:
                found.append(list(node.elts))
    return found


def _after(elements: list[ast.expr], flag: str) -> ast.expr:
    """The argument that follows a flag."""
    words = [one.value if isinstance(one, ast.Constant) else None for one in elements]
    return elements[words.index(flag) + 1]


def test_the_back_merge_pull_request_names_its_title_and_body() -> None:
    """One pr create, carrying --title and --body with a value each, and no --fill of any kind."""
    creates = _creates()
    assert len(creates) == 1, creates
    elements = creates[0]
    words = {one.value for one in elements if isinstance(one, ast.Constant)}
    assert not words & FILLS, words & FILLS
    for flag in ("--title", "--body"):
        assert flag in words, flag
        value = _after(elements, flag)
        assert isinstance(value, ast.JoinedStr), ast.dump(value)
