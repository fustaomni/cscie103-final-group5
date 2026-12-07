# tests/test_problem_codes.py
"""One registry of stable problem codes, and no branch on prose (D.177, R60)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

import spine
from gitenv import git
from nonvacuous import nonempty
from problem_codes import (
    ENTRYPOINT,
    POLICY,
    REGISTRY,
    ROOT,
    SUBJECT,
    Problem,
    ProblemInventory,
    ProseDispatch,
    Severity,
    judge,
    load,
    observe,
    prose_dispatches,
    register,
)
from template_publish import remote_from

NEWLINE = chr(10)


def _problem(code: str = "ERR_PROBE", title: str = "a probe") -> Problem:
    severity: Severity = "warning" if code.startswith("WARN_") else "error"
    return Problem(code=code, title=title, severity=severity)


def _inventory(
    *,
    declared: tuple[str, ...] = ("ERR_PROBE",),
    registry: tuple[Problem, ...] = (),
    base: tuple[Problem, ...] | None = (),
    prose: tuple[ProseDispatch, ...] = (),
) -> ProblemInventory:
    return ProblemInventory(declared=declared, registry=registry, base=base, prose=prose)


def _failing(inventory: ProblemInventory) -> set[str]:
    found = spine.evaluate(inventory, SUBJECT, POLICY, ENTRYPOINT)
    return {rule.code for rule in found.rules if rule.outcome == "fail"}


def test_an_unregistered_code_is_refused() -> None:
    assert "ERR_PROBLEMS_UNREGISTERED" in _failing(_inventory()), "a declared code went unseen"
    assert "ERR_PROBLEMS_UNREGISTERED" not in _failing(_inventory(registry=(_problem(),)))


def test_registry_and_emitters_agree_both_ways() -> None:
    decision = judge(ROOT)
    assert decision.action == "proceed", decision
    stale = _inventory(registry=(_problem(), _problem("ERR_GONE")))
    assert "ERR_PROBLEMS_UNDECLARED" in _failing(stale)
    retired = Problem(code="ERR_GONE", title="gone", severity="error", retired=True)
    assert "ERR_PROBLEMS_UNDECLARED" not in _failing(_inventory(registry=(_problem(), retired)))


def test_a_branch_on_message_text_fails_the_audit(tmp_path: Path) -> None:
    script = tmp_path / "scripts" / "probe.py"
    script.parent.mkdir()
    lines = [
        "def f(result):",
        '    if "not found" in result.stderr:',
        "        return 1",
        "    return [line for line in result.stdout.splitlines()]",
        "",
    ]
    script.write_text(NEWLINE.join(lines), encoding="utf-8")
    found = prose_dispatches(tmp_path)
    assert [(hit.line, hit.attribute) for hit in found] == [(2, "stderr")], found
    assert "ERR_PROBLEMS_PROSE_DISPATCH" in _failing(_inventory(prose=found))


def test_a_registered_code_is_never_repurposed() -> None:
    retitled = _inventory(registry=(_problem(title="another meaning"),), base=(_problem(),))
    assert "ERR_PROBLEMS_REPURPOSED" in _failing(retitled)
    removed = _inventory(registry=(), base=(_problem(),))
    assert "ERR_PROBLEMS_REPURPOSED" in _failing(removed)
    kept = _inventory(registry=(_problem(),), base=(_problem(),))
    assert "ERR_PROBLEMS_REPURPOSED" not in _failing(kept)


def test_every_entry_has_the_rfc_9457_members() -> None:
    for problem in nonempty(load(ROOT).problems):
        document = problem.document()
        assert document["type"] == "urn:cscie103:problem:" + problem.code, document
        assert document["title"] == problem.title, document
        assert document["status"] in (0, 2), document
    with pytest.raises(ValidationError):
        Problem(code="WARN_PROBE", title="a probe", severity="error")


def test_a_missing_repository_is_read_from_the_error_type() -> None:
    """template:publish reads NOT_FOUND from the error's type, never from its message."""
    typed = (
        '{"data": {"repository": null}, '
        '"errors": [{"type": "NOT_FOUND", "path": ["repository"], "message": "x"}]}'
    )
    assert remote_from(typed) == "absent"
    worded = '{"data": {"repository": null}, "errors": [{"message": "Could not resolve"}]}'
    assert remote_from(worded) == "unknown"
    assert remote_from('{"data": {"repository": {"isEmpty": true}}}') == "empty"


# A COMMIT NEEDS AN IDENTITY, AND NO MACHINE'S GLOBAL CONFIG MAY DECIDE IT (C.20 isolates the rest).
IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")


def _run(repo: Path, *args: str) -> None:
    done = git(*IDENTITY, *args, cwd=repo)
    assert done.returncode == 0, done.stderr


def _commit(repo: Path, *problems: Problem) -> None:
    """Write the registry holding exactly these problems, and commit it."""
    blocks = [
        f'[[problems]]{NEWLINE}code = "{p.code}"{NEWLINE}title = "{p.title}"{NEWLINE}'
        f'severity = "{p.severity}"{NEWLINE}'
        for p in problems
    ]
    path = repo / REGISTRY
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'contract = "problems/v1"{NEWLINE}{NEWLINE}' + NEWLINE.join(blocks), "utf-8")
    _run(repo, "add", REGISTRY)
    _run(repo, "commit", "-q", "-m", "registry")


