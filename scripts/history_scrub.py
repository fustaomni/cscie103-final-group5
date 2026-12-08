# scripts/history_scrub.py
"""history:scrub -- remove every refused commit-message line from history, and no more (D.541).

WHICH LINES: runs.commit_message decides, as at commit-msg, pre-push and in CI (D.540). A commit
is affected when its message is refused, and each line of its trailer block is judged alone, so
only refused lines go; the subject and body are never touched. WHICH COMMITS: the affected and
their descendants. Every other commit passes through fast-export and fast-import verbatim, its
id and signature unchanged. history-scrub/v1 records it all, and runs.history_scrub allows the
push only when no refused line remains, every ref keeps its tree, the rewritten set is the
expected one and only rewritten commits lost a signature: one atomic lease per changed ref.

A FRESH MIRROR, NEVER A CHECKOUT (D.551): the scrub runs in a mirror clone of the remote, so it
rewrites exactly the refs the remote holds and leaves every working clone untouched. Without
--push it reports what it would rewrite and changes nothing anywhere.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal, Protocol, TypedDict, get_args

from pydantic import JsonValue, TypeAdapter

import commit_message
from bounded import Exited
from command_outcome import announce
from contract_base import Contract, Reading
from gitenv import git, scrubbed_env
from nix_remediation import ActionableError
from safe_exec import ExecRequest
from safe_exec import run as run_bounded
from spine import Decision, decide, enforce, evaluate, refusal_code

ROOT = Path(__file__).resolve().parent.parent
SUBJECT = "history_scrub"
POLICY = ROOT / "policies" / "runs" / "history_scrub"
ENTRYPOINT = "data.runs.history_scrub.deny"
SOURCE = "history:scrub"
RULESET = ROOT / "contracts" / "ruleset-develop-and-main.json"
LISTING = "repos/{owner}/{repo}/rulesets"
# D.559: every ruleset a target declares against a rewrite, each in its own contract.
GUARDS = "ruleset-*.json"
# D.560: git's trailer grammar, the one detection reads through: a key of ASCII letters, digits
# and hyphens, any spaces or tabs, then the separator; the value may follow with no space.
TRAILER = re.compile(r"^[A-Za-z0-9-]+[ \t]*:")
MARK = re.compile(r"^(:\d+) ([0-9a-f]+)$")
REFS = ("refs/heads", "refs/tags")
# D.633: the history a push can carry is what a branch or tag reaches. A mirror also holds the
# host's read-only pull-request refs, whose commits no push can change.
PUSHABLE = ("--branches", "--tags")
REF_FORMAT = "--format=%(refname) %(objectname)"
EXPORT = ("fast-export", *PUSHABLE, "--show-original-ids", "--signed-commits=verbatim")
IMPORT = ("fast-import", "--force", "--quiet")


class ScrubError(ActionableError):
    """git could not show or rewrite the history: the scrub halts, it never guesses."""

    code = "ERR_HISTORY_SCRUB_UNOBSERVED"


class RefChange(Contract):
    """One branch or tag: the commit and tree it held before the scrub and after it."""

    name: str
    before: str
    after: str
    tree_before: str
    tree_after: str


class Scrub(Contract):
    """history-scrub/v1: what the scrub found, expected, rewrote and left behind."""

    CONTRACT_ID: ClassVar[str] = "history-scrub/v1"

    contract: Literal["history-scrub/v1"] = "history-scrub/v1"
    refs: tuple[RefChange, ...]
    affected: tuple[str, ...]
    expected: tuple[str, ...]
    rewritten: tuple[str, ...]
    remaining: tuple[str, ...]
    lost_signatures: tuple[str, ...]
    uncovered: tuple[str, ...] = ()
    host_signatures: tuple[str, ...] = ()
    residue: tuple[str, ...] = ()


def _out(repo: Path, *args: str) -> str:
    done = git(*args, cwd=repo)
    if done.returncode != 0:
        raise ScrubError(
            f"git {' '.join(args)} failed: {done.stderr.strip()}",
            remediation="run history:scrub in a repository git can read",
        )
    return done.stdout


def refused(
    declared: commit_message.TrailerDeclaration,
    sha: str,
    subject: str,
    trailers: tuple[commit_message.Trailer, ...],
) -> bool:
    """runs.commit_message's answer for one message, or for one trailer line alone."""
    # BY NAME (D.541): the evidence audit resolves a contract built by its bare name.
    from commit_message import CommitMessages, MessageTrailers

    message = MessageTrailers(sha=sha, subject=subject, trailers=trailers)
    observed = CommitMessages(source=SOURCE, declared=declared, commits=(message,))
    found = evaluate(
        observed, commit_message.SUBJECT, commit_message.POLICY, commit_message.ENTRYPOINT
    )
    return decide(found).action != "proceed"


