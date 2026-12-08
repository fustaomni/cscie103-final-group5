# scripts/readme_render.py
"""README.md is rendered from the project's contracts, never written by hand (A.11).

The team, the delivery timeline and the deck are data: contracts/team.toml,
contracts/timeline.toml and contracts/deck.toml. render() turns them into README.md, and
tests/test_readme.py compares the committed README with a fresh render, so an edit to the
README alone, or to a contract without re-rendering, is refused by the gate.
"""

from __future__ import annotations

import datetime
import hashlib
import importlib
import sys
import tomllib
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from gitenv import git
from plan_models import PlanObservation
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
README = "README.md"
TEAM = "contracts/team.toml"
TIMELINE = "contracts/timeline.toml"
DECK = "contracts/deck.toml"
# F.117: the newest plan:status decision, committed so the README shows the plan's live status.
OBSERVATION = "context/plan-observation.json"
RULES = "contracts/readme-rules.toml"
POINTS = "contracts/enforcement-points.toml"
SUBJECT = "readme"
POLICY = ROOT / "policies" / "runs" / "readme"
ENTRYPOINT = "data.runs.readme.deny"
COMMAND = "readme:render"
WRITE = "--write"
USAGE = "usage: mise run run readme:render [--write]"


class Role(Contract):
    """One role: what it owns and the role that backs it up."""

    role: str
    owns: str
    backup: str


class Team(Contract):
    """team/v1: contracts/team.toml. Roles only, never a person's name (A.25)."""

    CONTRACT_ID: ClassVar[str] = "team/v1"
    contract: Literal["team/v1"] = "team/v1"
    project: str
    dataset: str
    roles: tuple[Role, ...]


class Deliverable(Contract):
    """One deliverable, its due date and the plan step that delivers it."""

    name: str
    due: datetime.date
    step: str


class Timeline(Contract):
    """timeline/v1: contracts/timeline.toml."""

    CONTRACT_ID: ClassVar[str] = "timeline/v1"
    contract: Literal["timeline/v1"] = "timeline/v1"
    deliverables: tuple[Deliverable, ...]


class Deck(Contract):
    """deck/v1: contracts/deck.toml."""

    CONTRACT_ID: ClassVar[str] = "deck/v1"
    contract: Literal["deck/v1"] = "deck/v1"
    slides: int
    presented: datetime.date
    steps: tuple[str, ...]


class RuleGroup(Contract):
    """One enforced rule group: its policy package, its contract and the proof that bites."""

    package: str
    contract: str
    proof: str


class ReadmeRules(Contract):
    """readme-rules/v1: contracts/readme-rules.toml, the rule groups the README states."""

    CONTRACT_ID: ClassVar[str] = "readme-rules/v1"
    contract: Literal["readme-rules/v1"] = "readme-rules/v1"
    rules: tuple[RuleGroup, ...]


class ReadmeCheck(Contract):
    """readme-check/v2: the committed README's digest beside its fresh render's."""

    CONTRACT_ID: ClassVar[str] = "readme-check/v2"
    contract: Literal["readme-check/v2"] = "readme-check/v2"
    committed: str | None
    rendered: str
    hand_written: tuple[str, ...]


class _Point(Reading):
    package: str
    kind: str
    name: str


class _Points(Reading):
    points: tuple[_Point, ...] = ()


def _load[C: Contract](model: type[C], root: Path, path: str) -> C:
    return from_document(model, tomllib.loads((root / path).read_text(encoding="utf-8")))


def _titles(root: Path, package: str) -> tuple[str, ...]:
    """Each rule title the package's policy declares in METADATA after its package line."""
    folder = root / "policies" / Path(*package.split("."))
    titles: list[str] = []
    for rego in sorted(folder.glob("*.rego")):
        declared = False
        for line in rego.read_text(encoding="utf-8").splitlines():
            declared = declared or line.startswith("package ")
            if declared and line.startswith("# title: "):
                titles.append(line.removeprefix("# title: ").strip())
    if not titles:
        raise ValueError(f"{package} declares no rule title under {folder}")
    return tuple(titles)


def _contract(name: str) -> str:
    """The contract a rule names, refused unless it is a Contract the code defines."""
    module, _, model = name.partition(".")
    found = getattr(importlib.import_module(module), model, None)
    if not (isinstance(found, type) and issubclass(found, Contract)):
        raise ValueError(f"{name} is not a contract")
    return name


