# tests/test_evidence.py
"""Rubric deliverables, evidenced from the code: G.4 records the coordinator and every role.

Every proof drives the gate's real entry point, on the committed record and on broken copies.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import group_record
from check_all import GATES, selected
from contract_base import Reading
from group_record import DECLARATION, ROLES

GATE = ("scripts/group_record.py",)

# F.9: THE RELEASE AND ITS ROLLBACK, JUDGED FROM THE COMMITTED RECORD. develop is promoted to
# main, prod reruns day N and N+1 with no duplicate keys, and the code rollback the
# rollback-distinction contract declares (PREVIOUS_RELEASE_TAG) redeploys the previous release
# once, then the release is restored.
RELEASE = Path(__file__).resolve().parent.parent / "evidence" / "release.json"
SHA_DIGITS = set("0123456789abcdef")


class _ProdRun(Reading):
    run_id: int
    day: str
    life_cycle_state: str
    result_state: str


class _Deploy(Reading):
    tag: str
    commit: str
    run: _ProdRun


class _Release(Reading):
    tag: str
    commit: str
    previous_tag: str
    previous_commit: str
    day: str
    next_day: str
    runs: tuple[_ProdRun, ...]
    duplicate_keys: dict[str, int]
    rollback: _Deploy
    restored: _Deploy


def _ok(run: _ProdRun) -> bool:
    return (run.life_cycle_state, run.result_state) == ("TERMINATED", "SUCCESS")


def _release_problems(record: _Release) -> list[str]:
    """Everything that keeps this record from proving F.9, each named."""
    problems: list[str] = []
    for name in ("commit", "previous_commit"):
        sha = getattr(record, name)
        if len(sha) != 40 or not set(sha) <= SHA_DIGITS:
            problems.append(f"{name} {sha!r} is not a full sha")
    if record.tag == record.previous_tag or record.commit == record.previous_commit:
        problems.append("the release and the previous release are the same")
    if tuple(run.day for run in record.runs) != (record.day, record.next_day):
        problems.append("prod did not rerun day N then N+1")
    problems += [f"prod run {run.run_id} did not succeed" for run in record.runs if not _ok(run)]
    if not record.duplicate_keys:
        problems.append("no table was checked for duplicates")
    problems += [
        f"{table} holds {count} duplicate key(s)"
        for table, count in record.duplicate_keys.items()
        if count
    ]
    back = record.rollback
    previous = (record.previous_tag, record.previous_commit)
    if (back.tag, back.commit) != previous or not _ok(back.run):
        problems.append("the previous release was not redeployed")
    again = record.restored
    if (again.tag, again.commit) != (record.tag, record.commit) or not _ok(again.run):
        problems.append("the release was not restored")
    return problems


def _release() -> _Release:
    def ran(n: int, day: str) -> _ProdRun:
        return _ProdRun(run_id=n, day=day, life_cycle_state="TERMINATED", result_state="SUCCESS")

    return _Release(
        tag="v1.1.0",
        commit="b" * 40,
        previous_tag="v1.0.0",
        previous_commit="a" * 40,
        day="2016-06-01",
        next_day="2016-06-02",
        runs=(ran(1, "2016-06-01"), ran(2, "2016-06-02")),
        duplicate_keys={"gold_daily": 0},
        rollback=_Deploy(tag="v1.0.0", commit="a" * 40, run=ran(3, "2016-06-02")),
        restored=_Deploy(tag="v1.1.0", commit="b" * 40, run=ran(4, "2016-06-02")),
    )


def test_the_release_and_its_rollback_are_evidenced() -> None:
    """F.9: the committed record shows the release, its clean reruns, one rollback and restore."""
    assert RELEASE.is_file(), "evidence/release.json records no release yet"
    record = _Release.model_validate_json(RELEASE.read_text(encoding="utf-8"))
    assert _release_problems(record) == [], _release_problems(record)


@pytest.mark.parametrize(
    ("broken", "named"),
    [
        ({"commit": "main"}, "not a full sha"),
        ({"previous_tag": "v1.1.0", "previous_commit": "b" * 40}, "are the same"),
        ({"next_day": "2016-06-03"}, "did not rerun day N then N+1"),
        ({"duplicate_keys": {"gold_daily": 2}}, "duplicate key"),
        ({"duplicate_keys": {}}, "checked for duplicates"),
    ],
)
def test_a_release_record_that_proves_nothing_is_refused(
    broken: dict[str, object], named: str
) -> None:
    """F.9: an unpinned release, no new release, missed days or duplicates never pass."""
    found = _release_problems(_release().model_copy(update=broken))
    assert any(named in problem for problem in found), found


@pytest.mark.parametrize(
    ("leg", "update", "named"),
    [
        ("rollback", {"tag": "v1.1.0", "commit": "b" * 40}, "was not redeployed"),
        ("restored", {"tag": "v1.0.0", "commit": "a" * 40}, "was not restored"),
    ],
)
def test_a_rollback_that_is_not_the_previous_release_is_refused(
    leg: str, update: dict[str, object], named: str
) -> None:
    """F.9: the rollback redeploys the previous release tag, and the release comes back."""
    record = _release()
    changed = getattr(record, leg).model_copy(update=update)
    found = _release_problems(record.model_copy(update={leg: changed}))
    assert any(named in problem for problem in found), found


ROLE_IDS = (
    "data-engineer-platform",
    "data-engineer-ingestion",
    "data-architect",
    "bi-analyst",
    "data-scientist-model",
    "data-scientist-scoring",
)
DECLARED = (
    'contract = "group/v1"\n'
    'coordinator = "data-architect"\n'
    'backup = "data-engineer-platform"\n'
    'agreed_in = ["channel", "group-information-form"]\n'
)
MISSING = DECLARED.replace('backup = "data-engineer-platform"\n', "")
WRONG = DECLARED.replace('coordinator = "data-architect"', "coordinator = 7")
BREACHES = [
    pytest.param(
        'coordinator = "data-architect"',
        'coordinator = "leader"',
        "the coordinator is one of the declared roles",
        id="coordinator",
    ),
    pytest.param(
        'backup = "data-engineer-platform"',
        'backup = "data-architect"',
        "the coordinator's backup is another declared role",
        id="backup",
    ),
    pytest.param(
        '["channel", "group-information-form"]',
        '["channel"]',
        "the coordinator is agreed on group-information-form",
        id="agreed",
    ),
]

# F.6: THE SECOND-RUN DEMO, JUDGED FROM ITS COMMITTED RECORD. Databricks removes a run after 60
# days, so the record is saved. The daily job runs day N twice, then N+1. A MERGE that changes
# nothing still commits a Delta version, so a rerun is judged by its rows and its history's
# operation metrics, never by its version count.
SECOND_RUN = Path(__file__).resolve().parent.parent / "evidence" / "second-run.json"
HEX = set("0123456789abcdef")


class _DayRun(Reading):
    run_id: int
    day: str
    life_cycle_state: str
    result_state: str


class _TableDiff(Reading):
    table: str
    keys_added: int
    keys_removed: int
    values_changed: int
    total_delta: float
    rows_inserted: int
    rows_updated: int
    rows_deleted: int
    days_added: tuple[str, ...]


class _SecondRun(Reading):
    commit: str
    day: str
    next_day: str
    runs: tuple[_DayRun, ...]
    rerun: tuple[_TableDiff, ...]
    next: tuple[_TableDiff, ...]


def _second_run_problems(record: _SecondRun) -> list[str]:
    """Everything that keeps this record from proving F.6, each named."""
    problems: list[str] = []
    if len(record.commit) != 40 or not set(record.commit) <= HEX:
        problems.append(f"the deployed commit {record.commit!r} is not a full sha")
    days = tuple(run.day for run in record.runs)
    if days != (record.day, record.day, record.next_day):
        problems.append(f"the runs cover {days}, not day N twice then N+1")
    for run in record.runs:
        if (run.life_cycle_state, run.result_state) != ("TERMINATED", "SUCCESS"):
            ended = f"{run.life_cycle_state}/{run.result_state}"
            problems.append(f"run {run.run_id} is {ended}")
    if not record.rerun or not record.next:
        problems.append("the snapshot diff names no table")
    for diff in record.rerun:
        moved = (diff.keys_added, diff.keys_removed, diff.values_changed, diff.total_delta)
        written = (diff.rows_inserted, diff.rows_updated, diff.rows_deleted)
        if any(moved) or any(written) or diff.days_added:
            problems.append(f"the rerun of day N changed {diff.table}")
    if {diff.table for diff in record.rerun} != {diff.table for diff in record.next}:
        problems.append("the rerun and N+1 diffs name different tables")
    for diff in record.next:
        if diff.keys_removed or diff.values_changed or diff.rows_deleted:
            problems.append(f"N+1 removed or rewrote rows of {diff.table}")
        if set(diff.days_added) - {record.next_day}:
            problems.append(f"N+1 added days other than {record.next_day} to {diff.table}")
    if not any(diff.keys_added and diff.days_added for diff in record.next):
        problems.append(f"no table gained day {record.next_day}")
    return problems


def _second_run() -> _SecondRun:
    diff = {
        "keys_added": 0,
        "keys_removed": 0,
        "values_changed": 0,
        "total_delta": 0.0,
        "rows_inserted": 0,
        "rows_updated": 0,
        "rows_deleted": 0,
        "days_added": (),
    }
    grew = {**diff, "keys_added": 24, "rows_inserted": 24, "total_delta": 24.0}
    return _SecondRun(
        commit="a" * 40,
        day="2016-06-01",
        next_day="2016-06-02",
        runs=tuple(
            _DayRun(run_id=n, day=day, life_cycle_state="TERMINATED", result_state="SUCCESS")
            for n, day in enumerate(("2016-06-01", "2016-06-01", "2016-06-02"), start=1)
        ),
        rerun=(_TableDiff(table="gold_daily", **diff),),
        next=(_TableDiff(table="gold_daily", **{**grew, "days_added": ("2016-06-02",)}),),
    )


def test_the_second_run_snapshot_diff_is_evidenced() -> None:
    """F.6: the committed record shows day N run twice unchanged, then N+1 adding only N+1."""
    assert SECOND_RUN.is_file(), "evidence/second-run.json records no second-run demo yet"
    record = _SecondRun.model_validate_json(SECOND_RUN.read_text(encoding="utf-8"))
    assert _second_run_problems(record) == [], _second_run_problems(record)


@pytest.mark.parametrize(
    ("broken", "named"),
    [
        ({"commit": "develop"}, "not a full sha"),
        ({"next_day": "2016-06-01"}, "not day N twice then N+1"),
        ({"rerun": ()}, "names no table"),
    ],
)
def test_a_second_run_record_that_proves_nothing_is_refused(
    broken: dict[str, object], named: str
) -> None:
    """F.6: an unpinned commit, the wrong days or an empty diff never pass."""
    found = _second_run_problems(_second_run().model_copy(update=broken))
    assert any(named in problem for problem in found), found


@pytest.mark.parametrize(
    ("field", "value", "named"),
    [
        ("rows_updated", 3, "rerun of day N changed"),
        ("values_changed", 1, "rerun of day N changed"),
        ("days_added", ("2016-06-01",), "rerun of day N changed"),
    ],
)
def test_a_rerun_that_writes_anything_is_refused(field: str, value: object, named: str) -> None:
    """F.6: a rerun that inserts, updates or moves a value is named, whatever its version."""
    record = _second_run()
    changed = record.rerun[0].model_copy(update={field: value})
    found = _second_run_problems(record.model_copy(update={"rerun": (changed,)}))
    assert any(named in problem for problem in found), found


@pytest.mark.parametrize(
    ("update", "named"),
    [
        ({"keys_removed": 1}, "removed or rewrote"),
        ({"days_added": ("2016-06-02", "2016-05-31")}, "added days other than"),
        ({"keys_added": 0, "days_added": ()}, "no table gained"),
    ],
)
def test_an_n_plus_one_run_that_touches_more_than_its_day_is_refused(
    update: dict[str, object], named: str
) -> None:
    """F.6: N+1 that rewrites history, adds another day or adds nothing is named."""
    record = _second_run()
    changed = record.next[0].model_copy(update=update)
    found = _second_run_problems(record.model_copy(update={"next": (changed,)}))
    assert any(named in problem for problem in found), found


def _roles(ids: tuple[str, ...]) -> str:
    rows = "".join(f'  {{ id = "{role}", duty = "role" }},\n' for role in ids)
    return f"roles = [\n{rows}]\n"


def _repo(root: Path, declared: str | None, roles: tuple[str, ...] = ROLE_IDS) -> Path:
    (root / "contracts").mkdir(parents=True)
    (root / ROLES).write_text(_roles(roles), encoding="utf-8")
    if declared is not None:
        (root / DECLARATION).write_text(declared, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = group_record.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_the_coordinator_and_roles_are_recorded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """G.4: the committed record passes its gate; a coordinator outside the roles is refused."""
    code, said = _gated(group_record.ROOT, capsys)
    assert code == 0, said
    broken = DECLARED.replace('coordinator = "data-architect"', 'coordinator = "leader"')
    code, said = _gated(_repo(tmp_path / "broken", broken), capsys)
    assert code != 0, said
    assert "the coordinator is one of the declared roles" in said, said


@pytest.mark.parametrize(("before", "after", "named"), BREACHES)
def test_each_g4_rule_refuses_its_own_breach(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, named: str
) -> None:
    """G.4: every rule of runs.group fires on its own breach."""
    assert before in DECLARED, before
    code, said = _gated(_repo(tmp_path, DECLARED.replace(before, after)), capsys)
    assert code != 0, said
    assert named in said, said


def test_a_team_missing_a_role_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """G.4: five declared roles cannot record six members' roles."""
    code, said = _gated(_repo(tmp_path, DECLARED, ROLE_IDS[:-1]), capsys)
    assert code != 0, said
    assert "every member's role is recorded" in said, said


