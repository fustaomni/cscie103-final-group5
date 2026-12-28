# tests/test_dashboard_definition.py
"""F.181: the prod dashboard is a bundle resource whose datasets are the saved SQL, line for line.

The definition is committed beside the queries it shows. A dataset edited in the dashboard
alone, or a saved query changed without its dataset, is a second copy that drifts, so this
proof compares the two and fails on any difference.
"""

from pathlib import Path

from pydantic import Field

from contract_base import Reading

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "src" / "prosumers_pipeline" / "dashboard"
DEFINITION = DASHBOARD / "prosumers_dashboard.lvdash.json"
CHARTS = 6


class _Dataset(Reading):
    name: str
    query_lines: tuple[str, ...] = Field(alias="queryLines")


class _Spec(Reading):
    widget_type: str = Field(alias="widgetType")


class _Widget(Reading):
    spec: _Spec


class _Placed(Reading):
    position: dict[str, int]
    widget: _Widget


class _Page(Reading):
    layout: tuple[_Placed, ...]


class _Definition(Reading):
    datasets: tuple[_Dataset, ...]
    pages: tuple[_Page, ...]


def _definition() -> _Definition:
    return _Definition.model_validate_json(DEFINITION.read_text(encoding="utf-8"))


def test_every_dashboard_dataset_is_its_saved_query() -> None:
    """F.181: each dataset is its saved SQL file line for line, and no saved query is left out."""
    shown = {one.name: "".join(one.query_lines).splitlines() for one in _definition().datasets}
    saved = {
        path.stem: path.read_text(encoding="utf-8").splitlines()
        for path in sorted((DASHBOARD / "queries").glob("*.sql"))
    }
    assert shown == saved, sorted(set(shown) ^ set(saved))


def test_the_dashboard_places_its_six_charts() -> None:
    """F.181: the definition places exactly the six charts BI-001 declares (D.4)."""
    placed = [widget for page in _definition().pages for widget in page.layout]
    charts = [one for one in placed if not one.widget.spec.widget_type.startswith("filter-")]
    assert len(charts) == CHARTS, placed
