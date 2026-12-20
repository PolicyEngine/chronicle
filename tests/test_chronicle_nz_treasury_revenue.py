"""Treasury Budget 2026 Vote Revenue appropriations and publisher-cell lineage."""

from dataclasses import replace
from functools import cache
from pathlib import Path

import openpyxl
import pytest

from chronicle.bundle import _dimension_label_reports, build_bundle_coverage
from chronicle.consumer_contract import (
    consumer_fact_rows,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.source_package import (
    SOURCE_PACKAGE_ALIASES,
    load_source_package,
    validate_source_package,
)
from chronicle.sources import build_source_cell_key, validate_source_cells
from chronicle.sources.rows import build_source_row_key, validate_source_rows
from chronicle.sources.specs import resolve_source_record

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = Path("treasury/estimates_of_appropriations_2026_27_revenue")
PACKAGE = ROOT / "packages" / DIRECTORY
SHARED = "treasury-estimates-of-appropriations-2026-27"
ALIAS = f"{SHARED}-revenue"
WORKBOOK = "b26-expenditure-data.xlsx"
SHA256 = "3fc6bba178c78c4a4b259c920a6f55307ec95a547353f340086c86fc2a26f5a0"

# Physical Raw Data worksheet rows in order of the three publisher years.
YEARS = {
    2025: ("Actuals", "observation"),
    2026: ("Estimated Actual", "source_projection"),
    2027: ("Main Estimates", "source_projection"),
}
APPROPRIATIONS = {
    427: ("Child Support Payments", (1493, 1502, 1511)),
    428: ("Family Tax Credit", (1494, 1503, 1512)),
    8761: ("In-Work Tax Credit", (1497, 1505, 1514)),
    9118: ("KiwiSaver: Interest", (1498, 1506, 1515)),
    12196: ("Best Start Tax Credit", (1500, 1509, 1518)),
    3377: ("Minimum Family Tax Credit", (1496, 1504, 1513)),
    13907: ("FamilyBoost Tax Credit", (1501, 1510, 1519)),
    11062: ("Paid Parental Leave Payments", (1499, 1508, 1517)),
    10078: (
        "KiwiSaver: Tax Credit, Contribution and Residual Entitlement",
        (1495, 1507, 1516),
    ),
    12717: ("KiwiSaver: Employee and Employer Contributions", (1554, 1562, 1571)),
}


@cache
def _package():
    return load_source_package(PACKAGE)


@cache
def _rows():
    return _package().build_source_rows(2026)


@cache
def _cells():
    return _package().build_source_cells(2026, source_rows=_rows())


@cache
def _facts():
    return _package().build_facts(2026, cells=_cells(), source_rows=_rows())


def test_vote_revenue_validation_and_shared_workbook():
    assert SOURCE_PACKAGE_ALIASES[ALIAS] == DIRECTORY
    assert _package().package_id == ALIAS
    assert (
        _package().artifact.resource_directory
        == load_source_package(SHARED).artifact.resource_directory
    )
    report = validate_source_package(PACKAGE, year=2026)
    assert report.valid and not report.warnings, report.to_dict()
    assert report.counts["record_set_count"] == 6
    assert report.counts["source_record_count"] == 30
    assert len(_rows()) == 6451
    assert len(_cells()) == 17 * 31
    assert validate_source_rows(_rows()).valid
    assert validate_source_cells(_cells()).valid
    assert validate_facts(_facts()).valid
    assert validate_consumer_fact_contract(_facts()).valid
    for fact in _facts():
        assert fact.source.source_sha256 == SHA256
        assert (
            fact.source.url
            == f"https://www.budget.govt.nz/budget/excel/data/{WORKBOOK}"
        )
        assert fact.source.raw_r2_uri == (
            f"r2://ledger-raw/raw/nz/treasury/{SHARED}/2026/{SHA256}/{WORKBOOK}"
        )
    exported = consumer_fact_rows(_facts())
    assert _dimension_label_reports(ALIAS, exported) == ([], [])
    coverage = build_bundle_coverage(exported)
    assert coverage["counts"]["by_period"] == {
        "fiscal_year:2024": 10,
        "fiscal_year:2025": 10,
        "fiscal_year:2026": 10,
    }
    assert coverage["duplicates"] == {
        "aggregate_fact_keys": [],
        "semantic_fact_keys": [],
    }


def test_vote_revenue_every_fact_matches_one_physical_amount_and_scope():
    path = ROOT / "db" / _package().artifact.resource_directory / WORKBOOK
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = dict(enumerate(workbook["Raw Data"].values, start=1))
    finally:
        workbook.close()
    # Verify completeness and worksheet order independently of the pinned rows.
    assert _package().artifact.selected_rows == tuple(
        {"Vote": row[1], "App ID": row[2], "Year": row[11], "Amount Type": row[12]}
        for row in sheet.values()
        if row[1] == "Revenue"
        and row[11] in YEARS
        and (row[7] == "Benefits or Related Expenses" or row[2] == 12717)
    )
    physical_rows = {row.row_number: row for row in _rows()}
    cells = {cell.address: cell for cell in _cells()}
    specs = {
        spec.source_record_id: spec
        for spec in _package().build_source_record_specs(2026)
    }
    facts = {
        (fact.layout.groupby_value_label, fact.period.value): fact for fact in _facts()
    }
    assert len(facts) == len(_facts()) == 30
    for app_id, (name, numbers) in APPROPRIATIONS.items():
        for year, number in zip(YEARS, numbers, strict=True):
            amount_type, assertion = YEARS[year]
            row = sheet[number]
            assert (row[1], row[2], row[4]) == ("Revenue", app_id, name)
            assert row[11:13] == (year, amount_type)
            fact = facts[name, year - 1]
            spec = specs[fact.source_record_id]
            selector = spec.selector
            amount = cells[selector.address]
            virtual = amount.row_number
            assert selector.sheet_name == "Raw Data"
            assert selector.address == f"K{virtual}"
            assert selector.end_address is None
            assert spec.divisor_selector is None
            assert spec.round_to is None
            assert amount.raw_value == row[10]
            assert amount.note == f"source_line_number={number}"
            assert spec.value_scale == 1000
            assert fact.measure.unit == "nzd"
            assert fact.value == row[10] * 1000
            assert fact.source_row_keys == (
                build_source_row_key(physical_rows[number]),
            )
            assert build_source_cell_key(amount) in fact.source_cell_keys
            scope = cells[f"O{virtual}"]
            assert scope.raw_value == row[14]
            assert build_source_cell_key(scope) in fact.source_cell_keys

            if app_id == 12717:
                assert row[7] == "Non-Departmental Other Expenses"
                assert fact.entity.role == "contribution_paying_government"
                assert fact.domain == "government_expenditure"
                assert (
                    fact.measure.concept == "treasury.non_departmental_other_expenses"
                )
                dimension = "other_expense_component"
            else:
                assert row[7] == "Benefits or Related Expenses"
                assert fact.entity.role == "benefit_paying_government"
                assert fact.domain == "social_benefit_expenditure"
                assert fact.measure.concept == "treasury.benefits_or_related_expenses"
                dimension = "benefit_expense_component"
            assert fact.filters == {dimension: name, "amount_type": amount_type}
            assert fact.provenance_class == "administrative"
            assert (fact.geography.id, fact.geography.level) == ("NZ", "country")
            assert fact.entity.name == "government"
            assert fact.assertion == assertion
            assert fact.period.type == "fiscal_year"
            coverage = fact.period_coverage
            assert coverage.basis == "fiscal"
            assert coverage.source_period_label == str(year)
            assert coverage.start_date == f"{year - 1}-07-01"
            assert coverage.end_date == f"{year}-06-30"


def test_vote_revenue_guarded_headers_and_publisher_rows_reject_drift():
    for spec in _package().build_source_record_specs(2026):
        selector = spec.selector
        row = selector.address[1:]
        guards = {
            selector.expected_row_header_address: "row header",
            selector.expected_column_header_address: "column header",
            **{guard.address: guard.label for guard in selector.guard_cells},
        }
        assert set(guards) == {
            *(f"{col}1" for col in "BCEHKLMO"),
            *(f"{col}{row}" for col in "BCEHLMO"),
        }
        assert selector.expected_cell_type == "number"
        for address, label in guards.items():
            changed = [
                replace(cell, raw_value="changed") if cell.address == address else cell
                for cell in _cells()
            ]
            with pytest.raises(ValueError, match=label):
                resolve_source_record(changed, spec)