def _refused_commits(repo: Path, declared: commit_message.TrailerDeclaration) -> tuple[str, ...]:
    """Every commit on any ref whose message runs.commit_message refuses."""
    commits = commit_message.observe_range(commit_message.EVERY_REF, repo)
    return tuple(c.sha for c in commits if refused(declared, c.sha, c.subject, c.trailers))


def _pushable(repo: Path) -> frozenset[str]:
    """Every commit a branch or tag reaches: the history a push can carry (D.633)."""
    return frozenset(_out(repo, "rev-list", *PUSHABLE).split())


def affected_commits(repo: Path, declared: commit_message.TrailerDeclaration) -> tuple[str, ...]:
    """Every refused commit a branch or tag reaches: what the rewrite must change (D.633)."""
    reach = _pushable(repo)
    return tuple(sha for sha in _refused_commits(repo, declared) if sha in reach)


def residue_commits(repo: Path, declared: commit_message.TrailerDeclaration) -> tuple[str, ...]:
    """Every refused commit only a hidden ref holds: residue no push can clear (D.633)."""
    reach = _pushable(repo)
    return tuple(sha for sha in _refused_commits(repo, declared) if sha not in reach)


def held_refs(repo: Path) -> dict[str, tuple[str, str]]:
    """Each branch and tag: the commit it names and that commit's tree."""
    listed = _out(repo, "for-each-ref", REF_FORMAT, *REFS)
    held: dict[str, tuple[str, str]] = {}
    for line in listed.splitlines():
        name, sha = line.split()
        held[name] = (sha, _out(repo, "rev-parse", f"{sha}^{{tree}}").strip())
    return held


def descendants(repo: Path, affected: tuple[str, ...]) -> tuple[str, ...]:
    """The affected commits and every commit descending from one, parents before children."""
    listed = _out(repo, "rev-list", *PUSHABLE, "--parents", "--topo-order", "--reverse")
    marked = set(affected)
    expected: list[str] = []
    for line in listed.splitlines():
        sha, *parents = line.split()
        if sha in marked or marked.intersection(parents):
            marked.add(sha)
            expected.append(sha)
    return tuple(expected)


def plan(repo: Path) -> Scrub:
    """What a scrub of every ref would rewrite, observed before anything changes."""
    declared = commit_message.declaration()
    affected = affected_commits(repo, declared)
    refs = tuple(
        RefChange(name=name, before=sha, after=sha, tree_before=tree, tree_after=tree)
        for name, (sha, tree) in held_refs(repo).items()
    )
    expected = descendants(repo, affected) if affected else ()
    return Scrub(
        residue=residue_commits(repo, declared),
        refs=refs,
        affected=affected,
        expected=expected,
        rewritten=(),
        remaining=(),
        lost_signatures=(),
    )


def scrubbed(message: str, declared: commit_message.TrailerDeclaration, sha: str) -> str:
    """The message without the trailer lines runs.commit_message refuses, each judged alone."""
    lines = message.rstrip("\n").split("\n")
    blank = max((at for at, line in enumerate(lines) if not line.strip()), default=-1)
    if blank <= 0:
        return message
    subject, block = lines[0], lines[blank + 1 :]
    # FOLDED VALUES GO WITH THEIR KEY (D.560): git reads an indented line as the value's
    # continuation, so a refused trailer takes its continuation lines with it.
    kept: list[str] = []
    dropping = False
    for line in block:
        if dropping and line[:1] in (" ", "\t"):
            continue
        found = commit_message.trailer(line) if TRAILER.match(line) else None
        dropping = found is not None and refused(declared, sha, subject, (found,))
        if not dropping:
            kept.append(line)
    body = lines[:blank]
    while body and not body[-1].strip():
        body.pop()
    return "\n".join([*body, "", *kept] if kept else body) + "\n"


