# tests/test_evidence_ci.py
"""evidence:ci: a record is composed as the CI principal in deploy.yml, then fetched (F.234).

These proofs replace gh, the record declaration and the clock with scripts of their answers, so
nothing here reaches GitHub or Databricks; the download writes the artifact into tmp_path, and the
last proof reads the committed deploy.yml itself.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
import yaml

import spine
from evidence_ci import (
    ENTRYPOINT,
    POLICY,
    SKIPPED_ON_COMPOSE,
    EvidenceRequest,
    _deploying,
    main,
)

ROOT = Path(__file__).resolve().parent.parent
HEAD = "e" * 40
RUN_ID = 34
RECORD = "skeleton-run"
COMMIT = "c" * 40
OPTIONS = ["--catalog", "catalog_gh", "--schema", "schema_gh"]
RUNS = ["11", "12"]
COMPOSED = {"record": RECORD, "runs": [11, 12]}
WORKFLOW = ".github/workflows/deploy.yml"
DISPATCH = [
    "api",
    "-X",
    "POST",
    "repos/{owner}/{repo}/actions/workflows/deploy.yml/dispatches",
    "-f",
    "ref=main",
    "-f",
    f"inputs[compose]={RECORD} {COMMIT} {' '.join(OPTIONS)}",
    "-f",
    "inputs[runs]=11 12",
    "-F",
    "return_run_details=true",
]
GATE_PASSED = {"id": 2, "name": "quality gate", "status": "completed", "conclusion": "success"}
GATE_FAILED = {**GATE_PASSED, "id": 3, "conclusion": "failure"}
RUNNING = {"id": RUN_ID, "path": WORKFLOW, "head_sha": HEAD, "status": "in_progress"}
SUCCEEDED = {**RUNNING, "status": "completed", "conclusion": "success"}
FAILED = {**RUNNING, "status": "completed", "conclusion": "failure"}


class FakeGh:
    """gh as evidence_ci calls it: main's head, the gate, the dispatch, the run, the download."""

    def __init__(
        self,
        checks: Sequence[Mapping[str, object]],
        runs: Sequence[Mapping[str, object]],
    ) -> None:
        self.calls: list[list[str]] = []
        self.checks = checks
        self.runs = list(runs)

    def dispatches(self) -> list[list[str]]:
        return [call for call in self.calls if call[:3] == ["api", "-X", "POST"]]

    def __call__(self, args: list[str]) -> tuple[int, str]:
        self.calls.append(list(args))
        if args[:2] == ["run", "download"]:
            into = Path(args[args.index("--dir") + 1])
            (into / "runs").mkdir(parents=True, exist_ok=True)
            (into / f"{RECORD}.json").write_text(json.dumps(COMPOSED), encoding="utf-8")
            (into / "runs" / "11.json").write_text("{}", encoding="utf-8")
            return 0, ""
        if args[:3] == ["api", "-X", "POST"]:
            return 0, json.dumps({"workflow_run_id": RUN_ID, "run_url": "u", "html_url": "h"})
        if args[-1].endswith("/commits/main"):
            return 0, json.dumps({"sha": HEAD})
        if args[-1].endswith("/check-runs"):
            payload = {"total_count": len(self.checks), "check_runs": list(self.checks)}
            return 0, json.dumps(payload)
        if args[-1].endswith("/status"):
            return 0, json.dumps({"state": "success", "statuses": []})
        if args[-1].endswith(f"/actions/runs/{RUN_ID}"):
            seen = self.runs.pop(0) if len(self.runs) > 1 else self.runs[0]
            return 0, json.dumps(seen)
        return 0, ""


def _run(
    gh: FakeGh,
    root: Path,
    *,
    declared: bool = True,
    runs: Sequence[str] = RUNS,
    deploying: tuple[str, ...] | None = (),
) -> int:
    argv = [RECORD, COMMIT, *OPTIONS, *runs]
    return main(
        argv,
        gh=gh,
        root=root,
        declared=lambda _: declared,
        sleep=lambda _: None,
        deploying=lambda: deploying,
    )


