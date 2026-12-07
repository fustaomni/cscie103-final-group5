"""centralization:survey -- each declared sibling, measured from the hub both ways (D.305).

Every capability a sibling builds is centralized in this hub at once, and a
sibling imports what the hub has before using it. A sibling is declared in
contracts/siblings.toml, never discovered. Each is measured up, listing what it has that the hub
lacks, and down, counting how much of the hub it lacks. A declared sibling that cannot be read is
refused by its name, and a survey of nothing is refused, since it would prove nothing.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, NamedTuple

import yaml
from pydantic import Field, ValidationError

from centralization import capabilities
from command_outcome import announce
from contract_base import Contract, Reading, from_document
from git_observe import (
    GitObservationFailure,
    main_checkout,
    not_a_repository,
    unknown_main_checkout,
)
from gitenv import git as git_run
from library_errors import PreconditionError
from port_inventory import read_ledger
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
DECLARED = ROOT / "contracts" / "siblings.toml"
COMMAND = "centralization:survey"
SUBJECT = "centralization_survey"
POLICY = ROOT / "policies" / "runs" / "centralization_survey"
ENTRYPOINT = "data.runs.centralization_survey.deny"
ANSWERS = ".copier-answers.yml"


class SiblingSurvey(Contract):
    """One declared sibling, as measured: its head, what goes up, and how much comes down."""

    name: str
    head: str
    template_commit: str | None
    up: tuple[str, ...]
    down: int
    unaccounted: tuple[str, ...]


class CentralizationSurvey(Contract):
    """centralization-survey/v3: every declared sibling, and what its ledger accounts for."""

    contract: Literal["centralization-survey/v3"] = "centralization-survey/v3"
    hub: bool
    declared: tuple[str, ...]
    unreadable: tuple[str, ...]
    unanswered: tuple[str, ...]
    siblings: tuple[SiblingSurvey, ...]


class _Answers(Reading):
    """A sibling's .copier-answers.yml, read for the template commit it names (D.306)."""

    commit: str | None = Field(default=None, alias="_commit")


class _Declared(Reading):
    """contracts/siblings.toml: each sibling by its name, at its path from this checkout."""

    siblings: dict[str, str] = Field(default_factory=dict)


class Measured(NamedTuple):
    """One sibling, measured: its declared name, what goes up, and how much comes down."""

    name: str
    up: tuple[str, ...]
    down: int


def unreadable(siblings: Mapping[str, Path]) -> tuple[str, ...]:
    """Every declared sibling, by name, with no mise.toml where it is declared."""
    return tuple(name for name, root in siblings.items() if not (root / "mise.toml").is_file())


def _answers_commit(root: Path) -> str | None:
    """The commit a present answers file names, or None when it parses to no string _commit."""
    text = (root / ANSWERS).read_text(encoding="utf-8")
    try:
        return from_document(_Answers, yaml.safe_load(text)).commit
    except (yaml.YAMLError, ValidationError):
        return None


def template_commit(root: Path) -> str | None:
    """The template commit a sibling records, or None when it was never generated (D.306)."""
    if not (root / ANSWERS).is_file():
        return None
    return _answers_commit(root)


def unanswered(siblings: Mapping[str, Path]) -> tuple[str, ...]:
    """Every sibling, by name, whose answers file is present but names no template commit."""
    return tuple(
        name
        for name, root in siblings.items()
        if (root / ANSWERS).is_file() and _answers_commit(root) is None
    )


def accounted(ledger: Path) -> frozenset[str]:
    """Every capability a sibling's ledger names, written as the survey writes it (D.322)."""
    if not ledger.is_file():
        return frozenset()
    entries = read_ledger(ledger).capability
    tasks = {f"task:{name}" for entry in entries for name in entry.tasks}
    scripts = {f"script:{path}" for entry in entries for path in entry.scripts}
    return frozenset(tasks | scripts)


def unaccounted(up: tuple[str, ...], named: frozenset[str]) -> tuple[str, ...]:
    """Every capability the hub lacks that the sibling's ledger does not name (D.322)."""
    return tuple(item for item in up if item not in named)


def judge_answers(siblings: Mapping[str, Path]) -> None:
    """Name every sibling whose provenance is broken, so it is never read as never generated."""
    broken = unanswered(siblings)
    if broken:
        raise PreconditionError(
            f"answers files that name no template commit: {', '.join(broken)}",
            remediation="restore each _commit, or remove the file if it was never generated",
            unanswered=broken,
        )


def judge_declared(siblings: Mapping[str, Path]) -> None:
    """Refuse an empty declaration, and name every declared sibling that cannot be read."""
    if not siblings:
        raise PreconditionError(
            "no sibling is declared in contracts/siblings.toml, so nothing was measured",
            remediation="declare each sibling repository by its name and path",
        )
    missing = unreadable(siblings)
    if missing:
        raise PreconditionError(
            f"declared siblings that cannot be read: {', '.join(missing)}",
            remediation="clone each where contracts/siblings.toml says, or correct its path",
            unreadable=missing,
        )