RC_RECORD = Path(__file__).resolve().parent.parent / "evidence" / "release-candidate.json"
RC_STAGES = ("bronze", "silver", "fact")
HEX = frozenset("0123456789abcdef")


class _RunState(Reading):
    run_id: int
    life_cycle_state: str
    result_state: str


class _Stage(Reading):
    table: str
    rows: int
    keys: int


class _Retry(Reading):
    failed: _RunState
    repaired: _RunState
    tables_differing: tuple[str, ...]


class _Candidate(Reading):
    commit: str
    day: str
    run: _RunState
    stages: tuple[_Stage, ...]
    retry: _Retry


def _succeeded(run: _RunState) -> bool:
    return (run.life_cycle_state, run.result_state) == ("TERMINATED", "SUCCESS")


def _candidate_problems(record: _Candidate) -> list[str]:
    """Everything that keeps the release-candidate record from proving F.8, each named."""
    problems: list[str] = []
    if not _succeeded(record.run):
        ended = f"{record.run.life_cycle_state}/{record.run.result_state}"
        problems.append(f"run {record.run.run_id} ended {ended}")
    if len(record.commit) != 40 or not set(record.commit) <= HEX:
        problems.append(f"the deployed commit {record.commit!r} is not a full sha")
    tables = [stage.table for stage in record.stages]
    if tables != list(RC_STAGES):
        problems.append(f"the stages {tables} are not {list(RC_STAGES)}")
    for stage in record.stages:
        if stage.rows <= 0:
            problems.append(f"{stage.table} holds no rows")
        if stage.rows != stage.keys:
            problems.append(f"{stage.table} holds {stage.rows} rows for {stage.keys} keys")
    if len({stage.rows for stage in record.stages}) > 1:
        problems.append("the batch does not agree end to end")
    failed, repaired = record.retry.failed, record.retry.repaired
    if failed.result_state != "FAILED":
        problems.append(f"run {failed.run_id} never failed, so nothing was retried")
    if not _succeeded(repaired):
        problems.append(f"run {repaired.run_id} was not repaired to success")
    if repaired.run_id != failed.run_id:
        problems.append("the repair is a different run, not a retry of the failed one")
    if record.retry.tables_differing:
        problems.append(f"the retry changed {list(record.retry.tables_differing)}")
    return problems


