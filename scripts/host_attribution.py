# scripts/host_attribution.py
"""host:attribution [--repo <owner/name>] -- the host shows only declared attribution (D.686).

A rewritten history is clean on its branches, yet the host keeps more than branches: the
commits its pull-request refs hold, the contributors list it computes from them, and the
texts of pull requests, issues, comments and releases. This observes all of them through the
host's API and runs.host_attribution judges them as commit messages are judged (D.540): a
contributor no contract declares, and a trailer contracts/trailers.toml does not declare,
whether in a kept commit or in a text, is refused.

TRAILERS ARE A FINAL PARAGRAPH OF TRAILER-SHAPED LINES, as git reads them; a commit's subject
paragraph is never one. FETCH IS INJECTED: main takes the reader, so the proofs judge a fake
host and the task reads the real one through gh at the bounded runner, one item per line.
"""

from __future__ import annotations

import re
import sys
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Annotated, ClassVar, Literal

from pydantic import JsonValue, StringConstraints

from bounded import Exited, run
from command_outcome import announce
from contract_base import Contract, Reading, from_document
from library_errors import ToolFailedError
from plan_read import API_VERSION, GH_DEADLINE
from project_identity import load
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "host:attribution"
SUBJECT = "host_attribution"
POLICY = ROOT / "policies" / "runs" / "host_attribution"
ENTRYPOINT = "data.runs.host_attribution.deny"
USAGE = "usage: mise run run host:attribution [-- --repo <owner/name>]"
GITHUB = "https://github.com/"
PER_PAGE = 100
EACH = ".[] | tojson"
TRAILER = re.compile(r"^([A-Za-z][A-Za-z0-9-]*):\s+\S")
# F.213: a declared automation is a GitHub App bot login, so no person is declared through it.
BOT = r"^[A-Za-z0-9][A-Za-z0-9-]*\[bot\]$"

Payload = list[dict[str, object]]
Fetch = Callable[[str], Payload]


class Shown(Contract):
    """One thing the host shows, named for a reader, with the trailer keys it carries."""

    where: str
    trailers: tuple[str, ...]


class HostAttribution(Contract):
    """host-attribution/v1: what the host shows beside what the repository declares."""

    CONTRACT_ID: ClassVar[str] = "host-attribution/v1"

    contract: Literal["host-attribution/v1"] = "host-attribution/v1"
    repository: str
    declared_keys: tuple[str, ...]
    declared_people: tuple[str, ...]
    contributors: tuple[str, ...]
    kept: tuple[Shown, ...]
    texts: tuple[Shown, ...]


class _Keys(Reading):
    keys: tuple[str, ...] = ()


class _Person(Reading):
    github: str


class _Collaborators(Reading):
    collaborators: tuple[_Person, ...] = ()


class _Maintainers(Reading):
    maintainers: tuple[str, ...] = ()


class _Automations(Reading):
    """F.213: the automation logins the host may list as contributors, each a GitHub App bot."""

    automations: tuple[Annotated[str, StringConstraints(pattern=BOT)], ...] = ()


class _Item(Reading):
    """Any one item a list endpoint returns; only the fields judged here are read."""

    item: dict[str, JsonValue]


def trailer_keys(text: str, *, subject: bool) -> tuple[str, ...]:
    """The keys of the final paragraph when every line of it is trailer-shaped."""
    paragraphs = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    if subject:
        paragraphs = paragraphs[1:]
    if not paragraphs:
        return ()
    lines = [line for line in paragraphs[-1].splitlines() if line.strip()]
    matched = [TRAILER.match(line) for line in lines]
    if not all(matched):
        return ()
    return tuple(found.group(1) for found in matched if found is not None)


def _fetch(endpoint: str) -> Payload:
    """Every item of one GitHub list, all pages, through gh at the bounded runner."""
    joiner = "&" if "?" in endpoint else "?"
    header = f"X-GitHub-Api-Version: {API_VERSION}"
    path = f"{endpoint}{joiner}per_page={PER_PAGE}"
    command = ["gh", "api", "--paginate", "-H", header, path, "--jq", EACH]
    done = run(command, deadline=GH_DEADLINE, cwd=ROOT)
    if not (isinstance(done.termination, Exited) and done.termination.code == 0):
        raise ToolFailedError(
            f"gh api {endpoint} did not answer: {done.stderr.strip()}",
            remediation="Run gh auth status, then host:attribution again.",
            tool="gh",
        )
    items: Payload = []
    for line in done.stdout.splitlines():
        if line.strip():
            parsed = _Item.model_validate_json(f'{{"item": {line}}}').item
            row: dict[str, object] = {key: value for key, value in parsed.items()}
            items.append(row)
    return items


