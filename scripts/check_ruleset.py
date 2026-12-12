"""Verify develop and main are actually protected on the server.

WHY THE CONTENTS ARE CHECKED, NOT MERE EXISTENCE
A ruleset that exists but has been edited to require nothing is the failure mode
that looks like success. Asking "is there a ruleset" answers the wrong question.

WHY THIS IS NOT A DEPENDENCY OF `check`
That gate runs on every commit, and this needs network plus gh auth. Coupling
every commit to both blocks legitimate offline work for no benefit: a local
commit cannot weaken a server-side ruleset. It runs as its own CI step.

WHY NOT A SCHEDULED WORKFLOW
That was the obvious design and it is wrong. GitHub disables scheduled workflows
after 60 days without repository activity, and a successful scheduled run does
not itself count as activity. A security check that silently stops is worse than
no check, because it manufactures confidence. Tying it to CI removes the cron
dependency entirely.

NOW ALSO REQUIRED (D.168), BECAUSE EVERY LOCAL CONTROL DEFERS TO THIS ONE: the gate
PINNED to the app that produces it, since by name alone any status called "quality gate"
satisfies it; the STRICT policy, so a pass on a stale base cannot merge; and NO BYPASS.
The REST bypass list is returned only to a token with write access to the ruleset, so CI's
read-only token would see none either way; GraphQL's count is readable without it, and an
unreadable count is refused, never read as zero. Where the app behind develop's latest gate
can be read (not with CI's contents-only token), it must be the pinned one.

ON THE SPINE (D.65): ruleset-state/v1 is the evidence and runs.check_ruleset the policy.
Exit 2 is a refusal and exit 1 a halt, when GitHub could not be read. Both fail, because an
unverifiable protection is not a verified one.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, RootModel, ValidationError

from command_outcome import announce
from contract_base import Contract, Reading
from library_errors import ToolFailedError, ToolOutputUnreadableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "policies" / "runs" / "check_ruleset"
ENTRYPOINT = "data.runs.check_ruleset.deny"
SUBJECT = "ruleset_state"
COMMAND = "check:ruleset"
RULESET_NAME = "develop-and-main-protection"
# D.302: every branch, not only develop and main, refuses a force push on the remote.
FORCE_GUARD_NAME = "every-branch-no-force"
# THE CONTRACT repo:configure APPLIES (D.331), read here too: a live rule it lacks is drift.
DECLARED = ROOT / "contracts" / "ruleset-develop-and-main.json"
LISTING = "repos/{owner}/{repo}/rulesets"
PRODUCER = "repos/{owner}/{repo}/commits/develop/check-runs?check_name=quality%20gate&per_page=1"
BYPASS_QUERY = (
    "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) "
    "{ rulesets(first: 50) { nodes { name bypassActors { totalCount } } } } }"
)

Gh = Callable[[Sequence[str]], str | None]


def _gh(args: Sequence[str]) -> str | None:
    """gh's answer, or None when it gave none: an unread fact, never an empty one."""
    done = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    return done.stdout if done.returncode == 0 else None


class _GitHub(Reading):
    """GitHub owns these schemas: only the fields this check reads are declared."""


class _Summary(_GitHub):
    id: int
    name: str = ""


class _Listing(RootModel[tuple[_Summary, ...]]):
    """GET .../rulesets answers with a top-level array."""


class _Check(_GitHub):
    context: str
    integration_id: int | None = None


class _Parameters(_GitHub):
    required_status_checks: tuple[_Check, ...] = ()
    strict_required_status_checks_policy: bool | None = None
    allowed_merge_methods: tuple[str, ...] = ()
    # THE REVIEW COUNT (A.12): a merge needs no approving review, so CI alone decides it.
    required_approving_review_count: int | None = None
    # THE MERGE QUEUE'S METHOD (D.331): only MERGE keeps a queued pull request's commit ids.
    merge_method: str | None = None
    # A COMMIT MESSAGE PATTERN'S PARAMETERS (D.563), as GitHub reports them.
    negate: bool | None = None
    operator: str | None = None
    pattern: str | None = None


class _Rule(_GitHub):
    type: str
    parameters: _Parameters | None = None


class _RefName(_GitHub):
    include: tuple[str, ...] = ()


class _Conditions(_GitHub):
    ref_name: _RefName = _RefName()


class _Ruleset(_GitHub):
    enforcement: str = ""
    rules: tuple[_Rule, ...] = ()
    conditions: _Conditions = _Conditions()


class _Count(_GitHub):
    total_count: int = Field(alias="totalCount")


class _Node(_GitHub):
    name: str = ""
    bypass_actors: _Count = Field(alias="bypassActors")


