"""Table 1.4's refunds, Form 4797, Social Security and student loan lines.

``soi-table-1-4`` (Publication 1304 Table 1.4, ``2Xin14ar.xls``) reads four
more lines, returns and amount, at its 20 rows for all returns (the total and
19 AGI classes), for TY2020 to TY2023 (chronicle#492):

- state income tax refunds (Form 1040 Schedule 1 line 1);
- sales of property other than capital assets (Schedule 1 line 4, Form 4797),
  one pair for the net gain and one for the net loss;
- total Social Security benefits, the gross benefits (Form 1040 line 6a),
  which Table 1.4 marks "Not included in total income";
- the student loan interest deduction, the amount allowed on the return.

The congressional district files publish the refunds line (N00700/A00700) and
the student loan interest deduction (N03210/A03210), and Historic Table 2's
state rows the refunds line. Those four measures keep the ids, concepts and
labels of those packages, so the district files' US totals of the two lines
give no fact (chronicle#449, rule 1).

chronicle#492 also lists the educator expenses and health savings account
deductions. The package does not read them: the IRS prints some of their AGI
class cells as "**" (data combined to avoid disclosure), and under that mark
the workbook stores 0 or the value of a wider class.

These tests read the workbooks with xlrd and the district files with csv, so
the values they check do not depend on Chronicle's own cell or row parser.
"""

from __future__ import annotations

import csv
from dataclasses import replace
import re
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import xlrd
import yaml

from chronicle.consumer_contract import build_semantic_fact_key
from chronicle.core import GeographyDimension
from chronicle.source_package import load_source_package
from chronicle.sources.cells import build_source_cell_key

REPO_ROOT = Path(__file__).resolve().parents[1]
IRS_SOI_PACKAGES = REPO_ROOT / "packages" / "irs_soi"
TABLE_1_4_DIR = REPO_ROOT / "db" / "data" / "irs_soi" / "table_1_4"
GUIDE_DIR = Path(__file__).resolve().parent / "data" / "irs_soi_doc_guides"
YEARS = (2020, 2021, 2022, 2023)
DISTRICT_YEARS = (2022, 2023)
SAFE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


class Line(NamedTuple):
    concept: str
    label: str
    unit: str
    header: tuple[str, ...]  # Table 1.4's headings over the column
    columns: dict[int, str]  # Table 1.4's column by tax year
    district_variable: str | None  # the district files' column, if they read it


def _columns(ty2020: str, ty2021: str, from_2022: str) -> dict[int, str]:
    return {2020: ty2020, 2021: ty2021, 2022: from_2022, 2023: from_2022}


RETURNS = "Number of returns"
AMOUNT = "Amount"
REFUNDS = "State income tax refunds"
SALES = "Sales of property other than capital assets"
SOCIAL_SECURITY = "Social security benefits"
ADJUSTMENTS = "Statutory adjustments"

