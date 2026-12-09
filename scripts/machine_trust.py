# scripts/machine_trust.py
"""machine:trust -- a checkout's mise.toml is trusted only after its gate, by its own path (D.293).

PORTED FROM cs1090a-recsys A.27 and A.122 at 771684dd. UNDER PARANOID, A CHANGED mise.toml IS
UNTRUSTED, and mise then runs no task from it. So the gate and the trust are one operation: the
gate judges the file first; only on allow is `mise trust` run, on that checkout's own file by its
own path, so a linked worktree is never trusted through its main checkout. Each trust is logged.

THE GATE IS PROVENANCE, AS FOR A SIBLING (D.295). recsys judges the text with a founding policy
run through mise exec; the hub runs OPA from its own toolchain, never through mise exec, and
trusts a config only as a reviewed commit holds it: tracked, and unmodified at HEAD.
runs.machine_trust then judges the decision, so the task's exit comes from the spine.
"""

from __future__ import annotations

import getpass
import hashlib
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from nix_remediation import ActionableError
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "machine:trust"
SUBJECT = "machine_trust"
POLICY = ROOT / "policies" / "runs" / "machine_trust"
ENTRYPOINT = "data.runs.machine_trust.deny"
EVENTS = Path.home() / ".cache" / "machine-trust" / "trust-events.tsv"
Runner = Callable[[list[str], Path, str | None], subprocess.CompletedProcess[str]]


class TrustDecision(Contract):
    """trust-decision/v2: one checkout's mise.toml, observed by its gate, then trusted."""

    contract: Literal["trust-decision/v2"] = "trust-decision/v2"
    config: str
    sha256: str
    # WHAT THE GATE OBSERVED (D.142): tracked and unmodified at HEAD; runs.machine_trust concludes.
    committed: bool
    trusted: bool
    # TRUSTED AT A DIGEST ITS REVIEWER NAMED (D.436): an edited config, shown against its commit.
    reviewed: bool = False


class ReviewRequiredError(ActionableError):
    """An edited config, shown with its change and digest, that no reviewer has named (D.436)."""

    code = "ERR_MACHINE_TRUST_REVIEW_REQUIRED"


def _run(command: list[str], cwd: Path, stdin: str | None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, cwd=cwd, input=stdin, capture_output=True, text=True, check=False
    )


def committed(checkout: Path, text: str, name: str = "mise.toml") -> bool:
    """Whether the checkout's config NAME is tracked, unmodified at HEAD, and the text judged."""
    config = checkout / name
    tracked = git("ls-files", "--error-unmatch", "--", name, cwd=checkout).returncode == 0
    clean = git("diff", "--quiet", "HEAD", "--", name, cwd=checkout).returncode == 0
    return tracked and clean and config.read_text(encoding="utf-8") == text


def trust(
    checkout: Path,
    text: str,
    *,
    name: str = "mise.toml",
    allows: Callable[[str], bool] | None = None,
    run: Runner = _run,
    events: Path = EVENTS,
) -> TrustDecision:
    """Gate this checkout's config NAME's text; only on allow, trust that file by its own path."""
    config = (checkout / name).resolve()
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    allowed = allows(text) if allows is not None else committed(checkout, text, name)
    trusted = allowed and run(["mise", "trust", str(config)], Path.home(), None).returncode == 0
    if trusted:
        events.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        with events.open("a", encoding="utf-8") as log:
            log.write(f"{stamp}\ttrust\t{config}\tsha256={digest}\tby={getpass.getuser()}\n")
    return TrustDecision(config=str(config), sha256=digest, committed=allowed, trusted=trusted)


def review(
    checkout: Path,
    digest: str | None,
    *,
    name: str = "mise.toml",
    run: Runner = _run,
    events: Path = EVENTS,
) -> TrustDecision:
    """Trust an edited config only at the digest its reviewer names (D.436).

    SHOWN, THEN NAMED, as sibling:trust does for a sibling clone: a config unmodified at its
    commit goes through the gate as before; an edited one is refused with its diff against the
    commit and its sha256, and only content still hashing to the digest the reviewer then names
    is trusted. The digest comes from the reviewer, never from the config being trusted.
    """
    text = (checkout / name).read_text(encoding="utf-8")
    actual = hashlib.sha256(text.encode("utf-8")).hexdigest()
    # EDITED ONLY WHEN TRACKED AND DIFFERENT: outside a repository git diff falls back to
    # --no-index and exits 1 for paths it merely compares, so the repository is asked first.
    tracked = git("ls-files", "--error-unmatch", "--", name, cwd=checkout).returncode == 0
    if not tracked or git("diff", "--quiet", "HEAD", "--", name, cwd=checkout).returncode != 1:
        return trust(checkout, text, name=name, run=run, events=events)
    if digest is None:
        change = git("diff", "HEAD", "--", name, cwd=checkout).stdout
        raise ReviewRequiredError(
            f"{checkout / name} differs from its commit; review the change, then name its "
            f"digest:\n{change}\nsha256 {actual}",
            remediation="read the change, then run machine:trust <checkout> <sha256> naming it",
        )
    decided = trust(
        checkout, text, name=name, allows=lambda _: digest == actual, run=run, events=events
    )
    return decided.model_copy(update={"committed": False, "reviewed": decided.trusted})