def _text(item: dict[str, object], key: str) -> str:
    value = item.get(key)
    return value if isinstance(value, str) else ""


def _declared(root: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The declared trailer keys, and every declared login: maintainers, collaborators, bots."""
    contracts = root / "contracts"

    def text(name: str) -> str:
        return (contracts / name).read_text(encoding="utf-8")

    keys = from_document(_Keys, tomllib.loads(text("trailers.toml"))).keys
    invited = from_document(_Collaborators, tomllib.loads(text("collaborators.toml")))
    held = from_document(_Maintainers, tomllib.loads(text("maintainers.toml")))
    bots = from_document(_Automations, tomllib.loads(text("automations.toml")))
    people = (
        *held.maintainers,
        *(one.github for one in invited.collaborators),
        *bots.automations,
    )
    return keys, tuple(sorted({person.lower() for person in people}))


def observe(root: Path, repository: str, fetch: Fetch) -> HostAttribution:
    """What the host shows for repository, read in full before any verdict."""
    keys, people = _declared(root)
    base = f"repos/{repository}"
    contributors = tuple(
        sorted({_text(one, "login").lower() for one in fetch(f"{base}/contributors")})
    )
    kept: list[Shown] = []
    texts: list[Shown] = []
    for pull in fetch(f"{base}/pulls?state=all"):
        where = f"pull request {pull.get('number')}"
        texts.append(Shown(where=where, trailers=trailer_keys(_text(pull, "body"), subject=False)))
        for commit in fetch(f"{base}/pulls/{pull.get('number')}/commits"):
            inner = commit.get("commit")
            message = _text(inner, "message") if isinstance(inner, dict) else ""
            kept.append(Shown(where=where, trailers=trailer_keys(message, subject=True)))
    for issue in fetch(f"{base}/issues?state=all"):
        if "pull_request" not in issue:
            where = f"issue {issue.get('number')}"
            body = _text(issue, "body")
            texts.append(Shown(where=where, trailers=trailer_keys(body, subject=False)))
    for kind in ("issues/comments", "pulls/comments"):
        for comment in fetch(f"{base}/{kind}"):
            where = f"comment {comment.get('id')}"
            body = _text(comment, "body")
            texts.append(Shown(where=where, trailers=trailer_keys(body, subject=False)))
    for release in fetch(f"{base}/releases"):
        where = f"release {_text(release, 'tag_name')}"
        body = _text(release, "body")
        texts.append(Shown(where=where, trailers=trailer_keys(body, subject=False)))
    return HostAttribution(
        repository=repository,
        declared_keys=keys,
        declared_people=people,
        contributors=contributors,
        kept=tuple(kept),
        texts=tuple(texts),
    )


def _repository(root: Path) -> str:
    return load(root).repository.removeprefix(GITHUB)


def main(
    argv: Sequence[str] | None = None, *, root: Path = ROOT, fetch: Fetch | None = None
) -> int:
    """host:attribution: observed, judged by runs.host_attribution, reported in one pass."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args and (len(args) != 2 or args[0] != "--repo"):
        rejected = schema_verdict(SUBJECT, HostAttribution, USAGE)
        return enforce(announce(COMMAND, decide(rejected), "usage_invalid", reasons(rejected), {}))
    try:
        repository = args[1] if args else _repository(root)
        observed = observe(root, repository, fetch or _fetch)
    except (OSError, ValueError, ToolFailedError) as unreadable:
        reason = f"what the host shows could not be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "evidence_unreadable", reason, {}))
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "host_attribution_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    shown = len(observed.kept) + len(observed.texts)
    message = f"{observed.repository}: {shown} kept commit(s) and text(s), all attribution declared"
    return enforce(announce(COMMAND, decision, "host_attribution_declared", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
