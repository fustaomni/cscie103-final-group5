#!/usr/bin/env python3
# bootstrap/toolchain_prelude.py
"""The toolchain prelude -- install mise and gh on a machine with nothing yet, by digest (D.348).

PORTED FROM cs1090a-recsys's bootstrap_toolchain (RS.2). A FAS OnDemand session once installed
gh and mise from commands typed into a chat; this holds those steps once, checked. The hub's FAS
mode (D.289) then has mise install the flake's nine tools, so mise and gh are all this brings.

WHY IT STANDS OUTSIDE scripts/. Everything under scripts/ runs inside the governed environment:
its parses go into pydantic models and its decisions are made by OPA on the spine. This runs
before uv, mise, pydantic or OPA exist, so it uses the standard library only, reads its
declaration field by field, and decides in code. Where no mise exists it is run directly:
python3 bootstrap/toolchain_prelude.py --yes. Where the environment exists, bootstrap:toolchain
runs it and judges its answer on the spine; each refusal names its problem as a field for that.

DECIDE, THEN ACT. Every tool gets a plan first, and nothing is downloaded without --yes. A tool
already at its pinned version is left alone: a second copy is drift. A DIGEST MISMATCH INSTALLS
NOTHING and names both values; on the day upstream wrote this, that gate refused a placeholder
digest and a misread checksums file.
"""

from __future__ import annotations

import hashlib
import io
import json
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DECLARATION = ROOT / "contracts" / "bootstrap-toolchain.json"
DESTINATION = Path.home() / ".local" / "bin"
COMMAND = "bootstrap:toolchain"
CONTRACT = "bootstrap-toolchain/v1"
DOWNLOAD_SECONDS = 120
EXECUTABLE = 0o755
EXITS = {"success": 0, "failed": 1, "refused": 2}
SUPPORTED = {
    ("Linux", "x86_64"): "x86_64-linux",
    ("Darwin", "arm64"): "aarch64-darwin",
    ("Darwin", "aarch64"): "aarch64-darwin",
}

Fetch = Callable[[str], bytes]
Probe = Callable[[str, list[str]], "str | None"]


@dataclass(frozen=True)
class Artifact:
    """One platform's release archive or binary, and the digest its publisher states."""

    url: str
    sha256: str
    dir: str
    kind: str


@dataclass(frozen=True)
class Tool:
    """One pinned tool: its version, its artifacts, its binaries and how to ask its version."""

    version: str
    artifacts: dict[str, Artifact]
    binaries: tuple[str, ...]
    args: tuple[str, ...]
    pattern: str


def _text(table: object, key: str) -> str:
    value = table.get(key) if isinstance(table, dict) else None
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} is missing or not text")
    return value


def _tool(entry: object) -> Tool:
    artifacts = entry.get("artifacts") if isinstance(entry, dict) else None
    binaries = entry.get("binaries") if isinstance(entry, dict) else None
    probe = entry.get("probe") if isinstance(entry, dict) else None
    args = probe.get("args") if isinstance(probe, dict) else None
    if not isinstance(artifacts, dict) or not isinstance(binaries, list) or not binaries:
        raise ValueError("a tool lacks its artifacts or its binaries")
    if not isinstance(args, list):
        raise ValueError("a tool lacks its version probe")
    return Tool(
        version=_text(entry, "version"),
        artifacts={
            str(key): Artifact(
                url=_text(value, "url"),
                sha256=_text(value, "sha256"),
                dir=value.get("dir", ".") if isinstance(value, dict) else ".",
                kind=_text(value, "kind"),
            )
            for key, value in artifacts.items()
        },
        binaries=tuple(str(binary) for binary in binaries),
        args=tuple(str(arg) for arg in args),
        pattern=_text(probe, "pattern"),
    )


def tools(path: Path) -> dict[str, Tool]:
    """The declaration, checked field by field since nothing else is installed yet."""
    raw: object = json.loads(path.read_text(encoding="utf-8"))
    if _text(raw, "contract") != CONTRACT:
        raise ValueError(f"not {CONTRACT}")
    declared = raw.get("tools") if isinstance(raw, dict) else None
    if not isinstance(declared, dict) or not declared:
        raise ValueError("declares no tools")
    return {str(name): _tool(entry) for name, entry in declared.items()}


def _curl(url: str) -> bytes:
    """The artifact's bytes, through curl, which every supported machine has."""
    command = ["curl", "--fail", "--location", "--silent", "--show-error"]
    done = subprocess.run(
        [*command, "--max-time", str(DOWNLOAD_SECONDS), url], capture_output=True, check=False
    )
    if done.returncode != 0:
        raise OSError(done.stderr.decode(errors="replace").strip() or f"curl {done.returncode}")
    return done.stdout