# THE HOSTING SERVICE'S OWN TEXT (D.562): a pull request description, a review comment and an
# issue comment keep their own copies beside the history. The same predicate judges them.
HostedKind = Literal["description", "review_comment", "issue_comment"]
HOSTED_KINDS: tuple[HostedKind, ...] = get_args(HostedKind)


class HostedText(Contract):
    """One text the hosting service keeps beside the history (D.562)."""

    kind: HostedKind
    id: str
    body: str


class HostedScrub(Contract):
    """The texts a hosted scrub edited, and those whose kept revisions still hold a line."""

    edited: tuple[str, ...]
    revisions: tuple[str, ...]


class Host(Protocol):
    """The hosting service's texts: listed, edited, read back, and their revisions (D.562)."""

    def texts(self) -> tuple[HostedText, ...]: ...

    def edit(self, text: HostedText, body: str) -> None: ...

    def read(self, text: HostedText) -> str: ...

    def revisions(self, text: HostedText) -> tuple[str, ...]: ...


HOSTED_LINES = ROOT / "contracts" / "hosted-lines.toml"
EDITS = (
    "query($id: ID!) { node(id: $id) { ... on Comment {"
    " edits: userContentEdits(first: 100) { nodes { diff } } } } }"
)


class HostedLines(Contract):
    """hosted-lines/v1: lines a hosted text may not keep, each a pattern searched per line."""

    CONTRACT_ID: ClassVar[str] = "hosted-lines/v1"
    contract: Literal["hosted-lines/v1"] = "hosted-lines/v1"
    refused: tuple[str, ...]


def hosted_lines() -> tuple[re.Pattern[str], ...]:
    """The patterns contracts/hosted-lines.toml declares, compiled (D.604)."""
    text = HOSTED_LINES.read_text(encoding="utf-8")
    declared = HostedLines.model_validate(tomllib.loads(text), strict=False)
    return tuple(re.compile(pattern) for pattern in declared.refused)


GH_DEADLINE = 300.0
# WHAT gh NEEDS FROM THIS PROCESS AND NOTHING MORE (D.604): its config, its token and PATH.
GH_ENVIRONMENT = ("HOME", "PATH", "GH_TOKEN", "GH_HOST", "GH_CONFIG_DIR", "XDG_CONFIG_HOME")
_Item = dict[str, JsonValue]
PAGES = TypeAdapter(list[list[_Item]])
BODY = TypeAdapter(_Item)


class _EditNode(TypedDict):
    diff: str | None


class _Edits(TypedDict):
    nodes: list[_EditNode]


class _Node(TypedDict):
    edits: _Edits


class _Data(TypedDict):
    node: _Node


class _Answer(TypedDict):
    data: _Data


ANSWER = TypeAdapter(_Answer)


def _gh_environment() -> dict[str, str]:
    """The variables gh needs, taken from this process; nothing else is passed on."""
    return {key: os.environ[key] for key in GH_ENVIRONMENT if key in os.environ}


