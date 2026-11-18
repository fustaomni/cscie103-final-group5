# tests/test_centralization_survey.py
"""The hub measures every declared sibling in both directions (D.305).

Every capability a sibling builds is centralized in cscie103-data-engineering at once, and a
sibling imports what the hub has before using it. Neither rule can be planned against until the
hub can see, for each declared sibling, what it has that the hub lacks (up) and how much of the
hub it lacks (down). A declared sibling that cannot be read is refused by its name, never
skipped, and a survey of nothing proves nothing, so it is refused too.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

from library_errors import PreconditionError


def _survey() -> ModuleType:
    found = importlib.util.find_spec("centralization_survey")
    assert found is not None, "no centralization survey measures the siblings yet"
    return importlib.import_module("centralization_survey")


def _checkout(root: Path, scripts: tuple[str, ...], tasks: tuple[str, ...]) -> Path:
    """A checkout holding these scripts under scripts/ and these tasks in mise.toml."""
    (root / "scripts").mkdir(parents=True)
    for name in scripts:
        (root / "scripts" / name).write_text("x = 1\n", encoding="utf-8")
    blocks = [f'[tasks."{task}"]\nrun = "true"\n' for task in tasks]
    (root / "mise.toml").write_text("\n".join(blocks), encoding="utf-8")
    _published(root)
    return root


def _published(root: Path) -> None:
    """Commit to develop and push it to a local bare origin, so the survey fetches (D.493)."""
    from gitenv import git

    bare = root.with_name(f"{root.name}-origin.git")
    who = ("-c", "user.name=probe", "-c", "user.email=probe@example.invalid")
    steps = (
        ("init", "-q", "-b", "develop"),
        ("add", "-A"),
        (*who, "commit", "-q", "-m", "seed"),
        ("init", "-q", "--bare", str(bare)),
        ("remote", "add", "origin", str(bare)),
        ("push", "-q", "origin", "develop"),
    )
    from nonvacuous import nonempty

    for step in nonempty(steps):
        done = git(*step, cwd=root)
        assert done.returncode == 0, (step, done.stderr)


def test_a_capability_only_a_sibling_has_is_listed(tmp_path: Path) -> None:
    """A script and a task the sibling has and the hub lacks are listed up, by kind and id."""
    survey = _survey()
    hub = _checkout(tmp_path / "hub", ("shared.py",), ("shared",))
    sibling = _checkout(tmp_path / "sib", ("shared.py", "born_here.py"), ("shared", "born:here"))
    (measured,) = survey.survey(hub, {"sib": sibling})
    assert measured.name == "sib", measured
    assert measured.up == ("script:scripts/born_here.py", "task:born:here"), measured


def test_the_hub_capabilities_a_sibling_lacks_are_counted(tmp_path: Path) -> None:
    """The hub's own script and task the sibling lacks are counted down, and nothing goes up."""
    survey = _survey()
    hub = _checkout(tmp_path / "hub", ("shared.py", "hub_only.py"), ("shared", "hub:only"))
    sibling = _checkout(tmp_path / "sib", ("shared.py",), ("shared",))
    (measured,) = survey.survey(hub, {"sib": sibling})
    assert measured.down == 2, measured
    assert measured.up == (), measured


def test_an_unreadable_declared_sibling_is_refused_by_name(tmp_path: Path) -> None:
    """A declared sibling with no mise.toml is named in the refusal; a readable one is not."""
    survey = _survey()
    present = _checkout(tmp_path / "present", ("shared.py",), ("shared",))
    absent = tmp_path / "absent"
    absent.mkdir()
    declared = {"present-sibling": present, "absent-sibling": absent}
    with pytest.raises(PreconditionError) as refused:
        survey.judge_declared(declared)
    assert "absent-sibling" in str(refused.value), refused.value
    assert "present-sibling" not in str(refused.value), refused.value


def _run(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    declaration: str,
) -> tuple[int, str]:
    """Run the survey's main against a scratch hub and this declaration; exit code and output."""
    survey = _survey()
    hub = _checkout(tmp_path / "hub", ("shared.py",), ("shared",))
    declared = tmp_path / "siblings.toml"
    declared.write_text(declaration, encoding="utf-8")
    monkeypatch.setattr(survey, "ROOT", hub)
    monkeypatch.setattr(survey, "DECLARED", declared)
    exit_code = survey.main()
    return exit_code, capsys.readouterr().out


def test_an_unreadable_sibling_is_refused_by_its_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The policy refuses a declared sibling with no mise.toml, by its registered code and name."""
    declaration = '[siblings]\nmissing-sibling = "../missing"\n'
    exit_code, out = _run(monkeypatch, tmp_path, capsys, declaration)
    assert exit_code != 0, out
    assert "ERR_CENTRALIZATION_SURVEY_UNREADABLE" in out, out
    assert "missing-sibling" in out, out


def test_an_empty_declaration_is_refused_by_its_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The policy refuses a declaration that names no sibling, by its registered code."""
    exit_code, out = _run(monkeypatch, tmp_path, capsys, "[siblings]\n")
    assert exit_code != 0, out
    assert "ERR_CENTRALIZATION_SURVEY_EMPTY" in out, out


