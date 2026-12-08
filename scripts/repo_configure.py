# scripts/repo_configure.py
"""The repository's settings, applied from what it declares (D.90).

THE REMOTE FIRST. D.248 moved the declared repository to fustaomni while origin still named
ltphongssvn. GitHub redirects the old address, but a redirect is ambient state: origin is set to
the declared repository's SSH address, composed by template_publish.ssh_url exactly as a
published project's first remote is, and read back, so what is reported is what git says
afterwards. A remote git cannot read or set raises, and is never reported aligned.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from check_ruleset import (
    DECLARED,
    ENTRYPOINT,
    FORCE_GUARD_NAME,
    LISTING,
    POLICY,
    REMEDIATION,
    RULESET_NAME,
    SUBJECT,
    Gh,
    RulesetState,
    _asked,
    _gh,
    _Listing,
    _read,
    observe,
)
from command_outcome import announce
from contract_base import Contract
from git_observe import GitObservationFailure, git
from library_errors import ToolFailedError, ToolOutputUnreadableError
from nix_remediation import ActionableError
from project_identity import load as load_identity
from repo_check import ENTRYPOINT as SETTINGS_ENTRYPOINT
from repo_check import POLICY as SETTINGS_POLICY
from repo_check import (
    SETTINGS,
    WORKFLOW,
    declared,
    declared_workflow,
    hidden_reason,
    not_visible,
    observe_settings,
)
from repo_check import SUBJECT as SETTINGS_SUBJECT
from spine import decide, enforce, evaluate, halted, reasons, refusal_code
from template_publish import ssh_url

ROOT = Path(__file__).resolve().parent.parent
GITHUB = "https://github.com/"
COMMAND = "repo:configure"
# THE RULESET IS DECLARED HERE AND JUDGED BY check:ruleset (D.168): what is put is this file,
# and what is reported is what GitHub reads back, never the file itself.
RULESET = DECLARED
# D.302: the second ruleset, non_fast_forward on ~ALL alone, so no branch is force-pushed.
FORCE_GUARD = ROOT / "contracts" / "ruleset-every-branch.json"
# THE MERGE SETTINGS ARE DECLARED ONCE (D.345), in contracts/repository-settings.json, which
# repo:check reads too: what is sent is that file, and what is reported is what GitHub reads back.


class OriginAlignment(Contract):
    """origin as git reported it before and after it was set to the declared repository."""

    before: str
    after: str


class OriginNotAlignedError(ActionableError):
    """git could not read or set origin, so the remote is unverified, never reported aligned."""

    code = "ERR_REPO_ORIGIN_NOT_ALIGNED"


def _origin(root: Path) -> str:
    read = git(root, "remote", "get-url", "origin")
    if isinstance(read, GitObservationFailure):
        raise OriginNotAlignedError(
            f"origin could not be read: {read.detail}",
            remediation="run inside a git repository with an origin remote, then retry",
        )
    return read.stdout.strip()


def align_origin(root: Path, declared: str) -> OriginAlignment:
    """Set origin to the declared repository's SSH address, and read it back."""
    if not declared.startswith(GITHUB):
        raise OriginNotAlignedError(
            f"the declared repository {declared} is not on {GITHUB}",
            remediation="set repository in contracts/project-identity.toml to a GitHub URL",
        )
    before = _origin(root)
    wanted = ssh_url(declared.removeprefix(GITHUB))
    if before != wanted:
        changed = git(root, "remote", "set-url", "origin", wanted)
        if isinstance(changed, GitObservationFailure):
            raise OriginNotAlignedError(
                f"origin could not be set: {changed.detail}",
                remediation="check that .git/config is writable, then retry",
            )
    after = _origin(root)
    if after != wanted:
        raise OriginNotAlignedError(
            f"origin reads {after}, not {wanted}",
            remediation="look for a url.insteadOf or pushurl rule rewriting the remote, then retry",
        )
    return OriginAlignment(before=before, after=after)


def _wrote(gh: Gh, args: Sequence[str], endpoint: str) -> None:
    """A write gh answered with nothing is a typed failure, as an unread fact is."""
    if gh(args) is None:
        raise ToolFailedError(
            f"gh could not write {endpoint}", remediation=REMEDIATION, tool="gh", endpoint=endpoint
        )


