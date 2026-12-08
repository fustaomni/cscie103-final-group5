# scripts/template_adopt.py
"""template:adopt -- a sibling never generated from the template is brought under it (D.321).

template:update follows a project's .copier-answers.yml (D.273), and the siblings have none:
they grew beside the template, not from it. This renders the template at a pinned commit into
a clean sibling on a feature branch and records the answers, so template:update can carry it
forward from then on. Python observes; policies/runs/template/adopt decides.

NOTHING OF THE SIBLING'S IS OVERWRITTEN. Every file it tracks is excluded from the render by
its exact path, and the render runs with overwrite on, so the exclusion is what protects them:
the template brings only what the sibling lacks. As template:new runs Copier, never waiting on
a prompt, and the adoption is committed naming the plan step it serves.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal

from copier import run_copy

from command_outcome import announce
from contract_base import Contract
from gitenv import git
from spine import decide, enforce, evaluate, halted, reasons, refusal_code
from template_new import _non_interactive
from template_update import ANSWERS, _rewrite

ROOT = Path(__file__).resolve().parent.parent
ENTRYPOINT = "data.runs.template.adopt.deny"
COMMAND = "template:adopt"
SUBJECT = "template_adopt"
POLICY = ROOT / "policies" / "runs" / "template" / "adopt"
USAGE = "usage: mise run run template:adopt <sibling> <source> <ref> <step>"


class AdoptRequest(Contract):
    """template-adopt/v1: the sibling as observed, and the files it keeps."""

    CONTRACT_ID: ClassVar[str] = "template-adopt/v1"

    contract: Literal["template-adopt/v1"] = "template-adopt/v1"
    sibling: str
    source: str
    ref: str
    step: str
    repository: bool
    clean: bool
    branch: str
    generated: bool
    kept: tuple[str, ...]


def observe(sibling: Path, source: str, ref: str, step: str) -> AdoptRequest:
    """The sibling as it stands: a repository, clean, on which branch, and what it tracks."""
    target = sibling.expanduser().resolve()
    inside = git("rev-parse", "--is-inside-work-tree", cwd=target) if target.is_dir() else None
    repository = inside is not None and inside.returncode == 0 and inside.stdout.strip() == "true"
    status = git("status", "--porcelain", cwd=target) if repository else None
    clean = status is not None and status.returncode == 0 and status.stdout.strip() == ""
    branch = git("branch", "--show-current", cwd=target).stdout.strip() if repository else ""
    listed = git("ls-files", "-z", cwd=target) if repository else None
    tracked = listed.stdout.split("\0") if listed is not None and listed.returncode == 0 else []
    return AdoptRequest(
        sibling=str(target),
        source=source,
        ref=ref,
        step=step,
        repository=repository,
        clean=clean,
        branch=branch,
        generated=(target / ANSWERS).is_file(),
        kept=tuple(sorted(path for path in tracked if path)),
    )


def _commit(sibling: Path, ref: str, step: str) -> str:
    """Commit the adoption naming its step: empty when committed, else why not."""
    added = git("add", "--all", cwd=sibling)
    if added.returncode != 0:
        return added.stderr.strip() or "git add failed"
    message = f"chore(template): adopt template commit {ref[:12]}\n\nPlan-Step: {step}"
    done = git("commit", "--quiet", "-m", message, cwd=sibling)
    return "" if done.returncode == 0 else (done.stderr.strip() or "git commit failed")


def main(argv: Sequence[str] | None = None) -> int:
    """template:adopt <sibling> <source> <ref> <step> -- adopt, pinned, or refuse with reasons."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 4:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage", USAGE, {}))
    made = observe(Path(args[0]), args[1], args[2], args[3])
    observed = made.model_dump(mode="json")
    found = evaluate(made, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "template_adopt_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), observed))
    try:
        with _non_interactive(_rewrite(made.source)):
            run_copy(
                made.source,
                made.sibling,
                vcs_ref=made.ref,
                defaults=True,
                overwrite=True,
                quiet=True,
                exclude=[f"/{path}" for path in made.kept],
            )
    except Exception as problem:
        reason = (str(problem).strip() or type(problem).__name__).splitlines()[0]
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, reason)
        return enforce(announce(COMMAND, stopped, "adoption_failed", reason, observed))
    failed = _commit(Path(made.sibling), made.ref, made.step)
    if failed:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, failed)
        return enforce(announce(COMMAND, stopped, "commit_failed", failed, observed))
    message = f"{made.sibling} adopted at {made.ref[:12]}, keeping {len(made.kept)} file(s)"
    return enforce(announce(COMMAND, decision, "sibling_adopted", message, observed))


if __name__ == "__main__":
    from command_outcome import boundary

    raise SystemExit(boundary(__file__, main))
