# tests/test_course_dbc.py
"""A course .dbc becomes Databricks source notebooks, its scratch folder always gone (D.455).

The workspace is faked at the boundary: run records each call and plays the export, and
listing answers what the import left, so every proof sees the exact calls the conversion makes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import course_vendor
from course_dbc import NOTEBOOK_HEADER, NoSourceNotebookError, NotADbcArchiveError, convert
from library_errors import ToolFailedError

SCRATCH = "/Workspace/Users/someone/.course-dbc/assignment-04"
MKDIRS = ("workspace", "mkdirs", SCRATCH)
IMPORTED = f"{SCRATCH}/CSCIE103_2025_Assignment-04"
NOTEBOOK = f"{NOTEBOOK_HEADER}\n# COMMAND ----------\nprint(1)\n"
DELETE = ("workspace", "delete", SCRATCH, "--recursive")


class _Workspace:
    """Records every call; export-dir writes the files given, or fails when told to."""

    def __init__(self, out: Path, files: dict[str, str], *, export_fails: bool = False) -> None:
        self.calls: list[tuple[str, ...]] = []
        self._out = out
        self._files = files
        self._export_fails = export_fails

    def run(self, *args: str) -> None:
        self.calls.append(args)
        if args[:2] != ("workspace", "export-dir"):
            return
        if self._export_fails:
            raise RuntimeError("export-dir failed")
        for name, text in self._files.items():
            path = self._out / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def listing(self, path: str) -> tuple[str, ...]:
        return tuple(f"{path}/{name.removesuffix('.py')}" for name in self._files)


def _archive(tmp_path: Path) -> Path:
    archive = tmp_path / "CSCIE103_2025_Assignment-04.dbc"
    archive.write_bytes(b"PK\x03\x04" + bytes(26))
    return archive


def test_a_dbc_archive_becomes_databricks_source_notebooks(tmp_path: Path) -> None:
    """D.455: imported as DBC, exported as source, the scratch folder deleted after."""
    archive, out = _archive(tmp_path), tmp_path / "out"
    workspace = _Workspace(out, {"Assignment-04/assignment_04.py": NOTEBOOK})
    found = convert(archive, out, SCRATCH, workspace.run, workspace.listing)
    assert found == (out / "Assignment-04" / "assignment_04.py",)
    assert workspace.calls == [
        MKDIRS,
        ("workspace", "import", IMPORTED, "--file", str(archive), "--format", "DBC"),
        ("workspace", "export-dir", SCRATCH, str(out)),
        DELETE,
    ]


def test_the_scratch_folders_parent_is_made_before_the_import(tmp_path: Path) -> None:
    """D.457: a DBC import creates its target but not its parent, so the parent comes first."""
    archive, out = _archive(tmp_path), tmp_path / "out"
    workspace = _Workspace(out, {"Assignment-04/assignment_04.py": NOTEBOOK})
    convert(archive, out, SCRATCH, workspace.run, workspace.listing)
    assert workspace.calls[0] == MKDIRS
    assert workspace.calls[1][:3] == ("workspace", "import", IMPORTED)


def test_the_archive_is_imported_inside_the_scratch_folder_it_exports(tmp_path: Path) -> None:
    """D.459: one notebook or a tree, the archive lands inside a folder export-dir can export."""
    archive, out = _archive(tmp_path), tmp_path / "out"
    workspace = _Workspace(out, {"Assignment-04/assignment_04.py": NOTEBOOK})
    convert(archive, out, SCRATCH, workspace.run, workspace.listing)
    assert workspace.calls[0] == ("workspace", "mkdirs", SCRATCH)
    assert workspace.calls[1][:3] == ("workspace", "import", IMPORTED)
    assert workspace.calls[2] == ("workspace", "export-dir", SCRATCH, str(out))


def test_the_scratch_folder_is_deleted_when_the_export_fails(tmp_path: Path) -> None:
    """D.455: a failed export still leaves nothing behind in the workspace."""
    out = tmp_path / "out"
    workspace = _Workspace(out, {"Assignment-04/assignment_04.py": NOTEBOOK}, export_fails=True)
    with pytest.raises(RuntimeError):
        convert(_archive(tmp_path), out, SCRATCH, workspace.run, workspace.listing)
    assert workspace.calls[-1] == DELETE


def test_a_file_that_is_not_a_dbc_archive_is_refused_before_any_call(tmp_path: Path) -> None:
    """D.455: a source notebook is not an archive, so the workspace is never touched."""
    notebook = tmp_path / "assignment_04.py"
    notebook.write_text(NOTEBOOK, encoding="utf-8")
    workspace = _Workspace(tmp_path / "out", {})
    with pytest.raises(NotADbcArchiveError):
        convert(notebook, tmp_path / "out", SCRATCH, workspace.run, workspace.listing)
    assert workspace.calls == []


def test_an_export_with_no_databricks_source_notebook_is_refused(tmp_path: Path) -> None:
    """D.455: an export without the source header is refused, its scratch folder deleted."""
    out = tmp_path / "out"
    workspace = _Workspace(out, {"Assignment-04/notes.py": "print(1)\n"})
    with pytest.raises(NoSourceNotebookError):
        convert(_archive(tmp_path), out, SCRATCH, workspace.run, workspace.listing)
    assert workspace.calls[-1] == DELETE


def test_an_archive_without_the_dbc_suffix_or_zip_signature_is_refused(tmp_path: Path) -> None:
    """D.455: a zip under another name, or a .dbc that is no zip, never reaches the workspace."""
    renamed = tmp_path / "assignment-04.zip"
    renamed.write_bytes(_archive(tmp_path).read_bytes())
    unzipped = tmp_path / "assignment-04.dbc"
    unzipped.write_text(NOTEBOOK, encoding="utf-8")
    workspace = _Workspace(tmp_path / "out", {})
    with pytest.raises(NotADbcArchiveError):
        convert(renamed, tmp_path / "out", SCRATCH, workspace.run, workspace.listing)
    with pytest.raises(NotADbcArchiveError):
        convert(unzipped, tmp_path / "out", SCRATCH, workspace.run, workspace.listing)
    assert workspace.calls == []


def test_an_import_that_leaves_the_scratch_folder_empty_is_refused(tmp_path: Path) -> None:
    """D.455: an empty import is refused before any export, its scratch folder deleted."""
    out = tmp_path / "out"
    workspace = _Workspace(out, {})
    with pytest.raises(NoSourceNotebookError):
        convert(_archive(tmp_path), out, SCRATCH, workspace.run, workspace.listing)
    expected = [("workspace", "mkdirs"), ("workspace", "import"), ("workspace", "delete")]
    assert [call[:2] for call in workspace.calls] == expected


def test_course_vendor_vendors_the_notebooks_a_dbc_archive_converts_to(tmp_path: Path) -> None:
    """D.455: course:vendor converts a .dbc first, then vendors that folder as any archive."""
    archive = _archive(tmp_path)

    def converted(dbc: Path, out: Path) -> tuple[Path, ...]:
        assert dbc == archive
        notebook = out / "Assignment-04" / "assignment_04.py"
        notebook.parent.mkdir(parents=True, exist_ok=True)
        notebook.write_text(NOTEBOOK, encoding="utf-8")
        return (notebook,)

    root = tmp_path / "repo"
    argv = ["assignment-04", str(archive), "--yes"]
    assert course_vendor.main(argv, root=root, convert=converted) == 0
    landed = root / "assignments" / "assignment-04" / "data" / archive.stem
    assert (landed / "Assignment-04" / "assignment_04.py").read_text(encoding="utf-8") == NOTEBOOK
    manifest = course_vendor.read_manifest(course_vendor.manifest_path(root, "assignment-04"))
    assert manifest.archive == archive.stem


def test_a_reconversion_replaces_what_an_earlier_one_left(tmp_path: Path) -> None:
    """D.455: a notebook an earlier conversion left is never vendored as this one's."""
    archive, root = _archive(tmp_path), tmp_path / "repo"
    left = root / ".artifacts" / "course-dbc" / archive.stem / "Assignment-04" / "left.py"
    left.parent.mkdir(parents=True)
    left.write_text(NOTEBOOK, encoding="utf-8")

    def converted(dbc: Path, out: Path) -> tuple[Path, ...]:
        assert dbc == archive
        notebook = out / "Assignment-04" / "assignment_04.py"
        notebook.parent.mkdir(parents=True, exist_ok=True)
        notebook.write_text(NOTEBOOK, encoding="utf-8")
        return (notebook,)

    argv = ["assignment-04", str(archive), "--yes"]
    assert course_vendor.main(argv, root=root, convert=converted) == 0
    landed = root / "assignments" / "assignment-04" / "data" / archive.stem / "Assignment-04"
    assert (landed / "assignment_04.py").exists()
    assert not (landed / "left.py").exists()


def test_a_failed_conversion_is_refused_as_unreadable_evidence(tmp_path: Path) -> None:
    """D.455: a CLI failure during conversion is a typed refusal, never a traceback."""
    archive = _archive(tmp_path)

    def failing(dbc: Path, out: Path) -> tuple[Path, ...]:
        assert dbc == archive
        assert not out.exists()
        raise ToolFailedError(
            "databricks workspace import failed", remediation="Check auth.", tool="databricks"
        )

    argv = ["assignment-04", str(archive), "--yes"]
    assert course_vendor.main(argv, root=tmp_path / "repo", convert=failing) != 0
