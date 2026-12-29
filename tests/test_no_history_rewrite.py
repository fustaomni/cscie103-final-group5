# tests/test_no_history_rewrite.py
"""F.216: no declared task rewrites git history, and the history-rewrite kit is gone.

The hub's D.558 and D.687 keep history:scrub, history:remap and repo:recreate out of every
generated project; this repository was generated before them, so it proves their absence here.
A script rewrites history when it builds a git argument vector that starts with a rewriting
command (fast-import, filter-branch, filter-repo), amends a commit, or forces a push.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "mise.toml"
REWRITING = frozenset({"fast-import", "filter-branch", "filter-repo"})
FORCED = frozenset({"--force", "--force-with-lease", "--force-if-includes"})
REMOVED_TASKS = frozenset({"history:scrub", "history:remap", "repo:recreate"})
DECLARED = re.compile(r"python (scripts/[\w/]+\.py)")
TASK = re.compile(r'^\[tasks\."([^"]+)"\]', re.MULTILINE)
IMPORTS = re.compile(
    r"^\s*(?:import|from)\s+(?:history_scrub|history_remap|repo_recreate)\b", re.MULTILINE
)
KIT = (
    "scripts/history_scrub.py",
    "scripts/history_remap.py",
    "scripts/repo_recreate.py",
    "policies/runs/history_scrub/history_scrub.rego",
    "policies/runs/history_remap/history_remap.rego",
    "policies/runs/repo_recreate/origin.rego",
    "policies/runs/repo_recreate/repo_recreate.rego",
    "policies/runs/repo_recreate/scope.rego",
    "tests/test_history_scrub.py",
    "tests/test_history_remap.py",
    "tests/test_repo_recreate.py",
    "contracts/recreate.toml",
    "contracts/host-signers.toml",
    "contracts/schemas/contracts/history_scrub.HostSigners.json",
    "contracts/schemas/contracts/history_scrub.Scrub.json",
    "contracts/schemas/contracts/history_remap.CommitMap.json",
    "contracts/schemas/contracts/repo_recreate.Invitations.json",
    "contracts/mutations/d541.toml",
    "contracts/mutations/d555.toml",
    "contracts/mutations/d556.toml",
    "contracts/mutations/d557.toml",
    "contracts/mutations/d559.toml",
    "contracts/mutations/d560.toml",
    "contracts/mutations/d562.toml",
    "contracts/mutations/d626.toml",
    "contracts/mutations/d627.toml",
    "contracts/mutations/d628.toml",
    "contracts/mutations/d633.toml",
    "contracts/mutations/d636.toml",
    "contracts/mutations/d637.toml",
    "contracts/mutations/d649.toml",
    "contracts/mutations/d670.toml",
    "contracts/mutations/d673.toml",
)


def _declared_scripts() -> tuple[Path, ...]:
    """Every script a mise task runs."""
    text = TASKS.read_text(encoding="utf-8")
    return tuple(sorted({ROOT / found for found in DECLARED.findall(text)}))


def _argvs(source: str) -> Iterator[tuple[str, ...]]:
    """Every literal argument vector a script builds: a tuple or list, or a call's arguments."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Tuple | ast.List):
            items = node.elts
        elif isinstance(node, ast.Call):
            items = node.args
        else:
            continue
        yield tuple(
            item.value
            for item in items
            if isinstance(item, ast.Constant) and isinstance(item.value, str)
        )


def _rewrites(argv: tuple[str, ...]) -> bool:
    """Whether an argument vector, as git would run it, replaces commits that already exist."""
    if not argv:
        return False
    verb, rest = argv[0], argv[1:]
    if verb in REWRITING:
        return True
    if verb == "commit":
        return "--amend" in rest
    if verb == "push":
        return bool(FORCED.intersection(rest)) or any(arg.startswith("+") for arg in rest)
    return False


def test_no_declared_task_rewrites_history() -> None:
    """F.216: no script a task runs builds an argument vector that replaces existing commits."""
    scripts = _declared_scripts()
    assert scripts, "mise.toml declares no script, so nothing was judged"
    rewriting = sorted(
        f"{script.relative_to(ROOT)}: {' '.join(argv)}"
        for script in scripts
        if script.exists()
        for argv in _argvs(script.read_text(encoding="utf-8"))
        if _rewrites(argv)
    )
    assert not rewriting, rewriting


def test_the_rewrite_kit_is_absent() -> None:
    """F.216: the kit's files, tasks and imports are gone, so nothing here can run it."""
    present = [path for path in KIT if (ROOT / path).exists()]
    tasks = sorted(REMOVED_TASKS.intersection(TASK.findall(TASKS.read_text(encoding="utf-8"))))
    importers = sorted(
        str(path.relative_to(ROOT))
        for path in (ROOT / "scripts").glob("*.py")
        if IMPORTS.search(path.read_text(encoding="utf-8"))
    )
    assert (present, tasks, importers) == ([], [], [])