def _version_of(name: str, args: list[str]) -> str | None:
    """What a binary says its version is, or None when it is absent or silent."""
    found = shutil.which(name)
    if found is None:
        return None
    try:
        done = subprocess.run(
            [found, *args], capture_output=True, text=True, check=False, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _plan(name: str, tool: Tool, key: str, destination: Path, probe: Probe) -> dict[str, str]:
    """skip, install or refuse, and why, decided before anything is downloaded."""
    artifact = tool.artifacts.get(key)
    if artifact is None:
        return {"tool": name, "action": "refuse", "reason": f"no {key} artifact is declared"}
    expected = re.compile(tool.pattern.replace("{version}", re.escape(tool.version)))
    for candidate in (str(destination / Path(tool.binaries[0]).name), name):
        reported = probe(candidate, list(tool.args))
        if reported is not None and expected.search(reported):
            return {"tool": name, "action": "skip", "reason": f"{tool.version} at {candidate}"}
    return {"tool": name, "action": "install", "reason": f"{tool.version} from {artifact.url}"}


def _extract(body: bytes, url: str, into: Path) -> None:
    """Unpack into a scratch directory, refusing any member that would land outside it."""
    if not url.endswith(".zip"):
        # tarfile's data filter refuses absolute paths, .. and links that leave the directory.
        with tarfile.open(fileobj=io.BytesIO(body), mode="r:*") as archive:
            archive.extractall(into, filter="data")
        return
    # zipfile has no such filter, so each member is placed by hand and checked first.
    root = into.resolve()
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        for member in archive.infolist():
            target = (root / member.filename).resolve()
            if not target.is_relative_to(root):
                raise OSError(f"{member.filename} would land outside the archive's directory")
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(member))


def _install(
    name: str, tool: Tool, key: str, destination: Path, fetch: Fetch
) -> tuple[str, str] | None:
    """Download, verify, then install; the problem and its message when any of it fails."""
    artifact = tool.artifacts[key]
    try:
        body = fetch(artifact.url)
    except OSError as error:
        return "download_failed", f"[ERR_BOOTSTRAP_DOWNLOAD_FAILED] {name}: {error}"
    actual = hashlib.sha256(body).hexdigest()
    if actual != artifact.sha256:
        message = (
            f"[ERR_BOOTSTRAP_DIGEST_MISMATCH] {name}: expected {artifact.sha256}, "
            f"got {actual}; nothing was installed"
        )
        return "digest_mismatch", message
    destination.mkdir(parents=True, exist_ok=True)
    if artifact.kind == "binary":
        single = destination / name
        single.write_bytes(body)
        single.chmod(EXECUTABLE)
        return None
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        try:
            _extract(body, artifact.url, root)
        except (OSError, tarfile.TarError, zipfile.BadZipFile) as error:
            problem = f"the archive could not be unpacked: {error}"
            return "download_failed", f"[ERR_BOOTSTRAP_DOWNLOAD_FAILED] {name}: {problem}"
        for binary in tool.binaries:
            source = root / artifact.dir / binary
            if not source.is_file():
                missing = f"{binary} is not in the archive"
                return "download_failed", f"[ERR_BOOTSTRAP_DOWNLOAD_FAILED] {name}: {missing}"
            target = destination / source.name
            shutil.copyfile(source, target)
            target.chmod(EXECUTABLE)
    return None


def _say(verdict: str, code: str, message: str, data: dict[str, object]) -> int:
    """The command-outcome/v1 envelope, written by hand since pydantic is not here yet."""
    outcome = {
        "contract": "command-outcome/v1",
        "command": COMMAND,
        "outcome": verdict,
        "code": code,
        "message": message,
        "data": data,
    }
    print(json.dumps(outcome, indent=2))
    return EXITS[verdict]


def _refuse(problem: str, message: str, data: dict[str, object]) -> int:
    """A refusal naming its problem as a field, so no reader has to decide on the message."""
    return _say("refused", "bootstrap_refused", message, {**data, "problem": problem})


def main(
    argv: Sequence[str] | None = None,
    *,
    declaration: Path = DECLARATION,
    destination: Path = DESTINATION,
    system: tuple[str, str] | None = None,
    fetch: Fetch = _curl,
    probe: Probe = _version_of,
) -> int:
    """Plan every pinned tool; with --yes, install what is missing, each verified by digest."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args not in ([], ["--yes"]):
        return _say("refused", "usage", f"usage: bootstrap:toolchain [--yes]  (got {args})", {})
    machine = system or (platform.system(), platform.machine())
    key = SUPPORTED.get(machine)
    if key is None:
        declared = ", ".join(sorted(set(SUPPORTED.values())))
        message = (
            f"[ERR_BOOTSTRAP_UNSUPPORTED_PLATFORM] {machine[0]} {machine[1]} has no declared "
            f"artifact; declared: {declared}"
        )
        return _refuse("unsupported_platform", message, {})
    try:
        pinned = tools(declaration)
    except (OSError, ValueError) as error:
        message = f"[ERR_BOOTSTRAP_DECLARATION_UNREADABLE] {declaration.name}: {error}"
        return _refuse("declaration_unreadable", message, {})
    plans = [_plan(name, tool, key, destination, probe) for name, tool in pinned.items()]
    data: dict[str, object] = {"platform": key, "destination": str(destination), "plan": plans}
    refused = [plan["tool"] for plan in plans if plan["action"] == "refuse"]
    if refused:
        message = f"[ERR_BOOTSTRAP_UNSUPPORTED_PLATFORM] no {key} artifact for: {refused}"
        return _refuse("unsupported_platform", message, data)
    pending = [plan["tool"] for plan in plans if plan["action"] == "install"]
    if not args or not pending:
        code = "planned" if pending else "toolchain_present"
        message = f"{len(pending)} to install, {len(plans) - len(pending)} already pinned"
        return _say("success", code, message + ("; --yes installs" if pending else ""), data)
    for name in pending:
        problem = _install(name, pinned[name], key, destination, fetch)
        if problem is not None:
            return _refuse(problem[0], problem[1], data)
    return _say("success", "installed", f"installed {', '.join(pending)} into {destination}", data)


if __name__ == "__main__":
    raise SystemExit(main())
