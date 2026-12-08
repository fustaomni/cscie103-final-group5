# tests/test_readme.py
"""The README is rendered from its contracts, and a README that drifts from them is refused (A.11).

The team, the timeline and the deck are data; scripts/readme_render.py renders README.md from
them, and this proof compares the committed file with a fresh render, so an edit made to the
README alone, or to a contract without re-rendering, fails the gate.
"""

from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path

import pytest

import readme_render
from check_all import GATES, selected
from readme_render import POINTS, RULES, rules_section

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
SOURCES = ("team.toml", "timeline.toml", "deck.toml")


def test_the_readme_is_rendered_from_its_contracts() -> None:
    """README.md is exactly what readme_render renders from the three contracts."""
    missing = [name for name in SOURCES if not (ROOT / "contracts" / name).is_file()]
    assert missing == [], missing
    assert importlib.util.find_spec("readme_render") is not None, "scripts/readme_render.py"
    rendered = importlib.import_module("readme_render").render(ROOT)
    assert README.is_file(), README
    assert README.read_text(encoding="utf-8") == rendered


@pytest.mark.parametrize("broken", ["planned-point", "missing-proof"])
def test_a_rule_without_a_held_point_or_its_proof_is_refused(tmp_path: Path, broken: str) -> None:
    """A.11: the README states no rule whose point is not held or whose proof is gone."""
    (tmp_path / "contracts").mkdir()
    policy = tmp_path / "policies" / "runs" / "kept"
    policy.mkdir(parents=True)
    (policy / "kept.rego").write_text(
        "package runs.kept\n# METADATA\n# title: A kept rule\n", encoding="utf-8"
    )
    kind = "planned" if broken == "planned-point" else "gate"
    (tmp_path / POINTS).write_text(
        f'points = [{{ package = "runs.kept", kind = "{kind}", name = "kept" }}]\n',
        encoding="utf-8",
    )
    if broken == "planned-point":
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "test_kept.py").write_text("", encoding="utf-8")
    (tmp_path / RULES).write_text(
        'contract = "readme-rules/v1"\n\n[[rules]]\npackage = "runs.kept"\n'
        'contract = "branch_push.PushRequest"\nproof = "tests/test_kept.py"\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=r"runs\.kept"):
        rules_section(tmp_path)


def test_a_hand_edited_readme_is_refused_by_the_gate(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A.11: the gate passes the committed README and refuses one its render does not match."""
    assert readme_render.main([]) == 0, capsys.readouterr().out
    capsys.readouterr()
    monkeypatch.setattr(readme_render, "render", lambda _root: "# edited by hand\\n")
    assert readme_render.main([]) != 0
    assert "README.md differs from its render" in capsys.readouterr().out


def test_a_hand_written_markdown_file_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """F.114: a tracked Markdown file other than README.md is refused by the gate itself."""
    monkeypatch.setattr(readme_render, "_hand_written", lambda _root: ("docs/notes.md",))
    assert readme_render.main([]) != 0
    assert "docs/notes.md is hand-written Markdown" in capsys.readouterr().out


def test_the_readme_is_exactly_its_render() -> None:
    """F.114: the committed README is byte for byte its render, and nothing else is Markdown."""
    observed = readme_render.observe(ROOT)
    assert observed.committed == observed.rendered, observed
    assert observed.hand_written == (), observed.hand_written


def test_a_nul_terminated_listing_is_split_on_nul() -> None:
    """F.114: git ls-files -z ends every path with NUL, so the listing splits on NUL alone."""
    listing = "README.md\0docs/notes.md\0"
    assert readme_render.split_listing(listing) == ("README.md", "docs/notes.md")


def test_the_readme_renders_the_plan_status() -> None:
    """F.117: the status section is plan:status's recorded decision, counted by state."""
    commit = "a" * 40
    recorded = (
        '{"ref": "origin/develop", "commit": "' + commit + '", '
        '"observed_at": "2026-12-06T12:00:00+00:00", '
        '"status": {"ref": "origin/develop", "steps": '
        '{"F.1": {"state": "done"}, "F.2": {"state": "done"}}}}'
    )
    lines = readme_render.status_section(readme_render.observation_from(recorded))
    assert lines[0] == "## Plan status", lines
    assert "- done: 2" in lines, lines
    assert any(commit[:12] in line for line in lines), lines
    unobserved = readme_render.status_section(None)
    assert unobserved[2].startswith("Not yet observed"), unobserved


def test_the_rendered_readme_carries_the_plan_status() -> None:
    """F.117: the README render itself holds the plan-status section, read from the code."""
    rendered = readme_render.render()
    assert "## Plan status" in rendered, rendered[:400]


def test_a_readme_whose_plan_status_is_stale_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """F.117: a plan status newer than the committed README is drift the readme gate refuses."""
    # NO GIT IN THE TALLY'S COPY: the F.114 listing is fixed here, and proven by its own test.
    monkeypatch.setattr(readme_render, "_hand_written", lambda _root: ())
    assert readme_render.main([], root=ROOT) == 0
    newer = readme_render.observation_from(
        '{"ref": "origin/develop", "commit": "' + "b" * 40 + '", '
        '"observed_at": "2099-01-01T00:00:00+00:00", '
        '"status": {"ref": "origin/develop", "steps": {"F.117": {"state": "done"}}}}'
    )
    monkeypatch.setattr(readme_render, "_observation", lambda _root: newer)
    observed = readme_render.observe(ROOT)
    assert observed.committed != observed.rendered, observed
    assert readme_render.main([], root=ROOT) != 0


def test_the_readme_gate_runs_in_ci() -> None:
    """A.11: wired, not just written: one gate, selected by CI in either toolchain."""
    gates = [spec for spec in GATES if spec.command[-1:] == ("scripts/readme_render.py",)]
    assert len(gates) == 1, GATES
    (gate,) = gates
    assert gate.runs_in_ci, gate
    for toolchain in ("nix", "mise"):
        ran = selected(GATES, hooks=False, ci=True, toolchain=toolchain)
        assert gate in ran, (toolchain, [spec.name for spec in ran])