class GhHost:
    """One named repository's hosted texts, through gh's REST and GraphQL calls (D.604)."""

    PATHS: ClassVar[dict[str, str]] = {
        "description": "pulls",
        "review_comment": "pulls/comments",
        "issue_comment": "issues/comments",
    }

    def __init__(self, repository: str) -> None:
        self.repository = repository
        self.nodes: dict[tuple[str, str], str] = {}

    def _gh(self, *args: str) -> str:
        program = shutil.which("gh")
        if program is None:
            raise ScrubError("gh is not on PATH", remediation="install the GitHub CLI")
        request = ExecRequest(
            program=program,
            arguments=("api", *args),
            deadline_seconds=GH_DEADLINE,
            environment=_gh_environment(),
        )
        done = run_bounded(request)
        if not isinstance(done.termination, Exited) or done.termination.code != 0:
            raise ScrubError(
                f"gh api {' '.join(args)} failed: {done.stderr.strip()}",
                remediation="sign gh in with a token that can edit this repository",
            )
        return done.stdout

    def _endpoint(self, text: HostedText) -> str:
        return f"repos/{self.repository}/{self.PATHS[text.kind]}/{text.id}"

    def texts(self) -> tuple[HostedText, ...]:
        found: list[HostedText] = []
        for kind in HOSTED_KINDS:
            listing = f"repos/{self.repository}/{self.PATHS[kind]}?state=all&per_page=100"
            pages = PAGES.validate_json(self._gh("--paginate", "--slurp", listing))
            for item in (entry for page in pages for entry in page):
                key = str(item["number"] if kind == "description" else item["id"])
                self.nodes[(kind, key)] = str(item["node_id"])
                found.append(HostedText(kind=kind, id=key, body=str(item["body"] or "")))
        return tuple(found)

    def edit(self, text: HostedText, body: str) -> None:
        self._gh("--method", "PATCH", self._endpoint(text), "-f", f"body={body}")

    def read(self, text: HostedText) -> str:
        return str(BODY.validate_json(self._gh(self._endpoint(text)))["body"] or "")

    def revisions(self, text: HostedText) -> tuple[str, ...]:
        node = self.nodes.get((text.kind, text.id))
        if node is None:
            return ()
        reply = self._gh("graphql", "-f", f"query={EDITS}", "-f", f"id={node}")
        edits = ANSWER.validate_json(reply)["data"]["node"]["edits"]["nodes"]
        return tuple(str(edit["diff"] or "") for edit in edits)


def _hosted_body(body: str, declared: commit_message.TrailerDeclaration, at: str) -> str:
    """A hosted text without its refused lines, or exactly as it was when none is refused."""
    normal = body.replace("\r\n", "\n")
    refused = hosted_lines()
    lines = [line for line in normal.split("\n") if not any(p.search(line) for p in refused)]
    kept = scrubbed("\n".join(lines), declared, at)
    return body if kept.rstrip("\n") == normal.rstrip("\n") else kept


def scrub_hosted(host: Host) -> HostedScrub:
    """Each hosted text loses exactly its refused lines, verified by reading it back (D.562)."""
    declared = commit_message.declaration()
    edited: list[str] = []
    for text in host.texts():
        kept = _hosted_body(text.body, declared, text.id)
        if kept == text.body:
            continue
        host.edit(text, kept)
        if host.read(text) != kept:
            raise ScrubError(
                f"{text.kind} {text.id} still reads as it did before its edit",
                remediation="give the token write access to this text, then run history:scrub",
            )
        edited.append(text.id)
    revisions = tuple(
        text.id
        for text in host.texts()
        if any(_hosted_body(old, declared, text.id) != old for old in host.revisions(text))
    )
    return HostedScrub(edited=tuple(edited), revisions=revisions)


def _data(stream: bytes, at: int, header: bytes) -> tuple[bytes, int]:
    size = int(header.split(b" ", 1)[1])
    return stream[at : at + size], at + size


def edit(
    stream: bytes,
    affected: frozenset[str],
    expected: frozenset[str],
    declared: commit_message.TrailerDeclaration,
) -> tuple[bytes, dict[str, str], tuple[str, ...]]:
    """The fast-export stream with refused lines removed, every signature kept (D.626).

    Returns the edited stream, each commit's mark mapped to its original id, and the original
    signed commits the rewrite invalidates, which fast-import signs again.
    """
    out = bytearray()
    marks: dict[str, str] = {}
    lost: list[str] = []
    kind, mark, original = b"", "", ""
    at = 0
    while at < len(stream):
        end = stream.find(b"\n", at)
        end = len(stream) if end < 0 else end
        line, at = stream[at:end], end + 1
        if line.startswith((b"commit ", b"tag ", b"reset ")) or line == b"blob":
            kind, mark, original = line.split(b" ", 1)[0], "", ""
        elif line.startswith(b"mark "):
            mark = line[5:].decode()
        elif line.startswith(b"original-oid "):
            original = line[13:].decode()
            if kind == b"commit" and mark:
                marks[mark] = original
        elif line.startswith(b"gpgsig "):
            end = stream.find(b"\n", at)
            header, at = stream[at:end], end + 1
            body, at = _data(stream, at, header)
            if kind == b"commit" and original in expected:
                # KEPT FOR FAST-IMPORT TO JUDGE (D.626): the rewrite invalidates it, and
                # --signed-commits=sign-if-invalid writes the project's signature in its place.
                lost.append(original)
            out += line + b"\n" + header + b"\n" + body
            continue
        elif line.startswith(b"data "):
            body, at = _data(stream, at, line)
            if kind == b"commit" and original in affected:
                body = scrubbed(body.decode("utf-8"), declared, original).encode("utf-8")
            out += b"data %d\n" % len(body) + body
            continue
        out += line + b"\n"
    return bytes(out), marks, tuple(lost)