# measure_id -> line, in the package's order. The refunds and student loan
# interest ids, concepts and labels are the district packages'.
LINES = {
    "taxable_state_local_income_tax_refunds_returns": Line(
        "irs_soi.returns_with_taxable_state_local_income_tax_refunds",
        "Returns with taxable refunds of state and local income taxes",
        "count",
        (REFUNDS, RETURNS),
        _columns("P", "P", "AB"),
        "N00700",
    ),
    "taxable_state_local_income_tax_refunds_amount": Line(
        "irs_soi.taxable_state_local_income_tax_refunds",
        "Taxable refunds of state and local income taxes",
        "usd",
        (REFUNDS, AMOUNT),
        _columns("Q", "Q", "AC"),
        "A00700",
    ),
    "other_property_sales_net_gain_returns": Line(
        "irs_soi.returns_with_sales_of_property_other_than_capital_assets_net_gain",
        "Returns with sales of property other than capital assets (net gain)",
        "count",
        (SALES, "Net gain", RETURNS),
        _columns("AD", "AD", "AP"),
        None,
    ),
    "other_property_sales_net_gain_amount": Line(
        "irs_soi.sales_of_property_other_than_capital_assets_net_gain",
        "Sales of property other than capital assets (net gain)",
        "usd",
        (SALES, "Net gain", AMOUNT),
        _columns("AE", "AE", "AQ"),
        None,
    ),
    "other_property_sales_net_loss_returns": Line(
        "irs_soi.returns_with_sales_of_property_other_than_capital_assets_net_loss",
        "Returns with sales of property other than capital assets (net loss)",
        "count",
        (SALES, "Net loss", RETURNS),
        _columns("AF", "AF", "AR"),
        None,
    ),
    "other_property_sales_net_loss_amount": Line(
        "irs_soi.sales_of_property_other_than_capital_assets_net_loss",
        "Sales of property other than capital assets (net loss)",
        "usd",
        (SALES, "Net loss", AMOUNT),
        _columns("AG", "AG", "AS"),
        None,
    ),
    "total_social_security_returns": Line(
        "irs_soi.returns_with_total_social_security_benefits",
        "Returns with total Social Security benefits",
        "count",
        (SOCIAL_SECURITY, "Total", RETURNS),
        _columns("BT", "BV", "CH"),
        None,
    ),
    "total_social_security_amount": Line(
        "irs_soi.total_social_security_benefits",
        "Total Social Security benefits",
        "usd",
        (SOCIAL_SECURITY, "Total", AMOUNT),
        _columns("BU", "BW", "CI"),
        None,
    ),
    "student_loan_interest_deduction_returns": Line(
        "irs_soi.returns_with_student_loan_interest_deduction",
        "Returns with student loan interest deduction",
        "count",
        (ADJUSTMENTS, "Student loan interest deduction", RETURNS),
        _columns("DH", "DJ", "DV"),
        "N03210",
    ),
    "student_loan_interest_deduction_amount": Line(
        "irs_soi.student_loan_interest_deduction",
        "Student loan interest deduction",
        "usd",
        (ADJUSTMENTS, "Student loan interest deduction", AMOUNT),
        _columns("DI", "DK", "DW"),
        "A03210",
    ),
}
ROWS = {
    9: "all", 10: "under_1", 11: "1_to_5k", 12: "5k_to_10k", 13: "10k_to_15k",
    14: "15k_to_20k", 15: "20k_to_25k", 16: "25k_to_30k", 17: "30k_to_40k",
    18: "40k_to_50k", 19: "50k_to_75k", 20: "75k_to_100k", 21: "100k_to_200k",
    22: "200k_to_500k", 23: "500k_to_1m", 24: "1m_to_1_5m", 25: "1_5m_to_2m",
    26: "2m_to_5m", 27: "5m_to_10m", 28: "10m_plus",
}  # fmt: skip
# The AGI classes from $200,000 up.
FROM_200K = ("200k_to_500k", "500k_to_1m", "1m_to_1_5m", "1_5m_to_2m",
             "2m_to_5m", "5m_to_10m", "10m_plus")  # fmt: skip