def _printed(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    printed: dict[str, object] = json.loads(capsys.readouterr().out)
    return printed


def test_compose_runs_on_main_as_the_ci_principal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.234: deploy.yml is dispatched on main with the record, its options and its runs."""
    gh = FakeGh([GATE_PASSED], [RUNNING, SUCCEEDED])
    assert _run(gh, tmp_path) == 0
    printed = _printed(capsys)
    assert printed["code"] == "evidence_fetched", printed
    assert gh.dispatches() == [DISPATCH], gh.calls


def test_the_fetched_record_is_the_composed_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.234: the record the run uploaded lands under evidence/ exactly as it was composed."""
    gh = FakeGh([GATE_PASSED], [RUNNING, SUCCEEDED])
    assert _run(gh, tmp_path) == 0
    capsys.readouterr()
    fetched = tmp_path / "evidence" / f"{RECORD}.json"
    assert json.loads(fetched.read_text(encoding="utf-8")) == COMPOSED, fetched
    assert (tmp_path / "evidence" / "runs" / "11.json").is_file()


def test_an_undeclared_record_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A record contracts/evidence-queries.toml does not declare is never dispatched."""
    gh = FakeGh([GATE_PASSED], [SUCCEEDED])
    assert _run(gh, tmp_path, declared=False) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_EVIDENCE_CI_RECORD_UNDECLARED" in message, message
    assert gh.dispatches() == [], gh.calls


def test_a_record_without_runs_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A record is composed from its runs, so one named without any is never dispatched."""
    gh = FakeGh([GATE_PASSED], [SUCCEEDED])
    assert _run(gh, tmp_path, runs=["--day", "2023-05-30"]) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_EVIDENCE_CI_NO_RUNS" in message, message
    assert gh.dispatches() == [], gh.calls


def test_a_head_the_gate_did_not_pass_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A failed quality gate on main's head composes nothing."""
    gh = FakeGh([GATE_PASSED, GATE_FAILED], [SUCCEEDED])
    assert _run(gh, tmp_path) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_EVIDENCE_CI_GATE_NOT_PASSED" in message, message
    assert gh.dispatches() == [], gh.calls


def test_a_failed_workflow_run_fetches_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A workflow run that did not succeed leaves nothing to fetch, and nothing is fetched."""
    gh = FakeGh([GATE_PASSED], [RUNNING, FAILED])
    assert _run(gh, tmp_path) == 1
    assert _printed(capsys)["code"] == "compose_failed"
    assert not (tmp_path / "evidence").exists()


def test_an_absent_request_is_refused_by_the_policy() -> None:
    """Sent under any other key, the request is absent, and absence never passes."""
    request = EvidenceRequest(
        record=RECORD,
        commit=COMMIT,
        options=tuple(OPTIONS),
        runs=(11, 12),
        declared=True,
        ref="main",
        head=HEAD,
        workflow=WORKFLOW,
        triggers=("workflow_dispatch",),
        gate="success",
        deploying=(),
    )
    found = spine.evaluate(request, "not_evidence_ci", POLICY, ENTRYPOINT)
    codes = [rule.code for rule in found.rules if rule.outcome == "fail"]
    assert "ERR_EVIDENCE_CI_INPUT_MISSING" in codes, found


def test_the_deploy_workflow_composes_and_keeps_the_evidence() -> None:
    """deploy.yml records the named runs, composes the record, and uploads evidence/."""
    text = (ROOT / WORKFLOW).read_text(encoding="utf-8")
    assert 'mise run run evidence:record "$run"' in text, text
    assert 'mise run run evidence:compose "${composed[@]}" "${runs[@]}"' in text, text
    assert "COMPOSE: ${{ inputs.compose }}" in text, text
    assert "uses: actions/upload-artifact@" in text, text


# F.236: COMPOSING NEVER REDEPLOYS PROD.
def test_a_compose_dispatch_does_not_deploy() -> None:
    """A compose dispatch reaches no prod-changing command: the deploy step is skipped on it."""
    assert _deploying(ROOT) == (), _deploying(ROOT)
    workflow = yaml.safe_load((ROOT / WORKFLOW).read_text(encoding="utf-8"))
    steps = workflow["jobs"]["deploy"]["steps"]
    guards = [one.get("if") for one in steps if "bundle:deploy" in str(one.get("run", ""))]
    assert guards == [SKIPPED_ON_COMPOSE], guards


def test_a_deploy_step_skipped_on_compose_is_not_read_as_deploying(tmp_path: Path) -> None:
    """A prod-changing step guarded to skip a compose dispatch does not count as deploying."""
    workflow = tmp_path / WORKFLOW
    workflow.parent.mkdir(parents=True)
    deploy = {"if": SKIPPED_ON_COMPOSE, "run": "mise run run bundle:deploy prod"}
    steps = [deploy, {"run": "mise run run evidence:compose"}]
    workflow.write_text(yaml.safe_dump({"jobs": {"one": {"steps": steps}}}), encoding="utf-8")
    assert _deploying(tmp_path) == ()


def test_a_composing_job_with_a_deploy_step_is_read_as_deploying(tmp_path: Path) -> None:
    """A deploy step beside evidence:compose is read from the workflow before any dispatch."""
    workflow = tmp_path / WORKFLOW
    workflow.parent.mkdir(parents=True)
    steps = [{"run": "mise run run bundle:deploy prod"}, {"run": "mise run run evidence:compose"}]
    workflow.write_text(yaml.safe_dump({"jobs": {"one": {"steps": steps}}}), encoding="utf-8")
    assert _deploying(tmp_path) == ("bundle:deploy",)


def test_a_workflow_whose_composing_job_deploys_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """runs.evidence_ci refuses before dispatch when composing would redeploy prod."""
    gh = FakeGh([GATE_PASSED], [SUCCEEDED])
    assert _run(gh, tmp_path, deploying=("bundle:deploy",)) == 2
    message = str(_printed(capsys)["message"])
    assert "ERR_EVIDENCE_CI_WOULD_DEPLOY" in message, message
    assert gh.dispatches() == [], gh.calls
