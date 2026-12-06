# tests/test_model_registry.py
"""E.1: the baseline is registered under its name, the model and its version tagged BASELINE."""

from __future__ import annotations

from dataclasses import dataclass, field

from prosumers_pipeline.baseline import NAME, TAG, register


@dataclass
class _Version:
    version: str


@dataclass
class _Registry:
    """A registry that records every call, standing in for mlflow.MlflowClient."""

    models: dict[str, dict[str, str]] = field(default_factory=dict)
    versions: list[tuple[str, str, str | None, dict[str, str]]] = field(default_factory=list)

    def create_registered_model(self, name: str, tags: dict[str, str] | None = None) -> object:
        self.models[name] = dict(tags or {})
        return name

    def create_model_version(
        self,
        name: str,
        source: str,
        run_id: str | None = None,
        tags: dict[str, str] | None = None,
    ) -> _Version:
        self.versions.append((name, source, run_id, dict(tags or {})))
        return _Version(str(len(self.versions)))


def test_the_baseline_is_registered_and_tagged() -> None:
    """The baseline is registered by name, and both the model and its version carry BASELINE."""
    registry = _Registry()
    version = register(registry, "runs:/abc/model", "abc")
    assert version == "1", version
    assert registry.models == {NAME: {TAG: "true"}}, registry.models
    assert registry.versions == [(NAME, "runs:/abc/model", "abc", {TAG: "true"})], registry