HEADER_ROWS = (3, 4, 5, 6)
COLUMN_NUMBER_ROW = 8
FIRST_NEW_ORDINAL = 49
FOOTNOTE = re.compile(r"\s*\[(\d+)\]$")
NOT_IN_TOTAL_INCOME = "Not included in total income."
# The package's other lines that the tests below compare with.
TAXABLE_SOCIAL_SECURITY = {
    "total_social_security_returns": "taxable_social_security_returns",
    "total_social_security_amount": "taxable_social_security_amount",
}
OTHER_INCOME = (
    "other_income_net_income_returns",
    "other_income_net_income_amount",
    "other_income_net_loss_returns",
    "other_income_net_loss_amount",
)
FORM_4797 = tuple(measure_id for measure_id in LINES if "property_sales" in measure_id)
# The student loan interest deduction is capped at $2,500 a return.
STUDENT_LOAN_INTEREST_CAP = 2_500
# The marks that a cell's number format prints before its value. The notes
# under the table give their meaning.
COMBINED = "**"
CAUTION = "*"
MARK = re.compile(r'"(\*{1,2})\s')
ADDRESS = re.compile(r"([A-Z]+)(\d+)")
# The measures that the package read before chronicle#492 and that read "**"
# cells (92 cells in TY2020 to TY2023).
MEASURES_ON_COMBINED_CELLS = frozenset(
    {
        "alimony_received_returns",
        "alimony_received_amount",
        "alimony_paid_returns",
        "alimony_paid_amount",
        "capital_gain_distributions_returns",
        "capital_gain_distributions_amount",
        "estate_trust_net_loss_returns",
        "estate_trust_net_loss_amount",
    }
)
# The two lines of chronicle#492 that the package does not read: their
# returns and amount columns.
LEFT_OUT = {
    "Educator expenses deduction": (
        _columns("CN", "CP", "DB"),
        _columns("CO", "CQ", "DC"),
    ),
    "Health savings account deduction": (
        _columns("CR", "CT", "DF"),
        _columns("CS", "CU", "DG"),
    ),
}
# The district file's US cell of a shared line over Table 1.4's total.
DISTRICT_US_CELL_RATIOS = {
    2022: {
        "taxable_state_local_income_tax_refunds_returns": 0.9854,
        "taxable_state_local_income_tax_refunds_amount": 0.9428,
        "student_loan_interest_deduction_returns": 0.9654,
        "student_loan_interest_deduction_amount": 0.9534,
    },
    2023: {
        "taxable_state_local_income_tax_refunds_returns": 0.9545,
        "taxable_state_local_income_tax_refunds_amount": 0.9526,
        "student_loan_interest_deduction_returns": 0.9857,
        "student_loan_interest_deduction_amount": 0.9805,
    },
}


def _scale(measure_id: str) -> int:
    return 1000 if LINES[measure_id].unit == "usd" else 1


def _column_index(letters: str) -> int:
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - ord("A") + 1
    return number - 1


@cache
def _sheet(year: int) -> xlrd.sheet.Sheet:
    path = TABLE_1_4_DIR / f"{year % 100}in14ar.xls"
    return xlrd.open_workbook(str(path), formatting_info=True).sheet_by_index(0)


def _number(year: int, row_number: int, letters: str) -> int:
    cell = _sheet(year).cell(row_number - 1, _column_index(letters))
    assert cell.ctype == xlrd.XL_CELL_NUMBER, (year, row_number, letters)
    assert cell.value == int(cell.value), (year, row_number, letters)
    return int(cell.value)


def _mark(year: int, row_number: int, letters: str) -> str:
    """The mark that a cell's number format prints before its value, if any.

    The cell holds a number, so a reader that does not read number formats,
    as Chronicle's does not, sees no mark.
    """
    sheet = _sheet(year)
    xf_index = sheet.cell_xf_index(row_number - 1, _column_index(letters))
    format_key = sheet.book.xf_list[xf_index].format_key
    match = MARK.match(sheet.book.format_map[format_key].format_str)
    return match.group(1) if match else ""


def _heading(sheet: xlrd.sheet.Sheet, row_number: int, index: int) -> str:
    """The text over a cell: a merged range's text sits in its first cell."""
    for low_row, high_row, low_column, high_column in sheet.merged_cells:
        if low_row < row_number <= high_row and low_column <= index < high_column:
            return str(sheet.cell_value(low_row, low_column))
    return str(sheet.cell_value(row_number - 1, index))


def _raw_headings(year: int, letters: str) -> tuple[str, ...]:
    texts: list[str] = []
    for row_number in HEADER_ROWS:
        text = " ".join(
            _heading(_sheet(year), row_number, _column_index(letters)).split()
        )
        if text and text not in texts:
            texts.append(text)
    return tuple(texts)