def _git_bytes(repo: Path, args: tuple[str, ...], stdin: bytes | None = None) -> bytes:
    done = subprocess.run(
        ["git", *args], cwd=repo, env=scrubbed_env(), input=stdin, capture_output=True, check=False
    )
    if done.returncode != 0:
        raise ScrubError(
            f"git {args[0]} failed: {done.stderr.decode(errors='replace').strip()}",
            remediation="run history:scrub with the flake's git, 2.54 or newer",
        )
    return done.stdout


# SIGNED AGAIN IN THE IMPORT ITSELF (D.603, D.626): fast-import checks each signature as
# git verify-commit does and signs each one the rewrite invalidated with the project's key.
def _signing_key(repo: Path) -> str:
    return git("config", "--get", "user.signingkey", cwd=repo).stdout.strip()


def fast_import_argv(repo: Path) -> tuple[str, ...]:
    """fast-import, signing again with the project's key each signature the rewrite invalidated."""
    key = _signing_key(repo)
    mode = f"sign-if-invalid={key}" if key else "strip-if-invalid"
    return (*IMPORT, f"--signed-commits={mode}")


# THE PROBE NAMES ITS OWN IDENTITY (D.626): commit-tree refuses without one, and a CI runner
# has none configured, so a key that signs would read as one that cannot.
PROBE_NAME = "history-scrub probe"
PROBE_EMAIL = "@".join(("probe", "example.invalid"))
PROBE = {
    "GIT_AUTHOR_NAME": PROBE_NAME,
    "GIT_AUTHOR_EMAIL": PROBE_EMAIL,
    "GIT_COMMITTER_NAME": PROBE_NAME,
    "GIT_COMMITTER_EMAIL": PROBE_EMAIL,
}


def _can_sign(repo: Path) -> bool:
    """Whether the project's key signs here now: one probe through git's own signer (D.626)."""
    tree = git("mktree", cwd=repo, stdin="").stdout.strip()
    probe = git("commit-tree", "-S", tree, cwd=repo, extra_env=PROBE, stdin="probe\n")
    return probe.returncode == 0


def _signed(repo: Path, sha: str) -> bool:
    """Whether sha's commit carries a signature header."""
    head = _git_bytes(repo, ("cat-file", "commit", sha)).split(b"\n\n", 1)[0]
    return any(line.startswith(b"gpgsig") for line in head.split(b"\n"))


def export_argv(repo: Path, expected: frozenset[str]) -> tuple[str, ...]:
    """fast-export of the rewritten commits alone (D.626).

    Every other commit is named by its id, so fast-import never judges a signature the rewrite
    leaves valid: each parent outside the rewrite and each ref tip outside it is excluded.
    """
    graph = _git_bytes(repo, ("rev-list", "--parents", *PUSHABLE)).decode().splitlines()
    edges = (line.split() for line in graph)
    outside = {
        parent
        for sha, *parents in edges
        if sha in expected
        for parent in parents
        if parent not in expected
    }
    tips = _git_bytes(repo, ("for-each-ref", "--format=%(objectname) %(*objectname)", *REFS))
    for line in tips.decode().splitlines():
        tip = line.split()[-1]
        if tip not in expected:
            outside.add(tip)
    return (*EXPORT, "--reference-excluded-parents", "--not", *sorted(outside))


def _person(header: str) -> tuple[str, str, str]:
    """The name, email and raw date of an author or committer header's value."""
    name, rest = header.split(" <", 1)
    email, date = rest.split("> ", 1)
    return name, email, date


