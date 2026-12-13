# tests/test_filter_binding.py
"""F.217: verify sees the row filter report_published actually has.

D.12 protects the county tables with a catalog ABAC policy. information_schema.row_filters
never lists a filter a policy derives; SHOW EFFECTIVE POLICIES lists the policies in effect on
a table, inherited ones included, so the binding is judged over both.
"""

from __future__ import annotations

from prosumers_pipeline.gold.report import binding_holds, effective_policy_types


def test_an_abac_policy_in_effect_binds_report_published() -> None:
    """A row filter policy in effect binds the table though it has no filter of its own."""
    shown: list[dict[str, object]] = [
        {"Policy Name": "county_readers", "Policy Type": "ROW_FILTER"},
    ]
    assert binding_holds(0, effective_policy_types(shown))


def test_an_unprotected_report_published_is_refused() -> None:
    """No filter of its own and no row filter policy in effect: the table is not bound."""
    shown: list[dict[str, object]] = [{"Policy Name": "masks", "Policy Type": "COLUMN_MASK"}]
    assert not binding_holds(0, effective_policy_types(shown))
    assert not binding_holds(0, ())


def test_a_filter_of_its_own_still_binds() -> None:
    """The table-level binding keeps counting, so the older secured tables still pass."""
    assert binding_holds(1, ())
