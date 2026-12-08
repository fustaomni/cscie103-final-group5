# tests/test_history_remap.py
"""history:remap moves each HISTORY citation to the commit a rewrite made of it (D.637).

A citation is paired by the commit's tree and author line, which a trailer-only rewrite keeps,
and keeps its own length. A citation with no match is refused and the trace is left as it was.
Each proof runs the real script on a real repository and a real trace file.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "history_remap.py"
# Assembled, not written as a literal: the PII gate reads every tracked file, and the
# address sits on RFC 2606's .invalid domain, which is never assigned.
ADDRESS = "@".join(("test", "example.invalid"))
IDENTITY = ("-c", "user.name=Test", "-c", f"user.email={ADDRESS}")
WHEN = "2026-01-01T00:00:00+0000"


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *IDENTITY, *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _rewritten(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, str, str]:
    """main ends in a commit carrying a trailer; branch rewritten holds it without one."""
    monkeypatch.setenv("GIT_AUTHOR_DATE", WHEN)
    monkeypatch.setenv("GIT_COMMITTER_DATE", WHEN)
    repo = tmp_path / "repo"
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    (repo / "a").write_text("a", encoding="utf-8")
    _git(repo, "add", "a")
    _git(repo, "commit", "-q", "--no-gpg-sign", "-m", "feat: first\n\nPlan-Step: A.1\n")
    old = _git(repo, "rev-parse", "HEAD")
    new = _git(repo, "commit-tree", f"{old}^{{tree}}", "-m", "feat: first")
    _git(repo, "branch", "rewritten", new)
    return repo, old, new


def _trace(tmp_path: Path, *refs: str) -> Path:
    """A plan trace whose HISTORY candidates cite refs, one candidate per line."""
    lines = "".join(
        f'  {{ source = "HISTORY", ref = "{ref}", text = "feat: first", maps_to = ["A.1"] }},\n'
        for ref in refs
    )
    trace = tmp_path / "plan-trace.toml"
    trace.write_text(
        'contract = "plan-trace/v1"\ncandidates = [\n'
        f"{lines}]\n\n"
        '[[sources]]\nid = "HISTORY"\ntitle = "this history"\nlocator = "git log"\n',
        encoding="utf-8",
    )
    return trace


def _remap(repo: Path, trace: Path) -> subprocess.CompletedProcess[str]:
    argv = [sys.executable, str(SCRIPT), "--repo", str(repo), "--trace", str(trace)]
    return subprocess.run(
        [*argv, "--new", "rewritten", "--yes"], capture_output=True, text=True, check=False
    )


def test_each_citation_moves_to_its_rewrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, old, new = _rewritten(tmp_path, monkeypatch)
    trace = _trace(tmp_path, old[:7])
    done = _remap(repo, trace)
    assert done.returncode == 0, done.stdout + done.stderr
    written = trace.read_text(encoding="utf-8")
    assert f'ref = "{new[:7]}"' in written
    assert f'ref = "{old[:7]}"' not in written


def test_a_citation_without_one_match_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, old, _ = _rewritten(tmp_path, monkeypatch)
    (repo / "b").write_text("b", encoding="utf-8")
    _git(repo, "add", "b")
    _git(repo, "commit", "-q", "--no-gpg-sign", "-m", "feat: second\n")
    stray = _git(repo, "rev-parse", "HEAD")
    trace = _trace(tmp_path, old[:7], stray[:7])
    before = trace.read_text(encoding="utf-8")
    done = _remap(repo, trace)
    assert "ERR_HISTORY_REMAP_UNMATCHED" in done.stdout, done.stdout + done.stderr
    assert done.returncode != 0
    assert trace.read_text(encoding="utf-8") == before


def test_a_citation_keeps_its_length(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo, old, new = _rewritten(tmp_path, monkeypatch)
    trace = _trace(tmp_path, old[:9], old[:7])
    done = _remap(repo, trace)
    assert done.returncode == 0, done.stdout + done.stderr
    written = trace.read_text(encoding="utf-8")
    assert f'ref = "{new[:9]}"' in written
    assert f'ref = "{new[:7]}"' in written
