# scripts/policy_headers.py
"""policy:headers -- every file this repository authors opens with its own path (D.351).

PORTED FROM cs1090a-recsys's policy:headers (RS.20). A file read on its own -- in a diff, a
search result, an agent's context -- says nothing about where it lives, and the path says it
in one line. Kept by habit, the convention lapses: a sibling found thirty-five files drifted,
and one renamed by git mv whose comment still named the old path, which is worse than none.

DERIVED, NEVER REMEMBERED. The expected text is the path git lists. It may sit in the first
three lines, room for a shebang and too few to bury it. Only formats with a known comment
syntax are asked: a marker invented for an unknown format is confident nonsense. What is not
ours to write is declared in contracts/authored-trees.toml with its reason.

ADAPTED. The hub was not clean when this landed, so its offenders are listed in
context/header-baseline.toml, which only shrinks: a new offender is refused, and an entry
that is no longer an offender is refused as stale until it leaves the list.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field, JsonValue, NonNegativeInt, ValidationError

from command_outcome import announce
from contract_base import Contract, from_document
from gitenv import git
from spine import decide, enforce, evaluate, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "policy:headers"
SUBJECT = "headers"
POLICY = ROOT / "policies" / "runs" / "headers"
ENTRYPOINT = "data.runs.headers.deny"
DECLARATION = Path("contracts") / "authored-trees.toml"
BASELINE = Path("context") / "header-baseline.toml"

# HOW MANY LINES MAY PRECEDE THE PATH: one for a shebang, and one spare.
HEAD = 3

# EVERY FORMAT THIS REPOSITORY WRITES THAT CAN CARRY A COMMENT. JSON has none.
COMMENTABLE = frozenset({".py", ".toml", ".yaml", ".yml", ".rego", ".nix", ".sh"})


class Vendored(Contract):
    """A tree kept from elsewhere, and why a header there is not ours to write."""

    prefix: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class AuthoredTrees(Contract):
    """authored-trees/v1: what this repository writes, and what it keeps from elsewhere."""

    CONTRACT_ID: ClassVar[str] = "authored-trees/v1"

    contract: Literal["authored-trees/v1"] = "authored-trees/v1"
    authored: tuple[str, ...]
    vendored: tuple[Vendored, ...] = ()

    def checks(self, relative: str) -> bool:
        """A file named as authored is ours wherever it sits; a vendored prefix exempts."""
        if relative in self.authored:
            return True
        if any(relative.startswith(entry.prefix) for entry in self.vendored):
            return False
        return any(relative.startswith(prefix) for prefix in self.authored)


class HeaderBaseline(Contract):
    """header-baseline/v1: the authored files that predate the rule; the list only shrinks."""

    CONTRACT_ID: ClassVar[str] = "header-baseline/v1"

    contract: Literal["header-baseline/v1"] = "header-baseline/v1"
    paths: tuple[str, ...]


class HeadersObservation(Contract):
    """headers-observation/v1: which authored files name their path, as git lists them."""

    CONTRACT_ID: ClassVar[str] = "headers-observation/v1"

    contract: Literal["headers-observation/v1"] = "headers-observation/v1"
    readable: bool
    detail: str
    checked: NonNegativeInt
    baselined: NonNegativeInt
    missing: tuple[str, ...]
    stale: tuple[str, ...]


def names_its_path(relative: str, text: str) -> bool:
    """Whether a file's opening lines carry its own repository path."""
    return any(relative in line for line in text.splitlines()[:HEAD])


def _unreadable(detail: str) -> HeadersObservation:
    return HeadersObservation(
        readable=False, detail=detail, checked=0, baselined=0, missing=(), stale=()
    )


def observe(root: Path) -> HeadersObservation:
    """Every authored, commentable file git lists, judged against the baseline."""
    try:
        declared = from_document(
            AuthoredTrees, tomllib.loads((root / DECLARATION).read_text(encoding="utf-8"))
        )
        baseline = from_document(
            HeaderBaseline, tomllib.loads((root / BASELINE).read_text(encoding="utf-8"))
        )
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as error:
        first = " / ".join(str(error).splitlines()[:2])
        return _unreadable(f"{DECLARATION} or {BASELINE}: {first}")
    listed = git("ls-files", "-z", cwd=root)
    if listed.returncode != 0:
        return _unreadable(f"git ls-files: {listed.stderr.strip()}")
    offenders: list[str] = []
    checked = 0
    for relative in sorted(name for name in listed.stdout.split("\0") if name):
        path = root / relative
        if Path(relative).suffix not in COMMENTABLE:
            continue
        if not declared.checks(relative) or not path.is_file():
            continue
        checked += 1
        if not names_its_path(relative, path.read_text(encoding="utf-8", errors="replace")):
            offenders.append(relative)
    return HeadersObservation(
        readable=True,
        detail="",
        checked=checked,
        baselined=len(baseline.paths),
        missing=tuple(path for path in offenders if path not in baseline.paths),
        stale=tuple(path for path in baseline.paths if path not in offenders),
    )


def main(root: Path = ROOT) -> int:
    """Refuse while any authored file fails to name its own path, judged on the spine."""
    observed = observe(root)
    found = evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "headers_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), {}))
    data: dict[str, JsonValue] = {"checked": observed.checked, "baselined": observed.baselined}
    message = (
        f"{observed.checked - observed.baselined} authored file(s) name their own path; "
        f"{observed.baselined} predate the rule on {BASELINE}"
    )
    return enforce(announce(COMMAND, decision, "headers_named", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
