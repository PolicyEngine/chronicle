"""Table 1.4's tax-exempt interest and total pensions and annuities lines.

``soi-table-1-4`` (Publication 1304 Table 1.4, ``2Xin14ar.xls``) reads two
more lines, returns and amount, at its 20 rows for all returns (the total and
19 AGI classes), for TY2020 to TY2023: tax-exempt interest and the total
(gross) pensions and annuities. Table 1.4 footnotes both as "Not included in
total income"; the taxable part of pensions and annuities is the package's
``taxable_pension_income`` line. The Poverty Explorer (PolicyEngine/povcalc)
needs both to split CPS interest and pension income.

These tests read the workbooks with xlrd, so the values they check do not
depend on Chronicle's own cell or row parser. Historic Table 2 publishes
tax-exempt interest (N00400/A00400) from TY2022, so for TY2022 and TY2023 the
tests also compare the two tabulations.
"""

from __future__ import annotations

import csv
import re
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import xlrd
import yaml

from chronicle.consumer_contract import build_semantic_fact_key
from chronicle.source_package import load_source_package
from chronicle.sources.cells import build_source_cell_key

REPO_ROOT = Path(__file__).resolve().parents[1]
IRS_SOI_PACKAGES = REPO_ROOT / "packages" / "irs_soi"
TABLE_1_4_DIR = REPO_ROOT / "db" / "data" / "irs_soi" / "table_1_4"
HT2_DIR = REPO_ROOT / "db" / "data" / "irs_soi" / "historic_table_2"
YEARS = (2020, 2021, 2022, 2023)
HT2_PACKAGES = {2022: "soi-historic-table-2", 2023: "soi-historic-table-2-2023"}
HT2_NATIONAL_DIRS = {"historic_table_2", "historic_table_2_2023"}


class Line(NamedTuple):
    concept: str
    label: str
    header: tuple[str, ...]  # Table 1.4's headings over the column
    columns: dict[int, str]  # Table 1.4's column by tax year
    ht2_variable: str | None  # Historic Table 2's column for the line, if any


def _columns(before_2022: str, from_2022: str) -> dict[int, str]:
    return {2020: before_2022, 2021: before_2022, 2022: from_2022, 2023: from_2022}


# measure_id -> line, in the package's order. The tax-exempt interest ids,
# concepts and labels are the Historic Table 2 packages'.
LINES = {
    "tax_exempt_interest_returns": Line(
        "irs_soi.returns_with_tax_exempt_interest",
        "Returns with tax-exempt interest",
        ("Tax-exempt interest", "Number of returns"),
        _columns("J", "V"),
        "N00400",
    ),
    "tax_exempt_interest_amount": Line(
        "irs_soi.tax_exempt_interest",
        "Tax-exempt interest",
        ("Tax-exempt interest", "Amount"),
        _columns("K", "W"),
        "A00400",
    ),
    "total_pensions_and_annuities_returns": Line(
        "irs_soi.returns_with_total_pensions_and_annuities",
        "Returns with total pensions and annuities",
        ("Pensions and annuities", "Total", "Number of returns"),
        _columns("AJ", "AV"),
        None,
    ),
    "total_pensions_and_annuities_amount": Line(
        "irs_soi.total_pensions_and_annuities",
        "Total pensions and annuities",
        ("Pensions and annuities", "Total", "Amount"),
        _columns("AK", "AW"),
        None,
    ),
}
# The taxable part of each pensions line, which the package already reads.
TAXABLE_PENSIONS = {
    "total_pensions_and_annuities_returns": "taxable_pension_income_returns",
    "total_pensions_and_annuities_amount": "taxable_pension_income_amount",
}
ROWS = {
    9: "all", 10: "under_1", 11: "1_to_5k", 12: "5k_to_10k", 13: "10k_to_15k",
    14: "15k_to_20k", 15: "20k_to_25k", 16: "25k_to_30k", 17: "30k_to_40k",
    18: "40k_to_50k", 19: "50k_to_75k", 20: "75k_to_100k", 21: "100k_to_200k",
    22: "200k_to_500k", 23: "500k_to_1m", 24: "1m_to_1_5m", 25: "1_5m_to_2m",
    26: "2m_to_5m", 27: "5m_to_10m", 28: "10m_plus",
}  # fmt: skip
HEADER_ROWS = (3, 4, 5, 6)
COLUMN_NUMBER_ROW = 8
FIRST_NEW_ORDINAL = 45
CLASSES_IN_BOTH = {
    "all", "under_1", "50k_to_75k", "75k_to_100k", "100k_to_200k",
    "200k_to_500k", "500k_to_1m",
}  # fmt: skip
FOOTNOTE = re.compile(r"\s*\[(\d+)\]$")
NOT_IN_TOTAL_INCOME = "Not included in total income."
# The unit banner under the title. The amounts' value_scale of 1000 rests on it,
# and the package guards no cell of it, so a repinned workbook must keep it.
UNIT_BANNER = (
    "(All figures are estimates based on samples\N{EM DASH}money amounts are in "
    "thousands of dollars)"
)


