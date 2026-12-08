# scripts/source_apply.py
"""source:apply <spec.toml | -> -- create and edit source from a declarative spec (D.25).

EVERY EDIT WAS A PROGRAM WRITTEN INTO A TERMINAL. Each carried its own anchor counts, its own
line rules and its own write, invented at execution time and gone afterwards. A spec is data:
this fixed task validates it against a schema, observes what each operation would do, lets
runs.source_apply judge it, and writes nothing unless every operation is allowed.

    contract = "source-apply/v2"   # v1 still applies; only v2 may delete (D.232)

    [[operations]]
    op = "replace"            # or "create", with content; or "delete", a tracked path (D.232)
    path = "scripts/x.py"     # inside the repository, never under .git
    anchor = "..."            # found expected_count times (default 1)
    replacement = "..."
"""

from __future__ import annotations

import ast
import fcntl
import hashlib
import os
import sys
import tomllib
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, TextIO

from pydantic import Field, JsonValue, RootModel, ValidationError, model_validator

from claim import claim, decision_predicate_type, seal, store
from command_outcome import announce
from contract_base import Contract, from_document
from git_observe import GitObservationFailure, common_dir
from gitenv import git
from project_identity import load as load_identity
from spine import decide, enforce, evaluate, halted, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "source:apply"
SUBJECT = "source_apply"
POLICY = ROOT / "policies" / "runs" / "source_apply"
ENTRYPOINT = "data.runs.source_apply.deny"
LINE_LIMIT = 100  # M28: a line written into Python stays within ruff's 100
USAGE = "usage: mise run run source:apply <spec.toml | ->"
ATTESTATIONS = Path(".artifacts") / "attestations"


class _Strict(Contract):
    """This module's own data: a Contract, frozen, closed and strict (D.147)."""


class Create(_Strict):
    op: Literal["create"]
    path: str = Field(min_length=1)
    content: str


class Replace(_Strict):
    op: Literal["replace"]
    path: str = Field(min_length=1)
    anchor: str = Field(min_length=1)
    replacement: str
    expected_count: int = Field(default=1, ge=1)


class Delete(_Strict):
    """Remove a file git tracks, so its history still holds what it held (D.232)."""

    op: Literal["delete"]
    path: str = Field(min_length=1)