def test_a_survey_with_no_declared_sibling_is_refused() -> None:
    """A survey of nothing would pass vacuously, so it is refused instead."""
    survey = _survey()
    with pytest.raises(PreconditionError):
        survey.judge_declared({})


def _answers(root: Path, text: str) -> Path:
    """A sibling whose .copier-answers.yml holds this text, as a generated project's would."""
    root.mkdir(parents=True, exist_ok=True)
    (root / ".copier-answers.yml").write_text(text, encoding="utf-8")
    return root


def test_a_generated_sibling_reports_its_template_commit(tmp_path: Path) -> None:
    """A template instance names the commit it was generated from or last updated to (D.306)."""
    survey = _survey()
    commit = "3d06360" + "0" * 33
    sibling = _answers(tmp_path / "sib", f"_commit: {commit}\n_src_path: hub\n")
    assert survey.template_commit(sibling) == commit


def test_a_sibling_never_generated_reports_no_template_commit(tmp_path: Path) -> None:
    """With no answers file the sibling was never generated, so it needs adopting, not updating."""
    survey = _survey()
    sibling = tmp_path / "sib"
    sibling.mkdir()
    assert survey.template_commit(sibling) is None


def test_an_answers_file_naming_no_commit_is_refused_by_name(tmp_path: Path) -> None:
    """A broken answers file is named in the refusal, never read as a project never generated."""
    survey = _survey()
    broken = _answers(tmp_path / "broken", "_src_path: hub\n")
    sound = _answers(tmp_path / "sound", f"_commit: {'a' * 40}\n_src_path: hub\n")
    with pytest.raises(PreconditionError) as refused:
        survey.judge_answers({"broken-sibling": broken, "sound-sibling": sound})
    assert "broken-sibling" in str(refused.value), refused.value
    assert "sound-sibling" not in str(refused.value), refused.value


def test_the_survey_reports_each_siblings_template_commit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The announced survey carries each sibling's template commit, as its core reads it."""
    commit = "b" * 40
    sibling = _checkout(tmp_path / "sib", ("shared.py",), ("shared",))
    _answers(sibling, f"_commit: {commit}\n_src_path: hub\n")
    exit_code, out = _run(monkeypatch, tmp_path, capsys, '[siblings]\nsib = "../sib"\n')
    assert exit_code == 0, out
    (measured,) = json.loads(out)["data"]["siblings"]
    assert measured["template_commit"] == commit, measured


def test_a_broken_answers_file_is_refused_by_its_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The policy refuses a sibling whose answers file names no commit, by code and by name."""
    sibling = _checkout(tmp_path / "broken", ("shared.py",), ("shared",))
    _answers(sibling, "_src_path: hub\n")
    declaration = '[siblings]\nbroken-sibling = "../broken"\n'
    exit_code, out = _run(monkeypatch, tmp_path, capsys, declaration)
    assert exit_code != 0, out
    assert "ERR_CENTRALIZATION_SURVEY_ANSWERS_UNREADABLE" in out, out
    assert "broken-sibling" in out, out


def _ledger(path: Path, tasks: tuple[str, ...] = (), scripts: tuple[str, ...] = ()) -> Path:
    """A sibling's ledger: one capability built there, pending its port to the hub (D.322)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        'contract = "sibling-ledger/v2"\n'
        'source = "sib"\n\n'
        "[[capability]]\n"
        'id = "SB.1"\n'
        'name = "born here"\n'
        "cscie103 = []\n"
        f"tasks = {json.dumps(list(tasks))}\n"
        f"scripts = {json.dumps(list(scripts))}\n"
        'state = "new"\n'
        'upstream = "pending"\n',
        encoding="utf-8",
    )
    return path


def test_an_unaccounted_sibling_capability_is_refused_by_its_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A capability a sibling has, the hub lacks and no ledger names stops the hub (D.322)."""
    _checkout(tmp_path / "sib", ("shared.py",), ("shared", "born:here"))
    exit_code, out = _run(monkeypatch, tmp_path, capsys, '[siblings]\nsib = "../sib"\n')
    assert exit_code != 0, out
    assert "ERR_CENTRALIZATION_SURVEY_UNACCOUNTED" in out, out
    assert "task:born:here" in out, out


def test_a_capability_its_ledger_names_is_accounted(tmp_path: Path) -> None:
    """A task the sibling's ledger lists, pending its port, is accounted for (D.322)."""
    survey = _survey()
    ledger = _ledger(tmp_path / "siblings" / "sib.toml", tasks=("born:here",))
    assert survey.unaccounted(("task:born:here",), survey.accounted(ledger)) == ()


