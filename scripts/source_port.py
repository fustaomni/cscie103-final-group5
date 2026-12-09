"""Plan a port: print a source:apply spec that brings files from another checkout (A.29).

A PLAN, NOT A WRITE. Declarative tools split plan from apply: plan reads the desired sources
and prints the change, apply makes it, and planning again prints nothing. This is the plan
half. It reads each named file from a source checkout and prints one source-apply/v1 spec on
stdout that creates the file here, as it is, and records it in contracts/provenance.toml
with the digest of the bytes it carries. It writes nothing: source:apply is the only writer.

REFUSED BEFORE ANYTHING IS PRINTED: a file already present here (there is nothing to port),
a path outside either checkout, and a Python line over 100 columns, which source:apply would
refuse anyway -- so a refusal names the file and line here, not after a failed apply.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tomllib
from pathlib import Path
from typing import Literal

from command_outcome import announce
from contract_base import Contract, Reading, from_document
from gitenv import git
from library_errors import PreconditionError
from nix_remediation import ActionableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
PROVENANCE = "contracts/provenance.toml"
LINE_LIMIT = 100
EVIDENCE = ".artifacts"
COMMAND = "source:port"
SUBJECT = "source_port"
POLICY = ROOT / "policies" / "runs" / "source_port"
ENTRYPOINT = "data.runs.source_port.deny"
USAGE = (
    "usage: source_port.py [--into <checkout>] [--out <file under .artifacts>]"
    " <source-checkout> <path[=local]>..."
)


def _string(text: str) -> str:
    """A TOML basic string. JSON's string escapes are a subset TOML accepts."""
    return json.dumps(text, ensure_ascii=False)


def _inside(path: Path, root: Path) -> bool:
    return path.resolve().is_relative_to(root.resolve())


def _head(source: Path) -> str | None:
    """The commit a git checkout is at, or None for a plain directory."""
    if not (source / ".git").exists():
        return None
    found = git("rev-parse", "HEAD", cwd=source)
    return found.stdout.strip() if found.returncode == 0 else None


class _Pin(Reading):
    """The port record's own commit, the only field a plan reads from it."""

    commit: str | None = None


def build(source: Path, paths: list[str], here: Path = ROOT) -> str:
    """The spec's text, or PreconditionError naming the first refusal."""
    operations: list[str] = []
    entries: list[str] = []
    # THE CANONICAL SOURCE KEEPS NO PORT RECORD (A.217): its files are its own, so a port into
    # it creates them and records nothing; a sibling's record is kept exactly as before.
    recorded = (here / PROVENANCE).exists()
    record = (here / PROVENANCE).read_text(encoding="utf-8") if recorded else ""
    pinned = from_document(_Pin, tomllib.loads(record)).commit if recorded else None
    head = _head(source)
    # A FILE READ AT ANOTHER COMMIT SAYS SO (A.136); the record's own commit stays the default.
    at = f'commit = "{head}"\n' if head is not None and head != pinned else ""
    for spec in paths:
        # A PORT MAY LAND ELSEWHERE (A.123): upstream=local records the path it came from.
        upstream_path, _, local = spec.partition("=")
        path = local or upstream_path
        origin, target = source / upstream_path, here / path
        if not (_inside(origin, source) and _inside(target, here)):
            raise PreconditionError(
                f"{path}: outside a checkout",
                remediation="name a path inside both the source and the destination",
            )
        if target.exists():
            raise PreconditionError(
                f"{path}: already present here; nothing to port",
                remediation="port only what the destination lacks, or relocate it with =local",
            )
        data = origin.read_bytes()
        text = data.decode("utf-8")
        if path.endswith(".py"):
            lines = enumerate(text.splitlines(), start=1)
            long = [number for number, line in lines if len(line) > LINE_LIMIT]
            if long:
                raise PreconditionError(
                    f"{path}: lines over {LINE_LIMIT} columns: {long}",
                    remediation="wrap those lines in the source first, then port it",
                )
        operations.append(
            f'[[operations]]\nop = "create"\npath = {_string(path)}\ncontent = {_string(text)}\n'
        )
        digest = hashlib.sha256(data).hexdigest()
        moved = f"upstream_path = {_string(upstream_path)}\n" if path != upstream_path else ""
        entries.append(f'\n[[files]]\npath = {_string(path)}\n{moved}sha256 = "{digest}"\n{at}')
    if recorded:
        operations.append(
            f'[[operations]]\nop = "replace"\npath = "{PROVENANCE}"\n'
            f"anchor = {_string(record)}\nreplacement = {_string(record + ''.join(entries))}\n"
        )
    return 'contract = "source-apply/v1"\n\n' + "\n".join(operations)


class PortRequest(Contract):
    """port-request/v1: what a port names, observed before anything is read."""

    contract: Literal["port-request/v1"] = "port-request/v1"
    into: str | None
    out: str | None
    source: str
    paths: tuple[str, ...]


def _save(here: Path, out: str, source: str, paths: list[str]) -> str:
    """Save the plan under here's .artifacts, where here's own source:apply reads it."""
    target = here / out
    if not _inside(target, here / EVIDENCE):
        raise PreconditionError(
            f"--out must be under {EVIDENCE}, where evidence lives: {out}",
            remediation=f"name a file under {EVIDENCE}, such as {EVIDENCE}/port/plan.toml",
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build(Path(source), paths, here), encoding="utf-8")
    return f"planned {len(paths)} file(s) into {out}; apply it with source:apply {out}"


def main() -> int:
    """Plan a port on the spine: judged first, then saved with --out or returned as data.

    THE SAVED PLAN. The run gateway writes its run summary to the same stdout, so a piped spec
    would end in a line that is not TOML. As with `terraform plan -out`, the plan is saved as a
    file and `source:apply <file>` applies that exact file. It is saved under .artifacts, where
    evidence lives and git does not look, and nowhere else. Without --out the spec is the
    outcome's data, never loose text beside it.
    """
    match sys.argv[1:]:
        case ["--into", into, "--out", out, source, *paths]:
            asked = PortRequest(into=into, out=out, source=source, paths=tuple(paths))
        case ["--into", into, source, *paths]:
            asked = PortRequest(into=into, out=None, source=source, paths=tuple(paths))
        case ["--out", out, source, *paths]:
            asked = PortRequest(into=None, out=out, source=source, paths=tuple(paths))
        case [source, *paths] if not source.startswith("--"):
            asked = PortRequest(into=None, out=None, source=source, paths=tuple(paths))
        case other:
            usage = f"{USAGE}  (got {other})"
            stopped = halted(SUBJECT, ENTRYPOINT, POLICY, usage)
            return enforce(announce(COMMAND, stopped, "usage", usage, {}))
    found = evaluate(asked, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "port_refused")
        named = asked.model_dump(mode="json")
        return enforce(announce(COMMAND, decision, code, reasons(found), named))
    here = Path(asked.into) if asked.into is not None else ROOT
    try:
        if asked.out is not None:
            message = _save(here, asked.out, asked.source, list(asked.paths))
            return enforce(announce(COMMAND, decision, "port_planned", message, {"out": asked.out}))
        spec = build(Path(asked.source), list(asked.paths), here)
    except ActionableError as failed:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, failed.message)
        detail = {"problem": failed.code, "remediation": failed.remediation}
        return enforce(announce(COMMAND, stopped, "port_refused", failed.message, detail))
    message = f"planned {len(asked.paths)} file(s); the spec is this outcome's data"
    return enforce(announce(COMMAND, decision, "port_planned", message, {"spec": spec}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
