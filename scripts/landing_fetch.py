# scripts/landing_fetch.py
"""landing:fetch <target> -- land the declared source files in the target's raw volume (F.192).

THE SOURCE SYSTEM DELIVERS, NEVER A PERSON. contracts/source-manifest.toml names the source, a
Kaggle competition, and each file's size and SHA-256. This downloads the competition's archive
with the pinned Kaggle CLI, checks every declared file against the manifest, and only then copies
each to raw/landing/<source>/<file>, where bronze reads it. deploy.yml runs it as the CI
principal, the identity prod runs as, so a file reaches the raw volume by the pipeline's
identity alone (F.13), and recovering that volume is this same command.

DECIDE, THEN WRITE. runs.landing_fetch refuses an unread manifest, a source that is not a
competition, an unresolved landing folder, a missing token, and a declared file that is missing
or whose bytes differ: one bad file lands nothing. A file already landed at its declared size is
not copied again, so a second run lands nothing new.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
import tempfile
import tomllib
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from bounded import BoundedResult, Exited, run
from command_outcome import announce
from contract_base import Contract, Reading
from library_errors import ToolFailedError, ToolOutputUnreadableError
from load_assignment_data import DatabricksVolume, Volume
from source_approval_run import UNOBSERVED, staged_root
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "landing:fetch"
SUBJECT = "landing_fetch"
POLICY = ROOT / "policies" / "runs" / "landing_fetch"
ENTRYPOINT = "data.runs.landing_fetch.deny"
USAGE = "usage: mise run run landing:fetch <target> [--through <data_block_id>]   e.g. prod"
MANIFEST = Path("contracts") / "source-manifest.toml"
# F.211: the reference files a pipeline module reads from raw/reference, pinned like the sources.
REFERENCES = Path("contracts") / "reference-manifest.toml"
KAGGLE = "kaggle==2.0.1"
# F.209: the Kaggle CLI imports six without declaring it (kaggle-cli PR #1239, unreleased); six
# used to arrive through python-dateutil, which dropped it in 4.0.0, so it is pinned beside it.
SIX = "six==1.17.0"
CREDENTIAL = "KAGGLE_API_TOKEN"
FETCH_DEADLINE = 1800.0
SAID_LIMIT = 600
# F.253: the column every Enefit source carries; rows sharing it were known at one forecast time.
BLOCK = "data_block_id"

Resolve = Callable[[str], str | None]


class DeclaredFile(Reading):
    name: str
    size_bytes: int
    sha256: str


class SourceManifest(Reading):
    """The source manifest, kept to its source and each file's declared size and digest."""

    source: str
    files: tuple[DeclaredFile, ...]


class DeclaredReference(Reading):
    """A reference file a pipeline module reads, pinned once the archive's bytes are seen."""

    name: str
    size_bytes: int | None = None
    sha256: str | None = None


class ReferenceManifest(Reading):
    """contracts/reference-manifest.toml: the files landed in the raw volume's reference folder."""

    references: tuple[DeclaredReference, ...] = ()


class FetchedReference(Contract):
    """A declared reference as the download left it, beside its pin; None where either is absent."""

    name: str
    declared_size: int | None
    declared_sha256: str | None
    size: int | None
    sha256: str | None


class FetchedFile(Contract):
    """A declared file as the download left it: its size and digest, None when absent."""

    name: str
    declared_size: int
    declared_sha256: str
    size: int | None
    sha256: str | None


class Landed(Contract):
    """One file in the landing folder, and whether this run copied it."""

    path: str
    size: int
    copied: bool


class FetchOutcome(Contract):
    """How the Kaggle CLI ended and the last words it printed (F.208); policy judges it."""

    ended: str
    exit_code: int | None
    said: str


Fetch = Callable[[str, Path], FetchOutcome]