def _candidate() -> _Candidate:
    assert RC_RECORD.is_file(), "evidence/release-candidate.json records no candidate yet"
    return _Candidate.model_validate_json(RC_RECORD.read_text(encoding="utf-8"))


def test_the_release_candidate_checks_are_evidenced() -> None:
    """F.8: one batch agrees end to end and survives a failed and repaired prod run."""
    record = _candidate()
    assert _candidate_problems(record) == [], _candidate_problems(record)


def test_a_candidate_record_that_does_not_prove_f8_is_refused() -> None:
    """F.8: a lost row, a duplicated key or a retry that changed a table never passes."""
    record = _candidate()
    fact = record.stages[2]
    lost = record.model_copy(
        update={"stages": (*record.stages[:2], fact.model_copy(update={"rows": fact.rows - 1}))}
    )
    assert any("end to end" in one for one in _candidate_problems(lost))
    doubled = record.model_copy(
        update={"stages": (*record.stages[:2], fact.model_copy(update={"keys": fact.keys - 1}))}
    )
    assert any("rows for" in one for one in _candidate_problems(doubled))
    moved = record.model_copy(
        update={"retry": record.retry.model_copy(update={"tables_differing": ("fact",)})}
    )
    assert any("the retry changed" in one for one in _candidate_problems(moved))


def test_the_group_record_gate_runs_in_ci() -> None:
    """G.4: wired, not just written: one gate, selected by CI in either toolchain."""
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
def test_a_malformed_group_record_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """G.4: a record that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert DECLARATION in said, said