def apply_settings(gh: Gh) -> None:
    """The declared merge settings, sent as JSON booleans: -F, never -f (D.345)."""
    pairs = [f"{name}={str(value).lower()}" for name, value in declared().model_dump().items()]
    fields = [word for pair in pairs for word in ("-F", pair)]
    _wrote(gh, ["api", SETTINGS, "-X", "PATCH", *fields], SETTINGS)


def apply_workflow(gh: Gh) -> None:
    """The declared Actions workflow permissions, PUT to their own endpoint (F.169).

    The string goes with -f and the boolean with -F, so GitHub receives a JSON boolean (D.345).
    """
    wanted = declared_workflow()
    approve = str(wanted.can_approve_pull_request_reviews).lower()
    fields = [
        "-f",
        f"default_workflow_permissions={wanted.default_workflow_permissions}",
        "-F",
        f"can_approve_pull_request_reviews={approve}",
    ]
    _wrote(gh, ["api", WORKFLOW, "-X", "PUT", *fields], WORKFLOW)


def apply_ruleset(gh: Gh, name: str = RULESET_NAME, declared: Path = RULESET) -> None:
    """The declared ruleset, put over the one of its name, or posted when there is none."""
    listing = _read(_Listing, _asked(gh, LISTING), LISTING).root
    match = next((summary for summary in listing if summary.name == name), None)
    endpoint = LISTING if match is None else f"{LISTING}/{match.id}"
    method = "POST" if match is None else "PUT"
    _wrote(gh, ["api", endpoint, "-X", method, "--input", str(declared)], endpoint)


def _ruleset_read_back(gh: Gh) -> RulesetState:
    """What GitHub reports after the apply, read by check:ruleset's own observation (D.168).

    LOCAL AND ANNOTATED FOR audit:evidence, which resolves a call by its return annotation only
    when the name is local or unique: observe is defined in many modules, so never a guess.
    """
    return observe(gh)


def main(*, root: Path = ROOT, declared: str | None = None, gh: Gh = _gh) -> int:
    """Align origin, apply the settings and the ruleset, then judge what GitHub reads back."""
    try:
        aligned = align_origin(root, declared or load_identity(root).repository)
        apply_settings(gh)
        apply_ruleset(gh)
        apply_ruleset(gh, FORCE_GUARD_NAME, FORCE_GUARD)
        apply_workflow(gh)
        state = _ruleset_read_back(gh)
        settings = observe_settings(gh)
    except (OriginNotAlignedError, ToolFailedError, ToolOutputUnreadableError) as failed:
        # NOTHING IS REPORTED APPLIED THAT WAS NOT READ BACK: a failure halts, never passes.
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, failed.message)
        detail = {"decision": stopped.model_dump(mode="json"), "error": failed.as_dict()}
        return enforce(announce(COMMAND, stopped, "settings_unapplied", failed.message, detail))
    hidden = not_visible(settings)
    if hidden:
        # A SETTING GITHUB DID NOT SHOW IS NOT VERIFIED (D.345), however the write went.
        reason = hidden_reason(hidden)
        stopped = halted(SETTINGS_SUBJECT, SETTINGS_ENTRYPOINT, SETTINGS_POLICY, reason)
        shown = settings.model_dump(mode="json")
        detail = {"settings": shown, "decision": stopped.model_dump(mode="json")}
        return enforce(announce(COMMAND, stopped, "settings_not_visible", reason, detail))
    found = evaluate(state, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action == "proceed":
        found = evaluate(settings, SETTINGS_SUBJECT, SETTINGS_POLICY, SETTINGS_ENTRYPOINT)
        decision = decide(found)
    data = {
        **state.model_dump(mode="json"),
        "settings": settings.model_dump(mode="json"),
        "origin": aligned.model_dump(mode="json"),
        "decision": decision.model_dump(mode="json"),
    }
    if decision.action != "proceed":
        code = refusal_code(decision, "settings_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    message = f"settings and ruleset applied and verified; origin is {aligned.after}"
    return enforce(announce(COMMAND, decision, "settings_verified", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