def _header(year: int, letters: str) -> tuple[str, ...]:
    """The distinct headings over a column, without footnote markers."""
    texts: list[str] = []
    for heading in _raw_headings(year, letters):
        text = FOOTNOTE.sub("", heading)
        if text not in texts:
            texts.append(text)
    return tuple(texts)


def _footnote(year: int, marker: str) -> str:
    """The text of footnote ``[marker]`` under the table."""
    sheet = _sheet(year)
    prefix = f"[{marker}] "
    (text,) = [
        str(sheet.cell_value(row, 0)).strip()
        for row in range(28, sheet.nrows)
        if str(sheet.cell_value(row, 0)).strip().startswith(prefix)
    ]
    return text[len(prefix) :]


@cache
def _built(package_id: str, year: int) -> tuple[tuple[Any, ...], tuple[Any, ...]]:
    package = load_source_package(package_id)
    cells = tuple(package.build_source_cells(year))
    return cells, tuple(package.build_facts(year, cells=list(cells)))


@cache
def _facts(package_id: str, year: int) -> dict[str, Any]:
    _, facts = _built(package_id, year)
    return {fact.source_record_id: fact for fact in facts}


def _fact(year: int, value_id: str, measure_id: str) -> Any:
    record_id = f"irs_soi.ty{year}.table_1_4.{value_id}.{measure_id}"
    return _facts("soi-table-1-4", year)[record_id]


@cache
def _district_us_row(year: int) -> dict[str, str]:
    path = (
        REPO_ROOT
        / f"db/data/irs_soi/congressional_district_{year}"
        / f"{year % 100}incd.csv"
    )
    with path.open(newline="", encoding="utf-8-sig") as handle:
        (row,) = [
            row
            for row in csv.DictReader(handle)
            if row["STATE"] == "US"
            and int(row["CONG_DISTRICT"]) == 0
            and int(row["agi_stub"]) == 0
        ]
    return row


@cache
def _guide(year: int) -> dict[str, tuple[str, str]]:
    """The district guide's description and line of each variable."""
    path = GUIDE_DIR / f"{year % 100}incddocguide.tsv"
    with path.open(encoding="utf-8", newline="") as handle:
        return {
            row["variable"]: (row["description"], row["line_reference"])
            for row in csv.DictReader(
                (line for line in handle if not line.startswith("#")),
                delimiter="\t",
            )
        }


@pytest.mark.parametrize("year", YEARS)
def test_every_new_fact_is_its_published_cell(year):
    """Exhaustive: 10 measures at the 20 all-returns rows of the year."""
    cells, facts = _built("soi-table-1-4", year)
    address_by_key = {build_source_cell_key(cell): cell.address for cell in cells}
    # Counted before _facts indexes them, so a repeated record id would show.
    new = [fact for fact in facts if fact.layout.measure_id in LINES]

    assert len(new) == len({fact.source_record_id for fact in new})
    assert len(new) == len(LINES) * len(ROWS) == 200
    for row_number, value_id in ROWS.items():
        for ordinal, (measure_id, line) in enumerate(
            LINES.items(), start=FIRST_NEW_ORDINAL
        ):
            fact = _fact(year, value_id, measure_id)
            letters = line.columns[year]
            where = f"{year}:{value_id}:{measure_id}"
            addresses = {address_by_key[key] for key in fact.source_cell_keys}
            assert fact.value == _number(year, row_number, letters) * _scale(
                measure_id
            ), where
            assert addresses == {
                f"{letters}{row_number}",
                f"{letters}{COLUMN_NUMBER_ROW}",
            }, where
            assert fact.layout.groupby_value_label == (
                _sheet(year).cell_value(row_number - 1, 0).strip()
            ), where
            assert fact.layout.measure_label == line.label, where
            assert fact.layout.measure_ordinal == ordinal, where
            assert fact.measure.concept == line.concept, where
            assert fact.measure.unit == line.unit, where
            assert fact.measure.source_concept is None, where
            assert fact.assertion == "observation", where
            assert fact.domain == "all_individual_income_tax_returns", where
            assert fact.geography.id == "0100000US", where
            assert fact.period.type == "tax_year", where
            assert fact.period.value == year, where


