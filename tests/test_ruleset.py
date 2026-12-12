# tests/test_ruleset.py
"""Every branch refuses a force push on the remote (D.302).

WHY: the hook (D.301) is one client layer, and --no-verify skips it. GitHub's ruleset is the layer
no client flag can skip, so a second ruleset, every-branch-no-force, applies non_fast_forward to
~ALL. It carries no other rule: a deletion or pull-request rule on every branch would stop
branches:retire and every feature push.

ONLY gh IS REPLACED, as in test_check_ruleset: the observation, opa's verdict and the exit code are
real. Each proof states its own answers, so none depends on what the shared default holds.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_check_ruleset import Answers, _answers, _gh, _reason

from check_ruleset import LISTING, MessagePattern, _declared_messages, main
from commit_message import declaration
from nonvacuous import nonempty

ROOT = Path(__file__).resolve().parent.parent
MESSAGE_RULES: tuple[MessagePattern, ...] = _declared_messages()

PROTECTION = {"id": 7, "name": "develop-and-main-protection"}
GUARD = {"id": 8, "name": "every-branch-no-force"}


def _wire(rule: MessagePattern) -> dict[str, object]:
    """GitHub's commit_message_pattern rule as the rulesets API returns it, built from the SSOT."""
    return {"type": "commit_message_pattern", "parameters": rule.model_dump(mode="json")}


def _guard(
    *,
    enforcement: str = "active",
    include: tuple[str, ...] = ("~ALL",),
    rules: tuple[str, ...] = ("non_fast_forward",),
    messages: tuple[MessagePattern, ...] = MESSAGE_RULES,
) -> str:
    return json.dumps(
        {
            "enforcement": enforcement,
            "conditions": {"ref_name": {"include": list(include)}},
            "rules": [*({"type": kind} for kind in rules), *(_wire(m) for m in messages)],
        }
    )


def _graph(bypass: int) -> str:
    nodes = [
        {"name": PROTECTION["name"], "bypassActors": {"totalCount": 0}},
        {"name": GUARD["name"], "bypassActors": {"totalCount": bypass}},
    ]
    return json.dumps({"data": {"repository": {"rulesets": {"nodes": nodes}}}})


def _guarded(guard: str, bypass: int = 0) -> Answers:
    return _answers(
        {
            LISTING: json.dumps([PROTECTION, GUARD]),
            f"{LISTING}/8": guard,
            "graphql": _graph(bypass),
        }
    )


def test_every_branch_refuses_a_force_push(capsys: pytest.CaptureFixture[str]) -> None:
    unguarded = _answers({LISTING: json.dumps([PROTECTION])})
    assert main(gh=_gh(unguarded)) == 2
    assert _reason(capsys) == "ERR_RULESET_FORCE_ALLOWED"
    assert main(gh=_gh(_guarded(_guard()))) == 0
    assert _reason(capsys) == "ALL_RULES_PASS"


@pytest.mark.parametrize(
    ("guard", "bypass"),
    [
        pytest.param(_guard(enforcement="evaluate"), 0, id="inactive"),
        pytest.param(_guard(include=("refs/heads/develop",)), 0, id="sparing"),
        pytest.param(_guard(rules=("deletion",)), 0, id="ruleless"),
        pytest.param(_guard(), 1, id="bypassed"),
    ],
)
def test_a_guard_that_lets_a_force_push_through_is_refused(
    capsys: pytest.CaptureFixture[str], guard: str, bypass: int
) -> None:
    assert main(gh=_gh(_guarded(guard, bypass))) == 2
    assert _reason(capsys) == "ERR_RULESET_FORCE_ALLOWED"


def test_a_guard_without_the_declared_message_rule_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """D.563: a live guard whose message rule is absent or differs from the contract is refused."""
    assert main(gh=_gh(_guarded(_guard()))) == 0
    assert _reason(capsys) == "ALL_RULES_PASS"
    assert main(gh=_gh(_guarded(_guard(messages=())))) == 2
    assert _reason(capsys) == "ERR_RULESET_LINK_ALLOWED"
    (declared,) = MESSAGE_RULES
    loosened = declared.model_copy(update={"negate": False})
    assert main(gh=_gh(_guarded(_guard(messages=(loosened,))))) == 2
    assert _reason(capsys) == "ERR_RULESET_LINK_ALLOWED"


def test_the_declared_message_rule_refuses_a_link_trailer_and_keeps_every_declared_trailer() -> (
    None
):
    """D.563: the declared pattern matches a trailer valued as a link and no declared trailer."""
    (declared,) = MESSAGE_RULES
    pattern = re.compile(declared.pattern)
    assert pattern.search("fix: a subject\n\nSession: https://example.invalid/1\n")
    trailers = declaration()
    for key in nonempty(tuple(trailers.keys)):
        assert not pattern.search(f"fix: a subject\n\n{key}: D.563\n"), key
