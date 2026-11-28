# scripts/lineage.py
"""Every pipeline stage records its lineage as OpenLineage run events (D.535, recsys A.293).

Ported from cs1090a-recsys scripts/lineage.py. A stage writes one START event when it begins
and exactly one COMPLETE or FAIL event when it ends, as JSON files sharing one run id, in the
OpenLineage 2-0-2 RunEvent shape: eventTime, producer, schemaURL, run, job, and the input and
output datasets, each with its SHA-256. The COMPLETE events form a graph, so any output traces
back to its source files. Events are written from contracts and read back through them, never
as raw JSON (C.19), and nothing here is Any (C.14).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import Field, JsonValue

from contract_base import Contract
from project_identity import load

# The job namespace and producer are this project's declared identity, never a copy (D.52).
IDENTITY = load()
NAMESPACE = IDENTITY.name
PRODUCER = IDENTITY.repository
SCHEMA = "https://openlineage.io/spec/2-0-2/OpenLineage.json#/$defs/RunEvent"
DIGEST_FACET = f"{PRODUCER}/blob/develop/scripts/lineage.py#sha256"

EventType = Literal["START", "COMPLETE", "FAIL"]


class DigestFacet(Contract):
    """A dataset's SHA-256, as a custom OpenLineage facet."""

    producer: str = Field(alias="_producer")
    schema_url: str = Field(alias="_schemaURL")
    value: str


class DatasetFacets(Contract):
    sha256: DigestFacet


class Dataset(Contract):
    """One input or output dataset, named in the project's namespace."""

    namespace: str
    name: str
    facets: DatasetFacets


class Run(Contract):
    run_id: str = Field(alias="runId")


class Job(Contract):
    namespace: str
    name: str


class RunEvent(Contract):
    """One OpenLineage 2-0-2 run event, under the specification's own field names."""

    event_type: EventType = Field(alias="eventType")
    event_time: str = Field(alias="eventTime")
    producer: str
    schema_url: str = Field(alias="schemaURL")
    run: Run
    job: Job
    inputs: tuple[Dataset, ...]
    outputs: tuple[Dataset, ...]


def _datasets(named: Mapping[str, str]) -> list[JsonValue]:
    facet: dict[str, JsonValue] = {"_producer": PRODUCER, "_schemaURL": DIGEST_FACET}
    return [
        {"namespace": NAMESPACE, "name": name, "facets": {"sha256": {**facet, "value": digest}}}
        for name, digest in named.items()
    ]


def _event(
    kind: EventType, run_id: str, job: str, inputs: Mapping[str, str], outputs: Mapping[str, str]
) -> RunEvent:
    document: dict[str, JsonValue] = {
        "eventType": kind,
        "eventTime": datetime.now(UTC).isoformat(),
        "producer": PRODUCER,
        "schemaURL": SCHEMA,
        "run": {"runId": run_id},
        "job": {"namespace": NAMESPACE, "name": job},
        "inputs": _datasets(inputs),
        "outputs": _datasets(outputs),
    }
    return RunEvent.model_validate_json(json.dumps(document))


def _write(root: Path, event: RunEvent) -> None:
    root.mkdir(parents=True, exist_ok=True)
    sequence = len(list(root.glob("*.json")))
    path = root / f"{sequence:06d}-{event.event_type}.json"
    path.write_text(event.model_dump_json(by_alias=True), encoding="utf-8")


@contextmanager
def stage(
    root: Path, job: str, inputs: Mapping[str, str], outputs: Mapping[str, str]
) -> Iterator[str]:
    """Run one stage between its START event and its COMPLETE, or FAIL, event."""
    run_id = str(uuid.uuid4())
    _write(root, _event("START", run_id, job, inputs, {}))
    try:
        yield run_id
    except BaseException:
        _write(root, _event("FAIL", run_id, job, inputs, {}))
        raise
    _write(root, _event("COMPLETE", run_id, job, inputs, outputs))


def events(root: Path) -> list[RunEvent]:
    """Every event under root, in the order the stages wrote them, read through its contract."""
    paths = sorted(root.glob("*.json"))
    return [RunEvent.model_validate_json(path.read_text(encoding="utf-8")) for path in paths]


def trace(root: Path, dataset: str) -> set[str]:
    """The source datasets a dataset was built from, through every completed stage."""
    produced: dict[str, list[str]] = {}
    for event in events(root):
        if event.event_type != "COMPLETE":
            continue
        sources = [each.name for each in event.inputs]
        for output in event.outputs:
            produced.setdefault(output.name, []).extend(sources)
    found: set[str] = set()
    seen: set[str] = set()
    pending = [dataset]
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        parents = produced.get(name)
        if parents is None:
            found.add(name)
        else:
            pending.extend(parents)
    return found
