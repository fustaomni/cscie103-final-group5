# scripts/environment_portability.py
"""Every environment the bundle deploys to is declared (F.22, INT-006).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is contracts/environments.toml,
the targets databricks.yml declares and every string value in resources/*.yml.
environment-portability/v1 validates them; runs.environment_portability refuses an undeclared
target, a catalog not taken from its variable, a hardcoded workspace host, a literal path, and a
target whose schema resolves to one the bundle did not create (F.125).
"""

from __future__ import annotations

import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import ClassVar, Literal

import yaml
from pydantic import Field

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from spine import Decision, decide, enforce, evaluate, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "environment_portability"
POLICY = ROOT / "policies" / "runs" / "environment_portability"
ENTRYPOINT = "data.runs.environment_portability.deny"
ENVIRONMENTS = "contracts/environments.toml"
BUNDLE = "databricks.yml"
RESOURCES = "resources"
COMMAND = "environment-portability:gate"


class Target(Contract):
    """One deploy target: its catalog, schema prefix and deploying identity."""

    target: str
    catalog: str
    schema_prefix: str
    identity: str


class Environments(Contract):
    """environments/v1: contracts/environments.toml."""

    CONTRACT_ID: ClassVar[str] = "environments/v1"
    contract: Literal["environments/v1"] = "environments/v1"
    targets: tuple[Target, ...]
    foreign_schemas: tuple[str, ...] = ()


class ResourceValue(Contract):
    """One string a bundle resource file sets, with the key it is set under."""

    file: str
    key: str
    value: str


class Portability(Contract):
    """environment-portability/v1: the declared targets beside what the bundle names."""

    CONTRACT_ID: ClassVar[str] = "environment-portability/v1"
    contract: Literal["environment-portability/v1"] = "environment-portability/v1"
    declared: tuple[Target, ...]
    bundle_targets: tuple[str, ...]
    values: tuple[ResourceValue, ...]
    schema_name: str = ""
    foreign_schemas: tuple[str, ...] = ()


class _Variable(Reading):
    """One declared bundle variable, read for its default."""

    default: str | None = None


class _Bundle(Reading):
    """databricks.yml, read for the names of its targets and its variables' defaults."""

    targets: dict[str, object] = Field(default_factory=dict)
    variables: dict[str, _Variable] = Field(default_factory=dict)


class _Resources(Reading):
    """A resources/*.yml file, read for the resources it declares."""

    resources: dict[str, object] = Field(default_factory=dict)


def _resources(path: Path) -> dict[str, object]:
    """One resource file's resources, parsed straight into its model at the boundary."""
    text = path.read_text(encoding="utf-8")
    return from_document(_Resources, yaml.safe_load(text)).resources


def leaves(node: object, key: str = "") -> Iterator[tuple[str, str]]:
    """Every string in a parsed YAML document, with the key it sits under."""
    if isinstance(node, dict):
        for name, child in node.items():
            yield from leaves(child, str(name))
    elif isinstance(node, list):
        for child in node:
            yield from leaves(child, key)
    elif isinstance(node, str):
        yield key, node


def observe(root: Path = ROOT) -> Portability:
    """The declared targets, the bundle's targets and its resource values, validated."""
    declared = from_document(
        Environments, tomllib.loads((root / ENVIRONMENTS).read_text(encoding="utf-8"))
    )
    bundle = from_document(_Bundle, yaml.safe_load((root / BUNDLE).read_text(encoding="utf-8")))
    values = tuple(
        ResourceValue(file=str(path.relative_to(root)), key=key, value=value)
        for path in sorted((root / RESOURCES).glob("*.yml"))
        for key, value in leaves(_resources(path))
    )
    schema = bundle.variables.get("schema")
    return Portability(
        declared=declared.targets,
        bundle_targets=tuple(bundle.targets),
        values=values,
        schema_name="" if schema is None or schema.default is None else schema.default,
        foreign_schemas=declared.foreign_schemas,
    )


def judge(observed: Portability) -> tuple[Decision, str]:
    """runs.environment_portability's decision over the bundle."""
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return decide(found), reasons(found)


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, Portability, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "environments_invalid", reasons(rejected), {}))


def main(*, root: Path = ROOT) -> int:
    """The environment portability gate (F.105): judged by runs.environment_portability."""
    try:
        observed = observe(root)
    except (OSError, ValueError, yaml.YAMLError) as failure:
        named = f"{ENVIRONMENTS}, {BUNDLE} or {RESOURCES}/*.yml"
        return _unjudged(f"{named} cannot be validated: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "portability_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.bundle_targets)} target(s), each declared and portable"
    return enforce(announce(COMMAND, decision, "targets_portable", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