@pytest.mark.parametrize("year", YEARS)
def test_each_new_column_is_the_line_its_headings_name(year):
    """The headings over each column name its line, and row 8 its number.

    Each measure guards the column number row 8 prints, so a read of another
    column fails the build; here the headings tie that number to the line.
    """
    for measure_id, line in LINES.items():
        letters = line.columns[year]
        assert _header(year, letters) == line.header, (year, measure_id)
        # Column B is number 1, so a column's number is its index from A.
        number = _number(year, COLUMN_NUMBER_ROW, letters)
        assert number == _column_index(letters), (year, measure_id)
    assert _sheet(year).cell_value(8, 0) == "All returns, total"
    assert _sheet(year).cell_value(28, 0) == "Taxable returns, total"


@pytest.mark.parametrize("year", YEARS)
def test_the_social_security_total_is_footnoted_outside_total_income(year):
    """The "Total" column of Social security benefits carries one footnote
    marker, and the footnote reads "Not included in total income.". The
    taxable part is in total income, and its column has no marker.
    """
    for measure_id, taxable_id in TAXABLE_SOCIAL_SECURITY.items():
        markers = {
            match.group(1)
            for heading in _raw_headings(year, LINES[measure_id].columns[year])
            if (match := FOOTNOTE.search(heading))
        }
        assert len(markers) == 1, (year, measure_id, markers)
        assert _footnote(year, markers.pop()) == NOT_IN_TOTAL_INCOME
        taxable = _fact(year, "all", taxable_id)
        (taxable_letters,) = {
            address.rstrip("0123456789")
            for address in (
                cell.address
                for cell in _built("soi-table-1-4", year)[0]
                if build_source_cell_key(cell) in taxable.source_cell_keys
            )
        }
        assert _header(year, taxable_letters)[:2] == (SOCIAL_SECURITY, "Taxable")
        assert not any(
            FOOTNOTE.search(heading) for heading in _raw_headings(year, taxable_letters)
        ), (year, taxable_id)


@pytest.mark.parametrize("year", YEARS)
def test_agi_classes_add_up_to_the_all_returns_fact(year):
    """The 19 classes add up to the total within the cells' rounding.

    Each of the 20 cells is rounded to a return or to $1,000, so the classes
    can miss the total by half a unit per cell: 10 units. They miss by at
    most 3.
    """
    for measure_id in LINES:
        total = _fact(year, "all", measure_id).value
        classes = sum(
            _fact(year, value_id, measure_id).value
            for value_id in ROWS.values()
            if value_id != "all"
        )
        assert abs(classes - total) <= 10 * _scale(measure_id), (year, measure_id)


@pytest.mark.parametrize("year", YEARS)
def test_the_taxable_part_is_at_most_85_percent_of_total_social_security(year):
    """The total is the gross benefits that the taxable part is taken from.

    At most 85% of a return's benefits is taxable, so in every row the taxable
    amount is at most 85% of the total amount. The test allows one $1,000
    unit for the cells' rounding; the smallest margin without it is $3,750,
    in TY2023's $1.5M to $2M class. No more returns have taxable benefits
    than have benefits.
    """
    for value_id in ROWS.values():
        total = _fact(year, value_id, "total_social_security_amount").value
        taxable = _fact(year, value_id, "taxable_social_security_amount").value
        assert taxable <= 0.85 * total + 1_000, (year, value_id)
        total_returns = _fact(year, value_id, "total_social_security_returns").value
        taxable_returns = _fact(year, value_id, "taxable_social_security_returns")
        assert taxable_returns.value <= total_returns, (year, value_id)
    all_total = _fact(year, "all", "total_social_security_amount").value
    all_taxable = _fact(year, "all", "taxable_social_security_amount").value
    assert 0.45 < all_taxable / all_total < 0.55, year