def _scale(measure_id: str) -> int:
    return 1000 if measure_id.endswith("_amount") else 1


def _column_index(letters: str) -> int:
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - ord("A") + 1
    return number - 1


def _column_letters(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


@cache
def _sheet(year: int) -> xlrd.sheet.Sheet:
    path = TABLE_1_4_DIR / f"{year % 100}in14ar.xls"
    return xlrd.open_workbook(str(path), formatting_info=True).sheet_by_index(0)


def _number(year: int, row_number: int, letters: str) -> int:
    cell = _sheet(year).cell(row_number - 1, _column_index(letters))
    assert cell.ctype == xlrd.XL_CELL_NUMBER, (year, row_number, letters)
    assert cell.value == int(cell.value), (year, row_number, letters)
    return int(cell.value)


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
def _ht2_us_row(year: int) -> dict[str, str]:
    path = HT2_DIR / f"{year % 100}in55cmcsv.csv"
    with path.open(newline="", encoding="utf-8-sig") as handle:
        (row,) = [
            row
            for row in csv.DictReader(handle)
            if row["STATE"] == "US" and int(row["AGI_STUB"]) == 0
        ]
    return row


def _ht2_us_total(year: int, measure_id: str) -> int:
    """Historic Table 2's US total for the line, read from the file.

    The national package that builds the year must give the same cell.
    """
    variable = LINES[measure_id].ht2_variable
    total = int(_ht2_us_row(year)[variable].replace(",", "")) * _scale(measure_id)
    record_id = f"irs_soi.ty{year}.historic_table_2.us.all.{measure_id}"
    fact = _facts(HT2_PACKAGES[year], year)[record_id]
    assert fact.layout.source_column_id == variable
    assert fact.value == total, (year, measure_id)
    return total


@pytest.mark.parametrize("year", YEARS)
def test_every_new_fact_is_its_published_cell(year):
    """Exhaustive: four measures at the 20 all-returns rows of the year."""
    cells, facts = _built("soi-table-1-4", year)
    address_by_key = {build_source_cell_key(cell): cell.address for cell in cells}
    # Counted before _facts indexes them, so a repeated record id would show.
    new = [fact for fact in facts if fact.layout.measure_id in LINES]

    assert len(new) == len({fact.source_record_id for fact in new})
    assert len(new) == len(LINES) * len(ROWS) == 80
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
            assert fact.measure.unit == (
                "usd" if measure_id.endswith("_amount") else "count"
            ), where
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
def test_the_amounts_are_in_thousands_of_dollars(year):
    """The banner under the title puts the amounts in thousands of dollars.

    The amount measures scale each cell by 1,000. No package guard reads the
    banner, so this test fails if a repinned workbook changes it.
    """
    assert _sheet(year).cell_value(1, 0) == UNIT_BANNER


@pytest.mark.parametrize("year", YEARS)
def test_both_lines_are_footnoted_as_outside_total_income(year):
    """Each line's footnote marker points to "Not included in total income."."""
    for measure_id in (
        "tax_exempt_interest_returns",
        "total_pensions_and_annuities_returns",
    ):
        markers = {
            match.group(1)
            for heading in _raw_headings(year, LINES[measure_id].columns[year])
            if (match := FOOTNOTE.search(heading))
        }
        assert len(markers) == 1, (year, measure_id, markers)
        assert _footnote(year, markers.pop()) == NOT_IN_TOTAL_INCOME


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
def test_total_pensions_are_at_least_the_taxable_part(year):
    """Gross pensions and annuities cover their taxable part in every row."""
    for measure_id, taxable_id in TAXABLE_PENSIONS.items():
        for value_id in ROWS.values():
            total = _fact(year, value_id, measure_id).value
            taxable = _fact(year, value_id, taxable_id).value
            assert total >= taxable, (year, value_id, measure_id)
        assert (
            _fact(year, "all", measure_id).value > _fact(year, "all", taxable_id).value
        )


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2022, {"tax_exempt_interest_returns": 1.0081, "tax_exempt_interest_amount": 1.0087}),
        (2023, {"tax_exempt_interest_returns": 1.0222, "tax_exempt_interest_amount": 1.0251}),
    ],
)  # fmt: skip
def test_tax_exempt_interest_tracks_the_historic_table_2_us_row(year, expected):
    """Differential check against the other IRS tabulation of the same line.

    Table 1.4 estimates all returns from the SOI sample; Historic Table 2
    tabulates the state data. Their TY2022 and TY2023 totals are within 3%
    of each other, and neither neighbouring column of Table 1.4 comes close.
    """
    ratios = {}
    for measure_id in expected:
        ht2 = _ht2_us_total(year, measure_id)
        ratios[measure_id] = round(_fact(year, "all", measure_id).value / ht2, 4)
        index = _column_index(LINES[measure_id].columns[year])
        for neighbour in (index - 1, index + 1):
            letters = _column_letters(neighbour)
            ratio = _number(year, 9, letters) * _scale(measure_id) / ht2
            assert not 0.97 <= ratio <= 1.03, (year, measure_id, letters, ratio)

    assert ratios == expected
    assert all(0.97 <= ratio <= 1.03 for ratio in ratios.values())


