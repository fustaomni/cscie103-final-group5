# tests/test_reference_manifest.py
"""Every reference/ path the pipeline reads is declared in the reference manifest (F.211).

gold read raw/reference/county_id_to_name_map.json for weeks while nothing declared or landed
it, so a fresh volume failed on FileNotFoundError. This reads every string the pipeline's source
holds and refuses a reference/ file the manifest does not declare, and a declared reference no
module reads.
"""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIPELINE = ROOT / "src" / "prosumers_pipeline"
MANIFEST = ROOT / "contracts" / "reference-manifest.toml"
MARK = "reference/"
SHA256 = re.compile(r"[0-9a-f]{64}")


def _read_references() -> set[str]:
    """The file names after reference/ in every string constant of the pipeline's source."""
    found: set[str] = set()
    for path in sorted(PIPELINE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value
                if MARK in text:
                    found.add(text.split(MARK, 1)[1].split()[0].rstrip(".,"))
    return {name for name in found if name}


def test_every_reference_path_the_pipeline_reads_is_declared() -> None:
    """F.211: the declared references are exactly the reference/ files the pipeline reads."""
    declared = {
        one["name"] for one in tomllib.loads(MANIFEST.read_text(encoding="utf-8"))["references"]
    }
    read = _read_references()
    assert read, "the pipeline reads no reference/ file, so this proof proves nothing"
    assert read == declared, {"read": sorted(read), "declared": sorted(declared)}


def test_every_declared_reference_is_pinned() -> None:
    """F.212: each reference carries the size and SHA-256 its archive bytes were measured at."""
    references = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))["references"]
    assert references, "no reference is declared, so this proof proves nothing"
    unpinned = [
        one["name"]
        for one in references
        if not SHA256.fullmatch(str(one.get("sha256", ""))) or int(one.get("size_bytes", 0)) <= 0
    ]
    assert unpinned == [], unpinned