class FetchRequest(Contract):
    """What landing:fetch observed before deciding: the manifest, the folder, the files."""

    target: str
    manifest_read: bool
    competition: str | None
    landing: str | None
    credentials: bool
    files: tuple[FetchedFile, ...]
    download: FetchOutcome | None = None
    references_read: bool = True
    references: tuple[FetchedReference, ...] = ()


def _manifest(root: Path) -> SourceManifest | None:
    """The committed source manifest, validated at the boundary; None when unreadable."""
    try:
        text = (root / MANIFEST).read_text(encoding="utf-8")
        return SourceManifest.model_validate(tomllib.loads(text))
    except (OSError, ValueError):
        return None


def _references(root: Path) -> ReferenceManifest | None:
    """The committed reference manifest; empty when absent, None when it cannot be read."""
    path = root / REFERENCES
    if not path.is_file():
        return ReferenceManifest()
    try:
        return ReferenceManifest.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


# AN EXACT HOST (F.199): a hostname that merely ends in kaggle.com, such as evilkaggle.com, names
# no competition (CodeQL py/incomplete-url-substring-sanitization).
KAGGLE_HOSTS = frozenset({"kaggle.com", "www.kaggle.com"})


def competition(source: str) -> str | None:
    """The competition a Kaggle competition URL names; None for any other source."""
    parsed = urlparse(source)
    parts = parsed.path.strip("/").split("/")
    named = parsed.hostname in KAGGLE_HOSTS and len(parts) >= 2
    return parts[1] if named and parts[0] == "competitions" else None


def _landing(target: str) -> str | None:
    """The target's landing folder in its raw volume, as the bundle resolves it; None if not."""
    try:
        raw = staged_root(target, ROOT)
    except UNOBSERVED:
        return None
    return None if "${" in raw else f"{raw}/landing"


def _credentials() -> bool:
    return bool(os.environ.get(CREDENTIAL))


def outcome(result: BoundedResult) -> FetchOutcome:
    """How the CLI ended and its last lines, so a failed download is named, not read as absent.

    F.208: a failed download used to return silently, and every declared file then read as
    ERR_LANDING_FETCH_FILE_MISSING with Kaggle's own error (a 403, a refused token) thrown away.
    """
    ended = result.termination
    lines = [line.strip() for line in f"{result.stderr}\n{result.stdout}".splitlines()]
    said = " | ".join(line for line in lines if line)[-SAID_LIMIT:]
    return FetchOutcome(
        ended=" ".join(f"{key}={value}" for key, value in ended.model_dump().items()),
        exit_code=ended.code if isinstance(ended, Exited) else None,
        said=said,
    )


def download_command(slug: str, into: Path) -> list[str]:
    """The pinned Kaggle CLI, with the six it imports but does not declare (F.209)."""
    return [
        "uv",
        "tool",
        "run",
        "--from",
        KAGGLE,
        "--with",
        SIX,
        "kaggle",
        "competitions",
        "download",
        slug,
        "-p",
        str(into),
        "-q",
    ]


def _fetch(slug: str, into: Path) -> FetchOutcome:
    """The competition's archive downloaded with the pinned Kaggle CLI, then extracted."""
    command = download_command(slug, into)
    fetched = outcome(run(command, deadline=FETCH_DEADLINE, cwd=ROOT))
    if fetched.exit_code == 0:
        for archive in sorted(into.glob("*.zip")):
            with zipfile.ZipFile(archive) as opened:
                opened.extractall(into)
    return fetched


def _digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def measured(declared: DeclaredFile, into: Path) -> FetchedFile:
    """The declared file's bytes as downloaded, beside what the manifest declares."""
    path = into / declared.name
    present = path.is_file()
    return FetchedFile(
        name=declared.name,
        declared_size=declared.size_bytes,
        declared_sha256=declared.sha256,
        size=path.stat().st_size if present else None,
        sha256=_digest(path) if present else None,
    )