@pytest.mark.parametrize("year", YEARS)
def test_the_student_loan_interest_deduction_is_the_amount_allowed(year):
    """The deduction shows its cap and phase-out.

    It is at most $2,500 a return, and it phases out below $200,000 of
    modified AGI for every filing status in these years, so every class from
    $200,000 up is zero. A column of the interest paid would not have to keep
    either bound.
    """
    for value_id in ROWS.values():
        returns = _fact(year, value_id, "student_loan_interest_deduction_returns")
        amount = _fact(year, value_id, "student_loan_interest_deduction_amount")
        if value_id in FROM_200K:
            assert (returns.value, amount.value) == (0, 0), (year, value_id)
        elif returns.value:
            assert amount.value <= STUDENT_LOAN_INTEREST_CAP * returns.value, (
                year,
                value_id,
            )
    total = _fact(year, "all", "student_loan_interest_deduction_amount")
    assert total.value > 0, year


@pytest.mark.parametrize("year", YEARS)
def test_the_form_4797_legs_are_not_the_other_income_line(year):
    """Form 4797's gain and loss (Schedule 1 line 4) are their own columns.

    The package's ``other_income_net_*`` measures read the "Other income"
    columns (Schedule 1 line 8). The eight measures read eight columns, under
    two headings, and the workbook prints each net loss as a positive amount.
    """
    letters_by_measure = {
        measure_id: LINES[measure_id].columns[year] for measure_id in FORM_4797
    }
    for measure_id in OTHER_INCOME:
        fact = _fact(year, "all", measure_id)
        (letters,) = {
            cell.address.rstrip("0123456789")
            for cell in _built("soi-table-1-4", year)[0]
            if build_source_cell_key(cell) in fact.source_cell_keys
        }
        assert _header(year, letters)[0] == "Other income", (year, measure_id)
        letters_by_measure[measure_id] = letters
    assert len(set(letters_by_measure.values())) == 8, letters_by_measure
    for measure_id in FORM_4797:
        assert _header(year, letters_by_measure[measure_id])[0] == SALES
    for value_id in ROWS.values():
        for measure_id in (
            "other_property_sales_net_loss_returns",
            "other_property_sales_net_loss_amount",
        ):
            assert _fact(year, value_id, measure_id).value >= 0, (year, value_id)
    assert _fact(year, "all", "other_property_sales_net_loss_amount").value > 0


