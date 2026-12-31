# tests/test_dashboard.py
"""Dashboard queries are saved, parameterized SQL over report_published alone (D.3, BI-001).

contracts/dashboard-datasets.toml declares how every dataset reads: report_published only,
saved SQL, explicit columns, the date and county parameters, and batch_id and model_version
shown. Each saved query is held to that declaration here, so a dataset that reads another
table, selects *, drops a parameter or hides the batch or the model is refused before merge.
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import Field

from contract_base import Reading
from dashboard_datasets import observe
from nonvacuous import nonempty
from prosumers_pipeline.gold.report import REPORT_COLUMNS

ROOT = Path(__file__).resolve().parent.parent
QUERIES = ROOT / "src" / "prosumers_pipeline" / "dashboard" / "queries"
DASHBOARD = QUERIES.parent / "prosumers_dashboard.lvdash.json"
ITEM = re.compile(r"^(?P<column>[a-z_]+)(?:\s+as\s+(?P<alias>[a-z_]+))?$")
SOURCE = re.compile(r"\b(?:from|join)\s+([a-z_.`]+)")


def _statement(path: Path) -> str:
    """The query's SQL on one line, lowercased, its comment lines left out."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return " ".join(line for line in lines if not line.strip().startswith("--")).lower()


def test_every_dataset_reads_only_report_published_with_explicit_columns() -> None:
    """Each saved query reads report_published, names its columns and shows batch and model."""
    declared = observe(ROOT)
    assert declared.reads == "REPORT_PUBLISHED_ONLY", declared
    assert declared.columns == "EXPLICIT", declared
    for query in nonempty(sorted(QUERIES.glob("*.sql"))):
        sql = _statement(query)
        assert SOURCE.findall(sql) == ["report_published"], (query.name, SOURCE.findall(sql))
        listed = sql.split("select", 1)[1].split(" from ", 1)[0]
        shown: set[str] = set()
        for item in nonempty(listed.split(",")):
            found = ITEM.match(item.strip())
            assert found is not None, (query.name, item)
            assert found["column"] in REPORT_COLUMNS, (query.name, found["column"])
            shown.add(found["alias"] or found["column"])
        assert set(declared.shows) <= shown, (query.name, shown)
        for parameter in nonempty(declared.parameters):
            assert f":{parameter}" in sql, (query.name, parameter)


def test_the_dashboard_declares_its_six_named_charts() -> None:
    """D.4: the declared chart count is the six named charts, each with its own saved query."""
    named = (
        "actual_vs_forecast",
        "energy_vs_price",
        "forecast_error",
        "gas_prices",
        "publication",
        "row_status",
    )
    declared = observe(ROOT)
    saved = tuple(sorted(query.stem for query in QUERIES.glob("*.sql")))
    assert declared.charts == len(named), declared
    assert saved == named, saved


class _Choice(Reading):
    value: str


class _Values(Reading):
    data_type: str = Field(alias="dataType")
    values: tuple[_Choice, ...]


class _Default(Reading):
    values: _Values


class _Parameter(Reading):
    keyword: str
    data_type: str = Field(alias="dataType")
    default: _Default = Field(alias="defaultSelection")


class _Dataset(Reading):
    name: str
    parameters: tuple[_Parameter, ...] = ()


class _Source(Reading):
    dataset: str = Field(alias="datasetName")


class _Query(Reading):
    name: str
    query: _Source


class _Binding(Reading):
    parameter: str = Field(alias="parameterName")
    query: str = Field(alias="queryName")


class _Encodings(Reading):
    bound: tuple[_Binding, ...] = Field(default=(), alias="fields")


class _Spec(Reading):
    widget_type: str = Field(alias="widgetType")
    encodings: _Encodings = _Encodings()


class _Widget(Reading):
    queries: tuple[_Query, ...] = ()
    spec: _Spec


class _Placed(Reading):
    widget: _Widget


class _Page(Reading):
    layout: tuple[_Placed, ...]


class _Definition(Reading):
    datasets: tuple[_Dataset, ...]
    pages: tuple[_Page, ...]


def _definition() -> _Definition:
    """The dashboard as the bundle deploys it, read through its typed shape."""
    return _Definition.model_validate_json(DASHBOARD.read_text(encoding="utf-8"))


def _bound(definition: _Definition) -> dict[str, set[str]]:
    """Each parameter keyword a filter widget binds, with the datasets it binds it in."""
    bound: dict[str, set[str]] = {}
    for page in nonempty(definition.pages):
        for placed in nonempty(page.layout):
            widget = placed.widget
            if not widget.spec.widget_type.startswith("filter-"):
                continue
            datasets = {query.name: query.query.dataset for query in widget.queries}
            for binding in nonempty(widget.spec.encodings.bound):
                bound.setdefault(binding.parameter, set()).add(datasets[binding.query])
    return bound


def test_every_dataset_declares_a_shared_parameter_alike() -> None:
    """D.66: a keyword several datasets share has one type and one default in every one."""
    seen: dict[str, str] = {}
    for dataset in nonempty(_definition().datasets):
        for parameter in nonempty(dataset.parameters):
            declared = f"{parameter.data_type} {parameter.default.model_dump_json()}"
            first = seen.setdefault(parameter.keyword, declared)
            assert declared == first, (dataset.name, parameter.keyword)
    assert "county" in seen, seen


def test_one_filter_drives_county_in_every_dataset() -> None:
    """D.66: a parameter with no default value is bound by a filter in each dataset declaring it."""
    definition = _definition()
    bound = _bound(definition)
    for dataset in nonempty(definition.datasets):
        for parameter in nonempty(dataset.parameters):
            if parameter.default.values.values:
                continue
            within = bound.get(parameter.keyword, set())
            assert dataset.name in within, (dataset.name, parameter.keyword)
    assert "county" in bound, bound


# F.288: a single-value parameter whose default holds no value is left unselected, and every
# chart on the dashboard then fails with "Conflicting selections for parameter". Databricks
# handles "All" for a single-value parameter with a sentinel value, so county defaults to All.
CHOSEN = '"values": [\n                {\n                  "value": "All"\n                }'


def _unselected(definition: _Definition) -> list[tuple[str, str]]:
    """Each dataset parameter whose declared default does not hold exactly one value."""
    return [
        (dataset.name, parameter.keyword)
        for dataset in definition.datasets
        for parameter in dataset.parameters
        if len(parameter.default.values.values) != 1
    ]


def test_every_parameter_defaults_to_exactly_one_value() -> None:
    """F.288: every parameter's default holds one value, so each chart renders before a choice."""
    definition = _definition()
    declared = [one for dataset in definition.datasets for one in dataset.parameters]
    assert len(nonempty(declared)) == 12, declared
    assert _unselected(definition) == [], _unselected(definition)


def test_a_parameter_with_an_empty_default_is_refused() -> None:
    """F.288: the empty county default every chart failed on is named in every dataset."""
    text = DASHBOARD.read_text(encoding="utf-8")
    assert text.count(CHOSEN) == 6, text.count(CHOSEN)
    emptied = text.replace(CHOSEN + "\n              ]", '"values": []')
    definition = _Definition.model_validate_json(emptied)
    named = {dataset for dataset, keyword in _unselected(definition) if keyword == "county"}
    assert named == {dataset.name for dataset in nonempty(definition.datasets)}, named