def measured_reference(declared: DeclaredReference, into: Path) -> FetchedReference:
    """The reference's bytes as downloaded, beside its pin (F.211)."""
    path = into / declared.name
    present = path.is_file()
    return FetchedReference(
        name=declared.name,
        declared_size=declared.size_bytes,
        declared_sha256=declared.sha256,
        size=path.stat().st_size if present else None,
        sha256=_digest(path) if present else None,
    )


def land_references(
    references: Sequence[FetchedReference], into: Path, landing: str, volume: Volume
) -> tuple[Landed, ...]:
    """Each pinned reference to raw/reference/<file>; one already there at its size is kept.

    F.211: gold reads raw/reference/county_id_to_name_map.json, which no task ever landed, so a
    fresh volume failed gold_merge on FileNotFoundError. runs.landing_fetch refuses a reference
    that is missing, unpinned or changed before anything here runs.
    """
    folder = f"{landing.removesuffix('/landing')}/reference"
    landed: list[Landed] = []
    for one in references:
        if one.declared_size is None:
            continue
        volume.mkdir(folder)
        landed.append(_land_one(volume, into / one.name, f"{folder}/{one.name}", one.declared_size))
    return tuple(landed)


def _land_one(volume: Volume, local: Path, destination: str, size: int) -> Landed:
    """One file to its destination; one already there at its declared size is not copied again."""
    kept = volume.size(destination) == size
    if not kept:
        volume.copy(local, destination)
    return Landed(path=destination, size=size, copied=not kept)


def _within(row: list[str], at: int, through: int) -> bool:
    """A row at or before the block; one whose block cannot be read is kept for bronze to judge."""
    try:
        return float(row[at]) <= through
    except (IndexError, ValueError):
        return True


def cut(path: Path, through: int) -> None:
    """F.253: keep the header and every row whose data_block_id is at or before through.

    A file with no data_block_id column, the station-to-county mapping, is left whole. The cut
    streams row by row into a sibling file and replaces the original, so a large source is never
    held in memory.
    """
    with path.open(newline="", encoding="utf-8") as source:
        header = next(csv.reader(source), None)
    if header is None or BLOCK not in header:
        return
    at = header.index(BLOCK)
    cut_to = path.with_name(f"{path.name}.cut")
    with (
        path.open(newline="", encoding="utf-8") as source,
        cut_to.open("w", newline="", encoding="utf-8") as sink,
    ):
        writer = csv.writer(sink, lineterminator="\n")
        for number, row in enumerate(csv.reader(source)):
            if number == 0 or _within(row, at, through):
                writer.writerow(row)
    cut_to.replace(path)


def block_name(name: str, block: int) -> str:
    """F.265: the file one data block of a source file lands in, e.g. train.block-6.csv."""
    return f"{Path(name).stem}.block-{block}{Path(name).suffix}"


def _in_block(row: list[str], at: int, block: int) -> bool:
    """A row of exactly the block; one whose block cannot be read stays in the cut for bronze."""
    try:
        return float(row[at]) == block
    except (IndexError, ValueError):
        return False


def split(path: Path, block: int) -> Path | None:
    """F.265: move one block's rows out of a cut file into a file of their own.

    The stream reads each landed path once, so a later block landed inside the same file is
    never read. Each block therefore lands at a new path, and the file under the source's own
    name keeps only the blocks before it. A file with no data_block_id column is left whole.
    """
    with path.open(newline="", encoding="utf-8") as source:
        header = next(csv.reader(source), None)
    if not header or BLOCK not in header:
        return None
    at = header.index(BLOCK)
    kept_to = path.with_name(f"{path.name}.kept")
    block_to = path.with_name(block_name(path.name, block))
    with (
        path.open(newline="", encoding="utf-8") as source,
        kept_to.open("w", newline="", encoding="utf-8") as kept,
        block_to.open("w", newline="", encoding="utf-8") as own,
    ):
        keep = csv.writer(kept, lineterminator="\n")
        write = csv.writer(own, lineterminator="\n")
        for number, row in enumerate(csv.reader(source)):
            if number == 0:
                keep.writerow(row)
                write.writerow(row)
            elif _in_block(row, at, block):
                write.writerow(row)
            else:
                keep.writerow(row)
    kept_to.replace(path)
    return block_to


