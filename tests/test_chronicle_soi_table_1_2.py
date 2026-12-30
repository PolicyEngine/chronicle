"""Check Table 1.2 selectors against the IRS workbook's merged headings."""

from pathlib import Path

import pytest
import xlrd

from chronicle.source_package import load_source_package

DATA = Path(__file__).resolve().parents[1] / "db/data/irs_soi/table_1_2"
HEADINGS = {
    "return_count": "Number\nof\nreturns",
    "adjusted_gross_income": "Adjusted\ngross income\nless\ndeficit",
    "total_itemized_deductions_amount": "Total itemized deductions",
    "standard_deduction_amount": "Standard deduction",
    "taxable_income_amount": "Taxable income",
    "income_tax_after_credits_amount": "Income tax after credits",
    "total_income_tax_amount": "Total income tax",
}


@pytest.mark.parametrize("year", [2021, 2022, 2023])
def test_all_returns_columns_match_workbook_headings(year):
    workbook = xlrd.open_workbook(
        DATA / f"{year % 100}in12ms.xls", formatting_info=True
    )
    sheet = workbook.sheet_by_name("TBL12")
    package = load_source_package("soi-table-1-2")
    (spec,) = package.build_source_record_set_specs(year)
    (row,) = spec.rows
    assert row.filters["filing_status"] == "all"
    assert {measure.measure_id for measure in spec.measures} == HEADINGS.keys()
    for measure in spec.measures:
        column = ord(measure.column) - ord("A")
        # xlrd merge bounds are zero-based and half-open. Row 3 names the
        # filing status, row 4 the item and row 5 the count or amount.
        (status,) = (
            left
            for top, _, left, right in sheet.merged_cells
            if top == 2 and left <= column < right
        )
        assert sheet.cell_value(2, status) == "All returns"
        item = column
        if measure.measure_id.endswith("_amount"):
            assert sheet.cell_value(4, column) == "Amount"
            (item,) = (
                left
                for top, _, left, right in sheet.merged_cells
                if top == 3 and left <= column < right
            )
        assert sheet.cell_value(3, item) == HEADINGS[measure.measure_id]
