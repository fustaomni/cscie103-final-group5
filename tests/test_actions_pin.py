"""actions:pin: an action's newest stable release past the cooldown, pinned to its commit (D.370).

A SHA pin is only as good as the commit it names: zizmor checks that a pin is a SHA, not that it
is the release its comment claims. The release list and the commit come from GitHub, each call
recorded, and a release younger than the declared cooldown is never the one pinned.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

import spine
from contract_base import Contract

Answer = tuple[int, str]
Gh = Callable[[Sequence[str]], Answer]

ACTION = "nix-community/cache-nix-action"
COMMIT = "7df957e333c1e5da7721f60227dbba6d06080569"
NOW = datetime(2026, 11, 1, tzinfo=UTC)


def _release(tag: str, published: str, *, prerelease: bool = False) -> dict[str, object]:
    """One release as GitHub's list releases endpoint reports it."""
    return {
        "tag_name": tag,
        "published_at": f"{published}T00:00:00Z",
        "draft": False,
        "prerelease": prerelease,
    }


# NEWEST FIRST, AS GITHUB LISTS THEM: three days old, inside the cooldown; a prerelease fifteen
# days old, never pinned however old; and a stable release twenty-two days old, the one pinned.
RELEASES = (
    _release("v7.1.0", "2026-10-29"),
    _release("v8.0.0-rc.1", "2026-10-17", prerelease=True),
    _release("v7.0.1", "2026-10-10"),
)


def _gh(*, releases: Sequence[Mapping[str, object]] = RELEASES, failing: str | None = None) -> Gh:
    """A gh that answers the release list and v7.0.1's commit, or fails a named path."""

    def gh(args: Sequence[str]) -> Answer:
        path = args[-1]
        if failing is not None and failing in path:
            return 1, ""
        if path.startswith(f"repos/{ACTION}/releases"):
            return 0, json.dumps(list(releases))
        if path == f"repos/{ACTION}/commits/v7.0.1":
            return 0, json.dumps({"sha": COMMIT})
        return 1, ""

    return gh


def _never(args: Sequence[str]) -> Answer:
    raise AssertionError(f"GitHub was asked: {args}")


def _root(tmp_path: Path) -> Path:
    """A repository whose contract declares the cooldown, as contracts/actions-pin.toml does."""
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    declared = 'contract = "actions-pin/v1"\ncooldown_days = 7\n'
    (contracts / "actions-pin.toml").write_text(declared, encoding="utf-8")
    return tmp_path


def _codes(observed: Contract) -> set[str]:
    from actions_pin import ENTRYPOINT, POLICY, SUBJECT

    found = spine.evaluate(observed, SUBJECT, POLICY, ENTRYPOINT)
    return {rule.code for rule in found.rules if rule.outcome == "fail"}


def test_the_newest_cooled_release_is_pinned_to_its_commit(tmp_path: Path) -> None:
    """A three-day-old release and a prerelease are passed over; v7.0.1 is pinned."""
    from actions_pin import observe

    observed = observe((ACTION,), _gh(), NOW, _root(tmp_path))
    assert _codes(observed) == set()
    assert (observed.cooled_tag, observed.commit) == ("v7.0.1", COMMIT)


def test_an_action_with_no_cooled_release_is_refused(tmp_path: Path) -> None:
    """Only a three-day-old release: nothing is old enough, so nothing is pinned."""
    from actions_pin import observe

    young = (_release("v7.1.0", "2026-10-29"),)
    observed = observe((ACTION,), _gh(releases=young), NOW, _root(tmp_path))
    assert "ERR_ACTIONS_PIN_NONE_COOLED" in _codes(observed)


def test_not_an_action_is_refused_before_github_is_asked(tmp_path: Path) -> None:
    """An option-shaped name never reaches gh."""
    from actions_pin import observe

    observed = observe(("--paginate",), _never, NOW, _root(tmp_path))
    assert "ERR_ACTIONS_PIN_NOT_AN_ACTION" in _codes(observed)


def test_a_failed_gh_call_is_refused(tmp_path: Path) -> None:
    """A release list GitHub would not give is refused, never read as no releases."""
    from actions_pin import observe

    observed = observe((ACTION,), _gh(failing="releases"), NOW, _root(tmp_path))
    assert "ERR_ACTIONS_PIN_GH_FAILED" in _codes(observed)


def test_the_command_announces_the_pin_it_resolved(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """main runs end to end and announces the uses line to put in a workflow."""
    from actions_pin import main

    assert main([ACTION], gh=_gh(), now=NOW, root=_root(tmp_path)) == 0
    announced = json.loads(capsys.readouterr().out)
    assert announced["code"] == "action_pinned", announced
    assert announced["data"]["uses"] == f"{ACTION}@{COMMIT} # v7.0.1", announced


def test_an_undeclared_cooldown_is_refused_before_github_is_asked(tmp_path: Path) -> None:
    """With no declared cooldown there is no age to judge by, so GitHub is not asked."""
    from actions_pin import observe

    observed = observe((ACTION,), _never, NOW, tmp_path)
    assert "ERR_ACTIONS_PIN_COOLDOWN_UNDECLARED" in _codes(observed)
