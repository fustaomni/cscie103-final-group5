# scripts/course_dbc.py
"""course_dbc -- a course .dbc archive becomes Databricks source notebooks (D.455).

A .dbc is Databricks' own archive, a zip of notebook JSON with no source header, so
course:vendor cannot read it. The workspace converts it: the archive is imported into a
scratch folder as DBC, exported back as source files, and the scratch folder is deleted
whatever happens. Only the boundary's call and cli reach the workspace (D.454).
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from pydantic import Field, RootModel

from contract_base import Reading
from databricks_cli import call, cli
from library_errors import PreconditionError, ToolOutputUnreadableError

DBC_MAGIC = b"PK\x03\x04"
NOTEBOOK_HEADER = "# Databricks notebook source"


class NotADbcArchiveError(PreconditionError):
    """The file is not a .dbc archive, so nothing was sent to the workspace."""


class NoSourceNotebookError(ToolOutputUnreadableError):
    """The export held no Databricks source notebook."""


class Run(Protocol):
    """A workspace call whose answer is not read, as databricks_cli.call makes."""

    def __call__(self, *args: str) -> None: ...


class Listing(Protocol):
    """The workspace paths a folder holds, as read through databricks_cli.cli."""

    def __call__(self, path: str, /) -> tuple[str, ...]: ...


class Converter(Protocol):
    """A .dbc archive converted into source notebooks under out, as course:vendor needs."""

    def __call__(self, archive: Path, out: Path, /) -> tuple[Path, ...]: ...


def _opens_as_zip(path: Path) -> bool:
    """Whether the file begins with the zip signature every .dbc archive carries."""
    with path.open("rb") as handle:
        return handle.read(len(DBC_MAGIC)) == DBC_MAGIC


def _is_notebook(path: Path) -> bool:
    """Whether the file's first line is the Databricks source notebook header."""
    with path.open(encoding="utf-8") as handle:
        return handle.readline().rstrip() == NOTEBOOK_HEADER


def convert(archive: Path, out: Path, scratch: str, run: Run, listing: Listing) -> tuple[Path, ...]:
    """The source notebooks the archive holds, written under out, its scratch folder deleted."""
    if archive.suffix != ".dbc" or not archive.is_file() or not _opens_as_zip(archive):
        raise NotADbcArchiveError(
            f"{archive} is not a .dbc archive",
            remediation="Pass the .dbc file the course ships, as downloaded.",
            tool="databricks",
        )
    # INSIDE A FOLDER (D.457, D.459): mkdirs makes the scratch folder and its parent, and a DBC
    # holding one notebook imports as a notebook, so the archive goes in at <scratch>/<stem>.
    run("workspace", "mkdirs", scratch)
    target = f"{scratch}/{archive.stem}"
    run("workspace", "import", target, "--file", str(archive), "--format", "DBC")
    try:
        if not listing(scratch):
            raise NoSourceNotebookError(
                f"importing {archive.name} left {scratch} empty",
                remediation="Open the archive in the workspace: it imported no notebook.",
                tool="databricks",
            )
        run("workspace", "export-dir", scratch, str(out))
    finally:
        run("workspace", "delete", scratch, "--recursive")
    notebooks = tuple(path for path in sorted(out.rglob("*.py")) if _is_notebook(path))
    if not notebooks:
        raise NoSourceNotebookError(
            f"exporting {archive.name} held no source notebook",
            remediation="Check that the archive holds notebooks, not only files.",
            tool="databricks",
        )
    return notebooks


class _Me(Reading):
    """current-user me: only the user name is read, for the scratch folder's home."""

    user_name: str = Field(alias="userName")


class _Object(Reading):
    """One workspace object workspace list reports: only its path is read."""

    path: str


class _Objects(RootModel[tuple[_Object, ...]]):
    """workspace list answers with a top-level array."""


def _listed(path: str) -> tuple[str, ...]:
    """The workspace paths a folder holds, read through the boundary."""
    objects = cli(_Objects, "workspace", "list", path, "--output", "json")
    return tuple(each.path for each in objects.root)


def converted(archive: Path, out: Path) -> tuple[Path, ...]:
    """convert on the real boundary, its scratch folder under the current user's home."""
    me = cli(_Me, "current-user", "me", "--output", "json").user_name
    return convert(archive, out, f"/Workspace/Users/{me}/.course-dbc/{archive.stem}", call, _listed)
