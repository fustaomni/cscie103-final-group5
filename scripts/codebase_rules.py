# scripts/codebase_rules.py
"""The codebase rules, kept on disk and parsed at the boundary (F.142).

contracts/codebase-rules.toml holds every standing rule the code, its history and its deployment
are held to. codebase-rules/v1 parses it: each rule has a kebab-case id and a statement, and no id
appears twice. A file that is absent, is not TOML or breaks the contract raises, so a rule that
cannot be read is never taken as held.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from contract_base import Contract, from_document

ROOT = Path(__file__).resolve().parent.parent
RULES = "contracts/codebase-rules.toml"


class Rule(Contract):
    """One standing rule: a stable id and the statement it holds the code to."""

    id: str = Field(pattern=r"^[a-z][a-z0-9-]*$")
    statement: str = Field(min_length=1)


class CodebaseRules(Contract):
    """codebase-rules/v1: every standing rule, each id once."""

    CONTRACT_ID: ClassVar[str] = "codebase-rules/v1"
    contract: Literal["codebase-rules/v1"]
    rules: tuple[Rule, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _each_id_once(self) -> Self:
        ids = [rule.id for rule in self.rules]
        repeated = sorted({one for one in ids if ids.count(one) > 1})
        if repeated:
            raise ValueError(f"a rule id appears more than once: {repeated}")
        return self


def observe(root: Path = ROOT) -> CodebaseRules:
    """Read the rules from disk, parsed by codebase-rules/v1 at the boundary."""
    text = (root / RULES).read_text(encoding="utf-8")
    return from_document(CodebaseRules, tomllib.loads(text))