class ApplySpec(_Strict):
    """source-apply/v2: the operations, applied in order, all or nothing.

    v2 ADDED delete (D.232). A union gaining a variant is backward compatible, not forward:
    every v1 spec still applies, and a v1 spec never deletes, so nothing reading v1 is ever
    handed an operation it cannot know.
    """

    contract: Literal["source-apply/v1", "source-apply/v2"]
    operations: tuple[Create | Replace | Delete, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _a_delete_needs_v2(self) -> ApplySpec:
        if self.contract == "source-apply/v1" and any(
            isinstance(operation, Delete) for operation in self.operations
        ):
            raise ValueError("a delete needs contract source-apply/v2 (D.232)")
        return self


class ObservedOperation(_Strict):
    op: str
    path: str
    inside: bool
    exists_before: bool
    anchor_count: int | None
    expected_count: int | None
    longest_written_python_line: int
    # OBSERVED FOR A DELETE ONLY (D.232): whether git tracks the file it would remove.
    tracked: bool | None = None
    already_applied: bool | None = None
    # OBSERVED FOR EVERY OPERATION (D.206): whether its path passes through a symlink.
    symlinked: bool = False


class ObservedFile(_Strict):
    path: str
    python_parses: bool | None
    toml_parses: bool | None


class ApplyRequest(_Strict):
    """What source:apply observed before deciding: each operation, and each file's result."""

    operations: tuple[ObservedOperation, ...]
    files: tuple[ObservedFile, ...] = ()
    line_limit: int = LINE_LIMIT
    # OBSERVED AT WRITE TIME (D.206): each file whose bytes moved after they were read, and
    # each write that failed part way, once every file it changed was restored.
    changed_since_read: tuple[str, ...] = ()
    unwritten: tuple[str, ...] = ()


class _Toml(RootModel[dict[str, JsonValue]]):
    """Any TOML document: what a written .toml file must still parse as."""


def _python_parses(text: str) -> bool:
    try:
        ast.parse(text)
    except (SyntaxError, ValueError):
        return False
    return True


def _toml_parses(text: str) -> bool:
    try:
        _Toml.model_validate(tomllib.loads(text))
    except (tomllib.TOMLDecodeError, ValidationError):
        return False
    return True


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _touched(before: str, after: str | None) -> list[str]:
    """Every whole line of the result the write left new: in after, not already in before (D.470).

    A replace in the middle of a line is judged by the whole line it lands in, never by the
    fragment it wrote; a line repeated once more than before counts as new.
    """
    if after is None:
        return []
    kept: dict[str, int] = {}
    for line in before.splitlines():
        kept[line] = kept.get(line, 0) + 1
    touched: list[str] = []
    for line in after.splitlines():
        if kept.get(line, 0) > 0:
            kept[line] -= 1
        else:
            touched.append(line)
    return touched


def _tracked(base: Path, target: Path) -> bool:
    """Whether git tracks the file, so a delete can be undone from history (D.232)."""
    listed = git("ls-files", "--error-unmatch", "--", str(target.relative_to(base)), cwd=base)
    return listed.returncode == 0


def observe(spec: ApplySpec, root: Path) -> tuple[ApplyRequest, dict[Path, str | None]]:
    """Every operation run in memory, in order: the request to judge, and the files to write.

    A staged None is a file to delete (D.232); a later operation on its path sees it gone.
    """
    base = root.resolve()
    staged: dict[Path, str | None] = {}
    observed: list[ObservedOperation] = []
    for operation in spec.operations:
        target = (base / operation.path).resolve()
        inside = (
            target != base
            and target.is_relative_to(base)
            and target.relative_to(base).parts[0] != ".git"
        )
        current: str | None = None
        if target in staged:
            current = staged[target]
        elif inside and target.is_file():
            current = target.read_text(encoding="utf-8")
        count: int | None = None
        expected: int | None = None
        tracked: bool | None = None
        already: bool | None = None
        after: str | None
        if isinstance(operation, Create):
            after = operation.content
        elif isinstance(operation, Delete):
            after = None
            tracked = inside and (_tracked(base, target) or _in_head(base, target))
            # ALREADY APPLIED (D.277, D.725): gone from disk, and from the index too since
            # D.725, yet still in HEAD is this very deletion, not yet committed. Twice equals once.
            already = current is None and tracked
        else:
            count = 0 if current is None else current.count(operation.anchor)
            expected = operation.expected_count
            text = current or ""
            # ALREADY APPLIED (D.277, cs1090a's PI.94): the file holds the replacement, and the
            # anchor is left nowhere it would match again -- a re-run of this very operation.
            # Only an append, whose replacement CONTAINS its anchor, counts the anchor outside
            # each copy of the replacement. A deletion's replacement sits INSIDE its anchor, and
            # subtracting it there would cut the anchor apart: an unapplied deletion read as done.
            # Ansible's replace states the rule: a pattern must never match its own result.
            appends = operation.anchor in operation.replacement
            remainder = text.replace(operation.replacement, "") if appends else text
            already = (
                current is not None
                and operation.replacement in text
                and operation.anchor not in remainder
            )
            replaced = text.replace(operation.anchor, operation.replacement)
            after = replaced if count == expected and not already else text
        written = _touched(current or "", after) if target.suffix == ".py" else []
        observed.append(
            ObservedOperation(
                op=operation.op,
                path=operation.path,
                inside=inside,
                exists_before=current is not None,
                anchor_count=count,
                expected_count=expected,
                longest_written_python_line=max((len(line) for line in written), default=0),
                tracked=tracked,
                already_applied=already,
                symlinked=_symlinked(base, operation.path),
            )
        )
        if inside:
            staged[target] = after
    files = tuple(
        ObservedFile(
            path=str(target.relative_to(base)),
            python_parses=_python_parses(text) if target.suffix == ".py" else None,
            toml_parses=_toml_parses(text) if target.suffix == ".toml" else None,
        )
        for target, text in staged.items()
        if text is not None
    )
    return ApplyRequest(operations=tuple(observed), files=files), staged


def _in_head(base: Path, target: Path) -> bool:
    """The path is in HEAD's tree: a deletion already recorded in the index is still this one."""
    found = git("cat-file", "-e", f"HEAD:{target.relative_to(base).as_posix()}", cwd=base)
    return found.returncode == 0


def _unindex(gone: list[Path], base: Path) -> str | None:
    """Each deleted path removed from the index as git rm --cached does, or why not (D.725)."""
    if not gone:
        return None
    paths = [target.relative_to(base).as_posix() for target in gone]
    removed = git("rm", "--cached", "--quiet", "--ignore-unmatch", "--", *paths, cwd=base)
    if removed.returncode != 0:
        return f"index not updated: {removed.stderr.strip() or 'git rm --cached failed'}"
    return None


def _differs(target: Path, text: str | None) -> bool:
    """A deleted file that remains, or a written one whose bytes are not the spec's."""
    if text is None:
        return target.exists()
    return target.read_text(encoding="utf-8") != text


def _prune(target: Path, base: Path) -> None:
    """Remove each leading directory a delete emptied, as git rm does (D.250).

    rmdir refuses a directory that still holds anything, so the walk stops at the first one
    that does, and it never reaches the repository root or anything above it.
    """
    parent = target.parent
    while parent != base and parent.is_relative_to(base):
        try:
            parent.rmdir()
        except OSError:
            return
        parent = parent.parent


def _symlinked(base: Path, path: str) -> bool:
    """Whether any part of the path below the repository is a symlink (D.206).

    A path can resolve inside the repository through a link, and the link can change between
    the check and the write; so a path through any symlink is refused outright.
    """
    current = base
    for part in Path(path).parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _pre_images(spec: ApplySpec, base: Path) -> dict[Path, bytes | None]:
    """Each target's bytes before anything is decided, None where no file is (D.206)."""
    images: dict[Path, bytes | None] = {}
    for operation in spec.operations:
        target = (base / operation.path).resolve()
        if target not in images:
            images[target] = target.read_bytes() if target.is_file() else None
    return images


def _drifted(before: dict[Path, bytes | None]) -> tuple[str, ...]:
    """Each file whose bytes are no longer those read before deciding (D.206)."""
    return tuple(
        str(target)
        for target, image in before.items()
        if (target.read_bytes() if target.is_file() else None) != image
    )


@contextmanager
def _apply_lock(base: Path) -> Iterator[None]:
    """ONE WRITE AT A TIME PER CLONE (D.206): the re-check and the swap share one lock."""
    common = common_dir(base)
    if isinstance(common, GitObservationFailure):
        yield
        return
    with (common / "source-apply.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _swap(target: Path, text: str) -> str | None:
    """The new bytes written beside the target and renamed over it, or why not (D.206)."""
    temporary = target.with_name(f".{target.name}.source-apply")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, target)
    except OSError as failure:
        temporary.unlink(missing_ok=True)
        return failure.strerror or str(failure)
    return None


def _restore(done: list[Path], before: dict[Path, bytes | None]) -> None:
    """Each file already changed, put back exactly as it was read (D.206)."""
    for target in reversed(done):
        image = before.get(target)
        if image is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(image)
        elif target.exists():
            target.unlink()


def _write(
    staged: dict[Path, str | None], base: Path, before: dict[Path, bytes | None]
) -> str | None:
    """Every staged file swapped in whole, or every one put back as it was read (D.206).

    Each file is written beside its target and renamed over it, so a reader sees the old bytes
    or the new, never a part; a failure part way restores each file already changed.
    """
    done: list[Path] = []
    for target, text in staged.items():
        if text is None:
            # ALREADY APPLIED (D.277): a delete re-run finds its file gone, and only that is
            # quiet; the policy refuses every other missing file before anything is written.
            target.unlink(missing_ok=True)
            _prune(target, base)
        else:
            failure = _swap(target, text)
            if failure is not None:
                _restore(done, before)
                return f"{target.relative_to(base)}: {failure}"
        done.append(target)
    # RECORDED IN THE INDEX AS WELL (D.725): the nix flake and the next commit read the index,
    # so a deletion left there broke every task in the worktree. If the index refuses, every
    # file is put back as it was read, the deleted ones too, since done holds every target.
    gone = [target for target, text in staged.items() if text is None]
    recorded = _unindex(gone, base)
    if recorded is not None:
        _restore(done, before)
        return recorded
    return None


def _judged_again(request: ApplyRequest, found_now: dict[str, tuple[str, ...]]) -> int | None:
    """Write-time findings judged by runs.source_apply: a refusal's exit, or None (D.206)."""
    # RE-VALIDATED, NEVER COPIED (D.206): model_copy(update=...) skips validation, so the
    # write-time findings are judged only as a request the contract has accepted.
    judged = ApplyRequest.model_validate({**request.model_dump(), **found_now})
    found = evaluate(judged, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action == "proceed":
        return None
    code = refusal_code(decision, "spec_refused")
    observed = judged.model_dump(mode="json")
    return enforce(announce(COMMAND, decision, code, reasons(found), observed))


def _write_checked(
    request: ApplyRequest,
    staged: dict[Path, str | None],
    base: Path,
    before: dict[Path, bytes | None],
) -> int | None:
    """Each file written only over the bytes read before deciding, under one lock (D.206).

    Drift, and a write failing part way, are each judged by runs.source_apply; None once written.
    """
    with _apply_lock(base):
        drifted = _drifted(before)
        if drifted:
            refused = _judged_again(request, {"changed_since_read": drifted})
            if refused is not None:
                return refused
        try:
            failure = _write(staged, base, before)
        except OSError as error:
            failure = f"write failed: {error.strerror}"
        if failure is None:
            return None
        return _judged_again(request, {"unwritten": (failure,)})


def _errors(invalid: ValidationError) -> list[JsonValue]:
    """Each refused field as data: its dotted location, type and message (F.172, as F.171)."""
    return [
        {
            "field": ".".join(str(part) for part in error["loc"]),
            "type": error["type"],
            "message": error["msg"],
        }
        for error in invalid.errors(include_url=False)
    ]


def _spec_text(args: list[str], stdin: TextIO) -> tuple[str | None, str | None]:
    if len(args) != 1:
        return None, USAGE
    if args[0] == "-":
        return stdin.read(), None
    try:
        return Path(args[0]).read_text(encoding="utf-8"), None
    except OSError as error:
        return None, f"{args[0]}: {error.strerror}"


def main(
    argv: Sequence[str] | None = None, *, root: Path = ROOT, stdin: TextIO | None = None
) -> int:
    """source:apply <spec.toml | -> -- apply a declarative spec, all or nothing."""
    args = list(sys.argv[1:] if argv is None else argv)
    text, error = _spec_text(args, stdin or sys.stdin)
    spec: ApplySpec | None = None
    # EVERY REFUSED FIELD IS NAMED (F.172): the first line alone said only how many there were.
    errors: list[JsonValue] = []
    if text is not None:
        try:
            spec = from_document(ApplySpec, tomllib.loads(text))
        except tomllib.TOMLDecodeError as unparsed:
            error = str(unparsed).splitlines()[0]
        except ValidationError as invalid:
            error = str(invalid).splitlines()[0]
            errors = _errors(invalid)
    if spec is None:
        rejected = schema_verdict(SUBJECT, ApplySpec, error or USAGE)
        named: dict[str, JsonValue] = {"errors": errors}
        refused = announce(COMMAND, decide(rejected), "spec_invalid", reasons(rejected), named)
        return enforce(refused)
    # THE PRE-IMAGE, READ FIRST (D.206): what each file held before anything was decided.
    before = _pre_images(spec, root.resolve())
    request, staged = observe(spec, root)
    observed = request.model_dump(mode="json")
    found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "spec_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    # IDENTITY IS READ NOW, NEVER AT IMPORT: a claim names the repository running this.
    try:
        repository = load_identity(ROOT).repository
        # LOADED BEFORE ANYTHING IS WRITTEN (D.109): a corrupt key stops the apply, not a claim.
        from signing import load_signer

        signer = load_signer(root, Path.home())
    except (OSError, ValueError) as unreadable:
        reason = f"the project identity or signing key could not be read: {unreadable}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "identity_unreadable", reason, observed))
    # WRITTEN ONLY OVER WHAT WAS READ (D.206): drift and a failed write are judged, not assumed.
    refused = _write_checked(request, staged, root.resolve(), before)
    if refused is not None:
        return refused
    differing = [str(target) for target, text in staged.items() if _differs(target, text)]
    if differing:
        reason = f"bytes on disk differ from the spec: {', '.join(differing)}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "apply_unverified", reason, observed))
    base = root.resolve()
    written = [
        {"path": str(target.relative_to(base)), "sha256": _digest(text)}
        for target, text in staged.items()
        if text is not None
    ]
    deleted = [str(target.relative_to(base)) for target, text in staged.items() if text is None]
    # EVERY APPLIED SPEC ENDS IN A CLAIM (D.85): its subjects are the files it wrote.
    # SIGNED BY THE KEY THIS REPOSITORY PUBLISHES (D.109), or honestly unsigned where none is
    # published; verify() never reads an unsigned claim as signed.
    # A DELETED FILE IS NO SUBJECT (D.232): claim digests each artifact from disk, and the
    # deletion is bound through the evidence digest, which records each delete operation.
    paths = [str(target.relative_to(base)) for target, text in staged.items() if text is not None]
    statement = claim(
        found, decision, COMMAND, base, paths, predicate_type=decision_predicate_type(repository)
    )
    sealed = seal(statement, signer)
    stored = store(sealed, base / ATTESTATIONS, f"{SUBJECT}-{decision.verdict_digest[:12]}")
    message = f"applied {len(spec.operations)} operation(s) to {len(staged)} file(s)"
    repeated = sum(1 for operation in request.operations if operation.already_applied)
    if repeated:
        message += f", {repeated} already applied"
    applied = {
        **observed,
        "written": written,
        "deleted": deleted,
        "claim": str(stored.relative_to(base)),
    }
    return enforce(announce(COMMAND, decision, "applied", message, applied))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
