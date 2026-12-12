# tests/test_review_rules.py
"""A merge needs no approving review, and the quality gate is the required check (A.12).

THE COMMITTED RULESET IS JUDGED BY THE LIVE PAIR: contracts/ruleset-develop-and-main.json is what
repo:configure applies, and here it runs through ruleset-state/v3 and runs.check_ruleset, the same
pair check:ruleset enforces on the live ruleset. Only gh is replaced, by an injected function.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from check_ruleset import LISTING, PRODUCER, _declared_messages, main

ROOT = Path(__file__).resolve().parent.parent
DECLARED = ROOT / "contracts" / "ruleset-develop-and-main.json"
GUARD = {
    "enforcement": "active",
    "conditions": {"ref_name": {"include": ["~ALL"]}},
    "rules": [
        {"type": "non_fast_forward"},
        *(
            {"type": "commit_message_pattern", "parameters": rule.model_dump(mode="json")}
            for rule in _declared_messages()
        ),
    ],
}
NODES = [
    {"name": "develop-and-main-protection", "bypassActors": {"totalCount": 0}},
    {"name": "every-branch-no-force", "bypassActors": {"totalCount": 0}},
]


def _answers(ruleset: str) -> dict[str, str | None]:
    listing = [
        {"id": 7, "name": "develop-and-main-protection"},
        {"id": 8, "name": "every-branch-no-force"},
    ]
    return {
        LISTING: json.dumps(listing),
        f"{LISTING}/7": ruleset,
        f"{LISTING}/8": json.dumps(GUARD),
        "graphql": json.dumps({"data": {"repository": {"rulesets": {"nodes": NODES}}}}),
        PRODUCER: json.dumps({"check_runs": [{"app": {"id": 15368}}]}),
    }


def _gh(answers: dict[str, str | None]) -> Callable[[Sequence[str]], str | None]:
    def gh(args: Sequence[str]) -> str | None:
        return answers.get(args[1])

    return gh


def _reason(capsys: pytest.CaptureFixture[str]) -> str:
    outcome = json.loads(capsys.readouterr().out)
    return str(outcome["data"]["decision"]["reason_code"])


def test_a_merge_needs_no_review_and_the_quality_gate(capsys: pytest.CaptureFixture[str]) -> None:
    """A.12: the committed ruleset asks 0 reviews and a pinned, strict quality gate, and passes."""
    assert main(gh=_gh(_answers(DECLARED.read_text(encoding="utf-8")))) == 0
    assert _reason(capsys) == "ALL_RULES_PASS"


def test_a_ruleset_that_requires_a_review_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A.12: a required review is a human gate before CI's, so the policy refuses it."""
    declared = json.loads(DECLARED.read_text(encoding="utf-8"))
    for rule in declared["rules"]:
        if rule["type"] == "pull_request":
            rule["parameters"]["required_approving_review_count"] = 1
    assert main(gh=_gh(_answers(json.dumps(declared)))) == 2
    assert _reason(capsys) == "ERR_RULESET_REVIEW_REQUIRED"