def rules_section(root: Path = ROOT) -> list[str]:
    """The rules the repository enforces, each with its contract, policy, point and proof."""
    rules = _load(ReadmeRules, root, RULES)
    text = (root / POINTS).read_text(encoding="utf-8")
    points = from_document(_Points, tomllib.loads(text)).points
    lines = [
        "## Rules the repository enforces",
        "",
        "| Rules | Contract | Policy | Enforcement point | Proof |",
        "|---|---|---|---|---|",
    ]
    for rule in rules.rules:
        held = [f"{one.kind} {one.name}" for one in points if one.package == rule.package]
        held = [one for one in held if not one.startswith("planned ")]
        if not held:
            raise ValueError(f"{rule.package} has no held enforcement point in {POINTS}")
        if not (root / rule.proof).is_file():
            raise ValueError(f"{rule.package} names a proof that does not exist: {rule.proof}")
        titles = "; ".join(_titles(root, rule.package))
        contract = _contract(rule.contract)
        point = ", ".join(held)
        lines.append(f"| {titles} | {contract} | {rule.package} | {point} | {rule.proof} |")
    return lines


def observation_from(text: str) -> PlanObservation:
    """A committed plan:status observation, validated at the boundary."""
    return PlanObservation.model_validate_json(text)


def _observation(root: Path) -> PlanObservation | None:
    path = root / OBSERVATION
    return observation_from(path.read_text(encoding="utf-8")) if path.is_file() else None


def status_section(observation: PlanObservation | None) -> list[str]:
    """The plan's live status: plan:status's recorded decision, counted by state (F.117)."""
    lines = ["## Plan status", ""]
    if observation is None:
        return [*lines, f"Not yet observed: {OBSERVATION} is not committed.", ""]
    counts = Counter(entry.state for entry in observation.status.steps.values())
    when = observation.observed_at.isoformat()
    lines += [f"Observed on {observation.ref} at {observation.commit[:12]}, {when}.", ""]
    lines += [f"- {state}: {count}" for state, count in sorted(counts.items())]
    return [*lines, ""]


def render(root: Path = ROOT) -> str:
    """README.md exactly, rendered from the three contracts."""
    team = _load(Team, root, TEAM)
    timeline = _load(Timeline, root, TIMELINE)
    deck = _load(Deck, root, DECK)
    due = sorted(timeline.deliverables, key=lambda one: one.due)
    lines = [
        f"# {team.project}",
        "",
        f"<!-- Rendered by scripts/readme_render.py from {TEAM}, {TIMELINE} and {DECK}. -->",
        "",
        f"Dataset: {team.dataset}",
        "",
        "## Team",
        "",
        "| Role | Owns | Backup |",
        "|---|---|---|",
        *(f"| {one.role} | {one.owns} | {one.backup} |" for one in team.roles),
        "",
        "## Delivery timeline",
        "",
        "| Due | Deliverable | Plan step |",
        "|---|---|---|",
        *(f"| {one.due.isoformat()} | {one.name} | {one.step} |" for one in due),
        "",
        "## Final deck",
        "",
        f"{deck.slides} slides, presented {deck.presented.isoformat()} ({', '.join(deck.steps)}).",
        "",
        *status_section(_observation(root)),
        *rules_section(root),
    ]
    return "\n".join(lines) + "\n"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def split_listing(output: str) -> tuple[str, ...]:
    """Each path a NUL-terminated `git ls-files -z` listing names (F.114)."""
    return tuple(name for name in output.split("\0") if name)


def _hand_written(root: Path) -> tuple[str, ...]:
    """Every tracked Markdown file but README.md: each is hand-written prose (F.114)."""
    listed = git("ls-files", "-z", "--", "*.md", cwd=root)
    if listed.returncode != 0:
        raise OSError(f"git ls-files: {listed.stderr.strip()}")
    names = split_listing(listed.stdout)
    return tuple(sorted(name for name in names if name != README))


def observe(root: Path = ROOT) -> ReadmeCheck:
    """The committed README's digest beside its fresh render's, validated at the boundary."""
    target = root / README
    committed = _digest(target.read_text(encoding="utf-8")) if target.is_file() else None
    rendered = _digest(render(root))
    return ReadmeCheck(committed=committed, rendered=rendered, hand_written=_hand_written(root))


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, ReadmeCheck, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "readme_invalid", reasons(rejected), {}))


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    """readme:render [--write] -- README.md judged against its render by runs.readme (A.11)."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args not in ([], [WRITE]):
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage_invalid", USAGE, {}))
    try:
        if args == [WRITE]:
            (root / README).write_text(render(root), encoding="utf-8")
        observed = observe(root)
    except (OSError, ValueError) as failure:
        return _unjudged(f"{README} cannot be rendered: {failure}")
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "readme_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    return enforce(announce(COMMAND, decision, "readme_kept", f"{README} is its render", {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
