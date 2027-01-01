"""Run every gate, report every result, exit nonzero if any failed.

THE PROBLEM THIS REPLACES
`check` was a mise task with depends = [lint, types, test, ...]. mise runs
dependencies in PARALLEL, up to four jobs, with no order among them, and reports
failure as soon as one fails. The observed effect: `test` failed at 1.4s and
`types` never reported at all -- mypy was still running and nobody was listening.

That produces fix-one, re-run, discover-the-next: a treadmill built into the gate
itself. Worse, a task whose result is never printed is indistinguishable from one
that passed, so the gate can quietly under-report what it checked.

WHAT THIS DOES INSTEAD
Runs each gate to completion, captures its output, and prints a summary of ALL
results. Same contract as `pre-commit run --all-files`: one invocation tells the
whole truth. Serial by default, deliberately -- correctness of reporting beats
a few seconds. A gate declared concurrent (D.362) runs beside that sequential lane
instead, because the few seconds became fifteen minutes: every gate still runs to
completion, and every result is still reported.

WHY EACH GATE IS STILL ITS OWN mise TASK
So `mise run lint` works standalone during iteration. This aggregates them; it
does not replace them, and there is no second copy of the list to drift.
"""

from __future__ import annotations

import fcntl
import os
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import ClassVar, Literal, get_args

from pydantic import Field, model_validator

from bounded import Exited, TimedOut, run
from contract_base import Contract
from project_identity import load as load_identity

State = Literal["executed_passed", "executed_failed", "timed_out", "reused"]
# THE TOOLCHAIN A GATE RUNS IN (D.287): nix develop marks its shells with this variable, and
# every task enters one on the laptop and in CI; a FAS mode runs the same tasks in bash.
Toolchain = Literal["nix", "mise"]
NIX_SHELL = "IN_NIX_SHELL"
# THE CI JOBS THE GATES RUN IN (F.138): ci.yml starts one matrix leg per name, each on its own
# runner, and check:ci --job <name> runs that leg's gates. tests/test_gate_markers.py holds the
# matrix equal to JOBS, so no gate is declared into a job no leg runs.
Job = Literal["gate", "spark"]
JOBS: tuple[str, ...] = get_args(Job)
# ONE MACHINE-WIDE LOCK FOR HEAVY GATES (D.525): in the user cache, which every worktree on this
# machine shares; a nix shell gives each terminal its own TMPDIR, so a temporary lock would not.
# Its folder is the declared project name, never a copy of it (D.52).
GATE_LOCK = Path.home() / ".cache" / load_identity().name / "heavy-gates.lock"


class GateSpec(Contract):
    """One gate, declared: its command, whether the hooks run it, and its deadline (D.176, R2)."""

    name: str = Field(min_length=1)
    command: tuple[str, ...] = Field(min_length=1)
    runs_in_hooks: bool
    # FALSE FOR A GATE CI CANNOT RUN (D.322): it needs this machine, such as sibling checkouts.
    runs_in_ci: bool = True
    timeout_seconds: float = Field(gt=0)
    # "nix" only where the Nix toolchain is what the gate judges (D.287); every other gate
    # runs in any toolchain.
    toolchain: Literal["any", "nix"] = "any"
    # TRUE ONLY FOR A SELF-CONTAINED GATE (D.362): it shares no cache or working file with any
    # other gate, so it runs beside the sequential lane, in its own temporary root.
    concurrent: bool = False
    # THE CI JOB THAT RUNS IT (F.138): "spark" only for the spark-marked proofs, whose JVM timed
    # out at 1200 s while it shared one 2-CPU runner with every other gate.
    job: Job = "gate"
    # TRUE FOR A GATE THAT LOADS THE WHOLE SUITE OR A LARGE MODEL (D.525): it runs only while it
    # holds GATE_LOCK, so concurrent worktrees take turns rather than time out against each other.
    heavy: bool = False
    # TRUE FOR A GATE THAT CALLS DATABRICKS (D.128): check confirms the credential before any such
    # gate starts, so a missing login fails once, up front, not inside a gate's own deadline.
    needs_databricks: bool = False


class GateRun(Contract):
    """How one gate ended (R3): executed and passed or failed, timed out, or reused."""

    name: str
    state: State
    duration_seconds: float
    output: str
    provenance: str | None = None

    @model_validator(mode="after")
    def _reuse_names_its_source(self) -> GateRun:
        if (self.state == "reused") != (self.provenance is not None):
            raise ValueError("a reused gate names its provenance, and only a reused gate has one")
        return self

    @property
    def passed(self) -> bool:
        """Only an executed pass or a reused one; a timeout never passes."""
        return self.state in ("executed_passed", "reused")


class GateReport(Contract):
    """gate-report/v1: every gate run of one check, written with --report for a caller (D.178)."""

    CONTRACT_ID: ClassVar[str] = "gate-report/v1"

    contract: Literal["gate-report/v1"] = "gate-report/v1"
    gates: tuple[GateRun, ...]


