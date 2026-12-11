"""Fidelity checks for the Census P60 poverty tables used by Poverty Explorer."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

import openpyxl
import pytest
import yaml
from openpyxl.utils import get_column_letter

from chronicle.core import AggregateFact
from chronicle.source_package import load_source_package
from chronicle.sources import census_p60_packages
from chronicle.sources.cells import build_source_cell_key

REPO = Path(__file__).resolve().parents[1]
BUILD_YEAR = 2023
AGE_BANDS = ("all", "under_18", "18_to_64", "65_and_over")
ELEMENT_DIMENSION = "census_cps_spm.element"
ESTIMATE = "estimate"
MOE = "margin_of_error"
POPULATION = "population"
BELOW_POVERTY = "people_below_poverty"
RATE = "poverty_rate"
PREVALENCE_COLUMNS = (
    (POPULATION, ESTIMATE, "count"),
    (BELOW_POVERTY, ESTIMATE, "count"),
    (BELOW_POVERTY, MOE, "count"),
    (RATE, ESTIMATE, "percent"),
    (RATE, MOE, "percent"),
)


@dataclass(frozen=True)
class Table:
    report: int
    year: int
    table: str
    kind: str
    filename: str
    sheet: str

    @property
    def alias(self) -> str:
        return f"census-p60-{self.report}-table-{self.table}-{self.kind}"

    @property
    def directory(self) -> Path:
        return REPO / "db/data/census" / f"p60_{self.report}_poverty_{self.year}"


TABLES = {
    (table.year, table.kind): table
    for table in (
        Table(280, 2022, "a1", "opm", "tableA1_pov_characteristics.xlsx", "Table 1"),
        Table(280, 2022, "b2", "spm", "tableB-2.xlsx", "TableB-2"),
        Table(280, 2022, "b7", "spm-elements", "tableB-7.xlsx", "TableB-7"),
        Table(283, 2023, "a1", "opm", "tableA1_pov_characteristics.xlsx", "Table 1"),
        Table(283, 2023, "b2", "spm", "tableB-2.xlsx", "TableB-2"),
        Table(283, 2023, "b7", "spm-elements", "tableB-7.xlsx", "TableB-7"),
        Table(287, 2024, "a1", "opm", "tableA1_pov_characteristics.xlsx", "Table 1"),
        Table(287, 2024, "b2", "spm", "tableB-2.xlsx", "TableB-2"),
        Table(287, 2024, "b7", "spm-elements", "tableB-7.xlsx", "TableB-7"),
        Table(290, 2025, "1", "opm", "table_1_opm_person.xlsx", "Table 1"),
        Table(290, 2025, "4", "spm", "table_4_spm_person.xlsx", "Table 4"),
        Table(
            290,
            2025,
            "6",
            "spm-elements",
            "table_6_spm_program_effect_counts.xlsx",
            "Table 6",
        ),
    )
}
REPORT_YEARS = (2022, 2023, 2024, 2025)
ELEMENT_ROWS = {
    2022: (7, *range(9, 25), *range(26, 31)),
    2023: (7, *range(9, 24), *range(25, 30)),
    2024: (7, *range(9, 24), *range(25, 30)),
    2025: (7, *range(9, 23), *range(24, 29)),
}


@dataclass(frozen=True)
class FactKey:
    concept: str
    age_band: str
    statistic: str
    element: str | None = None


@cache
def _worksheet(table: Table):
    workbook = openpyxl.load_workbook(table.directory / table.filename, data_only=True)
    try:
        return workbook[table.sheet]
    finally:
        workbook.close()


@cache
def _build(table: Table):
    package = load_source_package(table.alias)
    cells = package.build_source_cells(BUILD_YEAR)
    facts = package.build_facts(BUILD_YEAR, cells=cells)
    return package, cells, facts


def _facts(table: Table) -> dict[FactKey, AggregateFact]:
    facts = {}
    for fact in _build(table)[2]:
        filters = fact.filters
        key = FactKey(
            fact.measure.concept,
            filters["age_band"],
            filters["statistic"],
            filters.get(ELEMENT_DIMENSION),
        )
        assert key not in facts, key
        facts[key] = fact
    return facts


def _statistic_concept(estimate_concept: str, statistic: str) -> str:
    if statistic == MOE:
        return f"{estimate_concept}_margin_of_error"
    return estimate_concept


def _prevalence_cells(table: Table) -> dict[FactKey, tuple[str, str]]:
    if table.kind == "opm":
        # G:K covers the issue year for all four OPM workbooks.
        spans = tuple((row, 7) for row in (8, 21, 22, 23))
        measures = PREVALENCE_COLUMNS
    elif table.table == "b2":
        # ALL RACES is A7 and the issue year immediately follows it.
        spans = tuple((8, column) for column in (2, 7, 12, 17))
        measures = PREVALENCE_COLUMNS
    else:
        # Table 4 publishes a count below poverty and a rate in F:I.
        spans = tuple((row, 6) for row in (6, 11, 12, 13))
        measures = PREVALENCE_COLUMNS[1:]
    prefix = f"census_cps_{table.kind}"
    return {
        FactKey(_statistic_concept(f"{prefix}.{measure}", statistic), age, statistic): (
            f"{get_column_letter(column + offset)}{row}",
            unit,
        )
        for age, (row, column) in zip(AGE_BANDS, spans, strict=True)
        for offset, (measure, statistic, unit) in enumerate(measures)
    }


def _element_id(label: str) -> str:
    if label in {"............All people", "Number of people in SPM poverty"}:
        return "baseline"
    if label == "Child Tax Credit (refundable portion)":
        return "refundable_child_tax_credit"
    # The fixture uses independent workbook labels, including fused note numbers.
    unnumbered = re.sub(r"[2-5](?= |$)", "", label).replace("'", "")
    return re.sub(r"[^a-z]+", "_", unnumbered.lower()).strip("_")


def _element_cells(table: Table) -> dict[FactKey, tuple[str, str]]:
    sheet = _worksheet(table)
    if table.year == 2022:
        baseline, effect, unit = RATE, "element_effect_rate", "percent"
    else:
        baseline, effect, unit = BELOW_POVERTY, "element_effect", "count"
    return {
        FactKey(
            _statistic_concept(
                f"census_cps_spm.{baseline if row == 7 else effect}", statistic
            ),
            age,
            statistic,
            _element_id(sheet[f"A{row}"].value),
        ): (f"{column}{row}", unit)
        for row in ELEMENT_ROWS[table.year]
        for age, columns in zip(AGE_BANDS, ("BC", "DE", "FG", "HI"), strict=True)
        for statistic, column in zip((ESTIMATE, MOE), columns, strict=True)
    }


@pytest.mark.parametrize("table", TABLES.values(), ids=lambda table: table.alias)
def test_every_census_p60_fact_matches_its_publisher_cell(table):
    sheet = _worksheet(table)
    facts = _facts(table)
    candidates = (
        _element_cells(table)
        if table.kind == "spm-elements"
        else _prevalence_cells(table)
    )
    expected = {
        key: (address, unit)
        for key, (address, unit) in candidates.items()
        if sheet[address].value != "Z"
    }
    assert set(facts) == set(expected)
    cells_by_key = {build_source_cell_key(cell): cell for cell in _build(table)[1]}
    for key, (address, unit) in expected.items():
        fact = facts[key]
        value = sheet[address].value
        assert type(value) in (int, float), address
        assert fact.measure.unit == unit
        assert fact.measure.source_concept == key.concept
        assert fact.layout.measure_id == key.concept.rsplit(".", 1)[1]
        if key.statistic == MOE:
            notes = fact.measure.concept_evidence_notes
            assert notes and "must not be added across rows" in notes
        assert fact.value == (1_000 * value if unit == "count" else value)
        value_key, *_ = fact.source_cell_keys
        value_cell = cells_by_key[value_key]
        assert (value_cell.sheet_name, value_cell.address) == (table.sheet, address)
        assert value_cell.raw_value == value
        assert (fact.period.type, fact.period.value) == ("calendar_year", table.year)
        assert "March of the following year" in fact.period_coverage.notes
        assert fact.geography.id == "0100000US"
        assert fact.assertion == "observation"


@pytest.mark.parametrize("year", REPORT_YEARS)
def test_spm_element_baselines_have_separate_record_sets(year):
    table = TABLES[year, "spm-elements"]
    prefix = f"census_cps_asec.p60_{table.report}.table_{table.table}"
    specs = {
        spec.record_set_id: spec
        for spec in _build(table)[0].build_source_record_set_specs(BUILD_YEAR)
    }
    baseline_ids = {f"{prefix}.{age}.baseline" for age in AGE_BANDS}
    effect_ids = {f"{prefix}.{age}" for age in AGE_BANDS}
    if year == 2025:
        effect_ids.add(f"{prefix}.65_and_over.margin_of_error_only")
    assert set(specs) == baseline_ids | effect_ids
    for record_set_id in baseline_ids:
        spec = specs[record_set_id]
        (row,) = spec.rows
        assert row.row_number == 7
        assert row.value_id == "baseline"
        assert row.table_record_kind == "total"
        assert {measure.filters["statistic"] for measure in spec.measures} == {
            ESTIMATE,
            MOE,
        }
    for record_set_id in effect_ids:
        spec = specs[record_set_id]
        assert all(row.value_id != "baseline" for row in spec.rows)
        if year == 2022:
            assert "percentage points" in spec.period_coverage.notes


def test_spm_table_6_documents_publisher_labels_and_non_additivity():
    table = TABLES[2025, "spm-elements"]
    previous = TABLES[2024, "spm-elements"]
    label_290 = _worksheet(table)["A13"].value
    label_287 = _worksheet(previous)["A13"].value
    element = "refundable_child_tax_credit"
    key = FactKey("census_cps_spm.element_effect", "all", ESTIMATE, element)
    for report in (table, previous):
        assert _element_cells(report)[key] == ("B13", "count")
        assert _facts(report)[key].layout.groupby_value_id == element

    package = _build(table)[0]
    with (package.package_path / "source_package.yaml").open(encoding="utf-8") as file:
        payload = yaml.safe_load(file)
    assert all(part in payload["notes"] for part in (label_290, label_287, element))
    non_additivity = _worksheet(table)["A59"].value.split(". ", maxsplit=1)[1].strip()
    for spec in package.build_source_record_set_specs(BUILD_YEAR):
        notes = spec.period_coverage.notes
        assert all(part in notes for part in (label_290, label_287, non_additivity))


@pytest.mark.parametrize("year", REPORT_YEARS)
def test_spm_element_markers_omit_only_rounded_zero_cells(year):
    table = TABLES[year, "spm-elements"]
    sheet = _worksheet(table)
    candidates = _element_cells(table)
    marked = {
        address for address, _ in candidates.values() if sheet[address].value == "Z"
    }
    assert (
        marked
        == {
            2022: set(),
            2023: {"H16", "I16", "H21", "I21"},
            2024: set(),
            2025: {"H21"},
        }[year]
    )
    facts = _facts(table)
    for key, (address, _) in candidates.items():
        if address in marked:
            assert key not in facts
        elif sheet[address].value == 0:
            assert facts[key].value == 0


@pytest.mark.parametrize("table", TABLES.values(), ids=lambda table: table.alias)
def test_census_p60_manifest_verifies_the_stored_workbook(table):
    package, _, facts = _build(table)
    manifest = yaml.safe_load(
        (table.directory / f"manifest_{table.table}.yaml").read_text("utf-8")
    )
    assert package.artifact.artifact_year == table.year
    assert set(manifest["files"]) == {table.year}
    entry = manifest["files"][table.year]
    raw = (table.directory / table.filename).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    assert entry["filename"] == table.filename
    assert entry["sha256"] == digest
    assert entry["size_bytes"] == len(raw)
    assert entry["source_url"] in entry["source_urls"]
    assert entry["source_url"].endswith(f"/p60/{table.report}/{table.filename}")
    assert {fact.source.source_sha256 for fact in facts} == {digest}


@pytest.mark.parametrize(
    ("year", "kind", "age", "address", "published"),
    [
        (2025, "opm", "all", "J8", 10.2),
        (2025, "opm", "under_18", "J21", 13.4),
        (2025, "opm", "65_and_over", "J23", 9.8),
        (2025, "spm", "all", "H6", 13.1),
        (2025, "spm", "under_18", "H11", 13.4),
        (2025, "spm", "65_and_over", "H13", 15.4),
        (2024, "opm", "all", "J8", 10.6),
        (2024, "opm", "under_18", "J21", 14.3),
        (2024, "spm", "all", "E8", 12.9),
        (2023, "opm", "all", "J8", 11.1),
        (2023, "spm", "all", "E8", 12.9),
        (2022, "opm", "all", "J8", 11.5),
        (2022, "spm", "all", "E8", 12.4),
    ],
)
def test_povcalc_published_poverty_rates(year, kind, age, address, published):
    table = TABLES[year, kind]
    key = FactKey(f"census_cps_{kind}.poverty_rate", age, ESTIMATE)
    fact = _facts(table)[key]
    assert _prevalence_cells(table)[key] == (address, "percent")
    assert fact.value == published


@pytest.mark.parametrize(
    ("year", "element", "address", "published_thousands"),
    [
        (2025, "social_security", "B9", -28_830),
        (2025, "snap", "B12", -3_116),
        (2024, "social_security", "B9", -28_700),
        (2023, "social_security", "B9", -27_620),
        (2023, "refundable_tax_credits", "B10", -6_388),
        (2023, "housing_subsidies", "B12", -2_758),
        (2023, "medical_expenses", "B29", 7_365),
    ],
)
def test_povcalc_published_spm_element_effects(
    year, element, address, published_thousands
):
    table = TABLES[year, "spm-elements"]
    key = FactKey("census_cps_spm.element_effect", "all", ESTIMATE, element)
    fact = _facts(table)[key]
    assert _element_cells(table)[key] == (address, "count")
    assert fact.value == 1_000 * published_thousands


@pytest.mark.parametrize(
    ("year", "kind", "address", "changed_value"),
    [
        (2022, "spm-elements", "A2", "Effect of individual elements in thousands"),
        (2022, "spm-elements", "A3", "Margins of error in thousands"),
        (2023, "spm-elements", "A16", "Child support paid"),
        (2023, "spm-elements", "A56", "Z means an exact zero."),
        (2024, "spm", "A7", "WHITE ALONE"),
        (2024, "spm", "A8", 2024),
        (2024, "spm", "H5", "Above Poverty"),
        (2024, "spm", "F6", "Confidence interval"),
        (2024, "spm", "A248", "Margins of error use a 95 percent confidence interval."),
        (2024, "spm-elements", "A13", "Child Tax Credit (refundable portion)"),
        (2025, "opm", "G4", 2024),
        (2025, "opm", "A55", "* An estimate is preliminary."),
        (2025, "opm", "A57", "2024 estimates are from the preceding report."),
        (2025, "spm", "F4", "SPM 2024"),
        (2025, "spm-elements", "A13", "Refundable Child Tax Credit"),
        (2025, "spm-elements", "A59", "Note: Details may not sum to totals."),
    ],
)
def test_census_p60_selectors_reject_changed_guards(year, kind, address, changed_value):
    package, cells, _ = _build(TABLES[year, kind])
    changed = [
        replace(cell, raw_value=changed_value, display_value=str(changed_value))
        if cell.address == address
        else cell
        for cell in cells
    ]
    assert changed != cells
    with pytest.raises(ValueError, match="expected"):
        package.build_facts(BUILD_YEAR, cells=changed)


def test_census_p60_builder_pins_the_literal_footnoted_year(monkeypatch):
    table = TABLES[2024, "spm"]
    definition = next(
        entry for entry in census_p60_packages.TABLES if entry.alias == table.alias
    )
    workbook = openpyxl.load_workbook(table.directory / table.filename, data_only=True)
    year_cell = workbook[table.sheet]["A8"]
    assert year_cell.value == "20243"
    year_cell.value = 20243
    monkeypatch.setattr(
        census_p60_packages, "load_workbook", lambda *_args, **_kwargs: workbook
    )
    with pytest.raises(ValueError, match=r"A8: expected '20243', got 20243"):
        census_p60_packages.build_census_p60_package(REPO, table=definition)