# THE HOST'S OWN SIGNATURES (D.628): a commit the hosting service made carries a signature only
# its key can make: a rewrite records that loss and refuses every other one.
HOST_SIGNERS = ROOT / "contracts" / "host-signers.toml"


class HostSigner(Contract):
    """A hosting service that signs the commits it makes, known by its committer identity."""

    name: str
    mailbox: str
    domain: str


class HostSigners(Contract):
    """host-signers/v1: the hosting services whose own signatures a rewrite cannot make again."""

    CONTRACT_ID: ClassVar[str] = "host-signers/v1"

    contract: Literal["host-signers/v1"] = "host-signers/v1"
    hosts: tuple[HostSigner, ...]


def _hosts(contract: Path = HOST_SIGNERS) -> frozenset[tuple[str, str]]:
    """Each declared host's committer name and address, the address joined only here."""
    declared = HostSigners.model_validate(
        tomllib.loads(contract.read_text(encoding="utf-8")), strict=False
    )
    return frozenset((host.name, "@".join((host.mailbox, host.domain))) for host in declared.hosts)


def _committer(repo: Path, sha: str) -> tuple[str, str]:
    """The committer name and address an original commit's header records."""
    for line in _out(repo, "cat-file", "--end-of-options", "commit", sha).splitlines():
        if line.startswith("committer "):
            name, email, _ = _person(line.removeprefix("committer "))
            return name, email
    raise ScrubError(
        f"commit {sha} names no committer",
        remediation="run history:scrub in a repository git can read",
    )


def rewrite(repo: Path, scrub: Scrub) -> Scrub:
    """Rewrite the affected commits and their descendants; record what changed."""
    if not scrub.affected:
        return scrub
    declared = commit_message.declaration()
    exported = _git_bytes(repo, export_argv(repo, frozenset(scrub.expected)))
    stream, marks, lost = edit(
        exported, frozenset(scrub.affected), frozenset(scrub.expected), declared
    )
    if lost and _signing_key(repo) and not _can_sign(repo):
        raise ScrubError(
            "the project's signing key cannot sign here, so no commit is rewritten",
            remediation="load the key user.signingkey names into the agent with ssh-add",
        )
    with tempfile.TemporaryDirectory() as scratch:
        recorded = Path(scratch) / "marks"
        argv = (*fast_import_argv(repo), f"--export-marks={recorded}")
        _git_bytes(repo, argv, stdin=stream)
        found = (MARK.match(line) for line in recorded.read_text(encoding="utf-8").splitlines())
        written = {match[1]: match[2] for match in found if match}
    rewritten = tuple(old for mark, old in marks.items() if written.get(mark, old) != old)
    new = {old: written[mark] for mark, old in marks.items() if mark in written}
    lost = tuple(old for old in lost if old not in new or not _signed(repo, new[old]))
    hosts = _hosts() if lost else frozenset[tuple[str, str]]()
    hosted = tuple(old for old in lost if _committer(repo, old) in hosts)
    lost = tuple(old for old in lost if old not in hosted)
    after = held_refs(repo)
    refs = tuple(
        ref.model_copy(
            update={
                "after": after.get(ref.name, ("", ""))[0],
                "tree_after": after.get(ref.name, ("", ""))[1],
            }
        )
        for ref in scrub.refs
    )
    remaining = tuple(f"{sha}: a refused line remains" for sha in affected_commits(repo, declared))
    return scrub.model_copy(
        update={
            "refs": refs,
            "rewritten": rewritten,
            "remaining": remaining,
            "lost_signatures": lost,
            "host_signatures": hosted,
        }
    )


def judge(scrub: Scrub) -> Decision:
    """runs.history_scrub's decision: may this rewritten history be pushed?"""
    return decide(evaluate(scrub, SUBJECT, POLICY, ENTRYPOINT))


def push_argv(scrub: Scrub, remote: str) -> tuple[str, ...]:
    """One push, all or nothing: each changed ref leased on the commit it replaces."""
    changed = [ref for ref in scrub.refs if ref.after != ref.before]
    leases = tuple(f"--force-with-lease={ref.name}:{ref.before}" for ref in changed)
    specs = tuple(f"{ref.after}:{ref.name}" for ref in changed)
    return ("push", "--atomic", *leases, remote, *specs)


