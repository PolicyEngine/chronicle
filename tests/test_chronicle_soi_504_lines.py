"""Check the Publication 1304 cells and IRS lines of chronicle#504 and #346."""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest
import xlrd
from xlrd.formula import colname

from chronicle.consumer_contract import (
    build_semantic_fact_key,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package, validate_source_package
from chronicle.sources.cells import build_source_cell_key, validate_source_cells

DATA = Path(__file__).resolve().parents[1] / "db/data/irs_soi"
AGI = "us:statutes/26/62#adjusted_gross_income"
ALL_RETURNS = "all_individual_income_tax_returns"
ITEMIZED = "individual_income_tax_returns_with_itemized_deductions"
YEARS_14 = (2020, 2021, 2022, 2023)
YEARS_21 = (2021, 2022, 2023)
HT2 = {2022: "soi-historic-table-2", 2023: "soi-historic-table-2-2023"}

# The letters and numbers printed above the columns, in tax year order.
BUSINESS_COLUMNS = {
    "business_net_income_returns": (("T", 19), ("T", 19), ("AF", 31), ("AF", 31)),
    "business_net_income_amount": (("U", 20), ("U", 20), ("AG", 32), ("AG", 32)),
    "business_net_loss_returns": (("V", 21), ("V", 21), ("AH", 33), ("AH", 33)),
    "business_net_loss_amount": (("W", 22), ("W", 22), ("AI", 34), ("AI", 34)),
}
COLUMNS_14 = {
    "net_capital_loss_returns": (("AB", 27), ("AB", 27), ("AN", 39), ("AN", 39)),
    "net_capital_loss_amount": (("AC", 28), ("AC", 28), ("AO", 40), ("AO", 40)),
    "self_employed_retirement_plans_returns": (
        ("CX", 101),
        ("CZ", 103),
        ("DL", 115),
        ("DL", 115),
    ),
    "ira_deduction_returns": (("DF", 109), ("DH", 111), ("DT", 123), ("DT", 123)),
    "ira_deduction_amount": (("DG", 110), ("DI", 112), ("DU", 124), ("DU", 124)),
}
COLUMNS_21 = {
    "charitable_returns": (("CW", 100), ("DG", 110), ("DG", 110)),
    "charitable_amount": (("CX", 101), ("DH", 111), ("DH", 111)),
    "charitable_cash_returns": (("CY", 102), ("DI", 112), ("DI", 112)),
    "charitable_cash_amount": (("CZ", 103), ("DJ", 113), ("DJ", 113)),
    "charitable_noncash_returns": (("DA", 104), ("DK", 114), ("DK", 114)),
    "charitable_noncash_amount": (("DB", 105), ("DL", 115), ("DL", 115)),
}
ROWS_14 = (
    "all", "under_1", "1_to_5k", "5k_to_10k", "10k_to_15k", "15k_to_20k",
    "20k_to_25k", "25k_to_30k", "30k_to_40k", "40k_to_50k", "50k_to_75k",
    "75k_to_100k", "100k_to_200k", "200k_to_500k", "500k_to_1m", "1m_to_1_5m",
    "1_5m_to_2m", "2m_to_5m", "5m_to_10m", "10m_plus",
)  # fmt: skip
ROWS_21 = (
    "all", "under_5k", "5k_to_10k", "10k_to_15k", "15k_to_20k", "20k_to_25k",
    "25k_to_30k", "30k_to_35k", "35k_to_40k", "40k_to_45k", "45k_to_50k",
    "50k_to_55k", "55k_to_60k", "60k_to_75k", "75k_to_100k", "100k_to_200k",
    "200k_to_500k", "500k_to_1m", "1m_to_1_5m", "1_5m_to_2m", "2m_to_5m",
    "5m_to_10m", "10m_plus",
)  # fmt: skip
# One star means a small sample. Two mean combined data to avoid disclosure.
CAUTION = {
    2020: {"CX11", "CX12", "CX13", "CX14"},
    2021: {"CZ11", "CZ12", "CZ15"},
    2022: {"DL11", "DL12"},
    2023: {"DL11", "DL12", "DL13", "DL14"},
}


@cache
def _built(package_id, year):
    report = validate_source_package(package_id, year=year)
    assert report.valid, report.errors
    package = load_source_package(package_id)
    cells = package.build_source_cells(year)
    assert validate_source_cells(cells).valid
    facts = package.build_facts(year, cells=cells)
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    by_line = {(f.filters["income_range"], f.layout.measure_id): f for f in facts}
    assert len(by_line) == len(facts) == report.counts["source_record_count"]
    assert len({build_semantic_fact_key(f) for f in facts}) == len(facts)
    return by_line, {build_source_cell_key(c): c.address for c in cells}


def _headings(sheet, column, number_row):
    """Read the merged headings from their top left cells."""
    headings = []
    for row in range(2, number_row - 1):
        text = sheet.cell_value(row, column)
        for top, bottom, left, right in sheet.merged_cells:
            if top <= row < bottom and left <= column < right:
                text = sheet.cell_value(top, left)
                break
        text = " ".join(text.split())
        if text and text not in headings:
            headings.append(text)
    return tuple(headings)


def _check_column(sheet, year, facts, addresses, rows, mid, column, headings):
    letters, number = column
    number_row = 8 if sheet.name == "TBL14" else 9
    is_amount = mid.endswith("_amount")
    scale = 1000 if is_amount else 1
    kind = "Amount" if is_amount else "Number of returns"
    # Column B is numbered 1 in both tables.
    assert colname(number) == letters
    assert sheet.cell_value(number_row - 1, number) == number
    assert _headings(sheet, number, number_row) == (*headings, kind)
    assert "money amounts are in thousands of dollars" in sheet.cell_value(1, 0)
    marked = set()
    for row, band in enumerate(rows, number_row + 1):
        address = f"{letters}{row}"
        where = (year, mid, address)
        cell = sheet.cell(row - 1, number)
        assert cell.ctype == xlrd.XL_CELL_NUMBER, where
        assert cell.value == int(cell.value), where
        # The IRS can hide a disclosure mark in a numeric cell's format.
        fmt = sheet.book.xf_list[cell.xf_index].format_key
        pattern = sheet.book.format_map[fmt].format_str
        if "*" in pattern:
            assert pattern.startswith('"* "') and "**" not in pattern, where
            marked.add(address)

        fact = facts[band, mid]
        assert fact.value == cell.value * scale, where
        assert fact.measure.unit == ("usd" if is_amount else "count"), where
        assert fact.period.type == "tax_year" and fact.period.value == year
        assert fact.geography.id == "0100000US"
        assert fact.assertion == "observation"
        assert fact.layout.groupby_value_id == band
        assert fact.layout.measure_id == mid
        assert fact.layout.groupby_value_label == sheet.cell_value(row - 1, 0).strip()
        assert fact.filters["filing_status"] == "all"
        expected = {address, f"{letters}{number_row}"}
        if sheet.name == "TBL21" and band == "all":
            expected.add("A1")
        assert {addresses[k] for k in fact.source_cell_keys} == expected, where

    assert marked == (
        CAUTION[year] if mid == "self_employed_retirement_plans_returns" else set()
    )
    # Half a printed unit per rounded cell, including the total.
    detail = sum(facts[band, mid].value for band in rows[1:])
    assert abs(detail - facts["all", mid].value) <= len(rows) * scale / 2, (year, mid)


@pytest.mark.parametrize("year", YEARS_14)
def test_table_1_4_business_income_and_loss(year):
    path = DATA / "table_1_4" / f"{year % 100}in14ar.xls"
    sheet = xlrd.open_workbook(str(path), formatting_info=True).sheet_by_name("TBL14")
    facts, addresses = _built("soi-table-1-4", year)
    assert len(facts) == {2020: 1424, 2021: 1628, 2022: 1624, 2023: 1618}[year]
    lines = {
        "business_net_income": ("Net income", "business_or_profession_net_profit"),
        "business_net_loss": ("Net loss", "business_or_profession_net_loss"),
    }
    for mid, columns in BUSINESS_COLUMNS.items():
        line, kind = mid.rsplit("_", 1)
        heading, concept = lines[line]
        headings = ("Business or profession", heading)
        _check_column(
            sheet, year, facts, addresses, ROWS_14, mid, columns[year - 2020], headings
        )
        if kind == "returns":
            concept = f"returns_with_{concept}"
        for band in ROWS_14:
            fact = facts[band, mid]
            assert fact.domain == ALL_RETURNS
            assert fact.measure.concept == f"irs_soi.{concept}"
            assert fact.value > 0
            assert ("positive magnitude" in fact.layout.measure_label) == (
                mid == "business_net_loss_amount"
            )


@pytest.mark.parametrize("year", YEARS_14)
def test_table_1_4_cells_and_headings(year):
    path = DATA / "table_1_4" / f"{year % 100}in14ar.xls"
    sheet = xlrd.open_workbook(str(path), formatting_info=True).sheet_by_name("TBL14")
    facts, addresses = _built("soi-table-1-4", year)
    assert sum(mid in COLUMNS_14 for _, mid in facts) == 100
    sales = "Sales of capital assets reported on Form 1040, Schedule D"
    for mid, columns in COLUMNS_14.items():
        if mid.startswith("net_capital_loss"):
            headings = (f"{sales} [{2 if year < 2022 else 3}]", "Taxable net loss")
        else:
            line = (
                "IRA payments" if mid.startswith("ira_") else "Payments to a Keogh plan"
            )
            headings = ("Statutory adjustments", line)
        _check_column(
            sheet, year, facts, addresses, ROWS_14, mid, columns[year - 2020], headings
        )
        for band in ROWS_14:
            fact = facts[band, mid]
            assert fact.domain == ALL_RETURNS
            if mid.startswith("net_capital_loss"):
                gain = facts[band, mid.replace("loss", "gains")]
                assert fact.measure.concept == gain.measure.concept.replace(
                    "gains", "losses"
                )
                # Only the dollars have a sign and a limit to explain.
                explained = "positive amount after the annual deduction limit"
                assert (explained in fact.layout.measure_label) == mid.endswith(
                    "_amount"
                )
                assert fact.value > 0


@pytest.mark.parametrize("year", YEARS_21)
def test_table_2_1_only_contributions_have_income_rows(year):
    path = DATA / "table_2_1" / f"{year % 100}in21id.xls"
    sheet = xlrd.open_workbook(str(path), formatting_info=True).sheet_by_name("TBL21")
    facts, addresses = _built("soi-table-2-1", year)
    assert sum(band == "all" for band, _ in facts) == 43
    assert {(band, mid) for band, mid in facts if band != "all"} == {
        (band, mid) for band in ROWS_21[1:] for mid in COLUMNS_21
    }
    lines = {
        "charitable": ("Total", "contributions_deduction"),
        "charitable_cash": ("Cash contributions", "cash_contributions"),
        "charitable_noncash": (
            "Other than cash contributions",
            "other_than_cash_contributions",
        ),
    }
    for mid, columns in COLUMNS_21.items():
        line, concept = lines[mid.rsplit("_", 1)[0]]
        headings = ("Itemized deductions", "Contributions deduction", line)
        _check_column(
            sheet, year, facts, addresses, ROWS_21, mid, columns[year - 2021], headings
        )
        if mid.endswith("_returns"):
            concept = f"returns_with_{concept}"
        for band in ROWS_21:
            fact = facts[band, mid]
            assert fact.measure.concept == f"irs_soi.{concept}"
            assert fact.domain == ITEMIZED
            assert fact.layout.measure_label == facts["all", mid].layout.measure_label
            if band == "all":
                group = "itemized_all_returns"
                assert fact.layout.table_record_kind == "total"
            else:
                group = "itemized_charitable_by_agi"
                assert fact.layout.table_record_kind == "detail"
            assert fact.source_record_id == (
                f"irs_soi.ty{year}.table_2_1.{group}.{band}.{mid}"
            )
            _check_bounds(fact)


def _check_bounds(fact):
    """Read the bounds from the checked row label, including the open ends."""
    label = fact.layout.groupby_value_label
    dollars = [int(n.replace(",", "")) for n in re.findall(r"\$([\d,]+)", label)]
    expected = {}
    if dollars and not label.startswith("Under"):
        expected[">="] = dollars[0]
    if dollars and not label.endswith("or more"):
        expected["<"] = dollars[-1]
    assert fact.filters.get("agi_lower_usd") == expected.get(">=")
    assert fact.filters.get("agi_upper_usd") == expected.get("<")
    assert {(c.variable, c.operator, c.value, c.unit) for c in fact.constraints} == {
        (AGI, op, value, "usd") for op, value in expected.items()
    }


@pytest.mark.parametrize("year", HT2)
def test_line_14_keeps_distinct_return_populations(year):
    """The same line and AGI bounds have different domains in the two tables."""
    itemized, _ = _built("soi-table-2-1", year)
    historic = {
        (f.filters["income_range"], f.layout.measure_id): f
        for f in load_source_package(HT2[year]).build_facts(year)
    }
    shared = {k for k in historic.keys() & itemized.keys() if k[1] in COLUMNS_21}
    assert shared == {
        (band, mid)
        for band in ("all", "75k_to_100k", "100k_to_200k", "200k_to_500k", "500k_to_1m")
        for mid in ("charitable_returns", "charitable_amount")
    }
    assert not {build_semantic_fact_key(f) for f in historic.values()} & {
        build_semantic_fact_key(f) for f in itemized.values()
    }
    for key in shared:
        table, ht2 = itemized[key], historic[key]
        assert table.domain == ITEMIZED and ht2.domain == ALL_RETURNS
        assert table.layout.measure_label == ht2.layout.measure_label
        assert ht2.layout.source_column_id == (
            "N19700" if key[1] == "charitable_returns" else "A19700"
        )
        # The domain alone distinguishes the two semantic keys.
        same_population = replace(table, domain=ht2.domain)
        assert build_semantic_fact_key(same_population) == build_semantic_fact_key(ht2)


@pytest.mark.parametrize(
    "package_id, record_set, mid, shifted, number",
    [
        ("soi-table-1-4", 0, "business_net_income_returns", "AG", 31),
        ("soi-table-1-4", 0, "business_net_income_amount", "AH", 32),
        ("soi-table-1-4", 0, "business_net_loss_returns", "AI", 33),
        ("soi-table-1-4", 0, "business_net_loss_amount", "AJ", 34),
        ("soi-table-1-4", 0, "ira_deduction_returns", "DU", 123),
        ("soi-table-2-1", 0, "charitable_cash_returns", "DJ", 112),
        ("soi-table-2-1", 1, "charitable_amount", "DI", 111),
    ],
)
def test_shifted_column_fails_the_number_guard(
    package_id, record_set, mid, shifted, number
):
    package = load_source_package(package_id)
    # Copy one set so changing a YAML alias cannot move the other set's column.
    sets = list(package.record_sets)
    sets[record_set] = deepcopy(sets[record_set])
    measures = sets[record_set].payload["measures"]
    measure = next(m for m in measures if m["measure_id"] == mid)
    measure["column_by_year"][2023] = shifted
    changed = replace(package, record_sets=tuple(sets))
    message = f"expected column header {number}, got {number + 1}"
    with pytest.raises(ValueError, match=message):
        changed.build_facts(2023)


@pytest.mark.parametrize("year", (2022, 2023))
def test_table_1_4_keeps_district_identities_and_replaces_only_us_totals(year):
    """Rule 1 of #449 applies to three measures. Rule 3 still covers A03300."""
    national, _ = _built("soi-table-1-4", year)
    package = load_source_package(f"soi-congressional-district-{year}")
    sets = package.build_source_record_set_specs(year)
    by_set = {
        rs.record_set_id.split(".")[-1]: {m.measure_id: m for m in rs.measures}
        for rs in sets
    }
    assert (
        sum(len(rs.rows) * len(rs.measures) for rs in sets)
        == {
            2022: 56_255,
            2023: 55_917,
        }[year]
    )
    us = by_set["all_returns_us_total"]
    assert len(us) == {2022: 21, 2023: 17}[year]
    for mid, variable in {
        "ira_deduction_returns": "N03150",
        "ira_deduction_amount": "A03150",
        "self_employed_retirement_plans_returns": "N03300",
    }.items():
        total = national["all", mid]
        assert mid not in us
        for name in ("all_returns", "all_returns_state_totals"):
            measure = by_set[name][mid]
            assert measure.source_column_id == variable
            assert measure.expected_column_header == variable
            assert measure.label == total.layout.measure_label
            assert measure.concept == total.measure.concept
            assert measure.unit == total.measure.unit
            assert measure.value_scale == (1000 if variable.startswith("A") else 1)
    pension = "self_employed_retirement_plans_amount"
    assert by_set["all_returns"][pension].source_column_id == "A03300"
    assert pension not in us
    assert ("all", "self_employed_pension_contribution_ald") in national