# ONE LIST, TWO MODES. Each gate declares whether it needs the network.
#
# WHY NOT TWO LISTS: hooks must be fast and must work offline, CI must be
# exhaustive. Writing that as two sets of checks in two places is precisely the
# drift this repo exists to prevent -- add a gate to one, forget the other, and
# the difference is invisible until something ships broken. A flag over a single
# list cannot drift.
#
# Order is presentation order, not dependency order; every selected gate runs
# regardless of whether an earlier one failed.
#
# WHY ONE SERIAL RUNNER RATHER THAN PARALLEL CI JOBS.
# A matrix fanning these into separate jobs would give per-gate check names that
# branch protection could require individually, and failure attribution visible
# from the check list rather than the log. Both are real advantages, and both
# are rejected on one ground: a matrix must ENUMERATE the gates in YAML, making
# ci.yml a second source of truth for this list. That copy goes stale silently,
# which is the drift the whole design avoids -- ci.yml runs `mise run check` and
# restates nothing.
#
# Running everything and reporting everything is also the right choice for a
# QUALITY gate specifically: fail-fast minimises wasted work after a decisive
# failure, while running all checks maximises the diagnostic information from
# one commit. A gate wants the second.
#
# EACH GATE IS A GateSpec (D.176, R2): its command, whether the hooks run it, and a deadline
# sized loosely from its observed runtime, so a hung gate ends as timed_out, never as a pass.
#
# runs_in_hooks=False means "CI only": either it needs the network and valid
# Databricks auth, or it is slow enough that including it would train people to
# bypass the hook. Both make a gate that belongs in CI, where a bypass is caught.
GATES: tuple[GateSpec, ...] = (
    # DONE MEANS OWNED AND EVIDENCED (F.116, GOV-003): runs.definition_of_done over the plan.
    GateSpec(
        name="definition of done",
        command=("uv", "run", "python", "scripts/definition_of_done.py"),
        runs_in_hooks=False,
        timeout_seconds=300.0,
    ),
    # MATERIAL JOINS, ENFORCED (C.19, SRC-008): every material join keeps its declared type,
    # unmatched policy and row rule. CI judges the real declaration; canaries run in the test gate.
    GateSpec(
        name="material joins",
        command=("uv", "run", "python", "scripts/material_joins.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="lint",
        command=("uv", "run", "ruff", "check", "--no-cache", "."),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    GateSpec(
        name="format",
        command=("uv", "run", "ruff", "format", "--check", "."),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # BOTH PLATFORMS, DELIBERATELY. mypy defaults to the OS it runs on and
    # NARROWS sys.platform comparisons, so a Darwin-only branch is invisible to a
    # Linux run and vice versa. This repo is a macOS laptop plus a Linux CI
    # runner; checking one leaves the other branch unverified everywhere.
    GateSpec(
        name="types (darwin)",
        command=("uv", "run", "mypy", "--platform", "darwin", "--cache-dir", ".mypy_cache/darwin"),
        runs_in_hooks=True,
        # D.462: at least twice the slowest run recorded in contracts/gate-runtimes.toml.
        timeout_seconds=900.0,
    ),
    GateSpec(
        name="types (linux)",
        command=("uv", "run", "mypy", "--platform", "linux", "--cache-dir", ".mypy_cache/linux"),
        runs_in_hooks=True,
        # D.462: at least twice the slowest run recorded in contracts/gate-runtimes.toml.
        timeout_seconds=900.0,
    ),
    GateSpec(
        name="test",
        # ACROSS WORKERS, STEALING WORK (D.520): one core held a 387 s suite.
        command=("uv", "run", "pytest", "-q", "-n", "auto", "--dist", "worksteal"),
        runs_in_hooks=True,
        # D.462: at least twice the slowest run recorded in contracts/gate-runtimes.toml.
        timeout_seconds=1500.0,
        concurrent=True,
        heavy=True,
    ),
    # Policy gets the same treatment as the Python: well-formed and tested, then
    # evaluated against the actual repo. Both are offline.
    GateSpec(
        name="policy",
        command=("mise", "run", "check:policy"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    GateSpec(
        name="policy decisions",
        command=("uv", "run", "python", "scripts/evaluate_policies.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # NO PERSON NAMED (D.539). The pre-commit job is the fast path; this entry is the push and CI
    # path, which a --no-verify commit cannot skip.
    GateSpec(
        name="roles",
        command=("mise", "run", "check:roles"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # EVERY CONTRACT GOVERNED (D.611). The pre-commit job is the fast path; this entry is the
    # push and CI path, which a --no-verify commit cannot skip.
    GateSpec(
        name="contract registry",
        command=("mise", "run", "check:contract-registry"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # FULL HISTORY, NOT THE WORKING TREE. A pre-commit hook only ever sees the
    # incoming change, so anything committed before hooks existed -- or pushed
    # with --no-verify -- has never been scanned. This repo already leaked an
    # OAuth secret to a terminal; the credential never reached a commit, but the
    # class of mistake did happen here.
    #
    # betterleaks rather than gitleaks: same author, MIT, drop-in, and gitleaks
    # now receives security patches only. It replaces Shannon entropy with token
    # efficiency scoring, which raises precision substantially -- precision
    # matters as much as recall, because a scanner that cries wolf trains people
    # to bypass it, which is how the gate really fails.
    #
    # --redact keeps any finding out of CI logs, where it would become a second
    # leak in the process of reporting the first.
    # DEBRIS, alongside the secret and PII scans. Those ask what a file
    # CONTAINS; this asks whether a tracked file looks like an accident at all.
    #
    # A zero-byte `nix_contract` -- a mistyped shell redirect -- was swept into
    # a commit by `git add -A` and no gate saw it. Offline and instant, so it
    # belongs in the hooks where the mistake is made.
    GateSpec(
        name="repo hygiene",
        command=("uv", "run", "python", "scripts/check_repo_hygiene.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    GateSpec(
        name="secrets (history)",
        command=("betterleaks", "git", "--redact", "--no-banner"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # THE WORKFLOW'S OWN CLAIMS, ENFORCED (D.84). ci.yml pins every action to a commit
    # SHA and grants the token contents: read; zizmor sat in the devShell and no gate
    # ran it, so nothing stopped an edit from making either claim false. PEDANTIC,
    # OBSERVED: the default persona suppressed a write-all probe ("3 suppressed"),
    # pedantic flagged it, and this repository's workflows are clean under it.
    # Offline and sub-second, so the hooks run it too.
    GateSpec(
        name="workflows",
        command=("uv", "run", "python", "scripts/workflow_audit.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # SECURITY MATRIX, ENFORCED (D.63): SEC-001's pair asked of the committed matrix and grants,
    # so a grant no role declares cannot merge. Offline and quick; CI runs it too.
    GateSpec(
        name="security matrix",
        command=("uv", "run", "python", "scripts/authorization_matrix.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    # SOURCE APPROVAL, ENFORCED (F.103): C.16's pair asked of every path this branch changes, so
    # ingestion code for an unapproved source cannot merge. Offline and quick; CI runs it too.
    # EXPECTED COVERAGE, ENFORCED (step, B.34): a frozen, versioned profile built once from the
    # training period, changed only by a reviewed PR, recomputing the past to 0 rows (COV-001).
    # SNAPSHOT MANIFEST, ENFORCED (F.30, INT-004): one manifest per batch, read by version; a
    # stale snapshot is never published. Offline and quick; CI runs it too.
    GateSpec(
        name="course submission",
        command=("uv", "run", "python", "scripts/course_submission.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="snapshot manifest",
        command=("uv", "run", "python", "scripts/snapshot_manifest.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="availability cutoffs",
        command=("uv", "run", "python", "scripts/availability_cutoffs.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="as-of features",
        command=("uv", "run", "python", "scripts/as_of_features.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="forecast eligibility",
        command=("uv", "run", "python", "scripts/forecast_eligibility.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # ADMISSION COMPLETENESS, ENFORCED (B.33, ING-008): one frozen listing per run; an
    # admission-incomplete batch is never published. Offline and quick; CI runs it too.
    GateSpec(
        name="admission completeness",
        command=("uv", "run", "python", "scripts/admission_completeness.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="numbered materialization",
        command=("uv", "run", "python", "scripts/numbered_materialization.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # ASK GENIE, GATED (D.13): report_published only, every benchmark graded on its SQL answer.
    GateSpec(
        name="genie benchmarks",
        command=("uv", "run", "python", "scripts/genie_benchmarks.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # THE PLATFORM'S GATES, PORTED (F.104): each declared held in contracts/enforcement-points.toml.
    GateSpec(
        name="end of options",
        command=("uv", "run", "python", "scripts/end_of_options_audit.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="git spawns",
        command=("uv", "run", "python", "scripts/git_spawn_audit.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="lineage audit",
        command=("uv", "run", "python", "scripts/lineage_audit.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="grader handoff",
        command=("uv", "run", "python", "scripts/grader_handoff.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="contracts gate",
        command=("uv", "run", "python", "scripts/contracts_gate.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="bundle names",
        command=("uv", "run", "python", "scripts/bundle_names.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # EVERY ENVELOPE NAMES A RUNNABLE COMMAND (F.167): runs.gate_command_names.
    GateSpec(
        name="gate command names",
        command=("uv", "run", "python", "scripts/gate_command_names.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # EVERY COURSE REQUIREMENT IS GATED BY WHAT PROVES IT (F.278): runs.requirements_matrix.
    GateSpec(
        name="requirements matrix",
        command=("uv", "run", "python", "scripts/requirements_matrix.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # EVERY RUBRIC LINE IS JUDGED IN A DECLARED STATE (F.118, GOV-005): runs.rubric_acceptance.
    GateSpec(
        name="rubric acceptance",
        command=("uv", "run", "python", "scripts/rubric_acceptance.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # A REGISTERED RUN IS REPRODUCIBLE (E.14, ML-004): runs.model_reproducibility.
    GateSpec(
        name="model reproducibility",
        command=("uv", "run", "python", "scripts/model_reproducibility.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # ONE FORECAST PER TARGET HOUR, BOUND TO THE CHAMPION (E.16, ML-006): runs.scoring_binding.
    GateSpec(
        name="scoring binding",
        command=("uv", "run", "python", "scripts/scoring_binding.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # EVERY ACTUAL AND EVERY FORECAST IS REPORTED (B.41, PUB-001): runs.report_grain.
    GateSpec(
        name="report grain",
        command=("uv", "run", "python", "scripts/report_grain.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # THE FIRST ACCEPTED FORECAST IS KEPT (E.17, ML-007): runs.forecast_acceptance.
    GateSpec(
        name="forecast acceptance",
        command=("uv", "run", "python", "scripts/forecast_acceptance.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # ONLY MATCHED PAIRS ARE SCORED (E.18, ML-008): runs.matched_evaluation.
    GateSpec(
        name="matched evaluation",
        command=("uv", "run", "python", "scripts/matched_evaluation.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # A CHALLENGER WINS ONLY ON VALIDATION EVIDENCE (E.15, ML-005): runs.model_promotion.
    GateSpec(
        name="model promotion",
        command=("uv", "run", "python", "scripts/model_promotion.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # SPLIT BY TIME, BEATEN BY A SEASONAL NAIVE BASELINE (E.13, ML-003): runs.temporal_split.
    GateSpec(
        name="temporal split",
        command=("uv", "run", "python", "scripts/temporal_split.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # A BOUNDED, LABELLED FORECAST BACKTEST (F.294): runs.backtest.
    GateSpec(
        name="backtest",
        command=("uv", "run", "python", "scripts/backtest_gate.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="load bearing tally",
        command=("uv", "run", "python", "scripts/load_bearing_tally.py"),
        runs_in_hooks=False,
        # A CHANGED MUTATION SPEC RUNS IN IT (F.128): each killer alone, up to mutation_check's
        # 900 s a run, so the deadline covers a spec's runs, not only the count.
        timeout_seconds=1800.0,
    ),
    GateSpec(
        name="obligation plan",
        command=("uv", "run", "python", "scripts/obligation_plan.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="load-bearing order",
        command=("uv", "run", "python", "scripts/load_bearing_order.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="onboarding",
        command=("uv", "run", "python", "scripts/onboarding.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # THE COORDINATOR AND EVERY ROLE ARE RECORDED (G.4): runs.group over contracts/group.toml.
    GateSpec(
        name="group record",
        command=("uv", "run", "python", "scripts/group_record.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # RECORD IDENTITY, ENFORCED (B.21, ING-004): one id per record from bronze on, rescued data
    # stops its batch, a violation is one keyed row. Offline and quick; CI runs it too.
    GateSpec(
        name="record identity",
        command=("uv", "run", "python", "scripts/record_identity.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # VIOLATION QUARANTINE, ENFORCED (B.26, SLV-002): one keyed violation row per record and
    # rule; a replay changes nothing. Offline and quick; CI runs it too.
    GateSpec(
        name="violation quarantine",
        command=("uv", "run", "python", "scripts/violation_quarantine.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="record dispositions",
        command=("uv", "run", "python", "scripts/record_dispositions.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="correction winner",
        command=("uv", "run", "python", "scripts/correction_winner.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="architecture diagram",
        command=("uv", "run", "python", "scripts/architecture_diagram.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="canonical grain",
        command=("uv", "run", "python", "scripts/canonical_grain.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="merge correctness",
        command=("uv", "run", "python", "scripts/merge_correctness.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # THE EXTENDED PRODUCT ADDS A TABLE, NEVER ALTERS ONE (B.39, GLD-004): runs.extended_gold.
    GateSpec(
        name="extended gold",
        command=("uv", "run", "python", "scripts/extended_gold.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # PRICES ARE NON-ADDITIVE (B.38, GLD-003): runs.price_policy over contracts/price-policy.toml.
    GateSpec(
        name="price policy",
        command=("uv", "run", "python", "scripts/price_policy.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # QUALITY ROUTING, ENFORCED (B.25, SLV-001): one disposition per rule, a backstop that fails
    # the job on an escaped row. Offline and quick; CI runs it too.
    GateSpec(
        name="quality routing",
        command=("uv", "run", "python", "scripts/quality_routing.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="expected coverage",
        command=("uv", "run", "python", "scripts/expected_coverage.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="source approval",
        command=("uv", "run", "python", "scripts/source_approval_gate.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    # NO MEMBER NAMED (A.25): every tracked file asked of runs.no_names against a denylist held
    # only as a CI secret and an untracked local file; CI without the denylist fails closed.
    GateSpec(
        name="names",
        command=("uv", "run", "python", "scripts/no_names.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    # GOLD SURVIVES RE-RUNS AND REPLAYS (B.40, GLD-005): runs.gold_robustness over its declaration.
    GateSpec(
        name="gold robustness",
        command=("uv", "run", "python", "scripts/gold_robustness.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="exec ratchet",
        command=("uv", "run", "python", "scripts/safe_exec.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="assertions",
        command=("uv", "run", "python", "scripts/assertion_audit.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # REGIONAL MATRIX, ENFORCED (D.64): SEC-004's pair asked of the committed matrix, so a
    # required case left undeclared cannot merge. Offline and quick; CI runs it too.
    GateSpec(
        name="regional matrix",
        command=("uv", "run", "python", "scripts/regional_matrix.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    # EVIDENCE HOLDS OBSERVATIONS ONLY (D.142). Offline and sub-second, so the hooks run it.
    GateSpec(
        name="evidence",
        command=("uv", "run", "python", "scripts/evidence_audit.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # IDENTITY SMOKE, ENFORCED (D.65): INT-007's pair asked of the committed identities, so an
    # identity with no probe, or one beyond the matrix, cannot merge. CI runs it too.
    GateSpec(
        name="refresh verdict",
        command=("uv", "run", "python", "scripts/refresh_verdict.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="viewer ids",
        command=("uv", "run", "python", "scripts/viewer_ids.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="identity smoke",
        command=("uv", "run", "python", "scripts/identity_smoke.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    # THE MODEL RATCHET (D.147): a new direct BaseModel subclass, or a stale entry, fails.
    GateSpec(
        name="models",
        command=("uv", "run", "python", "scripts/model_audit.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # ENVIRONMENT PORTABILITY, ENFORCED (F.105): INT-006's pair asked of the bundle, so an
    # undeclared target or a hardcoded host or path cannot merge. CI runs it too.
    GateSpec(
        name="daily completeness",
        command=("uv", "run", "python", "scripts/daily_completeness.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="environment portability",
        command=("uv", "run", "python", "scripts/environment_portability.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    # EXEMPTIONS LAPSE (D.174, R55.4): an expired one, or one naming a path that is gone, fails.
    GateSpec(
        name="exemptions",
        command=("uv", "run", "python", "scripts/exemptions.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # README, ENFORCED (A.11): README.md is its render from the contracts, so a hand edit, or a
    # contract changed without re-rendering, cannot merge. Offline and quick; CI runs it too.
    GateSpec(
        name="readme",
        command=("uv", "run", "python", "scripts/readme_render.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    # JOB DAG, ENFORCED (F.107): INT-003's pair asked of the committed DAG and job, so a task
    # wired differently from the declared DAG cannot merge. Offline and quick; CI runs it too.
    # DR RECONSTRUCTION, ENFORCED (step, F.37): a recovery is named EXACT or FUNCTIONAL by its
    # checks and rebuilt outside production. CI judges the real declaration; its canaries run in
    # the test gate.
    GateSpec(
        name="dr reconstruction",
        command=("uv", "run", "python", "scripts/dr_reconstruction.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="job dag",
        command=("uv", "run", "python", "scripts/job_dag.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    # RUN BUDGET, ENFORCED (F.29): OPS-002's pair asked of the committed budget and job, so a job
    # or task whose timeout, retry or alert path differs from the declared budget cannot merge.
    # SECURITY RUBRIC, ENFORCED (step, D.22): the rubric claims the verdict its six properties
    # give, over the tested groups and two users. CI judges the real declaration; its canaries
    # run in the test gate.
    # FIRST PUBLICATION, ENFORCED (step, D.18): report_published is created empty with its filter
    # bound, checked before any grant, probed at 0 rows, and starts NOT_PROBED (SEC-003).
    GateSpec(
        name="first publication",
        command=("uv", "run", "python", "scripts/first_publication.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="security rubric",
        command=("uv", "run", "python", "scripts/security_rubric.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="run budget",
        command=("uv", "run", "python", "scripts/run_budget.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    # TRIGGER TIMING, ENFORCED (F.28): OPS-001's pair asked of the committed timing and job,
    # so a schedule, zone, pause, concurrency or queue that differs from it cannot merge.
    # DASHBOARD PUBLISH, ENFORCED (step, D.27): individual data permissions, a bounded viewer
    # cache, a job-identity refresh and a freshness tile. CI judges the real declaration; its
    # canaries run in the test gate.
    # REFRESH RUNS, ENFORCED (step, D.28): three unattended PERIODIC runs prove the daily refresh,
    # the dashboard task runs last, and a failure keeps the last good batch (BI-004).
    GateSpec(
        name="refresh runs",
        command=("uv", "run", "python", "scripts/refresh_runs.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="dashboard publish",
        command=("uv", "run", "python", "scripts/dashboard_publish.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # RUN COORDINATION, ENFORCED (step, F.34): 1 concurrent run per job plus queueing, heavy runs
    # by 20:30 ET, DELAYED and QUOTA_BLOCKED reported, priority never preemption (INT-008).
    GateSpec(
        name="run coordination",
        command=("uv", "run", "python", "scripts/run_coordination.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="trigger timing",
        command=("uv", "run", "python", "scripts/trigger_timing.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    # INLINE SUPPRESSIONS ARE PERMISSIONS (D.219, R55.4): one with no live exemption fails.
    # PARSER PARITY, ENFORCED (step, B.22): the Python and Spark parsers agree on every typed row
    # of the shared fixture under one supported dialect. CI judges the real record; its canaries
    # run in the test gate.
    GateSpec(
        name="parser parity",
        command=("uv", "run", "python", "scripts/parser_parity.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="suppressions",
        command=("uv", "run", "python", "scripts/suppression_audit.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # WALKING SKELETON, ENFORCED (F.108): INT-001's pair asked of the committed checks, so a
    # dropped or ungoverned skeleton check cannot merge. Offline and quick; CI runs it too.
    GateSpec(
        name="walking skeleton",
        command=("uv", "run", "python", "scripts/skeleton_gate.py"),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    # ONE REGISTRY OF PROBLEM CODES (D.177, R60): unregistered, repurposed or prose fails.
    # BRONZE CONTRACT, ENFORCED (step, B.23): bronze is append-only, PERMISSIVE with a rescue
    # column, fails on new columns, reads the monitored Volume and refuses rescued data. CI judges
    # the real declaration; its canaries run in the test gate.
    GateSpec(
        name="bronze contract",
        command=("uv", "run", "python", "scripts/bronze_contract.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="problems",
        command=("uv", "run", "python", "scripts/problem_codes.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # TEST WEAKENING, ENFORCED (F.110): GOV-002's pair asked of the range since origin/develop,
    # judged by the base's policy, so a silently weakened test cannot merge. CI runs it too.
    GateSpec(
        name="test weakening",
        command=("uv", "run", "python", "scripts/weakening.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # EVERY VERSIONED CONTRACT'S SCHEMA IS COMMITTED (D.147): a stale one, or a break under
    # the same identifiers, fails. Offline and quick, so the hooks run it.
    # STORAGE LAYOUT, ENFORCED (step, B.24): staging, monitored and checkpoint paths are exclusive
    # to the pipeline and tests use the CI catalog. CI judges the real declaration; its canaries
    # run in the test gate.
    # INCREMENTAL STREAMS, ENFORCED (step, B.28): seven availableNow streams, one checkpoint each,
    # writing by MERGE in foreachBatch, proven five ways (SLV-004).
    GateSpec(
        name="incremental streams",
        command=("uv", "run", "python", "scripts/incremental_streams.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="stream offsets",
        command=("uv", "run", "python", "scripts/stream_offsets.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="benchmark correctness",
        command=("uv", "run", "python", "scripts/benchmark_correctness.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="current state conservation",
        command=("uv", "run", "python", "scripts/current_state_conservation.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="batch outcomes",
        command=("uv", "run", "python", "scripts/batch_outcomes.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="storage layout",
        command=("uv", "run", "python", "scripts/storage_layout.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="mutation anchors",
        command=("uv", "run", "python", "scripts/mutation_anchors.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # SCHEMA MIGRATION, ENFORCED (step, B.32): a schema change only adds a nullable column and
    # survives a crash between ALTER TABLE and the new reader's deploy (SLV-007).
    GateSpec(
        name="schema migration",
        command=("uv", "run", "python", "scripts/schema_migration.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="freeze exception",
        command=("uv", "run", "python", "scripts/freeze_exception.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # THE CODE FREEZE, BY AUTHOR (F.182): while it holds, only the releaser or the README bot.
    GateSpec(
        name="freeze author",
        command=("uv", "run", "python", "scripts/freeze_author.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="schemas",
        command=("uv", "run", "python", "scripts/schema_audit.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # EVERY AUTHORED FILE OPENS WITH ITS OWN PATH (D.351): derived from what git lists, the
    # past on a baseline that only shrinks. Offline and quick, so the hooks run it.
    # FILTER REPLACEMENT, ENFORCED (step, D.25): replacing the row-filter function keeps its owner,
    # grants, tables and rows. CI judges the real record; its canaries run in the test gate.
    GateSpec(
        name="filter replacement",
        command=("uv", "run", "python", "scripts/filter_replacement.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="headers",
        command=("uv", "run", "python", "scripts/policy_headers.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # THE CONFIGURATION STILL SAYS WHAT IS DECLARED (D.341): ruff's selection, no global ignore
    # or exclusion, mypy strict with its flags and error codes. Offline and quick.
    GateSpec(
        name="config policy",
        command=("uv", "run", "python", "scripts/config_policy.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
    ),
    # DECLARED TRAILERS ON EVERY COMMIT THE BRANCH ADDS (D.540). commit-msg judges a message
    # as it is written; rebase, cherry-pick and --no-verify skip that hook, so the range the
    # branch adds is judged again at pre-push and in CI. Offline and quick.
    GateSpec(
        name="declared trailers",
        command=(
            "uv",
            "run",
            "python",
            "scripts/commit_message.py",
            "--range",
            "origin/develop..HEAD",
        ),
        runs_in_hooks=True,
        timeout_seconds=120.0,
    ),
    # PII BY CONTENT, alongside the secret scan and the structural checks.
    # .gitignore filters by format and test_no_data_in_repo filters by path;
    # both are proxies. This reads what is in the file.
    #
    # Pattern-based recognizers only -- no PERSON. An earlier version enabled it
    # and reported 75 findings of which ~70 were `ruff`, `Darwin` and `dict[str`:
    # NER trained on prose reads capitalised identifiers in source as names.
    # Presidio's own guidance is to remove recognizers the data does not need.
    # MARKED AS "NETWORK" THOUGH IT MAKES NO NETWORK CALL.
    #
    # The flag really means "too expensive or too dependent for a git hook", and
    # this is the first gate that is slow rather than remote. Loading spaCy takes
    # ~16s, which took the pre-push gate from 4.5s to 20.8s -- a 4x cost on the
    # hook that runs most often.
    #
    # That matters more than it sounds: a slow hook is one people bypass with
    # --no-verify, and a bypassed hook catches nothing. The same reasoning put
    # the Databricks checks in CI. Renaming the flag would be honest and is
    # deferred deliberately -- it appears in three files and this is not the
    # branch for it.
    # FILE IDENTITY, ENFORCED (step, B.17): a payload is content-addressed, an alias adds no
    # rows, changed bytes at a known path are rejected, and nothing is overwritten (ING-001).
    GateSpec(
        name="admission validation",
        command=("uv", "run", "python", "scripts/admission_validation.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # REPORT SNAPSHOT, ENFORCED (B.42, PUB-002): report_published holds one committed batch,
    # verified before the commit, under one publication_id equal to its batch_id.
    GateSpec(
        name="report snapshot",
        command=("uv", "run", "python", "scripts/report_snapshot.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # STAGING VALIDATION, ENFORCED (B.43, PUB-003): a staging attempt is published only on an
    # all-true verdict row bound to its manifest, fingerprints and security hash.
    GateSpec(
        name="staging validation",
        command=("uv", "run", "python", "scripts/staging_validation.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # DASHBOARD DATASETS, ENFORCED (D.19, BI-001): every dataset reads only report_published
    # through saved, parameterized SQL, and the dashboard has exactly six named charts.
    GateSpec(
        name="dashboard datasets",
        command=("uv", "run", "python", "scripts/dashboard_datasets.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # ROW STATUSES, ENFORCED (D.26, BI-002): every report_published row is MATCHED,
    # PENDING_ACTUAL or NO_FORECAST, and its error is computed only on MATCHED rows.
    GateSpec(
        name="row statuses",
        command=("uv", "run", "python", "scripts/row_statuses.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="integration deadline",
        command=("uv", "run", "python", "scripts/integration_deadline.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="file identity",
        command=("uv", "run", "python", "scripts/file_identity.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="new insight",
        command=("uv", "run", "python", "scripts/new_insight.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="idempotency",
        command=("uv", "run", "python", "scripts/idempotency.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="pii",
        command=("uv", "run", "python", "scripts/check_pii.py"),
        runs_in_hooks=False,
        timeout_seconds=600.0,
        concurrent=True,
        heavy=True,
    ),
    # SOURCE LIFECYCLE, ENFORCED (step, B.16): every Enefit source holds one approval record,
    # and APPROVED carries its committed profile and approved schema hash (ING-010).
    GateSpec(
        name="result equivalence",
        command=("uv", "run", "python", "scripts/result_equivalence.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="source lifecycle",
        command=("uv", "run", "python", "scripts/source_lifecycle.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # NETWORK + DATABRICKS AUTH. Excluded from hooks deliberately: a pre-commit
    # that needs a live workspace blocks legitimate offline work, and a local
    # commit cannot invalidate server-side state anyway. More importantly, a hook
    # that fails on a plane is a hook people bypass with --no-verify, and a
    # bypassed hook catches nothing. CI is where these run.
    # Needs the bundle, so it needs the network.
    # DAILY DEADLINE, ENFORCED (step, F.33): the daily job's timeout ends by its 11 PM ET
    # publication deadline, and every run status the deadline names is declared (OPS-003).
    GateSpec(
        name="security hold",
        command=("uv", "run", "python", "scripts/security_hold.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="probe identity",
        command=("uv", "run", "python", "scripts/probe_identity.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="publish ledger",
        command=("uv", "run", "python", "scripts/publish_ledger.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="query commitment",
        command=("uv", "run", "python", "scripts/query_commitment.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="shared evidence",
        command=("uv", "run", "python", "scripts/shared_evidence.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="atomic publish",
        command=("uv", "run", "python", "scripts/atomic_publish.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="daily deadline",
        command=("uv", "run", "python", "scripts/daily_deadline.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # RETRY RECOVERY, ENFORCED (step, F.35): failures are injected before and after every write
    # and repair to a clean run; retries verify, never trust the state row. CI judges the real
    # record; its canaries run in the test gate.
    GateSpec(
        name="retry recovery",
        command=("uv", "run", "python", "scripts/retry_recovery.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # MODEL RECONSTRUCTION, ENFORCED (step, F.38): a rebuilt model is NUMERICALLY EQUIVALENT
    # only on the same commit and seed, within 0.5% MAE and 1e-6 per prediction (OPS-007).
    GateSpec(
        name="model reconstruction",
        command=("uv", "run", "python", "scripts/model_reconstruction.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="fixtures",
        command=("uv", "run", "python", "scripts/update_fixtures.py", "--check"),
        runs_in_hooks=False,
        timeout_seconds=600.0,
    ),
    # RECOVERY OBJECTIVES, ENFORCED (step, F.39): RPO one daily batch, RTO 4 hours from an empty
    # namespace, every step timed, a skipped or reused step labelled PARTIAL RECOVERY (OPS-008).
    GateSpec(
        name="recovery objectives",
        command=("uv", "run", "python", "scripts/recovery_objectives.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # The integration-marked tests, deselected from the hermetic `test` gate.
    GateSpec(
        name="test (integration)",
        command=("uv", "run", "pytest", "-m", "integration", "-n", "auto", "--dist", "worksteal"),
        runs_in_hooks=False,
        timeout_seconds=1200.0,
        concurrent=True,
        heavy=True,
    ),
    # THE SPARK-MARKED PROOFS (F.138), deselected from `test` because each module starts a local
    # Spark session with Delta tables. Without this gate the bronze, silver, gold, quality and
    # coverage proofs named in done_when entries pass every release gate by never executing.
    GateSpec(
        name="test (spark)",
        command=("uv", "run", "pytest", "-n", "auto", "--dist", "worksteal", "-m", "spark"),
        runs_in_hooks=False,
        timeout_seconds=1200.0,
        concurrent=True,
        job="spark",
    ),
    GateSpec(
        name="prereqs",
        command=("uv", "run", "python", "scripts/check_prereqs.py"),
        runs_in_hooks=False,
        timeout_seconds=300.0,
    ),
    # THE MACHINE ITSELF, judged by policies/machine/nix.
    #
    # NOT ci_only, AND THE FIRST ATTEMPT HAD THIS BACKWARDS. ci_only means
    # "skipped in hooks, run in CI" -- so marking it true ran the check ONLY on
    # the runner, which has no Nix, and never on the developer machine it
    # exists to judge. CI failed with observe_error, correctly.
    #
    # This gate is about the LOCAL toolchain. A CI runner needs Nix only once
    # flake.nix exists and the build depends on it; until then, checking the
    # runner's Nix is checking nothing anyone uses.
    #
    # It exits 1 on a policy-denied machine and 2 when the contract cannot be
    # evaluated at all, so the aggregator's returncode != 0 test covers both.
    GateSpec(
        name="nix contract",
        command=("uv", "run", "python", "scripts/nix_contract.py"),
        runs_in_hooks=True,
        timeout_seconds=300.0,
        toolchain="nix",
    ),
    # THE FLAKE EVALUATES ON EVERY PLATFORM, not just the one running the gate.
    #
    # nix:flake-check existed as a task and no gate ran it -- the
    # built-and-not-wired shape this session keeps removing. A flake that stops
    # evaluating is a toolchain nobody can install.
    #
    # ci_only BECAUSE CI NOW HAS NIX. The first draft of this line said
    # ci_only=True with a comment claiming it matched the contract, which is
    # ci_only=FALSE precisely because the runner had none -- the same backwards
    # flag that cost two CI failures earlier. Installing Nix on the runner is
    # what makes True correct here rather than a third repeat.
    #
    # --no-build proves every package NAME resolves on all four platforms in
    # seconds. It does NOT prove they build: an unfree licence passed four
    # green platforms and failed on the first real `nix develop`.
    GateSpec(
        name="nix flake",
        command=("nix", "flake", "check", "--no-build", "--all-systems"),
        runs_in_hooks=False,
        timeout_seconds=600.0,
        toolchain="nix",
    ),
    # THE HUB HOLDS EVERY SIBLING CAPABILITY FIRST (D.322). Offline, so the pre-push hook and pr's
    # snapshot both run it; CI has no sibling checkout, so it is skipped there by declaration.
    GateSpec(
        name="siblings accounted",
        command=("uv", "run", "python", "scripts/centralization_survey.py"),
        runs_in_hooks=True,
        runs_in_ci=False,
        timeout_seconds=120,
    ),
    # WHILE A SIBLING CAPABILITY IS OPEN, ONLY A PORT MAY LAND (D.380). It asks GitHub what has
    # merged, so it is CI and full mode only; a project declaring no siblings passes unread.
    GateSpec(
        name="parity",
        command=("uv", "run", "python", "scripts/parity_gate.py"),
        runs_in_hooks=False,
        timeout_seconds=120,
    ),
    # TIME IDENTITY, ENFORCED (C.17, SRC-009): every declared change day keeps the hours
    # Europe/Tallinn counts. CI judges the real declaration; its canaries run in the test gate.
    GateSpec(
        name="time identity",
        command=("uv", "run", "python", "scripts/time_identity.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="env-parity",
        command=("uv", "run", "python", "scripts/check_env_parity.py"),
        runs_in_hooks=False,
        timeout_seconds=300.0,
    ),
    # SOURCE EVIDENCE, ENFORCED (C.18, SRC-010): every admitted source has its whole evidence
    # chain. CI judges the real declaration; its canaries run in the test gate.
    GateSpec(
        name="source evidence",
        command=("uv", "run", "python", "scripts/source_evidence.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    # THE LOCKFILE AGAINST THE KNOWN VULNERABILITIES (D.356). osv-scanner sat in the flake with
    # no gate running it -- the built-and-not-wired shape again. Online, so never in a hook. It
    # judges uv.lock, not Nix, and both toolchains carry the scanner (mise.ood.toml pins it for
    # FAS OnDemand), so it runs in either.
    GateSpec(
        name="deps",
        command=("uv", "run", "python", "scripts/check_deps.py"),
        runs_in_hooks=False,
        timeout_seconds=300.0,
    ),
    # ROW FILTER, ENFORCED (D.17, SEC-002): the published report keeps its approved county row
    # filter. CI judges the real declaration; its canaries run in the test gate.
    GateSpec(
        name="rollback distinction",
        command=("uv", "run", "python", "scripts/rollback_distinction.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="candidate listing",
        command=("uv", "run", "python", "scripts/candidate_listing.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
    GateSpec(
        name="row filter",
        command=("uv", "run", "python", "scripts/row_filter.py"),
        runs_in_hooks=False,
        timeout_seconds=120.0,
    ),
)


def current_toolchain(environ: Mapping[str, str]) -> Toolchain:
    """Nix inside nix develop, as on the laptop and in CI; mise in a FAS mode's bash (D.287)."""
    return "nix" if environ.get(NIX_SHELL) else "mise"


def selected(
    specs: tuple[GateSpec, ...],
    *,
    hooks: bool,
    also: tuple[str, ...] = (),
    ci: bool = False,
    toolchain: Toolchain | None = None,
    job: str | None = None,
) -> tuple[GateSpec, ...]:
    """The hooks' gates or all, any named (D.234), less what the toolchain cannot run (D.287)."""
    available = current_toolchain(os.environ) if toolchain is None else toolchain
    chosen = (spec for spec in specs if spec.runs_in_hooks or not hooks or spec.name in also)
    # A FULL CHECK HERE RUNS WHAT ONLY THIS MACHINE CAN (D.293); --ci drops it for CI's runner.
    chosen = (spec for spec in chosen if hooks or not ci or spec.runs_in_ci or spec.name in also)
    # ONE CI LEG'S GATES WHEN A JOB IS NAMED (F.138); every gate otherwise.
    chosen = (spec for spec in chosen if job is None or spec.job == job)
    return tuple(spec for spec in chosen if spec.toolchain in ("any", available))


def _also(argv: list[str]) -> tuple[str, ...]:
    """Each gate named after --also: one the hooks skip, run here as well (D.234)."""
    return tuple(argv[at + 1] for at, word in enumerate(argv[:-1]) if word == "--also")


def _job(argv: list[str]) -> str | None:
    """--job <name>: only the gates one CI leg runs (F.138); absent, every gate."""
    if "--job" not in argv[:-1]:
        return None
    return argv[argv.index("--job") + 1]


@contextmanager
def _heavy_turn(spec: GateSpec) -> Iterator[None]:
    """A heavy gate's turn on this machine, waited for before its deadline starts (D.525)."""
    if not spec.heavy:
        yield
        return
    GATE_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with GATE_LOCK.open("a", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def run_gate(spec: GateSpec, env: Mapping[str, str] | None = None) -> GateRun:
    """Run one gate under its own deadline; a timeout is its own state, never a pass (R2, R3)."""
    # A TURN'S WAIT NEVER SPENDS THE DEADLINE (D.525): its clock starts once the turn is held.
    with _heavy_turn(spec):
        started = time.monotonic()
        result = run(list(spec.command), deadline=spec.timeout_seconds, cwd=Path.cwd(), env=env)
    ended = result.termination
    if isinstance(ended, TimedOut):
        state: State = "timed_out"
    elif isinstance(ended, Exited) and ended.code == 0:
        state = "executed_passed"
    else:
        state = "executed_failed"
    return GateRun(
        name=spec.name,
        state=state,
        duration_seconds=round(time.monotonic() - started, 3),
        output=(result.stdout + result.stderr).strip(),
    )


def gate_line(ran: GateRun, timeout: float | None = None) -> str:
    """One gate's result and its time, so the slowest gate shows without a report (D.362)."""
    late = f" (timed out after {timeout:g}s)" if ran.state == "timed_out" and timeout else ""
    return f"{'PASS' if ran.passed else 'FAIL'}  {ran.name} ({ran.duration_seconds:.1f}s){late}"


def _reported(spec: GateSpec) -> GateRun:
    """Run one gate and print its line as it ends.

    CONCURRENT PYTEST RUNS MUST NOT SHARE A BASE TEMPORARY DIRECTORY: pytest numbers and prunes
    its sessions under one root, so each concurrent gate is given its own, removed after it.
    """
    if spec.concurrent:
        with tempfile.TemporaryDirectory(prefix="gate-") as root:
            ran = run_gate(spec, {**os.environ, "PYTEST_DEBUG_TEMPROOT": root})
    else:
        ran = run_gate(spec)
    print(gate_line(ran, spec.timeout_seconds), flush=True)
    return ran


def _lane(specs: list[GateSpec]) -> list[GateRun]:
    return [_reported(spec) for spec in specs]


def run_gates(specs: tuple[GateSpec, ...], *, workers: int) -> tuple[GateRun, ...]:
    """Every gate runs to completion: concurrent ones beside one sequential lane (D.362).

    Nothing is cancelled when a gate fails, and the runs come back in declared order.
    """
    lane = [(index, spec) for index, spec in enumerate(specs) if not spec.concurrent]
    apart = [(index, spec) for index, spec in enumerate(specs) if spec.concurrent]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        lane_runs = pool.submit(_lane, [spec for _, spec in lane])
        futures = [(index, pool.submit(_reported, spec)) for index, spec in apart]
        runs = dict(zip((index for index, _ in lane), lane_runs.result(), strict=True))
        runs.update((index, future.result()) for index, future in futures)
    return tuple(runs[index] for index in range(len(specs)))


def _report_refusal(report: Path) -> str | None:
    """A report that cannot be written is found before the first gate, not after the last."""
    try:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.touch()
    except OSError as failure:
        return f"--report {report}: {failure}"
    return None


def _report_path(argv: list[str]) -> Path | None:
    """--report <path>: where the typed runs are written, beside the printed summary."""
    if "--report" not in argv[:-1]:
        return None
    return Path(argv[argv.index("--report") + 1])


def credential_confirmed() -> bool:
    """Whether the Databricks CLI proves an identity now: the one call every such gate needs."""
    from databricks_cli import call
    from library_errors import ToolFailedError

    try:
        call("current-user", "me")
    except ToolFailedError:
        return False
    return True


def run_check(argv: list[str], specs: tuple[GateSpec, ...]) -> int:
    """Run the selected gates, the report's path proven writable before the first one."""
    offline = "--offline" in argv
    ci = "--ci" in argv
    also = _also(argv)
    job = _job(argv)
    if job is not None and job not in JOBS:
        named = ", ".join(JOBS)
        print(f"refusing to run the gates: --job {job} is not one of {named}", file=sys.stderr)
        return 2
    toolchain = current_toolchain(os.environ)
    gates = selected(specs, hooks=offline, ci=ci, also=also, toolchain=toolchain, job=job)
    outside = [spec.name for spec in specs if spec.toolchain not in ("any", toolchain)]
    if outside:
        print(f"{toolchain} toolchain: skipping {', '.join(outside)}\n")

    if offline:
        skipped = [spec.name for spec in specs if not spec.runs_in_hooks and spec.name not in also]
        print(f"offline mode: skipping {', '.join(skipped)}\n")
    elif ci:
        local = [spec.name for spec in specs if not spec.runs_in_ci and spec.name not in also]
        if local:
            print(f"ci mode: skipping {', '.join(local)}, which need this machine\n")

    report = _report_path(argv)
    if report is not None:
        refusal = _report_refusal(report)
        if refusal is not None:
            print(f"refusing to run the gates: {refusal}", file=sys.stderr)
            return 2

    needing = [spec.name for spec in gates if spec.needs_databricks]
    if needing and not offline and not credential_confirmed():
        print(
            f"refusing to run {', '.join(needing)}: no Databricks credential is confirmed; "
            "run databricks auth login, then check again",
            file=sys.stderr,
        )
        return 2

    runs = list(run_gates(gates, workers=os.cpu_count() or 1))

    if report is not None:
        report.write_text(GateReport(gates=tuple(runs)).model_dump_json(), encoding="utf-8")

    failed = [ran for ran in runs if not ran.passed]

    if failed:
        for ran in failed:
            print(f"\n{'=' * 70}\nFAILED: {ran.name}\n{'=' * 70}", file=sys.stderr)
            print(ran.output, file=sys.stderr)
        print(
            f"\n{len(failed)} of {len(runs)} gates failed: {', '.join(ran.name for ran in failed)}",
            file=sys.stderr,
        )
        return 1

    print(f"\nall {len(runs)} gates passed")
    return 0


def main() -> int:
    return run_check(sys.argv, GATES)


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