def _behind(tmp_path: Path, branch: tuple[Problem, ...] | None = None) -> Path:
    """feature leaves develop holding ERR_PROBE; develop then adds ERR_LATER, as merges do."""
    _run(tmp_path, "init", "-q", "-b", "develop")
    _commit(tmp_path, _problem())
    _run(tmp_path, "switch", "-q", "-c", "feature")
    _run(tmp_path, "switch", "-q", "develop")
    _commit(tmp_path, _problem(), _problem("ERR_LATER", "added after the fork"))
    _run(tmp_path, "update-ref", "refs/remotes/origin/develop", "HEAD")
    _run(tmp_path, "switch", "-q", "feature")
    if branch is not None:
        _commit(tmp_path, *branch)
    return tmp_path


def test_a_branch_behind_its_base_is_not_refused_for_codes_the_base_added(tmp_path: Path) -> None:
    """D.269: a code develop gained after the fork is not one this branch removed."""
    assert "ERR_PROBLEMS_REPURPOSED" not in _failing(observe(_behind(tmp_path)))


def test_a_branch_that_retitles_a_shared_code_is_still_refused(tmp_path: Path) -> None:
    """D.269: a code both sides hold at the merge-base keeps its title for good."""
    repo = _behind(tmp_path, branch=(_problem(title="another meaning"),))
    assert "ERR_PROBLEMS_REPURPOSED" in _failing(observe(repo))


def test_a_branch_that_removes_a_shared_code_is_still_refused(tmp_path: Path) -> None:
    """D.269: a code both sides hold at the merge-base is never removed, only retired."""
    assert "ERR_PROBLEMS_REPURPOSED" in _failing(observe(_behind(tmp_path, branch=())))


FRAGMENTS = "contracts/problems.d"
PLANTED_RULE = NEWLINE.join(
    (
        "package runs.probe",
        "",
        "import rego.v1",
        "",
        "# METADATA",
        "# title: A rule this branch adds",
        "# custom:",
        "#   code: ERR_NEW_CODE",
        "deny contains denial if {",
        "\tfalse",
        '\tdenial := {"code": rego.metadata.rule().custom.code, "message": "never"}',
        "}",
        "",
    )
)


def _registry_tree(tmp_path: Path) -> Path:
    """A tree holding the frozen registry with one entry, and an empty fragment directory."""
    registry = tmp_path / REGISTRY
    registry.parent.mkdir(parents=True)
    registry.write_text(
        NEWLINE.join(
            (
                'contract = "problems/v1"',
                "",
                "[[problems]]",
                'code = "ERR_PROBE"',
                'title = "a probe"',
                'severity = "error"',
                "",
            )
        ),
        encoding="utf-8",
    )
    (tmp_path / FRAGMENTS).mkdir()
    return tmp_path


def test_the_registry_is_read_one_fragment_per_code(tmp_path: Path) -> None:
    """F.112: a code registered as its own fragment is read beside the frozen registry."""
    root = _registry_tree(tmp_path)
    fragment = root / FRAGMENTS / "ERR_FRAGMENT.toml"
    fragment.write_text(
        NEWLINE.join(
            (
                'code = "ERR_FRAGMENT"',
                'title = "a fragment"',
                'severity = "error"',
                "",
            )
        ),
        encoding="utf-8",
    )
    codes = [problem.code for problem in nonempty(load(root).problems)]
    assert codes == ["ERR_PROBE", "ERR_FRAGMENT"], codes


def test_register_writes_a_new_fragment_and_rewrites_none(tmp_path: Path) -> None:
    """F.112: a new code becomes its own fragment; the frozen registry is never rewritten."""
    root = _registry_tree(tmp_path)
    rule = root / "policies" / "runs" / "probe" / "probe.rego"
    rule.parent.mkdir(parents=True)
    rule.write_text(PLANTED_RULE, encoding="utf-8")
    before = (root / REGISTRY).read_bytes()
    assert register(root) == ("ERR_NEW_CODE",)
    assert (root / REGISTRY).read_bytes() == before
    assert (root / FRAGMENTS / "ERR_NEW_CODE.toml").is_file()


def test_the_registry_agrees_both_ways_on_a_branch_behind_its_base(tmp_path: Path) -> None:
    """D.269: the base is the registry the branch left, exactly; its own new code is no removal."""
    repo = _behind(tmp_path, branch=(_problem(), _problem("ERR_MINE", "this branch adds it")))
    observed = observe(repo)
    assert [p.code for p in nonempty(observed.base or ())] == ["ERR_PROBE"], observed.base
    assert "ERR_PROBLEMS_REPURPOSED" not in _failing(observed)


FRAGMENTS = "contracts/problems.d"
PLANTED_RULE = NEWLINE.join(
    (
        "package runs.probe",
        "",
        "import rego.v1",
        "",
        "# METADATA",
        "# title: A rule this branch adds",
        "# custom:",
        "#   code: ERR_NEW_CODE",
        "deny contains denial if {",
        "\tfalse",
        '\tdenial := {"code": rego.metadata.rule().custom.code, "message": "never"}',
        "}",
        "",
    )
)


def _registry_tree(tmp_path: Path) -> Path:
    """A tree holding the frozen registry with one entry, and an empty fragment directory."""
    registry = tmp_path / REGISTRY
    registry.parent.mkdir(parents=True)
    registry.write_text(
        NEWLINE.join(
            (
                'contract = "problems/v1"',
                "",
                "[[problems]]",
                'code = "ERR_PROBE"',
                'title = "a probe"',
                'severity = "error"',
                "",
            )
        ),
        encoding="utf-8",
    )
    (tmp_path / FRAGMENTS).mkdir()
    return tmp_path
