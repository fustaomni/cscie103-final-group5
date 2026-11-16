# tests/test_merge_state.py
"""The module that concludes a merge is named for what it does (D.450).

D.298 refreshes by merge and never rebases. The module that reads a stopped merge and records
its commit kept the name rebase_state, and its finisher continue_rebase, which invited reading
it as a rebase tool. A rebase is only ever detected there, so that it can be refused.
"""

from __future__ import annotations

from pathlib import Path

from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
SCANNED = ("scripts", "tests", "contracts", "policies")
KINDS = frozenset({".py", ".toml", ".rego", ".json"})
OLD = ("rebase_state", "continue_rebase")
# THE SIBLING LEDGERS RECORD OTHER REPOSITORIES (D.339): their entries name a sibling's own
# paths, so a sibling still holding rebase_state.py is named there, under its own name.
OTHER_REPOSITORIES = ROOT / "contracts" / "siblings"


def _sources() -> list[Path]:
    """mise.toml and this repository's own source files, this proof and sibling ledgers excepted."""
    found = [ROOT / "mise.toml"]
    for folder in SCANNED:
        found.extend(path for path in (ROOT / folder).rglob("*") if path.is_file())
    here = Path(__file__).resolve()
    return [
        path
        for path in found
        if path.suffix in KINDS
        and path.resolve() != here
        and not path.is_relative_to(OTHER_REPOSITORIES)
    ]


def test_no_source_names_the_rebase_module() -> None:
    assert (ROOT / "scripts" / "merge_state.py").is_file(), "no merge_state module"
    naming = [
        f"{path.relative_to(ROOT)}: {name}"
        for path in nonempty(_sources())
        for name in OLD
        if name in path.read_text(encoding="utf-8")
    ]
    assert naming == [], naming
