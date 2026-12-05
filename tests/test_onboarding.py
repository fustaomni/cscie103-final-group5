# tests/test_onboarding.py
"""A role's machine runs the project toolchain (A.23).

REAL OPA JUDGES EVERY PROOF: onboarding/v1 validates the records and runs.onboarding decides,
so each proof changes one fact and reads the refusal.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import onboarding
from nonvacuous import nonempty
from onboarding import Onboarded, Onboarding

RUN = "46717559559"


def _judged(
    *, outcome: str = "satisfied", platform: str = "aarch64-darwin", run_id: str = RUN
) -> tuple[str, str]:
    record = Onboarded(
        role="data-engineer-ingestion", platform=platform, outcome=outcome, run_id=run_id
    )
    decision, said = onboarding.judge(Onboarding(records=(record,)))
    return decision.action, said


def test_a_satisfied_record_proceeds() -> None:
    """A.23: the passing case, so each refusal below is the rule biting."""
    action, said = _judged()
    assert action == "proceed", said


def test_a_role_onboarded_without_a_passing_nix_contract_run_is_refused() -> None:
    """A.23: only a satisfied nix:contract run onboards a role's machine."""
    action, said = _judged(outcome="unsatisfied")
    assert action != "proceed"
    assert "unsatisfied" in said


def test_every_onboarding_record_names_its_platform_and_run() -> None:
    """A.23: a record without its platform or its run id proves nothing."""
    for field in nonempty(("platform", "run_id")):
        action, said = _judged(**{field: ""})
        assert action != "proceed", field
        assert field in said, said


def test_the_committed_records_proceed() -> None:
    """A.23: the records on this ref are judged as committed, not only as built here."""
    decision, said = onboarding.judge(onboarding.observe())
    assert decision.action == "proceed", said


def _recorded_everywhere(role: str) -> None:
    """The role holds a satisfied CI record on every system, and the whole team proceeds."""
    observed = onboarding.observe()
    assert observed.systems, observed
    for system in nonempty(observed.systems):
        cited = [r for r in observed.records if r.role == role and r.platform == system]
        assert cited, (role, system)
        for record in nonempty(cited):
            assert record.outcome == "satisfied", record
            assert record.run_id.isdigit(), record
    decision, said = onboarding.judge(observed)
    assert decision.action == "proceed", said


def test_the_ingestion_role_is_recorded_onboarded() -> None:
    """A.26: data-engineer-ingestion is recorded on every system by its CI bootstrap run."""
    _recorded_everywhere("data-engineer-ingestion")


def test_the_data_architect_role_is_recorded_onboarded() -> None:
    """A.27: data-architect is recorded on every system by its CI bootstrap run."""
    _recorded_everywhere("data-architect")


def test_the_bi_analyst_role_is_recorded_onboarded() -> None:
    """A.28: bi-analyst is recorded on every system by its CI bootstrap run."""
    _recorded_everywhere("bi-analyst")


def test_the_data_scientist_model_role_is_recorded_onboarded() -> None:
    """A.29: data-scientist-model is recorded on every system by its CI bootstrap run."""
    _recorded_everywhere("data-scientist-model")


def test_the_data_scientist_scoring_role_is_recorded_onboarded() -> None:
    """A.30: data-scientist-scoring is recorded on every system by its CI bootstrap run."""
    _recorded_everywhere("data-scientist-scoring")


def test_a_team_with_an_unrecorded_role_is_refused() -> None:
    """A.26: a team whose every role is not recorded onboarded is refused, naming the role."""
    committed = onboarding.observe()
    kept = tuple(r for r in committed.records if r.role != "bi-analyst")
    decision, said = onboarding.judge(committed.model_copy(update={"records": kept}))
    assert decision.action != "proceed"
    assert "bi-analyst is not recorded onboarded" in said, said


def test_a_record_citing_a_member_supplied_run_is_refused() -> None:
    """A.26: a run id that is not a GitHub Actions run id is refused."""
    action, said = _judged(run_id="b188d4e2-902e-4552-a9e3-9c8c329e3701")
    assert action != "proceed"
    assert "not a GitHub Actions run id" in said, said


def _record(role: str) -> str:
    return (
        f'[[records]]\nrole = "{role}"\nplatform = "x86_64-linux"\n'
        'outcome = "satisfied"\nrun_id = "1"\n'
    )


def _repo(root: Path, records: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    team = '[[roles]]\nrole = "first"\n[[roles]]\nrole = "second"\n'
    (root / onboarding.TEAM).write_text(team, encoding="utf-8")
    (root / onboarding.FLAKE).write_text('systems = [ "x86_64-linux" ];\n', encoding="utf-8")
    if records is not None:
        (root / onboarding.RECORDS).write_text(records, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = onboarding.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_the_onboarding_gate_refuses_an_unrecorded_role(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A.26: the gate itself exits non-zero, naming the role and system left unrecorded."""
    code, said = _gated(_repo(tmp_path / "kept", _record("first") + _record("second")), capsys)
    assert code == 0, said
    code, said = _gated(_repo(tmp_path / "broken", _record("first")), capsys)
    assert code != 0, said
    assert "second is not recorded onboarded on x86_64-linux" in said, said


@pytest.mark.parametrize(
    "records",
    [pytest.param(None, id="absent"), pytest.param("records = [\n", id="not-toml")],
)
def test_a_malformed_onboarding_record_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], records: str | None
) -> None:
    """A.26: records that cannot be read are refused, never passed."""
    code, said = _gated(_repo(tmp_path, records), capsys)
    assert code != 0, said
    assert "cannot be validated" in said, said
