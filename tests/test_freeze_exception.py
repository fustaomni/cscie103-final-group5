# tests/test_freeze_exception.py
"""After the freeze only a declared exception changes the release (F.24, GOV-004).

REAL OPA JUDGES EVERY PROOF: freeze-exception/v1 carries a release candidate and
runs.freeze_exception decides, so the contract is proven together with the rule.
"""

from __future__ import annotations

from datetime import date

import freeze_exception
from freeze_exception import FreezeException, FrozenRelease

TODAY = date(2026, 11, 28)
FROZEN = "sha256:" + "a" * 64
REBUILT = "sha256:" + "b" * 64
CHANGED = "scripts/hotfix.py"


def _allowed(expires: date) -> FreezeException:
    return FreezeException(path=CHANGED, reason="hotfix", step="F.24", expires=expires)


def _release(
    *, release: str = FROZEN, exceptions: tuple[FreezeException, ...] = ()
) -> FrozenRelease:
    return FrozenRelease(
        today=TODAY,
        changed=(CHANGED,),
        frozen_digest=FROZEN,
        release_digest=release,
        exceptions=exceptions,
    )


def _judged(observed: FrozenRelease) -> tuple[str, str]:
    decision, said = freeze_exception.judge(observed)
    return decision.action, said


def test_a_declared_change_in_the_frozen_artifact_proceeds() -> None:
    """F.24: the passing case, so each refusal below is the rule biting."""
    action, said = _judged(_release(exceptions=(_allowed(TODAY),)))
    assert action == "proceed", said


def test_a_change_after_the_freeze_without_an_exception_is_refused() -> None:
    """F.24: a path merged after the freeze that no exception names is refused."""
    action, said = _judged(_release())
    assert action != "proceed"
    assert f"{CHANGED} changed after the freeze and no exception declares it" in said


def test_an_expired_freeze_exception_is_refused() -> None:
    """F.24: an exception declares a change only until its expiry date."""
    action, said = _judged(_release(exceptions=(_allowed(date(2026, 11, 27)),)))
    assert action != "proceed"
    assert f"{CHANGED} is declared only by an exception that has expired" in said


def test_a_release_artifact_with_another_digest_is_refused() -> None:
    """F.24: a release whose digest is not the one built at the freeze is refused."""
    action, said = _judged(_release(release=REBUILT, exceptions=(_allowed(TODAY),)))
    assert action != "proceed"
    assert f"{REBUILT} is not the artifact built at the freeze, {FROZEN}" in said


def test_the_committed_freeze_exceptions_are_declared_as_data() -> None:
    """F.24: the committed exceptions file validates as freeze-exceptions/v1."""
    declared = freeze_exception.committed_exceptions()
    assert declared.contract == "freeze-exceptions/v1"
