# tests/test_sec_001_run.py
"""The role and authorization matrix is proven at runtime (D.31, SEC-001).

THE RUNTIME CHECK ITSELF IS DRIVEN: each proof calls main() on the committed matrix and bundle,
with the CLI boundary answering as a workspace would, and reads both its exit code, which
fails bundle:run, and the reason it announced, which shows the rule that fired.
"""

from __future__ import annotations

import json
import tomllib

import pytest

import security_matrix_run
from databricks_cli import CatalogPermissions
from library_errors import ToolOutputUnreadableError
from security_matrix_run import ROOT

Answer = dict[str, list[dict[str, object]]]
VALUES = {
    "catalog": "c",
    "schema": "prosumers",
    "schema_prefix": "dev_x_",
    "reader_principal": "readers",
    "runtime_principal": "pipeline",
}
HELD: Answer = {
    "c.dev_x_prosumers": [{"principal": "readers", "privileges": ["USE_SCHEMA", "SELECT"]}],
    "c.dev_x_prosumers.raw": [{"principal": "readers", "privileges": ["READ_VOLUME"]}],
    "c.dev_x_prosumers.audit": [{"principal": "readers", "privileges": ["READ_VOLUME"]}],
    "c.dev_x_prosumers.checkpoints": [
        {"principal": "pipeline", "privileges": ["READ_VOLUME", "WRITE_VOLUME"]}
    ],
}
INTRUDER: dict[str, object] = {"principal": "account users", "privileges": ["SELECT"]}


def _workspace(
    monkeypatch: pytest.MonkeyPatch, held: Answer, values: dict[str, str] = VALUES
) -> None:
    monkeypatch.setattr(security_matrix_run, "resolved", lambda target, root: dict(values))

    def answer(kind: str, full_name: str) -> CatalogPermissions:
        return CatalogPermissions.model_validate({"privilege_assignments": held[full_name]})

    monkeypatch.setattr(security_matrix_run, "live", answer)


def _ran(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = security_matrix_run.main("dev", root=ROOT)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_run_breaking_sec_001_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """D.31: live grants inside the matrix pass; one to an undeclared principal fails the run."""
    _workspace(monkeypatch, HELD)
    code, said = _ran(capsys)
    assert code == 0, said
    broken = {**HELD, "c.dev_x_prosumers": [*HELD["c.dev_x_prosumers"], INTRUDER]}
    _workspace(monkeypatch, broken)
    code, said = _ran(capsys)
    assert code != 0, said
    assert "account users" in said, said


@pytest.mark.parametrize("failure", ["unreadable", "unvalued"])
def test_a_run_whose_grants_cannot_be_observed_fails_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: str
) -> None:
    """D.31: an unreadable answer or an unvalued name is refused, naming why; never passed."""
    if failure == "unvalued":
        _workspace(monkeypatch, HELD, {k: v for k, v in VALUES.items() if k != "catalog"})
        expected = "var.catalog"
    else:
        _workspace(monkeypatch, HELD)

        def unreadable(kind: str, full_name: str) -> CatalogPermissions:
            raise ToolOutputUnreadableError("no shape", remediation="r", tool="databricks")

        monkeypatch.setattr(security_matrix_run, "live", unreadable)
        expected = "no shape"
    code, said = _ran(capsys)
    assert code != 0, said
    assert expected in said, said


def test_the_runtime_check_runs_after_every_job_run() -> None:
    """D.31: wired, not just written: bundle:run's last step is this check, on its target."""
    tasks = tomllib.loads((ROOT / "mise.toml").read_text(encoding="utf-8"))["tasks"]
    steps = tasks["bundle:run"]["run"]
    assert isinstance(steps, list) and len(steps) == 3, steps
    assert "scripts/bundle.py run" in steps[1], steps
    assert steps[2].endswith('scripts/security_matrix_run.py "${usage_target}"'), steps
