# scripts/reproduce.py
"""Reproducibility is tested automatically (D.535, recsys A.287).

Ported from cs1090a-recsys scripts/reproduce.py, on the hub's own evaluation evidence (D.494).
A recorded run is re-run from its evidence record alone: the record names its data snapshot,
seeds, protocol and commit, and the re-run receives nothing else. Before anything re-runs, the
data snapshot in hand must equal the recorded one digest for digest; a changed snapshot is
refused by the field that changed. Each recorded metric must then be matched by the re-run
within the declared tolerance, and every one that is not is named with its gap.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from contract_base import Contract
from evaluation_evidence import DataSnapshot, EvaluationEvidence
from nix_remediation import ActionableError

Rerun = Callable[[EvaluationEvidence], Mapping[str, float]]


class SnapshotChangedError(ActionableError):
    """The data in hand is not the data the recorded run read."""

    code = "ERR_REPRODUCE_SNAPSHOT_CHANGED"


class Reproduction(Contract):
    """A re-run's outcome: each recorded metric it missed, with its gap."""

    run_id: str
    tolerance: float
    differences: dict[str, float]

    @property
    def reproduced(self) -> bool:
        """Every recorded metric was matched within the tolerance."""
        return not self.differences


def reproduce(
    recorded: EvaluationEvidence, snapshot: DataSnapshot, rerun: Rerun, tolerance: float
) -> Reproduction:
    """Re-run a recorded run from its evidence and compare its metrics within tolerance."""
    if tolerance < 0:
        raise ValueError(f"a tolerance cannot be negative: {tolerance}")
    ours = recorded.data_snapshot.model_dump(mode="json")
    theirs = snapshot.model_dump(mode="json")
    changed = sorted(name for name in ours if ours[name] != theirs.get(name))
    if changed:
        named = ", ".join(changed)
        raise SnapshotChangedError(
            f"the data snapshot differs in {named}; nothing was re-run",
            remediation="Restore the recorded snapshot, or record a new run on this one.",
            changed=changed,
        )
    measured = rerun(recorded)
    differences: dict[str, float] = {}
    for metric in recorded.metrics:
        value = measured.get(metric.name)
        gap = float("inf") if value is None else abs(value - metric.value)
        if gap > tolerance:
            differences[metric.name] = gap
    return Reproduction(run_id=recorded.run_id, tolerance=tolerance, differences=differences)
