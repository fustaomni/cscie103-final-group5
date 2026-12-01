# tests/test_slv_004_pre.py
"""Seven incremental streams and five proofs are gated before merge (B.28, SLV-004).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import incremental_streams
from check_all import GATES, selected
from incremental_streams import STREAMS

GATE = ("scripts/incremental_streams.py",)
DECLARED = (
    'contract = "incremental-streams/v1"\n'
    'trigger = "availableNow"\n'
    "streams = 7\n"
    'checkpoint = "PER_SOURCE"\n'
    'write_mode = "MERGE_FOREACH_BATCH"\n'
    'watermark = "NONE"\n'
    'proofs = ["initial", "rerun_adds_zero", "new_batch_only", "correction", "failure_replay"]\n'
)
MISSING = DECLARED.replace('watermark = "NONE"\n', "")
WRONG = DECLARED.replace("streams = 7", 'streams = "seven"')
BREACHES = [
    pytest.param(
        'trigger = "availableNow"',
        'trigger = "processingTime"',
        "every stream must run with trigger availableNow",
        id="trigger",
    ),
    pytest.param(
        "streams = 7",
        "streams = 6",
        "all seven Enefit sources must stream incrementally",
        id="count",
    ),
    pytest.param(
        'checkpoint = "PER_SOURCE"',
        'checkpoint = "SHARED"',
        "each source must keep its own checkpoint",
        id="checkpoint",
    ),
    pytest.param(
        'write_mode = "MERGE_FOREACH_BATCH"',
        'write_mode = "APPEND"',
        "every stream must write by MERGE in foreachBatch",
        id="write",
    ),
    pytest.param(
        'watermark = "NONE"',
        'watermark = "EVENT_TIME"',
        "a stateless MERGE stream must carry no event-time watermark",
        id="watermark",
    ),
    pytest.param(
        '"correction", ',
        "",
        "all five incremental proofs must be declared",
        id="proofs",
    ),
]


def _repo(root: Path, declared: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if declared is not None:
        (root / STREAMS).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = incremental_streams.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_slv_004_is_refused_before_merge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B.28: the gate exits non-zero when a stream appends instead of merging, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    broken = DECLARED.replace('write_mode = "MERGE_FOREACH_BATCH"', 'write_mode = "APPEND"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "every stream must write by MERGE in foreachBatch" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_slv_004_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """B.28: every rule of runs.incremental_streams fires on its own breach, through the gate."""
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_the_incremental_streams_gate_runs_in_ci() -> None:
    """B.28: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("contract = [\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_stream_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """B.28: a stream declaration that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert STREAMS in said, said