class _Nodes(_GitHub):
    nodes: tuple[_Node, ...] = ()


class _Repository(_GitHub):
    rulesets: _Nodes


class _Data(_GitHub):
    repository: _Repository


class _Graph(_GitHub):
    data: _Data


class _App(_GitHub):
    id: int


class _CheckRun(_GitHub):
    app: _App


class _CheckRuns(_GitHub):
    check_runs: tuple[_CheckRun, ...] = ()


class RequiredCheck(Contract):
    """One required status check, as the ruleset declares it."""

    context: str
    integration_id: int | None


class MessagePattern(Contract):
    """One commit_message_pattern rule of the every-branch ruleset, facts only (D.563)."""

    negate: bool | None
    operator: str
    pattern: str


class ForceGuard(Contract):
    """The every-branch ruleset as GitHub reports it, facts only (D.302)."""

    found: bool
    enforcement: str
    refs: tuple[str, ...]
    rule_types: tuple[str, ...]
    bypass_actor_count: int | None
    message_patterns: tuple[MessagePattern, ...] = ()


class RulesetState(Contract):
    """ruleset-state/v3: both rulesets as GitHub reports them, facts only (D.168, D.302, D.331).

    v3 adds the merge queue's method, None without a queue, and the rule types the committed
    contract declares, so the policy can refuse a rewriting queue and a rule added outside it.
    """

    contract: Literal["ruleset-state/v3"] = "ruleset-state/v3"
    found: bool
    enforcement: str
    rule_types: tuple[str, ...]
    refs: tuple[str, ...]
    required_checks: tuple[RequiredCheck, ...]
    strict: bool | None
    merge_methods: tuple[str, ...]
    bypass_actor_count: int | None
    producer_app_id: int | None
    force_guard: ForceGuard
    queue_method: str | None
    declared_rule_types: tuple[str, ...]
    required_approvals: int | None = None
    # EVERY STATE CARRIES THE DECLARED RULE (D.563): read when the state is built, late-bound
    # because the reader is defined below, so no constructor can leave it out.
    declared_message_patterns: tuple[MessagePattern, ...] = Field(
        default_factory=lambda: _declared_messages()
    )


def _bypass_count(gh: Gh, name: str = RULESET_NAME) -> int | None:
    """GraphQL's count, readable without write access; None, never 0, when it cannot be read."""
    query = ["api", "graphql", "-F", "owner={owner}", "-F", "name={repo}"]
    answer = gh([*query, "-f", f"query={BYPASS_QUERY}"])
    if answer is None:
        return None
    try:
        nodes = _Graph.model_validate_json(answer).data.repository.rulesets.nodes
    except ValidationError:
        return None
    match = next((node for node in nodes if node.name == name), None)
    return None if match is None else match.bypass_actors.total_count


def _producer(gh: Gh) -> int | None:
    """The app behind develop's latest quality gate; None where checks cannot be read (CI)."""
    answer = gh(["api", PRODUCER])
    if answer is None:
        return None
    try:
        runs = _CheckRuns.model_validate_json(answer).check_runs
    except ValidationError:
        return None
    return runs[0].app.id if runs else None


def _declared() -> tuple[str, ...]:
    """The rule types the committed contract declares, read through the live answer's model."""
    declared = _Ruleset.model_validate_json(DECLARED.read_text(encoding="utf-8"))
    return tuple(sorted({rule.type for rule in declared.rules}))


def _absent(guard: ForceGuard) -> RulesetState:
    return RulesetState(
        found=False,
        enforcement="",
        rule_types=(),
        refs=(),
        required_checks=(),
        strict=None,
        merge_methods=(),
        bypass_actor_count=None,
        producer_app_id=None,
        force_guard=guard,
        queue_method=None,
        declared_rule_types=_declared(),
    )


REMEDIATION = "check gh auth status and that this repository is reachable, then rerun"


def _read[M: BaseModel](model: type[M], answer: str, endpoint: str) -> M:
    """A gh answer read through its model; another shape is a typed error, never a value."""
    try:
        return model.model_validate_json(answer)
    except ValidationError as error:
        message = f"{endpoint} answered in another shape: {str(error).splitlines()[0]}"
        raise ToolOutputUnreadableError(
            message, remediation=REMEDIATION, tool="gh", endpoint=endpoint
        ) from error


def _asked(gh: Gh, endpoint: str) -> str:
    """gh's answer for an endpoint; no answer is a typed error, so evidence stays one type."""
    answer = gh(["api", endpoint])
    if answer is None:
        raise ToolFailedError(
            f"gh could not read {endpoint}", remediation=REMEDIATION, tool="gh", endpoint=endpoint
        )
    return answer


