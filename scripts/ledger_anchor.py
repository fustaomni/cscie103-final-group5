# scripts/ledger_anchor.py
"""ledger:anchor -- the ledger's newest record is anchored where its writer cannot reach (D.293).

PORTED FROM cs1090a-recsys A.87 at 771684dd. A hash chain shows an edited or deleted record, but
cutting its newest records leaves a valid, shorter chain. The anchor asserts that the record at a
position has a given run id and digest; it is committed and pushed, so a truncation is caught by
any checkout holding a newer anchor than the ledger can satisfy. It moves only forward, and never
past an anchor that no longer holds, since advancing over a broken one would launder the
truncation it exposes.

ON THE SPINE. runs.ledger judges the chain and its anchor first, and plan refuses with a
PreconditionError rather than exiting, since a library never ends the process. Nothing is written
to contracts here: the anchor is planned as a source-apply/v1 spec for source:apply.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from command_outcome import announce
from library_errors import PreconditionError
from run_ledger import (
    ANCHOR,
    ENTRYPOINT,
    POLICY,
    SUBJECT,
    LedgerAnchor,
    LedgerReport,
    RunRecord,
    declared_anchor,
    declared_waivers,
    default_ledger,
    verify,
)
from signing import published_keys, registered_keys
from spine import decide, enforce, evaluate, halted, reasons, refusal_code

ROOT = Path(__file__).resolve().parent.parent
COMMAND = "ledger:anchor"
TRIPLE = "'" * 3
USAGE = "usage: mise run run ledger:anchor <spec.toml under .artifacts>"


def _toml(anchor: LedgerAnchor) -> str:
    return (
        "# contracts/ledger-anchor.toml\n"
        "# ledger-anchor/v1 (D.293), written only by ledger:anchor.\n"
        "# The run ledger's record at this position has this run id and digest.\n"
        "# It never moves backwards, nor past an anchor that no longer holds.\n"
        f'contract = "{anchor.contract}"\n'
        f'ledger = "{anchor.ledger}"\n'
        f"position = {anchor.position}\n"
        f'run_id = "{anchor.run_id}"\n'
        f'sha256 = "{anchor.sha256}"\n'
    )


def _refused(message: str) -> PreconditionError:
    remedy = "Run runs:verify, and restore the ledger before anchoring it."
    return PreconditionError(message, remediation=remedy, tool="run_ledger")


def plan(root: Path, ledger: Path) -> str:
    """The spec moving the anchor to the ledger's newest record, after every check has held."""
    current = declared_anchor(root)
    if current is not None and current.ledger != str(ledger):
        raise _refused(f"the anchor names {current.ledger}, not {ledger}; nothing is anchored")
    report = verify(ledger, anchor=current)
    if not report.intact:
        raise _refused(f"the ledger breaks at record {report.broken_at}; nothing is anchored")
    if report.anchor_broken:
        raise _refused("the anchor no longer holds; advancing it would hide a truncation")
    lines = [line for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        raise _refused(f"{ledger} holds no record to anchor")
    head = RunRecord.model_validate_json(lines[-1])
    anchor = LedgerAnchor(
        ledger=str(ledger), position=len(lines), run_id=head.run_id, sha256=head.sha256
    )
    text = _toml(anchor)
    target = root / ANCHOR
    path = ANCHOR.as_posix()
    if target.exists():
        old = target.read_text(encoding="utf-8")
        body = f'op = "replace"\npath = "{path}"\n'
        body += f"anchor = {TRIPLE}\n{old}{TRIPLE}\nreplacement = {TRIPLE}\n{text}{TRIPLE}\n"
    else:
        body = f'op = "create"\npath = "{path}"\ncontent = {TRIPLE}\n{text}{TRIPLE}\n'
    return f'contract = "source-apply/v1"\n\n[[operations]]\n{body}'


def _verified(ledger: Path, anchor: LedgerAnchor | None) -> LedgerReport:
    """The ledger verified with its keys, waivers and anchor, as runs:verify verifies it."""
    keys, waivers, lifecycle = registered_keys(ROOT), declared_waivers(ROOT), published_keys(ROOT)
    return verify(ledger, keys, waivers, lifecycle, anchor=anchor)


def main(argv: Sequence[str] | None = None) -> int:
    """ledger:anchor <spec> -- judged by runs.ledger, then the anchor's move is planned."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1 or Path(args[0]).parts[:1] != (".artifacts",):
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, USAGE)
        return enforce(announce(COMMAND, stopped, "usage_invalid", USAGE, {}))
    ledger = default_ledger()
    report = _verified(ledger, declared_anchor(ROOT))
    data: dict[str, object] = report.model_dump(mode="json")
    found = evaluate(report, SUBJECT, POLICY, ENTRYPOINT)
    decision = decide(found)
    if decision.action != "proceed":
        code = refusal_code(decision, "anchor_refused")
        return enforce(announce(COMMAND, decision, code, reasons(found), data))
    try:
        text = plan(ROOT, ledger)
    except PreconditionError as refused:
        stopped = halted(SUBJECT, ENTRYPOINT, POLICY, str(refused))
        return enforce(announce(COMMAND, stopped, "anchor_refused", str(refused), data))
    target = ROOT / args[0]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    message = f"planned the ledger anchor into {args[0]}; apply it with source:apply {args[0]}"
    return enforce(announce(COMMAND, decision, "anchor_planned", message, data))


if __name__ == "__main__":
    from command_outcome import boundary

    sys.exit(boundary(__file__, main))
