# tests/test_freeze_exception_gate.py
"""Freeze exceptions are enforced before merge, not only proven (F.109, GOV-004).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads its exit code, which reaches the quality gate, and its announced reason, checked against
the decision runs.freeze_exception gives the same candidate.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import freeze_exception
from check_all import GATES, selected
from freeze_exception import CANDIDATE, EXCEPTIONS

GATE = ("scripts/freeze_exception.py",)
DIGEST = "sha256:" + "a" * 64
NONE_DECLARED = "exceptions = []\n"


def _candidate(changed: str, digest: str = DIGEST) -> str:
    return f'changed = {changed}\nfrozen_digest = "{DIGEST}"\nrelease_digest = "{digest}"\n'


def _repo(root: Path, exceptions: str | None, candidate: str | None) -> Path:
    (root / "contracts").mkdir(parents=True)
    if exceptions is not None:
        (root / EXCEPTIONS).write_text(exceptions, encoding="utf-8")
    if candidate is not None:
        (root / CANDIDATE).write_text(candidate, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = freeze_exception.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_gov_004_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.109: an undeclared change after the freeze is refused, for the policy's reason."""
    kept = _repo(tmp_path / "kept", NONE_DECLARED, _candidate("[]"))
    code, said = _gated(kept, capsys)
    assert code == 0, said
    broken = _repo(tmp_path / "broken", NONE_DECLARED, _candidate('["scripts/bronze.py"]'))
    code, said = _gated(broken, capsys)
    assert code != 0, said
    observed = freeze_exception.candidate(broken)
    assert observed is not None
    decision, why = freeze_exception.judge(observed)
    assert decision.reason_code.startswith("ERR_FREEZE"), decision
    assert why in said, (why, said)


def test_no_freeze_declared_passes_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.109: before a freeze, the exceptions are validated and no freeze is declared."""
    code, said = _gated(_repo(tmp_path, NONE_DECLARED, None), capsys)
    assert code == 0, said
    assert "no freeze declared" in said, said


def test_the_freeze_exception_gate_runs_in_ci() -> None:
    """F.109: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param(None, id="absent"),
        pytest.param("exceptions = [\n", id="not-toml"),
        pytest.param('exceptions = [{ path = "scripts/x.py" }]\n', id="missing-field"),
        pytest.param("exceptions = 1\n", id="wrong-type"),
    ],
)
def test_a_malformed_exceptions_file_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.109: a malformed exceptions file is refused, even before any freeze."""
    code, said = _gated(_repo(tmp_path / "repo", text, None), capsys)
    assert code != 0, said
    assert EXCEPTIONS in said, said


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(_candidate('"scripts/x.py"'), id="changed-not-list"),
        pytest.param(_candidate("[]", "sha256:zz"), id="bad-digest"),
        pytest.param('changed = []\nfrozen_digest = "x"\n', id="missing-field"),
    ],
)
def test_a_malformed_release_candidate_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    """F.109: a release candidate that cannot be validated is refused, naming it."""
    code, said = _gated(_repo(tmp_path / "repo", NONE_DECLARED, text), capsys)
    assert code != 0, said
    assert CANDIDATE in said, said
