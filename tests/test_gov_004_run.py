# tests/test_gov_004_run.py
"""A frozen release changes only by a declared exception, proven where a deploy runs (F.63).

GOV-004 RUN. THE DEPLOY STEP ITSELF IS DRIVEN: each proof reads bundle:deploy's freeze step
from mise.toml, runs that gate's entry point on a fixture repository and reads its exit code,
which stops bundle:deploy before anything reaches the workspace, and the reason it announced.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

import freeze_exception
from freeze_exception import CANDIDATE, EXCEPTIONS

ROOT = Path(__file__).resolve().parent.parent
STEP = "uv run --no-sync python scripts/freeze_exception.py"
DIGEST = "sha256:" + "a" * 64
NONE_DECLARED = "exceptions = []\n"


def _steps() -> list[str]:
    tasks = tomllib.loads((ROOT / "mise.toml").read_text(encoding="utf-8"))["tasks"]
    steps = tasks["bundle:deploy"]["run"]
    assert isinstance(steps, list), steps
    return [str(step) for step in steps]


def _repo(root: Path, changed: str) -> Path:
    (root / "contracts").mkdir(parents=True)
    (root / EXCEPTIONS).write_text(NONE_DECLARED, encoding="utf-8")
    candidate = f'changed = {changed}\nfrozen_digest = "{DIGEST}"\nrelease_digest = "{DIGEST}"\n'
    (root / CANDIDATE).write_text(candidate, encoding="utf-8")
    return root


def _deployed(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = freeze_exception.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_gov_004_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.63: a deploy of a kept candidate proceeds; one changed after the freeze is refused."""
    assert STEP in _steps(), _steps()
    code, said = _deployed(_repo(tmp_path / "kept", "[]"), capsys)
    assert code == 0, said
    broken = _repo(tmp_path / "broken", '["scripts/bronze.py"]')
    code, said = _deployed(broken, capsys)
    assert code != 0, said
    observed = freeze_exception.candidate(broken)
    assert observed is not None
    decision, why = freeze_exception.judge(observed)
    assert decision.reason_code.startswith("ERR_FREEZE"), decision
    assert why in said, (why, said)


@pytest.mark.parametrize(
    "broken",
    [
        pytest.param(EXCEPTIONS, id="exceptions-not-toml"),
        pytest.param(CANDIDATE, id="candidate-not-toml"),
    ],
)
def test_a_deploy_whose_freeze_exceptions_cannot_be_read_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], broken: str
) -> None:
    """F.129: freeze inputs the deploy cannot read stop it with a reason, never ship unjudged."""
    root = _repo(tmp_path, '["scripts/bronze.py"]')
    (root / broken).write_text("exceptions = [\n", encoding="utf-8")
    code, said = _deployed(root, capsys)
    assert code != 0, said
    assert "cannot be validated" in said, said


def test_every_deploy_judges_the_freeze_before_it_ships() -> None:
    """F.63: wired, not just written: the freeze step follows the weakening gate, then deploy."""
    steps = _steps()
    assert len(steps) == 3, steps
    assert steps[1] == STEP, steps
    assert "scripts/bundle.py deploy" in steps[2], steps


def test_the_freeze_judge_itself_is_mutated_for_gov_004() -> None:
    """F.132: GOV-004's mutants reach the freeze judge, so its enforcement point is proven."""
    spec = tomllib.loads((ROOT / "contracts/mutations/f63.toml").read_text(encoding="utf-8"))
    files = {str(mutant["file"]) for mutant in spec["mutants"]}
    assert "scripts/freeze_exception.py" in files, files
