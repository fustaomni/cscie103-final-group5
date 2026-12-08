# scripts/bundle_names.py
"""bundle:names -- no bundle resource hardcodes a catalog or schema name (F.4).

WHY A VARIABLE, NEVER A LITERAL. Every target deploys the same resource files, so a literal
catalog_name or schema_name sends dev and prod into one namespace: dev writes where prod
reads. The names come from ${var.catalog} and ${var.schema}, which each target sets.

READ AS TEXT. Only two keys are judged, each on its own line, so a line scan observes them
exactly without a parser dependency; the policy alone decides what is allowed.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "bundle:names"
SUBJECT = "bundle_names"
POLICY = ROOT / "policies" / "runs" / "bundle_names"
ENTRYPOINT = "data.runs.bundle_names.deny"
FIELD = re.compile(r"^\s*(?P<field>catalog_name|schema_name):\s*(?P<value>[^#]*)")
QUOTES = "\"'"


class NameUse(Contract):
    """bundle-name-use/v1: one catalog_name or schema_name a bundle file sets."""

    CONTRACT_ID: ClassVar[str] = "bundle-name-use/v1"

    contract: Literal["bundle-name-use/v1"] = "bundle-name-use/v1"
    path: str
    line: int
    field: Literal["catalog_name", "schema_name"]
    value: str


class BundleNames(Contract):
    """bundle-names/v1: every catalog and schema name the bundle's files set (F.4)."""

    CONTRACT_ID: ClassVar[str] = "bundle-names/v1"

    contract: Literal["bundle-names/v1"] = "bundle-names/v1"
    files: tuple[str, ...]
    uses: tuple[NameUse, ...]


def _files(root: Path) -> list[Path]:
    top = root / "databricks.yml"
    found = [top] if top.is_file() else []
    return found + sorted((root / "resources").glob("*.yml"))


def observe(root: Path) -> BundleNames:
    """Read every bundle file once and record each catalog_name and schema_name it sets."""
    files = _files(root)
    uses: list[NameUse] = []
    for path in files:
        relative = path.relative_to(root).as_posix()
        lines = path.read_text(encoding="utf-8").splitlines()
        for number, text in enumerate(lines, start=1):
            match = FIELD.match(text)
            if match is None:
                continue
            value = match["value"].strip().strip(QUOTES)
            if not value:
                continue
            field: Literal["catalog_name", "schema_name"] = (
                "catalog_name" if match["field"] == "catalog_name" else "schema_name"
            )
            uses.append(NameUse(path=relative, line=number, field=field, value=value))
    names = tuple(path.relative_to(root).as_posix() for path in files)
    return BundleNames(files=names, uses=tuple(uses))


def main() -> int:
    """Judge the bundle's catalog and schema names on the spine."""
    observed = observe(ROOT)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "bundle_names_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    message = f"{len(observed.uses)} catalog or schema name(s), all from variables"
    data = {"files": list(observed.files)}
    return enforce(announce(COMMAND, decision, "bundle_names", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