class Ruleset(Protocol):
    """The develop-and-main ruleset: disabled for one push, then put back (D.556)."""

    def lift(self) -> bool: ...

    def restore(self) -> bool: ...


class _Listed(Reading):
    """One ruleset as GitHub lists it: only its id and name are read; the rest is ignored."""

    id: int
    name: str


_LISTING = TypeAdapter(list[_Listed])
_OBJECT = TypeAdapter(dict[str, JsonValue])


class GhRuleset:
    """The ruleset on GitHub, put back from contracts/ruleset-develop-and-main.json (D.556).

    Removing single rules never suffices: the pull-request and status-check rules refuse a
    direct push on their own, so the lift sets the whole ruleset's enforcement to disabled,
    GitHub's way to suspend a ruleset without deleting it, and the restore sends the contract.
    """

    def __init__(self, repo: Path, contract: Path = RULESET) -> None:
        self.repo = repo
        declared = contract.read_text(encoding="utf-8")
        self.body: dict[str, JsonValue] = _OBJECT.validate_json(declared)

    def _put(self, body: dict[str, JsonValue]) -> bool:
        environment = {**os.environ, "GH_PROMPT_DISABLED": "1"}
        listed = subprocess.run(
            ["gh", "api", LISTING],
            capture_output=True,
            text=True,
            check=False,
            cwd=self.repo,
            env=environment,
            stdin=subprocess.DEVNULL,
        )
        if listed.returncode != 0:
            return False
        listing = _LISTING.validate_json(listed.stdout)
        named = [item for item in listing if item.name == body["name"]]
        if len(named) != 1:
            return False
        put = subprocess.run(
            ["gh", "api", "-X", "PUT", f"{LISTING}/{named[0].id}", "--input", "-"],
            input=json.dumps(body),
            capture_output=True,
            text=True,
            check=False,
            cwd=self.repo,
            env=environment,
        )
        return put.returncode == 0

    def lift(self) -> bool:
        return self._put({**self.body, "enforcement": "disabled"})

    def restore(self) -> bool:
        return self._put(self.body)


class Every:
    """Every guard a target declares, as one Ruleset (D.559).

    Each is lifted in turn and the lift stops at the first refusal. Every one is restored: the
    results are gathered before they are judged, so one guard that fails to come back never
    keeps another from being put back.
    """

    def __init__(self, members: Sequence[Ruleset]) -> None:
        self.members = tuple(members)

    def lift(self) -> bool:
        return all(member.lift() for member in self.members)

    def restore(self) -> bool:
        restored = [member.restore() for member in self.members]
        return all(restored)


def guards(repo: Path) -> tuple[GhRuleset, ...]:
    """Each ruleset the target declares against a rewrite, read from the target's contracts.

    GitHub aggregates every ruleset that targets a ref, so the develop-and-main protection and
    the every-branch force guard both refuse the push (D.559). Every contracts/ruleset-*.json
    is a guard (D.560); a target declaring none is refused here, before anything is lifted.
    """
    declared = tuple(sorted((repo / "contracts").glob(GUARDS)))
    if not declared:
        raise ScrubError(
            f"the target declares no ruleset contract matching contracts/{GUARDS}",
            remediation="name a target whose contracts declare each of its guards",
        )
    return tuple(GhRuleset(repo, path) for path in declared)


def origin_refs(repo: Path, remote: str) -> dict[str, str]:
    """Each branch and tag the remote holds now, as ls-remote lists it (D.555)."""
    listed = _out(repo, "ls-remote", "--heads", "--tags", "--end-of-options", remote)
    pairs = (line.split("\t", 1) for line in listed.splitlines() if "\t" in line)
    return {ref: sha for sha, ref in pairs if not ref.endswith("^{}")}


def uncovered(repo: Path, remote: str, scrub: Scrub) -> tuple[str, ...]:
    """Each branch or tag the remote holds that the scrubbed mirror does not (D.555).

    A lease covers only the refs a push updates; a ref created on the remote after the mirror
    was cut is updated by nobody, and it keeps the old history reachable.
    """
    held = {ref.name for ref in scrub.refs}
    return tuple(sorted(ref for ref in origin_refs(repo, remote) if ref not in held))


