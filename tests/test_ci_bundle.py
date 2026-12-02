# tests/test_ci_bundle.py
"""No bundle resource hardcodes a catalog or schema name (F.4).

A catalog or schema written as a literal in a resource deploys every target into the same
namespace, so dev writes where prod reads. The names come from ${var.catalog} and
${var.schema}, which each target sets. The contract observes every catalog_name and
schema_name a resource declares, the policy refuses one that is not a variable reference,
and this proof shows the pair bites.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType

import spine

ROOT = Path(__file__).resolve().parent.parent
PLANTED = """resources:
  schemas:
    planted:
      catalog_name: main
      name: planted
"""


def _subject() -> ModuleType:
    return importlib.import_module("bundle_names")


def _judged(root: Path) -> tuple[str, str]:
    """The policy's decision on root's bundle files, and the reasons it gives."""
    subject = _subject()
    verdict = spine.evaluate(
        subject.observe(root), subject.SUBJECT, subject.POLICY, subject.ENTRYPOINT
    )
    action: str = spine.decide(verdict).action
    found: str = spine.reasons(verdict)
    return action, found


def test_no_resource_hardcodes_a_catalog_or_schema(tmp_path: Path) -> None:
    """The repository's bundle passes, and a planted literal catalog is refused."""
    action, said = _judged(ROOT)
    assert action == "proceed", said
    (tmp_path / "resources").mkdir()
    (tmp_path / "resources" / "planted.yml").write_text(PLANTED, encoding="utf-8")
    action, said = _judged(tmp_path)
    assert action != "proceed", said
    assert "ERR_BUNDLE_NAME_HARDCODED" in said, said