def _guard(gh: Gh, listing: Sequence[_Summary]) -> ForceGuard:
    """The force guard, from the listing already read; absent is found=False, never a pass."""
    match = next((summary for summary in listing if summary.name == FORCE_GUARD_NAME), None)
    if match is None:
        return ForceGuard(
            found=False, enforcement="", refs=(), rule_types=(), bypass_actor_count=None
        )
    endpoint = f"{LISTING}/{match.id}"
    ruleset = _read(_Ruleset, _asked(gh, endpoint), endpoint)
    return ForceGuard(
        found=True,
        enforcement=ruleset.enforcement,
        refs=tuple(sorted(ruleset.conditions.ref_name.include)),
        rule_types=tuple(sorted({rule.type for rule in ruleset.rules})),
        bypass_actor_count=_bypass_count(gh, FORCE_GUARD_NAME),
        message_patterns=_messages(ruleset.rules),
    )


GUARD_CONTRACT = Path(__file__).resolve().parent.parent / "contracts" / "ruleset-every-branch.json"


def _messages(rules: Sequence[_Rule]) -> tuple[MessagePattern, ...]:
    """Each commit_message_pattern rule among these, facts only (D.563)."""
    return tuple(
        MessagePattern(
            negate=rule.parameters.negate,
            operator=rule.parameters.operator or "",
            pattern=rule.parameters.pattern or "",
        )
        for rule in rules
        if rule.type == "commit_message_pattern" and rule.parameters is not None
    )


def _declared_messages() -> tuple[MessagePattern, ...]:
    """The message rules the committed every-branch contract declares (D.563)."""
    declared = _Ruleset.model_validate_json(GUARD_CONTRACT.read_text(encoding="utf-8"))
    return _messages(declared.rules)


def observe(gh: Gh) -> RulesetState:
    """The ruleset as GitHub reports it.

    ONE RETURN TYPE (D.142, D.67): audit:evidence proves the evidence type from this
    annotation, so an unreadable answer raises a typed library error for main to halt on,
    rather than returning a string beside the evidence.
    """
    listing = _read(_Listing, _asked(gh, LISTING), LISTING).root
    guard = _guard(gh, listing)
    match = next((summary for summary in listing if summary.name == RULESET_NAME), None)
    if match is None:
        return _absent(guard)
    endpoint = f"{LISTING}/{match.id}"
    ruleset = _read(_Ruleset, _asked(gh, endpoint), endpoint)
    checks: list[RequiredCheck] = []
    strict: bool | None = None
    methods: tuple[str, ...] = ()
    queue: str | None = None
    approvals: int | None = None
    for rule in ruleset.rules:
        params = rule.parameters or _Parameters()
        if rule.type == "required_status_checks":
            strict = params.strict_required_status_checks_policy
            checks.extend(
                RequiredCheck(context=check.context, integration_id=check.integration_id)
                for check in params.required_status_checks
            )
        if rule.type == "pull_request":
            methods = params.allowed_merge_methods
            approvals = params.required_approving_review_count
        if rule.type == "merge_queue":
            queue = params.merge_method
    return RulesetState(
        found=True,
        enforcement=ruleset.enforcement,
        rule_types=tuple(sorted({rule.type for rule in ruleset.rules})),
        refs=tuple(sorted(ruleset.conditions.ref_name.include)),
        required_checks=tuple(checks),
        strict=strict,
        merge_methods=methods,
        bypass_actor_count=_bypass_count(gh),
        producer_app_id=_producer(gh),
        force_guard=guard,
        queue_method=queue,
        declared_rule_types=_declared(),
        required_approvals=approvals,
        declared_message_patterns=_declared_messages(),
    )


def main(*, gh: Gh = _gh) -> int:
    """Observe the ruleset, judge it, and exit from the decision alone."""
    try:
        state = observe(gh)
    except (ToolFailedError, ToolOutputUnreadableError) as unreadable:
        # UNREADABLE IS A HALT, NOT A PASS: an unverifiable protection is not a verified one.
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, unreadable.message)
        detail = {"decision": stopped.model_dump(mode="json"), "error": unreadable.as_dict()}
        reason = unreadable.message
        return enforce(announce(COMMAND, stopped, "ruleset_unreadable", reason, detail))
    found = evaluate(state, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    data = {**state.model_dump(mode="json"), "decision": decision.model_dump(mode="json")}
    if decision.action != "proceed":
        code = refusal_code(decision, "ruleset_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = "the gate is required, pinned to its app, strict and unbypassable"
    return enforce(announce(COMMAND, decision, "ruleset_verified", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
