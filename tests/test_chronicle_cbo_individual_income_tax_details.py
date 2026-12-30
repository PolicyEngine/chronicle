"""``cbo-individual-income-tax-details-2026-02`` against CBO's own workbook.

The package reads three lines of the sheet "3.Individual Income Tax Details":
taxable Social Security benefits, the earned income tax credit and the child tax
credit with the credit for other dependents. These tests find each line and year
in the workbook with openpyxl, without Chronicle's selectors.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from chronicle.consumer_contract import consumer_fact_rows
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package, validate_source_package
from chronicle.sources.cells import validate_source_cells

PACKAGE = "cbo-individual-income-tax-details-2026-02"
CSV_PACKAGE = "cbo-revenue-projections-income-by-source-2026-02"
WORKBOOK = (
    Path(__file__).resolve().parents[1]
    / "db/data/cbo/individual_income_tax_details_2026_02/51138-2026-02-Revenue.xlsx"
)
SHEET = "3.Individual Income Tax Details"
YEARS = range(2023, 2037)
# Value id -> CBO's row label, with its footnote letter. Each prefix is the part
# of the source record id that follows the year.
LINES = {
    "taxable_social_security_benefits": (
        "income_by_source",
        "Taxable Social Security benefits",
    ),
    "earned_income_tax_credit": ("tax_credits", "Earned income tax credito"),
    "child_tax_credit_and_credit_for_other_dependents": (
        "tax_credits",
        "Child tax credit/credit for other dependentso",
    ),
}


@pytest.fixture(scope="module")
def printed():
    """CBO's printed value, in billions, by value id and calendar year."""
    sheet = openpyxl.load_workbook(WORKBOOK, data_only=True)[SHEET]
    assert sheet["A6"].value == "Billions of dollars"
    assert sheet["A9"].value == "Calendar year"
    columns = {cell.value: cell.column for cell in sheet[9]}
    rows: dict[str, list[int]] = {}
    for (cell,) in sheet.iter_rows(max_col=1):
        if isinstance(cell.value, str):
            rows.setdefault(cell.value.strip(), []).append(cell.row)
    values = {}
    for value_id, (_, label) in LINES.items():
        (row,) = rows[label]
        for year in YEARS:
            values[value_id, year] = sheet.cell(row, columns[year]).value
    return values


@pytest.mark.parametrize("year", YEARS)
def test_each_fact_is_its_workbook_cell(printed, year):
    package = load_source_package(PACKAGE)
    cells = package.build_source_cells(year)
    facts = package.build_facts(year, cells=cells)

    assert validate_source_package(PACKAGE, year=year).valid
    assert validate_source_cells(cells).valid
    assert validate_facts(facts).valid
    assert [fact.layout.groupby_value_id for fact in facts] == list(LINES)
    for fact in facts:
        value_id = fact.layout.groupby_value_id
        group, _ = LINES[value_id]
        billions = Decimal(repr(printed[value_id, year]))
        assert Decimal(repr(fact.value)) == billions * 10**9
        assert fact.source_record_id == (
            f"cbo.revenue_projection.ty{year}.{group}.{value_id}.projected_amount"
        )
        assert fact.measure.concept == f"cbo.{value_id}_projection"
        assert fact.measure.unit == "usd"
        assert (fact.period.type, fact.period.value) == ("tax_year", year)
        assert fact.assertion == "source_projection"
        assert fact.provenance_class == "model_output"
        assert not fact.constraints


def test_the_credits_say_that_they_include_the_part_paid_out():
    """Footnote o applies to both credits, and only to them."""
    package = load_source_package(PACKAGE)
    for fact in package.build_facts(2024):
        both_parts = "outlay portion" in fact.measure.concept_evidence_notes
        assert both_parts == (fact.layout.groupby_dimension == "cbo.tax_credit")


def test_no_line_or_key_is_in_the_csv_package():
    rows = consumer_fact_rows(load_source_package(PACKAGE).build_facts(2024))
    others = consumer_fact_rows(load_source_package(CSV_PACKAGE).build_facts(2024))

    assert len(rows) == 3
    assert len(others) == 6
    for key in ("aggregate_fact_key", "semantic_fact_key"):
        assert len({row[key] for row in (*rows, *others)}) == 9
    assert not (
        {row["observed_measure"]["source_concept"] for row in rows}
        & {row["observed_measure"]["source_concept"] for row in others}
    )


@pytest.mark.parametrize("year", [2022, 2037])
def test_a_year_that_is_not_projected_refuses(year):
    """2022 is CBO's "Actual" column, and the sheet ends at 2036."""
    with pytest.raises(ValueError, match=f"No source artifact for year {year}"):
        load_source_package(PACKAGE).build_facts(year)


@pytest.mark.parametrize(
    ("address", "text"),
    [
        ("A18", "Taxable pensions and annuities and IRA distributions"),
        ("A75", "Child tax credit/credit for other dependentso"),
        ("A6", "Millions of dollars"),
        ("A105", "o. Excludes the outlay portion of the credit."),
        ("E9", 2025),
    ],
)
def test_a_changed_label_or_heading_stops_the_build(address, text):
    package = load_source_package(PACKAGE)
    cells = [
        replace(cell, raw_value=text, display_value=str(text))
        if cell.address == address
        else cell
        for cell in package.build_source_cells(2024)
    ]
    with pytest.raises(ValueError, match="expected"):
        package.build_facts(2024, cells=cells)
