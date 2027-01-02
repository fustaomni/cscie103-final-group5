# tests/test_backtest.py
"""The score task's forecast backtest holds to its declaration (F.295, contracts/backtest.toml).

The origins are chosen, labelled and skipped by plain functions, proven here without a cluster:
the window is read from the Champion's own run, each target day inside it is backtested once from
the first block that reaches it, at most the declared number of origins, and every forecast is
labelled apart from live ones and written once, so a rerun writes nothing new.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from pyspark.sql import SparkSession

from prosumers_pipeline.runtime import Names
from prosumers_pipeline.scoring import backtest
from prosumers_pipeline.scoring.backtest import (
    BATCH_PREFIX,
    ORIGINS,
    TEST_END,
    VALIDATION_END,
    BacktestWindowError,
    choose,
    window,
)
from prosumers_pipeline.scoring.score import Champion

ROOT = Path(__file__).resolve().parent.parent
START, END = date(2023, 4, 5), date(2023, 5, 31)


@dataclass(frozen=True)
class _Data:
    tags: dict[str, str]


@dataclass(frozen=True)
class _Run:
    data: _Data


@dataclass
class _Reader:
    tags: dict[str, str]
    asked: list[str] = field(default_factory=list)

    def get_run(self, run_id: str) -> _Run:
        self.asked.append(run_id)
        return _Run(_Data(self.tags))


SPLIT = {VALIDATION_END: START.isoformat(), TEST_END: END.isoformat()}


def test_the_backtest_follows_its_declaration() -> None:
    """F.295: the pipeline's origins and label are the ones contracts/backtest.toml declares."""
    text = (ROOT / "contracts" / "backtest.toml").read_text(encoding="utf-8")
    declared = tomllib.loads(text)
    assert declared["origins"] == ORIGINS, (ORIGINS, declared["origins"])
    assert declared["batch_prefix"] == BATCH_PREFIX, (BATCH_PREFIX, declared["batch_prefix"])


def test_the_window_is_read_from_the_champion_run() -> None:
    """F.295: the window is the Champion run's split tags; a run without them is refused."""
    reader = _Reader(SPLIT)
    assert window(reader, "run-1") == (START, END)
    assert reader.asked == ["run-1"]
    with pytest.raises(BacktestWindowError, match=TEST_END):
        window(_Reader({VALIDATION_END: START.isoformat()}), "run-2")
    backwards = {VALIDATION_END: END.isoformat(), TEST_END: START.isoformat()}
    with pytest.raises(BacktestWindowError):
        window(_Reader(backwards), "run-3")


def test_each_test_day_is_backtested_once_from_its_first_block() -> None:
    """F.295: one origin per day inside the window, its first block, the newest ORIGINS of them."""
    days = {100: START, 101: START + timedelta(days=1), 102: START + timedelta(days=1)}
    days |= {200 + n: END - timedelta(days=n) for n in range(ORIGINS + 5)}
    days[300] = END + timedelta(days=1)
    chosen = choose(days, START, END)
    assert chosen == sorted(200 + n for n in range(ORIGINS)), chosen
    assert choose(
        {100: START, 101: START + timedelta(days=1), 102: START + timedelta(days=1)}, START, END
    ) == [101]


@dataclass
class _Written:
    batches: list[str] = field(default_factory=list)
    manifests: list[str] = field(default_factory=list)


def test_a_backtest_labels_its_forecasts_and_skips_held_origins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F.295: each origin is a backtest- batch from its own cutoff, and a held one is skipped."""
    written = _Written()
    cutoffs: list[int] = []
    days = {7: END - timedelta(days=1), 8: END}

    def assemble(spark: object, names: object, *, cutoff: int, batch_id: str) -> str:
        cutoffs.append(cutoff)
        return batch_id

    def forecasts(rows: str, champion: Champion, **lineage: object) -> str:
        assert lineage["batch_id"] == rows, (lineage, rows)
        written.manifests.append(str(lineage["origin_manifest_id"]))
        return rows

    def write(spark: object, names: object, scored: str) -> None:
        written.batches.append(scored)

    monkeypatch.setattr(backtest, "target_days", lambda spark, names: days)
    monkeypatch.setattr(backtest, "held", lambda spark, names: {f"{BATCH_PREFIX}7"})
    monkeypatch.setattr(backtest, "assemble", assemble)
    monkeypatch.setattr(backtest, "forecasts", forecasts)
    monkeypatch.setattr(backtest, "write_forecasts", write)
    champion = cast(Champion, SimpleNamespace(run_id="train-9"))
    now = datetime(2027, 1, 1, tzinfo=UTC)
    spark, names = cast(SparkSession, object()), cast(Names, object())
    done = backtest.backtest(spark, names, champion, _Reader(SPLIT), now)
    assert done == [8], done
    assert cutoffs == [8], cutoffs
    assert written.batches == [f"{BATCH_PREFIX}8"], written
    assert written.manifests == ["backtest:train-9"], written