def survey(hub: Path, siblings: Mapping[str, Path]) -> tuple[Measured, ...]:
    """Each declared sibling, in declared order, measured against the hub."""
    ours = capabilities(hub)
    measured = []
    for name, root in siblings.items():
        theirs = capabilities(root)
        measured.append(Measured(name, tuple(sorted(theirs - ours)), len(ours - theirs)))
    return tuple(measured)


def home(root: Path) -> Path:
    """The main checkout siblings are declared from, from any worktree (D.322, D.340).

    A CHECKOUT NO REPOSITORY HOLDS resolves from itself, as D.322 decided: git answered that.
    Any other way git cannot name the main checkout -- a bare main, a timeout -- is raised.
    """
    checkout = main_checkout(root)
    if isinstance(checkout, Path):
        return checkout
    if isinstance(checkout, GitObservationFailure) and not_a_repository(checkout):
        return root.resolve()
    raise unknown_main_checkout(root, checkout)


def _head(root: Path) -> str:
    """The sibling's checked-out commit and refs, or unknown when git cannot tell."""
    read = git_run("log", "-1", "--format=%H %D", cwd=root)
    return read.stdout.strip() if read.returncode == 0 else "unknown"


def _fetched(root: Path, branch: str) -> str | None:
    """origin's branch tip after a fetch, or None when origin cannot be fetched (D.493)."""
    fetched = git_run("fetch", "--quiet", "--end-of-options", "origin", branch, cwd=root)
    if fetched.returncode != 0:
        return None
    ref = f"refs/remotes/origin/{branch}"
    read = git_run("rev-parse", "--verify", "--end-of-options", ref, cwd=root)
    return read.stdout.strip() if read.returncode == 0 else None


def judge_fetched(siblings: Mapping[str, Path], branch: str) -> dict[str, str]:
    """Each sibling's fetched branch tip; any whose origin cannot be fetched is refused by name."""
    tips = {name: _fetched(root, branch) for name, root in siblings.items()}
    lost = tuple(name for name, tip in tips.items() if tip is None)
    if lost:
        raise PreconditionError(
            f"declared siblings whose origin cannot be fetched: {', '.join(lost)}",
            remediation="make each origin reachable, or correct its declared source",
            unfetched=lost,
        )
    return {name: tip for name, tip in tips.items() if tip is not None}


def fetched_tip(root: Path, branch: str) -> str:
    """The commit origin's branch holds after a fetch, never the one checked out (D.493)."""
    return judge_fetched({root.name: root}, branch)[root.name]


def locations(text: str, root: Path | None = None) -> dict[str, Path]:
    """Each declared sibling's location: ~ expanded, a relative path from the main checkout.

    root defaults to ROOT, read when called rather than bound at import, so a proof that points
    the module at another tree is honoured.
    """
    base = home(ROOT if root is None else root)
    return {
        name: (base / Path(path).expanduser()).resolve()
        for name, path in from_document(_Declared, tomllib.loads(text)).siblings.items()
    }


def main() -> int:
    """Measure every declared sibling against this checkout, judged on the spine."""
    text = DECLARED.read_text(encoding="utf-8") if DECLARED.exists() else ""
    declared = locations(text)
    missing = unreadable(declared)
    readable = {name: root for name, root in declared.items() if name not in missing}
    broken = unanswered(readable)
    try:
        # MEASURED AT ORIGIN'S TIP (D.493): a sibling's checkout may lag what it published.
        tips = judge_fetched(readable, "develop")
    except PreconditionError as lost:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, str(lost))
        return enforce(announce(COMMAND, stopped, "survey_unfetched", str(lost), {}))
    siblings = tuple(
        SiblingSurvey(
            name=item.name,
            head=tips.get(item.name, "unknown"),
            template_commit=template_commit(declared[item.name]),
            up=item.up,
            down=item.down,
            unaccounted=unaccounted(
                item.up, accounted(DECLARED.parent / "siblings" / f"{item.name}.toml")
            ),
        )
        for item in survey(ROOT, readable)
    )
    observed = CentralizationSurvey(
        hub=DECLARED.exists(),
        declared=tuple(declared),
        unreadable=missing,
        unanswered=broken,
        siblings=siblings,
    )
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = observed.model_dump(mode="json")
    if decision.action != "proceed":
        code = refusal_code(decision, "survey_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    lifted = sum(len(item.up) for item in siblings)
    message = f"{len(siblings)} sibling(s) measured; {lifted} capability(ies) the hub lacks"
    return enforce(announce(COMMAND, decision, "survey_measured", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
