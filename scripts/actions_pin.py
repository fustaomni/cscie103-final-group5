# scripts/actions_pin.py
"""actions:pin <owner/repo> -- an action's newest cooled release, pinned to its commit (D.370).

WHY THIS EXISTS. Every action a workflow here uses is pinned to a commit SHA with its tag as a
comment, and zizmor checks only that a pin is a SHA, never that it is the release the comment
names. A pin resolved by hand, or recalled, can name the wrong commit with nothing to catch it.

THE NEWEST STABLE RELEASE PAST THE COOLDOWN. A release younger than contracts/actions-pin.toml's
cooldown_days is skipped, as are drafts and prereleases: a freshly published release is the window
in which a compromised one goes unnoticed, the soak 2026 practice declares as a cooldown.

THE COMMIT FROM GITHUB'S COMMITS ENDPOINT. GET /repos/{owner}/{repo}/commits/{tag} answers the
commit a tag names, an annotated tag dereferenced, so the pin is the code, never the tag object.

EVERY gh CALL IS RECORDED, NEVER RAISED, as ci:report records its own (D.366).
"""

from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import TypeAdapter, ValidationError

from ci_report import Gh, GhCall
from command_outcome import announce
from contract_base import Contract, Reading
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "actions:pin"
SUBJECT = "actions_pin"
POLICY = ROOT / "policies" / "runs" / "actions_pin"
ENTRYPOINT = "data.runs.actions_pin.deny"
DECLARED = Path("contracts") / "actions-pin.toml"
# OWNER/REPO AND NOTHING ELSE: never an option, a URL or a path, before gh is asked.
ACTION_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][A-Za-z0-9._-]*")
FULL_SHA = re.compile(r"[0-9a-f]{40}")
# THE SHELL'S OWN "COMMAND NOT FOUND": a missing gh is evidence, never a crash.
NOT_FOUND = 127
SECONDS_PER_DAY = 86400


class ReleaseSeen(Contract):
    """One release as GitHub listed it, and how old it was when read."""

    tag: str
    published_at: datetime | None
    draft: bool
    prerelease: bool
    age_days: float | None


class ActionPin(Contract):
    """action-pin-evidence/v1: what GitHub answered for one action's releases and commit."""

    CONTRACT_ID: ClassVar[str] = "action-pin-evidence/v1"

    contract: Literal["action-pin-evidence/v1"] = "action-pin-evidence/v1"
    request: str
    action: str | None
    cooldown_days: int | None
    calls: tuple[GhCall, ...]
    releases: tuple[ReleaseSeen, ...] = ()
    cooled_tag: str | None = None
    commit: str | None = None


class ActionPinned(Contract):
    """What actions:pin announces: the uses line, the release's age, newer ones skipped."""

    action: str
    tag: str
    commit: str
    age_days: float
    uses: str
    skipped: tuple[ReleaseSeen, ...]


class _Declared(Reading):
    contract: Literal["actions-pin/v1"]
    cooldown_days: int


class _Release(Reading):
    tag_name: str
    published_at: datetime | None = None
    draft: bool = False
    prerelease: bool = False


class _Commit(Reading):
    sha: str


_RELEASES = TypeAdapter(tuple[_Release, ...])


def _gh(args: Sequence[str]) -> tuple[int, str]:
    try:
        result = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    except OSError:
        return NOT_FOUND, ""
    return result.returncode, result.stdout


def _cooldown(root: Path) -> int | None:
    """The declared cooldown, or None when contracts/actions-pin.toml is absent or unreadable."""
    try:
        text = (root / DECLARED).read_text(encoding="utf-8")
        return _Declared.model_validate(tomllib.loads(text)).cooldown_days
    except (OSError, tomllib.TOMLDecodeError, ValidationError):
        return None


def _age(published: datetime | None, now: datetime) -> float | None:
    """How many days before now a release was published, or None when GitHub gave no date."""
    if published is None:
        return None
    return (now - published).total_seconds() / SECONDS_PER_DAY


def observe(argv: Sequence[str], gh: Gh, now: datetime, root: Path) -> ActionPin:
    """Read the cooldown, ask gh for the releases, then for the cooled release's commit."""
    request = " ".join(argv)
    action = argv[0] if len(argv) == 1 and ACTION_NAME.fullmatch(argv[0]) else None
    cooldown = _cooldown(root)
    calls: list[GhCall] = []
    releases: tuple[ReleaseSeen, ...] = ()

    def ask(*args: str) -> str | None:
        code, out = gh(args)
        calls.append(GhCall(args=args, exit_code=code))
        return out if code == 0 else None

    def seen(tag: str | None = None, commit: str | None = None) -> ActionPin:
        return ActionPin(
            request=request,
            action=action,
            cooldown_days=cooldown,
            calls=tuple(calls),
            releases=releases,
            cooled_tag=tag,
            commit=commit,
        )

    if action is None:
        return seen()
    if cooldown is None:
        return seen()
    limit = cooldown
    listed = ask("api", f"repos/{action}/releases?per_page=30")
    if listed is None:
        return seen()
    newest_first = sorted(
        _RELEASES.validate_json(listed),
        key=lambda release: release.published_at or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )
    releases = tuple(
        ReleaseSeen(
            tag=release.tag_name,
            published_at=release.published_at,
            draft=release.draft,
            prerelease=release.prerelease,
            age_days=_age(release.published_at, now),
        )
        for release in newest_first
    )
    cooled = next(
        (
            release
            for release in releases
            if not release.draft
            and not release.prerelease
            and release.age_days is not None
            and release.age_days >= limit
        ),
        None,
    )
    if cooled is None:
        return seen()
    got = ask("api", f"repos/{action}/commits/{cooled.tag}")
    if got is None:
        return seen(cooled.tag)
    sha = _Commit.model_validate_json(got).sha
    return seen(cooled.tag, sha if FULL_SHA.fullmatch(sha) else None)


def _pinned(observed: ActionPin) -> ActionPinned | None:
    """The pin to announce, once the evidence holds an action, a cooled tag and its commit."""
    if observed.action is None or observed.cooled_tag is None or observed.commit is None:
        return None
    index = next(i for i, r in enumerate(observed.releases) if r.tag == observed.cooled_tag)
    cooled = observed.releases[index]
    return ActionPinned(
        action=observed.action,
        tag=cooled.tag,
        commit=observed.commit,
        age_days=cooled.age_days or 0.0,
        uses=f"{observed.action}@{observed.commit} # {cooled.tag}",
        skipped=observed.releases[:index],
    )


def main(
    argv: Sequence[str] | None = None,
    gh: Gh = _gh,
    now: datetime | None = None,
    root: Path = ROOT,
) -> int:
    """actions:pin <owner/repo>: the uses line to pin, or why no release could be pinned.

    gh, the clock and the repository root are the command's effects, passed in so its whole
    run is proven (D.367).
    """
    asked = sys.argv[1:] if argv is None else argv
    observed = observe(asked, gh, now or datetime.now(UTC), root)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    pinned = _pinned(observed)
    if decision.action != "proceed" or pinned is None:
        code = refusal_code(decision, "actions_pin_refused")
        data = observed.model_dump(mode="json")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"{pinned.uses} ({pinned.age_days:.0f} days old)"
    # JSON MODE (D.367): a plain dump keeps tuples and datetimes, which announce refuses.
    data = pinned.model_dump(mode="json")
    return enforce(announce(COMMAND, decision, "action_pinned", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
