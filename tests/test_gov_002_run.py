# tests/test_gov_002_run.py
"""A test is never weakened silently, proven where a run starts (F.48, GOV-002 RUN).

THE DEPLOY GATE ITSELF IS DRIVEN: each proof builds a real branch off an integration branch
holding the policy, calls the gate a deploy runs first and reads both its exit code, which
stops bundle:deploy before anything reaches the workspace, and the reason it announced.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

import weakening
from gitenv import git

IDENT = ("-c", "user.name=probe", "-c", "user.email=probe")
POLICY = f"{weakening.POLICY_DIR}/test_weakening.rego"
RULES = (weakening.ROOT / POLICY).read_text(encoding="utf-8")
PROOFS = "tests/test_x.py"
KEPT = "def test_kept() -> None:\n    assert 1 + 1 == 2\n"
REMOVED = "\n\ndef test_removed() -> None:\n    assert 2 + 2 == 4\n"
ADDED = "\n\ndef test_added() -> None:\n    assert 3 + 3 == 6\n"
BASES = {"dev": "develop"}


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


def _deployed(root: Path, target: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = weakening.at_deploy(target, root=root, bases=BASES)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_gov_002_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.48: a deploy carrying a kept range proceeds; one that removes a proof is refused."""
    kept = _branch(tmp_path / "kept", {PROOFS: KEPT}, {PROOFS: KEPT + ADDED})
    code, said = _deployed(kept, "dev", capsys)
    assert code == 0, said
    broken = _branch(tmp_path / "broken", {PROOFS: KEPT + REMOVED}, {PROOFS: KEPT})
    code, said = _deployed(broken, "dev", capsys)
    assert code != 0, said
    assert "removed_proof tests/test_x.py::test_removed weakens the tests" in said, said


def test_a_deploy_to_an_undeclared_target_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.48: a target with no release base is refused, naming it; never judged as empty."""
    kept = _branch(tmp_path / "kept", {PROOFS: KEPT}, {PROOFS: KEPT + ADDED})
    code, said = _deployed(kept, "staging", capsys)
    assert code != 0, said
    assert "staging" in said, said


def test_every_deploy_first_judges_its_range() -> None:
    """F.48: wired, not just written: bundle:deploy's first step is this gate, on its target."""
    tasks = tomllib.loads((weakening.ROOT / "mise.toml").read_text(encoding="utf-8"))["tasks"]
    steps = tasks["bundle:deploy"]["run"]
    assert isinstance(steps, list) and len(steps) == 3, steps
    assert steps[0].endswith('scripts/weakening.py "${usage_target}"'), steps
    assert "scripts/bundle.py deploy" in steps[2], steps


def test_a_deploy_whose_range_cannot_be_judged_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.129: a declaration the deploy gate cannot read stops it with a reason."""
    head = {PROOFS: KEPT + ADDED, weakening.EXCEPTIONS: "exceptions = [\n"}
    broken = _branch(tmp_path / "broken", {PROOFS: KEPT}, head)
    code, said = _deployed(broken, "dev", capsys)
    assert code != 0, said
    assert "cannot be validated" in said, said