@pytest.mark.parametrize("year", DISTRICT_YEARS)
def test_two_lines_are_the_district_files_lines_under_one_key(year):
    """The refunds and student loan interest pairs are the district files'.

    Each publication's own words name the line: Table 1.4's heading, and the
    district guide's description and tax-form line of the variable. The
    district package reads the variable under the same measure id, concept,
    label, unit and scale. Its US total would have the Table 1.4 total's
    semantic key, so it gives no fact (chronicle#449, rule 1). The file's US
    cell is 0.80 to 1 of the Table 1.4 total, as for the district test's
    other Publication 1304 pairs: the district file protects small cells and
    leaves out returns that match no district.
    """
    guide_words = {
        "N00700": ("Number of returns with state and local income tax refunds", "Schedule 1:1"),
        "A00700": ("State and local income tax refunds amount", "Schedule 1:1"),
        "N03210": ("Number of returns with student loan interest deduction", "Schedule 1:21"),
        "A03210": ("Student loan interest deduction amount", "Schedule 1:21"),
    }  # fmt: skip
    package_id = f"soi-congressional-district-{year}"
    prefix = f"irs_soi.ty{year}.congressional_district_{year}.all_returns"
    payload = yaml.load(
        (
            IRS_SOI_PACKAGES / f"congressional_district_{year}" / "source_package.yaml"
        ).read_text(),
        Loader=SAFE_LOADER,
    )
    (all_returns,) = [
        record_set
        for record_set in payload["record_sets"]
        if record_set["record_set_id"] == prefix
    ]
    (us_total,) = [
        record_set
        for record_set in payload["record_sets"]
        if record_set["record_set_id"] == f"{prefix}_us_total"
    ]
    declared = {measure["measure_id"]: measure for measure in all_returns["measures"]}
    district_facts = _facts(package_id, year)
    us = GeographyDimension(level="country", id="0100000US", vintage="2020_census")
    ratios = {}
    shared = [
        (measure_id, line)
        for measure_id, line in LINES.items()
        if line.district_variable is not None
    ]
    assert len(shared) == 4
    for measure_id, line in shared:
        variable = line.district_variable
        assert _guide(year)[variable] == guide_words[variable], variable
        assert line.header[0] in (REFUNDS, ADJUSTMENTS)
        assert line.header[-2] in (REFUNDS, "Student loan interest deduction")

        measure = declared[measure_id]
        assert measure["source_column_id"] == variable
        assert (measure["concept"], measure["label"], measure["unit"]) == (
            line.concept,
            line.label,
            line.unit,
        )
        assert measure.get("value_scale", 1) == _scale(measure_id)
        assert measure_id not in {
            measure["measure_id"] for measure in us_total["measures"]
        }

        table_1_4 = _fact(year, "all", measure_id)
        a_district = next(
            fact
            for fact in district_facts.values()
            if fact.layout.record_set_id == prefix
            and fact.layout.measure_id == measure_id
        )
        total = replace(a_district, geography=us)
        assert build_semantic_fact_key(total) == build_semantic_fact_key(table_1_4)
        assert f"{prefix}.us.{measure_id}" not in district_facts

        cell = float(_district_us_row(year)[variable]) * _scale(measure_id)
        ratios[measure_id] = round(cell / table_1_4.value, 4)
    assert all(0.80 <= ratio < 1.0 for ratio in ratios.values()), ratios
    assert ratios == DISTRICT_US_CELL_RATIOS[year]


def test_the_new_measures_carry_one_identity_across_irs_soi_packages():
    """Every IRS SOI package declares each line with one id, label, unit and
    scale. The district packages and Historic Table 2's state packages
    declare the refunds line, and the district packages the student loan
    interest deduction; no other package declares the other six measures'
    concepts.
    """
    by_concept = {line.concept: measure_id for measure_id, line in LINES.items()}
    declared: dict[str, set[str]] = {measure_id: set() for measure_id in LINES}
    for path in sorted(IRS_SOI_PACKAGES.glob("*/source_package.yaml")):
        package_dir = path.parent.name
        payload = yaml.load(path.read_text(), Loader=SAFE_LOADER)
        for record_set in payload["record_sets"]:
            for measure in record_set.get("measures", ()):
                if measure.get("concept") not in by_concept:
                    continue
                measure_id = by_concept[measure["concept"]]
                where = f"{package_dir}:{measure['measure_id']}"
                assert measure["measure_id"] == measure_id, where
                assert measure["label"] == LINES[measure_id].label, where
                assert measure["unit"] == LINES[measure_id].unit, where
                assert measure.get("value_scale", 1) == _scale(measure_id), where
                declared[measure_id].add(package_dir)

    districts = {"congressional_district_2022", "congressional_district_2023"}
    states = {"historic_table_2_state_broad_2022", "historic_table_2_state_broad_2023"}
    for measure_id, packages in declared.items():
        if measure_id.startswith("taxable_state_local_income_tax_refunds"):
            assert packages == districts | states | {"table_1_4"}, measure_id
        elif measure_id.startswith("student_loan_interest_deduction"):
            assert packages == districts | {"table_1_4"}, measure_id
        else:
            assert packages == {"table_1_4"}, measure_id


