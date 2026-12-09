# scripts/plan_report.py
"""plan:report -- the newest recorded plan:status observation, read aloud (D.350).

PORTED FROM cs1090a-recsys's plan:report (RS.14).

WHY A RECORD AND NOT A FRESH LOOK. plan:status observes and writes what it saw; a report that
observed again would describe a different moment each run and could contradict the record it
claims to summarise. Reading the record shows exactly what was seen, instantly and offline,
and every earlier record stays beside it.

ONE MOMENT, NOT A MIXTURE. The plan is read at the commit the record was observed at, so a
step added since is not mistaken for part of that moment, and a record whose steps are not the
plan's at its commit is refused rather than half-rendered.

ONE RENDERER. The report is plan_render.render, the function plan:status prints with, so the
two views cannot drift apart, which is how recsys's diverged the first time.

ADAPTED. The moment lives on the record, plan-observation/v1; a record written before it names
none, and is refused with the command that makes a new one.
"""

from __future__ import annotations

import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import JsonValue, NonNegativeInt, ValidationError

from command_outcome import announce
from contract_base import Contract, from_document
from gitenv import git
from plan_models import PlanObservation, ProjectPlan
from plan_render import render
from plan_status import RECORDS
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "plan:report"
SUBJECT = "plan_report"
POLICY = ROOT / "policies" / "runs" / "plan_report"
ENTRYPOINT = "data.runs.plan_report.deny"
PLAN_FILE = "context/plan.toml"

PlanReader = Callable[[str], "ProjectPlan | None"]


class ReportObservation(Contract):
    """plan-report/v1: which record was found, and whether it can be read as one moment."""

    CONTRACT_ID: ClassVar[str] = "plan-report/v1"

    contract: Literal["plan-report/v1"] = "plan-report/v1"
    record: str
    kept: NonNegativeInt
    readable: bool
    plan_matches: bool
    detail: str


def read_plan_at(commit: str, root: Path = ROOT) -> ProjectPlan | None:
    """The plan as it stood at a commit, parsed as plan_files.load parses it; None if absent."""
    shown = git("show", "--end-of-options", f"{commit}:{PLAN_FILE}", cwd=root)
    if shown.returncode != 0:
        return None
    return from_document(ProjectPlan, tomllib.loads(shown.stdout))


def observe(
    records: Path, plan_at: PlanReader
) -> tuple[ReportObservation, PlanObservation | None, ProjectPlan | None]:
    """The newest record, read as one moment: the decision and the plan it was made against."""
    found = sorted(records.glob("*.json")) if records.is_dir() else []
    if not found:
        empty = ReportObservation(record="", kept=0, readable=False, plan_matches=False, detail="")
        return empty, None, None
    newest = found[-1]
    try:
        observed = PlanObservation.model_validate_json(newest.read_text(encoding="utf-8"))
    except ValidationError as error:
        detail = f"not plan-observation/v1 ({error.error_count()} problem(s))"
        unread = ReportObservation(
            record=newest.name, kept=len(found), readable=False, plan_matches=False, detail=detail
        )
        return unread, None, None
    plan = plan_at(observed.commit)
    matches = plan is not None and {s.id for s in plan.steps} == set(observed.status.steps)
    if plan is None:
        detail = f"{PLAN_FILE} could not be read at {observed.commit[:12]}"
    elif not matches:
        detail = (
            f"the record decides {len(observed.status.steps)} step(s); "
            f"the plan at {observed.commit[:12]} has {len(plan.steps)}"
        )
    else:
        detail = ""
    found_one = ReportObservation(
        record=newest.name, kept=len(found), readable=True, plan_matches=matches, detail=detail
    )
    return found_one, observed, plan


def main(records: Path = RECORDS, plan_at: PlanReader = read_plan_at) -> int:
    """Report the newest observation, judged on the spine: the report to stderr, data out."""
    observed, record, plan = observe(records, plan_at)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "plan_report_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    if record is None or plan is None:
        return enforce(announce(COMMAND, decision, "plan_report_refused", observed.detail, {}))
    print(render(plan, record.status), file=sys.stderr)
    done = sum(1 for entry in record.status.steps.values() if entry.state == "done")
    message = (
        f"{done} of {len(record.status.steps)} steps done at {record.commit[:12]}, "
        f"observed {record.observed_at:%Y-%m-%d %H:%M} UTC"
    )
    data: dict[str, JsonValue] = {
        "record": observed.record,
        "kept": observed.kept,
        "ref": record.ref,
        "commit": record.commit,
        "observed_at": record.observed_at.isoformat(),
    }
    return enforce(announce(COMMAND, decision, "plan_reported", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
