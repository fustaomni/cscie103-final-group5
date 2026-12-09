# tests/test_check_ruleset.py
"""check:ruleset judges the live ruleset on the spine (D.168).

ONLY gh IS REPLACED, and by an injected function rather than a global patch: the
observation, the readings, opa's verdict and the exit code are all real.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence

import pytest

from check_ruleset import GUARD_CONTRACT, LISTING, PRODUCER, _Ruleset, main

Answers = dict[str, str | None]


def _queue(method: str) -> dict[str, object]:
    """The merge_queue rule's parameters as GitHub reports them, every one required (D.331)."""
    return {
        "merge_method": method,
        "grouping_strategy": "ALLGREEN",
        "check_response_timeout_minutes": 60,
        "max_entries_to_build": 5,
        "max_entries_to_merge": 5,
        "min_entries_to_merge": 1,
        "min_entries_to_merge_wait_minutes": 0,
    }


def _ruleset(
    *,
    pinned: int | None = 15368,
    strict: bool = True,
    queue: str | None = "MERGE",
    extra: tuple[str, ...] = (),
) -> str:
    check: dict[str, object] = {"context": "quality gate"}
    if pinned is not None:
        check["integration_id"] = pinned
    rules: list[dict[str, object]] = [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {"type": "pull_request", "parameters": {"allowed_merge_methods": ["merge"]}},
        {
            "type": "required_status_checks",
            "parameters": {
                "strict_required_status_checks_policy": strict,
                "required_status_checks": [check],
            },
        },
    ]
    if queue is not None:
        rules.append({"type": "merge_queue", "parameters": _queue(queue)})
    rules.extend({"type": kind} for kind in extra)
    return json.dumps(
        {
            "enforcement": "active",
            "conditions": {"ref_name": {"include": ["refs/heads/develop", "refs/heads/main"]}},
            "rules": rules,
        }
    )


# THE DEFAULT IS THE FULLY PROTECTED REPOSITORY (D.302): the force guard is present and sound.
GUARD = json.dumps(
    {
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~ALL"]}},
        "rules": _Ruleset.model_validate_json(
            GUARD_CONTRACT.read_text(encoding="utf-8")
        ).model_dump(mode="json", by_alias=True, exclude_none=True)["rules"],
    }
)


def _graph(count: int) -> str:
    nodes = [
        {"name": "develop-and-main-protection", "bypassActors": {"totalCount": count}},
        {"name": "every-branch-no-force", "bypassActors": {"totalCount": 0}},
    ]
    return json.dumps({"data": {"repository": {"rulesets": {"nodes": nodes}}}})


def _answers(changes: Answers | None = None) -> Answers:
    answers: Answers = {
        LISTING: json.dumps(
            [
                {"id": 7, "name": "develop-and-main-protection"},
                {"id": 8, "name": "every-branch-no-force"},
            ]
        ),
        f"{LISTING}/7": _ruleset(),
        f"{LISTING}/8": GUARD,
        "graphql": _graph(0),
        PRODUCER: json.dumps({"check_runs": [{"app": {"id": 15368}}]}),
    }
    answers.update(changes or {})
    return answers


def _gh(answers: Answers) -> Callable[[Sequence[str]], str | None]:
    def gh(args: Sequence[str]) -> str | None:
        return answers.get(args[1])

    return gh


def _reason(capsys: pytest.CaptureFixture[str]) -> str:
    outcome = json.loads(capsys.readouterr().out)
    return str(outcome["data"]["decision"]["reason_code"])


def test_a_pinned_strict_unbypassable_ruleset_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(gh=_gh(_answers())) == 0
    assert _reason(capsys) == "ALL_RULES_PASS"


def test_a_check_required_by_name_only_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """Any status called "quality gate", from any token, would satisfy an unpinned check."""
    assert main(gh=_gh(_answers({f"{LISTING}/7": _ruleset(pinned=None)}))) == 2
    assert _reason(capsys) == "ERR_RULESET_CHECK_UNPINNED"


def test_a_ruleset_that_is_not_strict_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(gh=_gh(_answers({f"{LISTING}/7": _ruleset(strict=False, queue=None)}))) == 2
    assert _reason(capsys) == "ERR_RULESET_NOT_STRICT"


def test_a_queued_branch_needs_no_up_to_date_requirement(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """D.489: the merge queue tests on the latest base, so strict up-to-date is not required."""
    assert main(gh=_gh(_answers({f"{LISTING}/7": _ruleset(strict=False)}))) == 0
    assert _reason(capsys) == "ALL_RULES_PASS"


def test_a_bypass_actor_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(gh=_gh(_answers({"graphql": _graph(1)}))) == 2
    assert _reason(capsys) == "ERR_RULESET_BYPASS_PRESENT"


def test_an_unreadable_bypass_count_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A count that could not be read is not zero."""
    assert main(gh=_gh(_answers({"graphql": None}))) == 2
    assert _reason(capsys) == "ERR_RULESET_BYPASS_UNOBSERVED"


def test_a_gate_from_another_app_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """A pin that is not the producer would lock every merge out."""
    other = json.dumps({"check_runs": [{"app": {"id": 999}}]})
    assert main(gh=_gh(_answers({PRODUCER: other}))) == 2
    assert _reason(capsys) == "ERR_RULESET_PRODUCER_MISMATCH"


def test_an_unobservable_producer_is_not_a_refusal(capsys: pytest.CaptureFixture[str]) -> None:
    """CI's contents-only token cannot read check runs; that is recorded, not judged."""
    assert main(gh=_gh(_answers({PRODUCER: None}))) == 0
    assert _reason(capsys) == "ALL_RULES_PASS"


def test_a_missing_ruleset_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    guard_only = json.dumps([{"id": 8, "name": "every-branch-no-force"}])
    assert main(gh=_gh(_answers({LISTING: guard_only}))) == 2
    assert _reason(capsys) == "ERR_RULESET_MISSING"


def test_github_unreachable_halts(capsys: pytest.CaptureFixture[str]) -> None:
    """An unverifiable protection is not a verified one: halt, never pass."""
    assert main(gh=_gh(_answers({LISTING: None}))) == 1
    assert _reason(capsys) == "UNEVALUABLE"


@pytest.mark.parametrize("method", ["SQUASH", "REBASE"])
def test_a_queue_that_rewrites_lineage_is_refused(
    method: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Squash and rebase give every merged commit a new id: lineage rewritten (D.297, D.331)."""
    assert main(gh=_gh(_answers({f"{LISTING}/7": _ruleset(queue=method)}))) == 2
    assert _reason(capsys) == "ERR_RULESET_QUEUE_REWRITES"


def test_a_queue_that_merges_by_merge_commit_is_accepted(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A merge commit keeps every queued pull request's commits and their ids (D.331)."""
    assert main(gh=_gh(_answers({f"{LISTING}/7": _ruleset(queue="MERGE")}))) == 0
    assert _reason(capsys) == "ALL_RULES_PASS"


def test_a_rule_the_contract_does_not_declare_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A rule added outside repo:configure is drift from the contract, refused by name (D.331)."""
    drifted = _ruleset(extra=("required_linear_history",))
    assert main(gh=_gh(_answers({f"{LISTING}/7": drifted}))) == 2
    assert _reason(capsys) == "ERR_RULESET_UNDECLARED_RULE"
