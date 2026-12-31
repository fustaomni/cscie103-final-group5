# tests/test_cli_retention_range.py
"""F.287: no Databricks CLI pin sits in the release range that zeroed catalog and schema retention.

Databricks CLI 1.18.0 through 1.31.x set custom_max_retention_hours to 0 on every bundle catalog
and schema it deployed, so anything dropped there was gone at once and UNDROP could not restore
it; 1.32.0 fixed the default. Both pins are read as the toolchain reads them: mise.ood.toml's
tools table, and the version of the release archive flake.nix fetches.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIRST_AFFECTED = (1, 18, 0)
FIRST_FIXED = (1, 32, 0)
FLAKE_PIN = re.compile(r'pname = "databricks-cli";\s*version = "([^"]+)";')


def _release(text: str) -> tuple[int, int, int]:
    major, minor, patch = (int(part) for part in text.split("."))
    return major, minor, patch


def affected(version: str) -> bool:
    """True when this CLI release deploys a zero retention by default."""
    return FIRST_AFFECTED <= _release(version) < FIRST_FIXED


def _pins() -> dict[str, str]:
    tools = tomllib.loads((ROOT / "mise.ood.toml").read_text(encoding="utf-8"))["tools"]
    found = FLAKE_PIN.search((ROOT / "flake.nix").read_text(encoding="utf-8"))
    assert found is not None, "flake.nix pins no databricks-cli release"
    return {"mise.ood.toml": str(tools["databricks-cli"]), "flake.nix": found.group(1)}


def test_no_cli_pin_deploys_a_zero_retention() -> None:
    """F.287: every Databricks CLI pin is outside 1.18.0 through 1.31.x."""
    pins = _pins()
    inside = {where: version for where, version in pins.items() if affected(version)}
    assert inside == {}, inside


def test_the_affected_range_is_refused_at_both_ends() -> None:
    """F.287: the check bites at the range's first and last releases and passes either side."""
    assert affected("1.18.0")
    assert affected("1.20.0")
    assert affected("1.31.9")
    assert not affected("1.17.9")
    assert not affected("1.32.0")
