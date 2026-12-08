# tests/test_command_codes_registry.py
"""The command-code registry is a strict contract, judged in the gate (D.220).

Every running process reads it leniently, so a process imported before a field was added still
works; strictness lives here instead, where a typo or an unknown key fails the gate.
"""

from __future__ import annotations

import tomllib

from command_outcome import REGISTRY, CommandCodes
from contract_base import from_document


def test_the_registry_is_a_strict_contract() -> None:
    """D.220: every key is known and every list is typed, or the gate refuses."""
    document = tomllib.loads(REGISTRY.read_text(encoding="utf-8"))
    registry = from_document(CommandCodes, document)
    assert registry.framework, "the registry declares no framework code"
    assert registry.commands, "the registry declares no command"
