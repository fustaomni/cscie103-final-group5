# tests/test_environment_portability_gate.py
"""Environment portability is enforced before merge, not only proven (F.105, F.22, INT-006).

THE GATE ITSELF IS DRIVEN: each proof calls the gate's entry point on a fixture repository and
reads both its exit code, which reaches the quality gate, and the reason it announced, which
shows the rule that fired. A non-zero exit without the reason would prove only that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import environment_portability
from check_all import GATES, selected
from environment_portability import BUNDLE, ENVIRONMENTS

GATE = ("scripts/environment_portability.py",)
VARIABLE = "${var.catalog}"
TARGET = 'target = "dev"\ncatalog = "${var.catalog}"\nschema_prefix = "dev_"\n'
MISSING = 'contract = "environments/v1"\n\n[[targets]]\n' + TARGET
DECLARED = MISSING + 'identity = "the developer"\n'
WRONG = MISSING + "identity = 7\n"


def _repo(root: Path, environments: str | None, catalog: str = VARIABLE) -> Path:
    (root / "resources").mkdir(parents=True)
    if environments is not None:
        (root / "contracts").mkdir()
        (root / ENVIRONMENTS).write_text(environments, encoding="utf-8")
    (root / BUNDLE).write_text("targets:\n  dev: {}\n", encoding="utf-8")
    schema = f'resources:\n  schemas:\n    bronze:\n      catalog_name: "{catalog}"\n'
    (root / "resources" / "unity_catalog.yml").write_text(schema, encoding="utf-8")
    return root


def _gated(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = environment_portability.main(root=root)
    said = json.loads(capsys.readouterr().out or "{}").get("message", "")
    return code, str(said)


def test_a_change_breaking_int_006_is_refused_by_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.105: the gate exits non-zero for a literal catalog, naming it."""
    code, said = _gated(_repo(tmp_path / "kept", DECLARED), capsys)
    assert code == 0, said
    code, said = _gated(_repo(tmp_path / "broken", DECLARED, "main"), capsys)
    assert code != 0, said
    assert "names catalog main outside the declared catalog variable" in said, said


def test_the_environment_portability_gate_runs_in_ci() -> None:
    """F.105: wired, not just written: one gate, selected by CI in either toolchain."""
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
        pytest.param("[[targets]\n", id="not-toml"),
        pytest.param(MISSING, id="missing-field"),
        pytest.param(WRONG, id="wrong-type"),
    ],
)
def test_a_malformed_environment_declaration_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    """F.105: declarations that cannot be validated are refused, naming them; never passed."""
    code, said = _gated(_repo(tmp_path / "repo", text), capsys)
    assert code != 0, said
    assert ENVIRONMENTS in said, said


def test_a_target_schema_owned_outside_the_bundle_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.125: a target resolving to a schema the bundle did not create is refused, naming it."""
    foreign = DECLARED.replace('schema_prefix = "dev_"', 'schema_prefix = ""')
    foreign = foreign.replace("\n\n[[targets]]", '\nforeign_schemas = ["lab_00"]\n\n[[targets]]')
    bundle = "targets:\n  dev: {}\nvariables:\n  schema:\n    default: lab_00\n"
    kept = _repo(tmp_path / "kept", foreign)
    (kept / BUNDLE).write_text(bundle.replace("lab_00", "prosumers"), encoding="utf-8")
    code, said = _gated(kept, capsys)
    assert code == 0, said
    broken = _repo(tmp_path / "broken", foreign)
    (broken / BUNDLE).write_text(bundle, encoding="utf-8")
    code, said = _gated(broken, capsys)
    assert code != 0, said
    assert "deploys schema lab_00, which the bundle did not create" in said, said


def test_the_committed_targets_claim_no_foreign_schema() -> None:
    """F.125: the committed targets name default and lab_00 foreign and resolve to neither."""
    observed = environment_portability.observe()
    assert {"default", "lab_00"} <= set(observed.foreign_schemas), observed.foreign_schemas
    assert observed.schema_name == "prosumers", observed.schema_name
    decision, why = environment_portability.judge(observed)
    assert decision.action == "proceed", why
