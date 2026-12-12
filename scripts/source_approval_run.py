# scripts/source_approval_run.py
"""Only approved sources reach a run (C.20, SRC-001 RUN).

OBSERVATION, CONTRACT, POLICY, ENFORCEMENT, PROOF. The observation is every source folder under
the raw volume's landing/ that holds a file, listed through the CLI boundary, each named as the
source it carries: landing:fetch puts each source in landing/<source>/ (F.192, F.194).
source-approval/v1 holds them beside contracts/source-approvals.toml, and runs.source_approval,
the policy the merge gate (F.103) asks, refuses a staged source that is not approved or whose
schema hash is missing. A listing that cannot be read refuses: nothing unread becomes a pass.
"""

from __future__ import annotations

import sys
from pathlib import Path

from pydantic import RootModel

from command_outcome import announce
from contract_base import Reading
from databricks_cli import ResolvedBundle, cli
from library_errors import ToolFailedError, ToolOutputUnreadableError
from project_identity import load as load_identity
from source_approval import SUBJECT, SourceApproval, judge, observe
from spine import decide, enforce, reasons, refusal_code, schema_verdict

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "source-approval:run"
# D.52: the schema is the identity's declared slot, never a copy; its raw volume follows it.
SCHEMA = load_identity(ROOT).default_schema
VOLUME = f"{SCHEMA}_raw"
# The folder runs.storage_layout pins as the arrival trigger's watched folder (F.193).
LANDING = "landing"
UNOBSERVED: tuple[type[Exception], ...] = (
    OSError,
    ValueError,
    KeyError,
    ToolFailedError,
    ToolOutputUnreadableError,
)


class _Entry(Reading):
    name: str = ""
    is_directory: bool = False


class _Listing(RootModel[tuple[_Entry, ...]]):
    """fs ls answers with a top-level array."""


def staged_root(target: str, root: Path = ROOT) -> str:
    """The raw volume's path as the target resolves the bundle, development renames included."""
    args = ("bundle", "validate", "-t", target, "--output", "json")
    resources = cli(ResolvedBundle, *args, cwd=root).resources
    schema, volume = resources["schemas"][SCHEMA], resources["volumes"][VOLUME]
    return f"dbfs:/Volumes/{schema['catalog_name']}/{schema['name']}/{volume['name']}"


def _entries(path: str) -> tuple[_Entry, ...]:
    return cli(_Listing, "fs", "ls", path, "--output", "json").root


def listing(path: str) -> tuple[str, ...]:
    """Each source folder under landing that holds a file, through the CLI boundary (F.194).

    A folder with no file stages nothing, and a file loose in landing is no source's.
    """
    found: list[str] = []
    for entry in _entries(path):
        folder = f"{path}/{Path(entry.name).name}"
        if entry.is_directory and any(not one.is_directory for one in _entries(folder)):
            found.append(entry.name)
    return tuple(found)


def staged(names: tuple[str, ...]) -> tuple[str, ...]:
    """Each staged file named as the source it carries: train.csv is the train source."""
    return tuple(sorted(Path(name).stem for name in names))


def _unjudged(reason: str) -> int:
    rejected = schema_verdict(SUBJECT, SourceApproval, reason)
    decision = decide(rejected)
    return enforce(announce(COMMAND, decision, "sources_unobserved", reasons(rejected), {}))


def main(target: str = "dev", *, root: Path = ROOT) -> int:
    """The runtime check (C.20): the staged sources judged by runs.source_approval."""
    try:
        path = staged_root(target, root)
        if "${" in path:
            raise ValueError(f"{path} holds an unresolved name")
        observed = observe(staged(listing(f"{path}/{LANDING}")), root, at_run=True)
    except UNOBSERVED as failure:
        return _unjudged(f"the sources staged for {target} cannot be observed: {failure}")
    decision, why = judge(observed)
    if decision.action != "proceed":
        code = refusal_code(decision, "source_refused")
        return enforce(announce(COMMAND, decision, code, why, {}))
    message = f"{len(observed.touched)} staged source(s) on {target}, each approved"
    return enforce(announce(COMMAND, decision, "sources_approved", message, {}))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, lambda: main(*sys.argv[1:2])))
