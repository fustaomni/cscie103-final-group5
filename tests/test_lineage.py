# tests/test_lineage.py
"""Every pipeline stage records its lineage as OpenLineage run events (D.535, recsys A.293).

Each stage writes one START event and exactly one COMPLETE or FAIL event, sharing one run id
and naming its input and output datasets with their digests, so any output traces back
through the stages to its source files. Ported from cs1090a-recsys tests/test_lineage.py;
the events are read back through their contract, never as raw JSON (C.19).
"""

from __future__ import annotations

import importlib
import importlib.util
import uuid
from pathlib import Path
from types import ModuleType

import pytest

REQUIRED = {"eventType", "eventTime", "producer", "schemaURL", "run", "job"}


def _subject() -> ModuleType:
    found = importlib.util.find_spec("lineage")
    assert found is not None, "scripts/lineage.py does not exist"
    return importlib.import_module("lineage")


def test_every_stage_emits_openlineage_start_and_complete_events(tmp_path: Path) -> None:
    subject = _subject()
    with subject.stage(tmp_path, "load", {"ratings.dat": "a" * 64}, {"ratings": "b" * 64}):
        pass
    start, complete = subject.events(tmp_path)
    assert (start.event_type, complete.event_type) == ("START", "COMPLETE"), start
    assert start.run.run_id == complete.run.run_id, complete
    uuid.UUID(start.run.run_id)
    for event in (start, complete):
        assert set(event.model_dump(mode="json", by_alias=True)) >= REQUIRED, event
        assert event.job.name == "load", event
    assert [each.name for each in complete.inputs] == ["ratings.dat"], complete
    assert [each.name for each in complete.outputs] == ["ratings"], complete


def test_a_failing_stage_emits_fail_and_reraises(tmp_path: Path) -> None:
    subject = _subject()
    with pytest.raises(RuntimeError), subject.stage(tmp_path, "split", {"ratings": "b" * 64}, {}):
        raise RuntimeError("the stage failed")
    start, failed = subject.events(tmp_path)
    assert (start.event_type, failed.event_type) == ("START", "FAIL"), failed
    assert start.run.run_id == failed.run.run_id, failed


def test_an_output_traces_back_to_its_source_files(tmp_path: Path) -> None:
    subject = _subject()
    files = {"ratings.dat": "1" * 64, "users.dat": "2" * 64, "movies.dat": "3" * 64}
    with subject.stage(tmp_path, "load", files, {"table": "4" * 64}):
        pass
    halves = {"train": "5" * 64, "test": "6" * 64}
    with subject.stage(tmp_path, "split", {"table": "4" * 64}, halves):
        pass
    with subject.stage(tmp_path, "evaluate", {"train": "5" * 64}, {"evidence": "7" * 64}):
        pass
    assert subject.trace(tmp_path, "evidence") == set(files), subject.events(tmp_path)