def blocks_of(name: str, into: Path) -> tuple[Path, ...]:
    """F.265: the block files split out of one source file, in name order."""
    return tuple(sorted(into.glob(f"{Path(name).stem}.block-*{Path(name).suffix}")))


def cut_all(files: Sequence[FetchedFile], into: Path, through: int | None) -> None:
    """F.253: each downloaded source file cut at the through block; nothing is cut without one."""
    if through is None:
        return
    for one in files:
        cut(into / one.name, through)
        split(into / one.name, through)


def _through(args: Sequence[str]) -> int | None:
    """F.253: the block a --through <data_block_id> option names; None when there is none."""
    if len(args) == 3 and args[1] == "--through" and args[2].isdigit():
        return int(args[2])
    return None


# F.262: where landing:fetch lands the replay manifest, below the target's raw volume.
REPLAY = "replay/manifest.toml"


# A Reading, as SourceManifest is: both are read back from a TOML file, whose arrays a strict
# Contract refuses as tuples, so the round trip in render_replay must validate in lax mode.
class ReplayEntry(Reading):
    """F.262: one landed source file, its own digest, and the digest Git lists for its source."""

    name: str
    sha256: str
    from_sha256: str
    through: int | None = None
    # F.265: the source file a block file was split from; None when the entry is that file.
    source: str | None = None


class ReplayManifest(Reading):
    """replay-manifest/v1: what landing:fetch landed, each file chained to the source manifest."""

    contract: Literal["replay-manifest/v1"] = "replay-manifest/v1"
    files: tuple[ReplayEntry, ...]


def _block_entries(
    files: Sequence[FetchedFile], into: Path, through: int | None
) -> tuple[ReplayEntry, ...]:
    """F.265: each block file, naming the source file it was split from and its Git digest."""
    return tuple(
        ReplayEntry(
            name=block.name,
            sha256=_digest(block),
            from_sha256=one.declared_sha256.lower(),
            through=through,
            source=one.name,
        )
        for one in files
        for block in blocks_of(one.name, into)
    )


def replay_manifest(
    files: Sequence[FetchedFile], into: Path, through: int | None
) -> ReplayManifest:
    """F.262: each landed file's digest as it lies in into, beside the digest Git lists for it.

    A cut file's bytes are not the bytes the source manifest records, so bronze would refuse
    it. This names the cut as its own subject and the Git digest as the material it came from;
    bronze admits it only when that material is what the source manifest in Git lists.
    """
    return ReplayManifest(
        files=tuple(
            ReplayEntry(
                name=one.name,
                sha256=_digest(into / one.name),
                from_sha256=one.declared_sha256.lower(),
                through=through,
            )
            for one in files
        )
        + _block_entries(files, into, through)
    )


def render_replay(manifest: ReplayManifest) -> str:
    """The manifest as TOML, refused unless it reads back as the same contract."""
    lines = [f"contract = {json.dumps(manifest.contract)}"]
    for one in manifest.files:
        lines += ["", "[[files]]", f"name = {json.dumps(one.name)}"]
        lines += [f"sha256 = {json.dumps(one.sha256)}"]
        lines += [f"from_sha256 = {json.dumps(one.from_sha256)}"]
        lines += [] if one.through is None else [f"through = {one.through}"]
        lines += [] if one.source is None else [f"source = {json.dumps(one.source)}"]
    text = "\n".join(lines) + "\n"
    if ReplayManifest.model_validate(tomllib.loads(text)) != manifest:
        raise ValueError("the replay manifest does not read back as it was written")
    return text