def trust_environments(
    checkout: Path, *, run: Runner = _run, events: Path = EVENTS
) -> tuple[TrustDecision, ...]:
    """Each tracked mise.<env>.toml, gated like mise.toml, then trusted by its own path (D.427).

    UNDER PARANOID A WORKTREE INHERITS NO TRUST, and on FAS it is mise.ood.toml that replaces
    the nix shell, so trusting mise.toml alone left a new worktree's tasks under nix develop.
    """
    decisions: list[TrustDecision] = []
    for name in environments(checkout):
        text = (checkout / name).read_text(encoding="utf-8")
        decisions.append(trust(checkout, text, name=name, run=run, events=events))
    return tuple(decisions)


def trust_merged(
    checkout: Path, *, run: Runner = _run, events: Path = EVENTS
) -> tuple[TrustDecision, ...]:
    """Each config a held merge changes, trusted at the content the merged commit holds (D.451).

    GIT RUNS COMMIT-MSG INSIDE A MERGE COMMIT, and the hook runs mise, which refuses a changed
    config it does not trust, so trusting after the commit, as refresh once did, is too late. A
    config is admitted only while it is byte for byte the merged commit's, which its base gated.
    """
    if git("rev-parse", "-q", "--verify", "MERGE_HEAD", cwd=checkout).returncode != 0:
        return ()
    decisions: list[TrustDecision] = []
    for name in ("mise.toml", *environments(checkout)):
        if git("diff", "--quiet", "HEAD", "--", name, cwd=checkout).returncode != 1:
            continue
        held = git("show", f"MERGE_HEAD:{name}", cwd=checkout)
        if held.returncode != 0:
            continue
        merged = held.stdout
        text = (checkout / name).read_text(encoding="utf-8")
        decisions.append(
            trust(checkout, text, name=name, allows=merged.__eq__, run=run, events=events)
        )
    return tuple(decisions)


def environments(checkout: Path) -> tuple[str, ...]:
    """Each tracked mise.<env>.toml, a personal *.local.toml excepted, in order (D.427, D.295)."""
    tracked = git("ls-files", "-z", "--", "mise.*.toml", cwd=checkout).stdout
    names = (name for name in tracked.split("\x00") if name)
    return tuple(sorted(name for name in names if not name.endswith(".local.toml")))


def _sha256(checkout: Path, name: str) -> str:
    """A config's digest as it stands, computed as review computes it."""
    text = (checkout / name).read_text(encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _named(checkout: Path, name: str, named: tuple[str, ...]) -> str | None:
    """The digest the reviewer named for this config, or None when none matches it (D.477)."""
    actual = _sha256(checkout, name)
    return actual if actual in named else None


def main(argv: Sequence[str] | None = None) -> int:
    """machine:trust [<checkout>] -- gate and trust a checkout's mise.toml as it stands on disk.

    With no argument it is this checkout. With one it is that checkout, judged and trusted by its
    own path, so a trusted worktree trusts another without mise ever loading the other (A.122).
    """
    args = list(sys.argv[1:] if argv is None else argv)
    checkout = Path(args[0]).expanduser().resolve() if args else ROOT
    named = tuple(args[1:])
    config = checkout / "mise.toml"
    if not config.is_file():
        reason = f"{checkout} holds no mise.toml, so there is nothing to trust"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "config_missing", reason, {}))
    # EACH FILE AT ITS OWN DIGEST (D.477): a named digest no config hashes to trusts nothing.
    listed = ("mise.toml", *environments(checkout))
    configs = [name for name in listed if (checkout / name).is_file()]
    hashes = {_sha256(checkout, name) for name in configs}
    unmatched = [digest for digest in named if digest not in hashes]
    if unmatched:
        reason = f"no config in {checkout} hashes to {', '.join(unmatched)}"
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "digest_unmatched", reason, {}))
    try:
        decision = review(checkout, _named(checkout, "mise.toml", named))
    except ReviewRequiredError as unreviewed:
        reason = str(unreviewed)
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "review_required", reason, {}))
    data: dict[str, object] = decision.model_dump(mode="json")
    found = evaluate(decision, SUBJECT, POLICY, ENTRYPOINT)
    judged = decide(found)
    if judged.action != "proceed":
        code = refusal_code(judged, "trust_refused")
        return enforce(announce(COMMAND, judged, code, reasons(found), data))
    # EACH ENVIRONMENT CONFIG, JUDGED AS mise.toml IS (D.427): the first one refused stops here.
    for name in environments(checkout):
        # A REVIEWED DIGEST REACHES AN ENVIRONMENT CONFIG TOO (D.448): paranoid trust is bound to
        # each config's content, so an edited mise.<env>.toml is trusted only at the digest named.
        try:
            environment = review(checkout, _named(checkout, name, named), name=name)
        except ReviewRequiredError as unreviewed:
            reason = str(unreviewed)
            stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
            return enforce(announce(COMMAND, stopped, "review_required", reason, {}))
        found = evaluate(environment, SUBJECT, POLICY, ENTRYPOINT)
        judged = decide(found)
        if judged.action != "proceed":
            code = refusal_code(judged, "trust_refused")
            refused = environment.model_dump(mode="json")
            return enforce(announce(COMMAND, judged, code, reasons(found), refused))
    return enforce(announce(COMMAND, judged, "trusted", f"{decision.config} is trusted", data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