def test_the_ty2023_totals_are_the_lines_chronicle_492_lists():
    """The TY2023 all-returns totals, as published (amounts in dollars).

    chronicle#492 lists them rounded: 3,109,096 and $4.31B of refunds;
    945,122 and $49.6B of net gain, and 775,387 and $19.4B of net loss, from
    sales of property other than capital assets; 32,104,077 and $973.6B of
    Social Security benefits; and 6,844,802 and $5.28B of student loan
    interest deductions. It also lists the educator expenses and health
    savings account deductions, which the package does not read.
    """
    assert {
        measure_id: _fact(2023, "all", measure_id).value for measure_id in LINES
    } == {
        "taxable_state_local_income_tax_refunds_returns": 3_109_096,
        "taxable_state_local_income_tax_refunds_amount": 4_311_977_000,
        "other_property_sales_net_gain_returns": 945_122,
        "other_property_sales_net_gain_amount": 49_567_896_000,
        "other_property_sales_net_loss_returns": 775_387,
        "other_property_sales_net_loss_amount": 19_448_929_000,
        "total_social_security_returns": 32_104_077,
        "total_social_security_amount": 973_642_779_000,
        "student_loan_interest_deduction_returns": 6_844_802,
        "student_loan_interest_deduction_amount": 5_284_561_000,
    }


@pytest.mark.parametrize("year", YEARS)
def test_no_new_measure_reads_a_cell_the_irs_marks(year):
    """No new fact is a cell that the IRS marks "**" or "*".

    Under "**" (data combined to avoid disclosure) the workbook stores 0 or
    the value of a wider class, so a fact from that cell would be wrong. "*"
    marks an estimate from few sample returns, and a fact does not carry the
    mark. Of the package's other measures, only the eight that it read
    before chronicle#492 read "**" cells, so a measure added later fails
    here if it reads one.
    """
    sheet = _sheet(year)
    notes = [
        text
        for text in (
            str(sheet.cell_value(row, 0)).strip() for row in range(28, sheet.nrows)
        )
        if text.startswith(CAUTION)
    ]
    assert len(notes) == 2, notes
    assert notes[0].startswith("* Estimate should be used with caution"), notes
    assert notes[1].startswith("** Data combined to"), notes

    cells, facts = _built("soi-table-1-4", year)
    address_by_key = {build_source_cell_key(cell): cell.address for cell in cells}
    measures_by_mark: dict[str, set[str]] = {COMBINED: set(), CAUTION: set()}
    for fact in facts:
        ((letters, row_number),) = [
            (letters, int(row))
            for letters, row in (
                ADDRESS.fullmatch(address_by_key[key]).groups()
                for key in fact.source_cell_keys
            )
            if int(row) in ROWS
        ]
        if mark := _mark(year, row_number, letters):
            measures_by_mark[mark].add(fact.layout.measure_id)
    assert not measures_by_mark[COMBINED] & set(LINES), year
    assert not measures_by_mark[CAUTION] & set(LINES), year
    assert measures_by_mark[COMBINED] <= MEASURES_ON_COMBINED_CELLS, year


def test_the_two_lines_left_out_have_combined_cells():
    """The educator expenses and health savings account lines have "**"
    cells in the returns and the amount column alike: the classes from
    $200,000 up for educator expenses in TY2020, TY2021 and TY2023, and no
    AGI and $1 to $5,000 for the HSA deduction in TY2023.
    """
    combined = {}
    for line, (returns_columns, amount_columns) in LEFT_OUT.items():
        for year in YEARS:
            rows = []
            for columns, kind in ((returns_columns, RETURNS), (amount_columns, AMOUNT)):
                letters = columns[year]
                assert _header(year, letters) == (ADJUSTMENTS, line, kind), year
                rows.append(
                    tuple(row for row in ROWS if _mark(year, row, letters) == COMBINED)
                )
            assert rows[0] == rows[1], (line, year, rows)
            if rows[0]:
                combined[(line, year)] = tuple(ROWS[row] for row in rows[0])
    assert combined == {
        ("Educator expenses deduction", 2020): FROM_200K,
        ("Educator expenses deduction", 2021): FROM_200K,
        ("Educator expenses deduction", 2023): FROM_200K,
        ("Health savings account deduction", 2023): ("under_1", "1_to_5k"),
    }