def land_replay(
    files: Sequence[FetchedFile], into: Path, landing: str, volume: Volume, through: int | None
) -> tuple[Landed, ...]:
    """F.262: the replay manifest to raw/replay/manifest.toml, copied on every landing.

    It is always copied: a manifest cut through block 6 is the size of one cut through block
    5, so the size check _land_one keeps a file by would leave the older one in place.
    """
    # F.262: only a --through landing cuts files, so only it lands a replay manifest; prod's
    # whole-file landings stay exactly as they were. Spelled apart from cut_all's own guard,
    # which F.253's cut-without-through mutant anchors exactly once.
    whole_files = through is None
    if whole_files:
        return ()
    written = into / "replay-manifest.toml"
    written.write_text(render_replay(replay_manifest(files, into, through)), encoding="utf-8")
    destination = f"{landing.removesuffix('/landing')}/{REPLAY}"
    volume.mkdir(destination.rsplit("/", 1)[0])
    volume.copy(written, destination)
    return (Landed(path=destination, size=written.stat().st_size, copied=True),)


def land(
    files: Sequence[FetchedFile], into: Path, landing: str, volume: Volume
) -> tuple[Landed, ...]:
    """Each file to raw/landing/<source>/<file>; one already there at its size is kept."""
    landed: list[Landed] = []
    for one in files:
        folder = f"{landing}/{Path(one.name).stem}"
        volume.mkdir(folder)
        # F.253: a cut file lands at its own size, which a whole file shares with the manifest.
        local = into / one.name
        landed.append(_land_one(volume, local, f"{folder}/{one.name}", local.stat().st_size))
        # F.265: each block file lands at its own path, so a landed file is never rewritten.
        for block in blocks_of(one.name, into):
            landed.append(_land_one(volume, block, f"{folder}/{block.name}", block.stat().st_size))
    return tuple(landed)


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path = ROOT,
    resolve: Resolve = _landing,
    credentials: Callable[[], bool] = _credentials,
    fetch: Fetch = _fetch,
    volume: Volume | None = None,
) -> int:
    """landing:fetch <target> -- observe and download, judge, then land every declared file."""
    args = list(sys.argv[1:] if argv is None else argv)
    through = _through(args)
    if len(args) != 1 and through is None:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    target = args[0]
    manifest = _manifest(root)
    declared = _references(root)
    slug = None if manifest is None else competition(manifest.source)
    landing = resolve(target)
    allowed = credentials()
    download: FetchOutcome | None = None
    with tempfile.TemporaryDirectory() as scratch:
        into = Path(scratch)
        if manifest is not None and slug is not None and landing is not None and allowed:
            download = fetch(slug, into)
        files = () if manifest is None else tuple(measured(one, into) for one in manifest.files)
        held = () if declared is None else declared.references
        references = tuple(measured_reference(one, into) for one in held)
        request = FetchRequest(
            target=target,
            manifest_read=manifest is not None,
            competition=slug,
            landing=landing,
            credentials=allowed,
            files=files,
            download=download,
            references_read=declared is not None,
            references=references,
        )
        observed = request.model_dump(mode="json")
        found = evaluate(request, SUBJECT, POLICY, ENTRYPOINT)
        decision = decide(found)
        if decision.action != "proceed" or landing is None:
            code = refusal_code(decision, "fetch_refused")
            return enforce(announce(COMMAND, decision, code, reasons(found), observed))
        try:
            into_volume = volume or DatabricksVolume()
            cut_all(files, into, through)
            landed = land(files, into, landing, into_volume)
            landed += land_references(references, into, landing, into_volume)
            landed += land_replay(files, into, landing, into_volume, through)
        except (ToolFailedError, ToolOutputUnreadableError, OSError) as failure:
            reason = f"landing stopped: {failure}"
            stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
            return enforce(announce(COMMAND, stopped, "landing_failed", reason, observed))
    copied = sum(one.copied for one in landed)
    message = f"{len(landed)} declared file(s) in {landing}, {copied} copied"
    result = {**observed, "landed": [one.model_dump(mode="json") for one in landed]}
    return enforce(announce(COMMAND, decision, "landed", message, result))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
