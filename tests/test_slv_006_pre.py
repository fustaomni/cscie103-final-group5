# tests/test_slv_006_pre.py
"""Stream offset and optimize behavior is gated before merge (B.30, SLV-006).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import stream_offsets
from check_all import GATES, selected
from stream_offsets import DECLARATION

GATE = ("scripts/stream_offsets.py",)
DECLARED = (
    'contract = "stream-offsets/v1"\n'
    'trigger = "AVAILABLE_NOW"\n'
    'write = "MERGE_IN_FOREACH_BATCH"\n'
    'state = "STATELESS"\n'
    'watermark = "NONE"\n'
    'offsets = "RECORDED_AGAINST_DESCRIBE_HISTORY"\n'
    'version = "NEVER_FORCED"\n'
    'optimize = "EMPTY_BATCH_TOLERATED"\n'
    'checkpoint = "ONE_PER_SOURCE"\n'
    'source = "APPEND_ONLY"\n'
)
MISSING = DECLARED.replace('source = "APPEND_ONLY"\n', "")
WRONG = DECLARED.replace('checkpoint = "ONE_PER_SOURCE"', "checkpoint = 1")
BREACHES = [
    pytest.param(
        '"AVAILABLE_NOW"',
        '"PROCESSING_TIME"',
        "each stream runs with trigger availableNow",
        id="trigger",
    ),
    pytest.param(
        '"MERGE_IN_FOREACH_BATCH"',
        '"APPEND"',
        "silver applies each batch with MERGE in foreachBatch",
        id="write",
    ),
    pytest.param(
        '"STATELESS"',
        '"STATEFUL"',
        "the stream keeps no state between batches",
        id="state",
    ),
    pytest.param(
        '"NONE"',
        '"EVENT_TIME"',
        "a stateless stream declares no event-time watermark",
        id="watermark",
    ),
    pytest.param(
        '"RECORDED_AGAINST_DESCRIBE_HISTORY"',
        '"UNRECORDED"',
        "offsets are recorded and explained against DESCRIBE HISTORY",
        id="offsets",
    ),
    pytest.param(
        '"NEVER_FORCED"',
        '"PINNED"',
        "a stream is never forced to one table version",
        id="version",
    ),
    pytest.param(
        '"EMPTY_BATCH_TOLERATED"',
        '"EMPTY_BATCH_FAILS"',
        "an empty batch after OPTIMIZE is tolerated",
        id="optimize",
    ),
    pytest.param(
        '"ONE_PER_SOURCE"',
        '"SHARED"',
        "each source has its own checkpoint",
        id="checkpoint",
    ),
    pytest.param(
        '"APPEND_ONLY"',
        '"UPDATES_ALLOWED"',
        "the streaming source is append-only",
        id="source",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = stream_offsets.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_slv_006_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.30: the gate exits non-zero when an empty batch after OPTIMIZE would fail the run."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('"EMPTY_BATCH_TOLERATED"', '"EMPTY_BATCH_FAILS"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "an empty batch after OPTIMIZE is tolerated" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_slv_006_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.30: every rule of runs.stream_offsets fires on its own breach."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_stream_offsets_gate_runs_in_ci() -> None:
    """B.30: wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == GATE]
    assert len(gates) == 1, GATES
    (gate,) = gates
    assert gate.runs_in_ci, gate
    for toolchain in ("nix", "mise"):
        ran = selected(GATES, hooks=False, ci=True, toolchain=toolchain)
        assert gate in ran, (toolchain, [spec.name for spec in ran])


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="absent"),
        pytest.param("contract = [\\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_stream_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.30: a declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