def publish(cloned: Path, scrub: Scrub, ruleset: Ruleset) -> tuple[bool, bool]:
    """Lift the ruleset, push once, and always put it back (D.556).

    Returns whether the push landed and whether the ruleset was restored. The restore runs in
    finally and its result is returned, never raised there, so it cannot mask the push's error.
    """
    # BY URL: a --mirror clone sets remote.origin.mirror, and git refuses refspecs pushed to
    # such a remote by name, so the push names origin's URL and each ref explicitly.
    url = _out(cloned, "remote", "get-url", "origin").strip()
    if not ruleset.lift():
        return False, ruleset.restore()
    try:
        push(cloned, push_argv(scrub, url))
    except ScrubError:
        pushed = False
    else:
        pushed = True
    finally:
        restored = ruleset.restore()
    return pushed, restored


def push(repo: Path, argv: tuple[str, ...]) -> None:
    """The one push of a judged rewrite: atomic, each changed ref leased (D.551)."""
    _git_bytes(repo, argv)


# THE MIRROR SIGNS AS ITS CHECKOUT DOES (D.627): a fresh clone starts with no configuration of
# its own, so each signing setting the checkout has is set in the mirror once clone made it,
# every value after --end-of-options (D.267).
SIGNING = (
    "gpg.format",
    "user.signingkey",
    "gpg.program",
    "gpg.ssh.program",
    "gpg.ssh.allowedSignersFile",
)


def _signing_config(repo: Path) -> tuple[tuple[str, str], ...]:
    """Each signing setting the checkout has, by name."""
    pairs = ((name, git("config", "--get", name, cwd=repo).stdout.strip()) for name in SIGNING)
    return tuple((name, value) for name, value in pairs if value)


def mirror(repo: Path, remote: str, into: Path) -> Path:
    """A fresh mirror clone of the remote: every ref it holds, no working clone touched."""
    url = _out(repo, "remote", "get-url", "--end-of-options", remote).strip()
    target = into / "mirror.git"
    _out(repo, "clone", "--quiet", "--mirror", "--", url, str(target))
    for name, value in _signing_config(repo):
        _out(target, "config", "--local", "--end-of-options", name, value)
    return target


def main(argv: Sequence[str] | None = None) -> int:
    """history:scrub [--repo PATH] [--remote NAME] [--push] -- a dry run unless --push."""
    parser = argparse.ArgumentParser(prog=SOURCE)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--push", action="store_true")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as scratch:
        cloned = mirror(args.repo, args.remote, Path(scratch))
        scrub = rewrite(cloned, plan(cloned))
        decision = judge(scrub)
        data = scrub.model_dump(mode="json")
        if decision.action != "proceed":
            code = refusal_code(decision, "scrub_refused")
            message = f"{len(scrub.remaining)} refused line(s) remain; nothing pushed"
            return enforce(announce(SOURCE, decision, code, message, data))
        if not args.push:
            message = f"would rewrite {len(scrub.rewritten)} commit(s); --push pushes them"
            return enforce(announce(SOURCE, decision, "scrub_planned", message, data))
        scrub = scrub.model_copy(update={"uncovered": uncovered(cloned, "origin", scrub)})
        decision = judge(scrub)
        data = scrub.model_dump(mode="json")
        if decision.action != "proceed":
            code = refusal_code(decision, "scrub_refused")
            message = f"origin holds {len(scrub.uncovered)} ref(s) the mirror lacks; nothing pushed"
            return enforce(announce(SOURCE, decision, code, message, data))
        pushed, restored = publish(cloned, scrub, Every(guards(args.repo)))
        if not restored:
            contract = RULESET.relative_to(ROOT)
            unrestored = f"the ruleset was not restored; restore it from {contract}"
            print(f"{SOURCE}: {unrestored}", file=sys.stderr)
            return 1
        if not pushed:
            refused = "origin refused the push; nothing moved and the ruleset is restored"
            print(f"{SOURCE}: {refused}", file=sys.stderr)
            return 1
        message = f"pushed {len(scrub.rewritten)} rewritten commit(s) to {args.remote}"
        return enforce(announce(SOURCE, decision, "scrub_pushed", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