@pytest.mark.parametrize("year", sorted(HT2_PACKAGES))
def test_seven_classes_share_a_key_with_historic_table_2s_us_row(year):
    """Where a Table 1.4 row has a Historic Table 2 class's bounds, the two
    tax-exempt interest facts share a semantic key: 2 lines at 7 classes.
    Chronicle keeps both values (chronicle#295). The pensions totals have no
    Historic Table 2 twin.
    """
    ht2_keys = {
        build_semantic_fact_key(fact): fact
        for fact in _facts(HT2_PACKAGES[year], year).values()
    }
    shared = {}
    for value_id in ROWS.values():
        for measure_id, line in LINES.items():
            twin = ht2_keys.get(
                build_semantic_fact_key(_fact(year, value_id, measure_id))
            )
            if twin is None:
                continue
            assert line.ht2_variable is not None, (value_id, measure_id)
            assert twin.layout.measure_id == measure_id
            assert twin.layout.source_column_id == line.ht2_variable
            shared[(value_id, measure_id)] = twin

    assert len(shared) == 2 * len(CLASSES_IN_BOTH) == 14
    assert {value_id for value_id, _ in shared} == CLASSES_IN_BOTH


def test_the_new_measures_carry_one_identity_across_irs_soi_packages():
    """Every IRS SOI package declares each line with one id, label, unit and
    scale. Historic Table 2's national packages declare tax-exempt interest
    at N00400/A00400; no other package declares the pensions totals.
    """
    by_concept = {line.concept: measure_id for measure_id, line in LINES.items()}
    declared: dict[str, set[str]] = {measure_id: set() for measure_id in LINES}
    for path in sorted(IRS_SOI_PACKAGES.glob("*/source_package.yaml")):
        package_dir = path.parent.name
        for record_set in yaml.safe_load(path.read_text())["record_sets"]:
            for measure in record_set.get("measures", ()):
                if measure.get("concept") not in by_concept:
                    continue
                measure_id = by_concept[measure["concept"]]
                where = f"{package_dir}:{measure['measure_id']}"
                assert measure["measure_id"] == measure_id, where
                assert measure["label"] == LINES[measure_id].label, where
                assert measure["unit"] == (
                    "usd" if measure_id.endswith("_amount") else "count"
                ), where
                assert measure.get("value_scale", 1) == _scale(measure_id), where
                if package_dir in HT2_NATIONAL_DIRS:
                    assert (
                        measure["source_column_id"] == LINES[measure_id].ht2_variable
                    ), where
                declared[measure_id].add(package_dir)

    for measure_id in ("tax_exempt_interest_returns", "tax_exempt_interest_amount"):
        assert HT2_NATIONAL_DIRS | {"table_1_4"} <= declared[measure_id]
    for measure_id in TAXABLE_PENSIONS:
        assert declared[measure_id] == {"table_1_4"}
