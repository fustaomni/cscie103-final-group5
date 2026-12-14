# tests/test_deploy_preflight_grants.py
"""A grants entry in the plan belongs to the resource it grants on (F.226)."""

from __future__ import annotations

from deploy_preflight import foreign

DECLARED = {"schemas": ["prosumers"], "volumes": ["prosumers_raw"]}


def test_a_grant_on_a_resource_the_bundle_declares_is_its_own() -> None:
    """F.226: a first deploy plans the schema and its grants; neither is foreign."""
    changes = [
        ("resources.schemas.prosumers", "create"),
        ("resources.schemas.prosumers.grants", "create"),
        ("resources.volumes.prosumers_raw.grants", "create"),
    ]
    assert foreign(changes, DECLARED) == (), changes


def test_a_grant_on_a_resource_the_bundle_does_not_declare_is_foreign() -> None:
    """F.226: a grant on an object this bundle neither declares nor creates is still refused."""
    changes = [("resources.schemas.stranger.grants", "create")]
    assert foreign(changes, DECLARED) == ("resources.schemas.stranger.grants",), changes


def test_another_child_of_a_declared_resource_stays_foreign() -> None:
    """F.226: only grants and permissions are read as their parent, never any child key."""
    changes = [("resources.schemas.prosumers.owner", "update")]
    assert foreign(changes, DECLARED) == ("resources.schemas.prosumers.owner",), changes
