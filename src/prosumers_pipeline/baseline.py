# src/prosumers_pipeline/baseline.py
"""E.1: the trivial baseline, registered in MLflow under its name and tagged BASELINE.

register() names the baseline in the model registry and tags the registered model and its
version BASELINE, so every later model is compared against the one the registry marks as the
baseline. It is handed the part of mlflow.MlflowClient it uses.
"""

from __future__ import annotations

from typing import Protocol

TAG = "BASELINE"
NAME = "prosumers_baseline"


class _Version(Protocol):
    version: str


class Registry(Protocol):
    """The part of mlflow.MlflowClient the registration uses."""

    def create_registered_model(self, name: str, tags: dict[str, str] | None = None) -> object: ...

    def create_model_version(
        self,
        name: str,
        source: str,
        run_id: str | None = None,
        tags: dict[str, str] | None = None,
    ) -> _Version: ...


def register(registry: Registry, source: str, run_id: str, name: str = NAME) -> str:
    """Register the baseline at source under name, tagged BASELINE; return its version."""
    registry.create_registered_model(name, tags={TAG: "true"})
    version = registry.create_model_version(name, source, run_id=run_id, tags={TAG: "true"})
    return version.version
