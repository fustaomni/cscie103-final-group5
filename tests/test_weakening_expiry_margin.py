# tests/test_weakening_expiry_margin.py
"""F.292: an exception a range relies on must last past today (UTC), or the gate refuses it.

#753 relied on an exception that lapsed at the end of 2026-12-31. Its pre-push gate ran before
UTC midnight and passed; CI's gate ran minutes after and refused. Both read the UTC date. The
margin makes the earlier gate refuse too, so the exception is renewed before CI judges it.
"""

from __future__ import annotations

from datetime import date

import weakening
from weakening import RangeWeakening, Weakening, WeakeningException

POLICY = weakening.ROOT / weakening.POLICY_DIR
TODAY = date(2026, 12, 31)
FIXTURE = "tests/fixtures/bundle-resolved-fixture-target.json"


def _judged(expires: date) -> tuple[str, str]:
    """The action and reasons runs.test_weakening gives one changed fixture and its exception."""
    observed = RangeWeakening(
        base="base",
        head="head",
        today=TODAY,
        policy_ref="base",
        found=(Weakening(kind="changed_fixture", target=FIXTURE),),
        exceptions=(
            WeakeningException(
                kind="changed_fixture",
                target=FIXTURE,
                reason="the fixture is captured again by fixtures:update",
                step="F.292",
                expires=expires,
            ),
        ),
    )
    decision, why = weakening.judge(observed, policy=POLICY)
    return decision.action, why


def test_an_exception_lapsing_today_is_refused_before_ci_judges_it() -> None:
    """F.292: an exception in force today but not tomorrow is refused, named as expiring."""
    action, why = _judged(TODAY)
    assert action != "proceed", why
    assert "ERR_TEST_EXCEPTION_EXPIRING" in why, why
    assert "ERR_TEST_EXCEPTION_EXPIRED" not in why, why
    action, why = _judged(date(2026, 12, 30))
    assert action != "proceed", why
    assert "ERR_TEST_EXCEPTION_EXPIRED" in why, why
    assert "ERR_TEST_EXCEPTION_EXPIRING" not in why, why


def test_an_exception_lasting_past_today_is_kept() -> None:
    """F.292: an exception still in force tomorrow keeps the range."""
    action, why = _judged(date(2027, 1, 1))
    assert action == "proceed", why
