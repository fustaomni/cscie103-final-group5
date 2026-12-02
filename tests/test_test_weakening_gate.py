# tests/test_test_weakening_gate.py
"""A test is never weakened silently, enforced before merge (F.110, F.19, GOV-002).

THE GATE ITSELF IS DRIVEN: each proof builds a real branch off a develop with the policy at its
base, calls the gate's entry point and reads both its exit code, which reaches the quality
gate, and the reason it announced, which shows the rule that fired.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import weakening
from check_all import GATES, selected
from gitenv import git
from weakening import EXCEPTIONS

GATE = ("scripts/weakening.py",)
IDENT = ("-c", "user.name=probe", "-c", "user.email=probe")
POLICY = f"{weakening.POLICY_DIR}/test_weakening.rego"
RULES = (weakening.ROOT / POLICY).read_text(encoding="utf-8")
PROOFS = "tests/test_x.py"
KEPT = "def test_kept() -> None:\n    assert 1 + 1 == 2\n"
REMOVED = "\n\ndef test_removed() -> None:\n    assert 2 + 2 == 4\n"
ADDED = "\n\ndef test_added() -> None:\n    assert 3 + 3 == 6\n"
GONE = "tests/test_x.py::test_removed"
EXCEPTION = '[[exceptions]]\nkind = "removed_proof"\ntarget = "x"\nreason = "r"\nstep = "F.19"\n'
MISSING = 'contract = "test-exceptions/v1"\n\n' + EXCEPTION
WRONG = MISSING + 'expires = "soon"\n'


def _commit(repo: Path, files: dict[str, str], message: str) -> None:
    for name, text in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    git("add", "-A", cwd=repo)
    git(*IDENT, "commit", "-q", "-m", message, cwd=repo)


def _branch(root: Path, base: dict[str, str], head: dict[str, str]) -> Path:
    root.mkdir()
    git("init", "-q", "-b", "develop", cwd=root)
    _commit(root, {POLICY: RULES, **base}, "base")
    git("checkout", "-q", "-b", "feature", cwd=root)
    _commit(root, head, "head")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = weakening.main(root=root, base="develop")
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_gov_002_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.110: the gate exits non-zero for a branch that removes a proof, naming it."""
    kept = _branch(tmp_path / "kept", {PROOFS: KEPT}, {PROOFS: KEPT + ADDED})
    code, said = _gated(kept, capsys)
    assert code == 0, said
    broken = _branch(tmp_path / "broken", {PROOFS: KEPT + REMOVED}, {PROOFS: KEPT})
    code, said = _gated(broken, capsys)
    assert code != 0, said
    assert f"removed_proof {GONE} weakens the tests" in said, said


def test_the_test_weakening_gate_runs_in_ci() -> None:
    """F.110: wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == GATE]
    assert len(gates) == 1, GATES
    (gate,) = gates
    assert gate.runs_in_ci, gate
    for toolchain in ("nix", "mise"):
        ran = selected(GATES, hooks=False, ci=True, toolchain=toolchain)
        assert gate in ran, (toolchain, [spec.name for spec in ran])


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("[[exceptions]\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_exceptions_file_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    """F.110: an exceptions file that cannot be validated is refused, naming it; never passed."""
    repo = _branch(tmp_path / "repo", {PROOFS: KEPT}, {EXCEPTIONS: text})
    code, said = _gated(repo, capsys)
    assert code != 0, said
    assert EXCEPTIONS in said, said