def test_a_script_its_ledger_names_is_accounted(tmp_path: Path) -> None:
    """A script the sibling's ledger lists is accounted for, by its path (D.322)."""
    survey = _survey()
    ledger = _ledger(tmp_path / "siblings" / "sib.toml", scripts=("scripts/born_here.py",))
    named = survey.accounted(ledger)
    assert survey.unaccounted(("script:scripts/born_here.py",), named) == ()


def test_a_checkout_that_is_not_a_hub_is_not_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A generated project declares no siblings, so it is not a hub and its pushes pass."""
    survey = _survey()
    project = _checkout(tmp_path / "project", ("shared.py",), ("shared",))
    monkeypatch.setattr(survey, "ROOT", project)
    monkeypatch.setattr(survey, "DECLARED", project / "contracts" / "siblings.toml")
    exit_code = survey.main()
    out = capsys.readouterr().out
    assert exit_code == 0, out
    assert json.loads(out)["data"]["hub"] is False, out


def test_the_offline_gates_run_the_survey() -> None:
    """The enforcement point: the gate the pre-push hook and pr's snapshot both run (D.322)."""
    from check_all import GATES, selected
    from publish_policy import expected

    offline = [spec.name for spec in selected(GATES, hooks=True)]
    assert "siblings accounted" in offline, offline
    assert "siblings accounted" in expected(), expected()


def test_ci_does_not_run_the_survey() -> None:
    """CI has no sibling checkouts, so the gate exists but CI skips it by declaration (D.322)."""
    from check_all import GATES, selected

    assert "siblings accounted" in [spec.name for spec in GATES]
    ci = [spec.name for spec in selected(GATES, hooks=False, ci=True)]
    assert "siblings accounted" not in ci, ci


def test_a_linked_worktree_resolves_siblings_from_the_main_checkout(tmp_path: Path) -> None:
    """pr gates a linked worktree in a temporary directory; its siblings stay found (D.322)."""
    from gitenv import git

    survey = _survey()
    hub = tmp_path / "hub"
    hub.mkdir()
    identity = ("-c", "user.name=proof", "-c", "user.email=proof")
    assert git("init", "-q", cwd=hub).returncode == 0
    made = git(*identity, "commit", "-q", "--allow-empty", "-m", "start", cwd=hub)
    assert made.returncode == 0, made.stderr
    linked = tmp_path / "elsewhere" / "snapshot"
    added = git("worktree", "add", "-q", "--detach", str(linked), cwd=hub)
    assert added.returncode == 0, added.stderr
    assert survey.home(linked) == hub.resolve()


def test_a_checkout_outside_git_resolves_siblings_from_itself(tmp_path: Path) -> None:
    """A checkout no repository holds resolves its declaration from itself, as before (D.322)."""
    survey = _survey()
    plain = tmp_path / "plain"
    plain.mkdir()
    assert survey.home(plain) == plain.resolve()


def _committed(repo: Path, message: str) -> str:
    """One more empty commit on repo; its full id."""
    from gitenv import git

    identity = ("-c", "user.name=proof", "-c", "user.email=proof")
    made = git(*identity, "commit", "-q", "--allow-empty", "-m", message, cwd=repo)
    assert made.returncode == 0, made.stderr
    return str(git("rev-parse", "HEAD", cwd=repo).stdout).strip()


def test_a_sibling_is_measured_at_its_fetched_branch_tip(tmp_path: Path) -> None:
    """D.493: the head is origin's develop after a fetch, never the commit checked out."""
    from gitenv import git

    survey = _survey()
    origin = tmp_path / "origin"
    origin.mkdir()
    assert git("init", "-q", "-b", "develop", cwd=origin).returncode == 0
    _committed(origin, "start")
    clone = tmp_path / "clone"
    assert git("clone", "-q", str(origin), str(clone), cwd=tmp_path).returncode == 0
    tip = _committed(origin, "moved on")
    assert survey.fetched_tip(clone, "develop") == tip


def test_a_sibling_whose_origin_cannot_be_fetched_is_refused_by_name(tmp_path: Path) -> None:
    """D.493: an origin that cannot be fetched is refused by the sibling's name, never read."""
    from gitenv import git

    survey = _survey()
    clone = tmp_path / "clone"
    clone.mkdir()
    assert git("init", "-q", "-b", "develop", cwd=clone).returncode == 0
    _committed(clone, "start")
    gone = str(tmp_path / "gone")
    assert git("remote", "add", "origin", gone, cwd=clone).returncode == 0
    with pytest.raises(PreconditionError) as refused:
        survey.judge_fetched({"lost-sibling": clone}, "develop")
    assert "lost-sibling" in str(refused.value), refused.value
