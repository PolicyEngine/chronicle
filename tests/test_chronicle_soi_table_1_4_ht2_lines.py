"""Table 1.4's all-returns lines that Historic Table 2's US row also publishes.

``soi-table-1-4`` (Publication 1304 Table 1.4, ``2Xin14ar.xls``) reads four
more lines, returns and amount, at its 20 rows for all returns (the total and
19 AGI classes), for TY2020 to TY2023: taxable interest, ordinary dividends,
qualified dividends and taxable income. Historic Table 2's US row publishes the
same lines as N00300/A00300, N00600/A00600, N00650/A00650 and N04800/A04800,
and the new measures carry the ids, concepts and labels that its packages
declare for those columns.

Table 1.1 gives no all-returns taxable income: its "Taxable income" columns
(K and L) sit under its "Taxable returns" heading. Table 1.4's rows 9 to 28 are
its all-returns block.

These tests read the workbooks with xlrd and the Historic Table 2 files with
the csv module, so the values they check do not depend on Chronicle's own cell
or row parser. For TY2022 and TY2023 they also check that Historic Table 2's
national packages give the US totals its files print.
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
TABLE_1_1_DIR = REPO_ROOT / "db" / "data" / "irs_soi" / "table_1_1"
TABLE_1_4_DIR = REPO_ROOT / "db" / "data" / "irs_soi" / "table_1_4"
HT2_DIR = REPO_ROOT / "db" / "data" / "irs_soi" / "historic_table_2"
YEARS = (2020, 2021, 2022, 2023)
# Historic Table 2's national packages, by the tax year they are pinned to. No
# package builds the TY2020 and TY2021 files of the same manifest, so the
# ratio check reads those files' US rows directly.
HT2_PACKAGES = {2022: "soi-historic-table-2", 2023: "soi-historic-table-2-2023"}
HT2_NATIONAL_DIRS = {"historic_table_2", "historic_table_2_2023"}


class Line(NamedTuple):
    variable: str  # Historic Table 2's column for the same line
    concept: str
    label: str
    header: tuple[str, str]  # Table 1.4's headings over the column
    columns: dict[int, str]  # Table 1.4's column by tax year


def _columns(before_2022: str, from_2022: str) -> dict[int, str]:
    return {2020: before_2022, 2021: before_2022, 2022: from_2022, 2023: from_2022}


# measure_id -> line. The id, concept and label are the Historic Table 2
# packages' for the variable; the headings and columns are read off the files.
LINES = {
    "taxable_interest_returns": Line(
        "N00300",
        "irs_soi.returns_with_taxable_interest",
        "Returns with taxable interest",
        ("Taxable interest", "Number of returns"),
        _columns("H", "T"),
    ),
    "taxable_interest_amount": Line(
        "A00300",
        "irs_soi.taxable_interest",
        "Taxable interest",
        ("Taxable interest", "Amount"),
        _columns("I", "U"),
    ),
    "ordinary_dividends_returns": Line(
        "N00600",
        "irs_soi.returns_with_ordinary_dividends",
        "Returns with ordinary dividends",
        ("Ordinary dividends", "Number of returns"),
        _columns("L", "X"),
    ),
    "ordinary_dividends_amount": Line(
        "A00600",
        "irs_soi.ordinary_dividends",
        "Ordinary dividends",
        ("Ordinary dividends", "Amount"),
        _columns("M", "Y"),
    ),
    "qualified_dividends_returns": Line(
        "N00650",
        "irs_soi.returns_with_qualified_dividends",
        "Returns with qualified dividends",
        ("Qualified dividends", "Number of returns"),
        _columns("N", "Z"),
    ),
    "qualified_dividends_amount": Line(
        "A00650",
        "irs_soi.qualified_dividends",
        "Qualified dividends",
        ("Qualified dividends", "Amount"),
        _columns("O", "AA"),
    ),
    "taxable_income_returns": Line(
        "N04800",
        "irs_soi.returns_with_taxable_income",
        "Returns with taxable income",
        ("Taxable income", "Number of returns"),
        _columns("EB", "EL"),
    ),
    "taxable_income_amount": Line(
        "A04800",
        "irs_soi.taxable_income",
        "Taxable income",
        ("Taxable income", "Amount"),
        _columns("EC", "EM"),
    ),
}
# The package's row value ids by workbook row: the all-returns total, then the
# 19 AGI classes. Row 29 starts the taxable-returns block, which no measure
# reads.
ROWS = {
    9: "all", 10: "under_1", 11: "1_to_5k", 12: "5k_to_10k", 13: "10k_to_15k",
    14: "15k_to_20k", 15: "20k_to_25k", 16: "25k_to_30k", 17: "30k_to_40k",
    18: "40k_to_50k", 19: "50k_to_75k", 20: "75k_to_100k", 21: "100k_to_200k",
    22: "200k_to_500k", 23: "500k_to_1m", 24: "1m_to_1_5m", 25: "1_5m_to_2m",
    26: "2m_to_5m", 27: "5m_to_10m", 28: "10m_plus",
}  # fmt: skip
HEADER_ROWS = (3, 4, 5, 6)
COLUMN_NUMBER_ROW = 8
# Historic Table 2 publishes 11 AGI classes. Seven of them have the bounds of
# a Table 1.4 row, and there the two tables' facts share a semantic key.
CLASSES_IN_BOTH = {
    "all", "under_1", "50k_to_75k", "75k_to_100k", "100k_to_200k",
    "200k_to_500k", "500k_to_1m",
}  # fmt: skip
# Table 1.2 labels its all-returns taxable income amount (column I) otherwise.
OTHER_LABELS = {("table_1_2", "taxable_income_amount"): "Taxable income amount"}
FOOTNOTE = re.compile(r"\s*\[\d+\]$")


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
def _open(path: Path) -> xlrd.sheet.Sheet:
    return xlrd.open_workbook(str(path), formatting_info=True).sheet_by_index(0)


def _sheet(year: int) -> xlrd.sheet.Sheet:
    return _open(TABLE_1_4_DIR / f"{year % 100}in14ar.xls")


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


def _header(year: int, letters: str) -> tuple[str, ...]:
    """The distinct headings over a column, without footnote markers."""
    texts: list[str] = []
    for row_number in HEADER_ROWS:
        heading = _heading(_sheet(year), row_number, _column_index(letters))
        text = " ".join(heading.split())
        text = FOOTNOTE.sub("", text)
        if text and text not in texts:
            texts.append(text)
    return tuple(texts)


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


@cache
def _built(package_id: str, year: int) -> tuple[tuple[Any, ...], tuple[Any, ...]]:
    package = load_source_package(package_id)
    cells = tuple(package.build_source_cells(year))
    return cells, tuple(package.build_facts(year, cells=list(cells)))


@cache
def _facts(package_id: str, year: int) -> dict[str, Any]:
    """The package's facts, built at the tax year they publish."""
    _, facts = _built(package_id, year)
    return {fact.source_record_id: fact for fact in facts}


def _new_fact(year: int, value_id: str, measure_id: str) -> Any:
    record_id = f"irs_soi.ty{year}.table_1_4.{value_id}.{measure_id}"
    return _facts("soi-table-1-4", year)[record_id]


def _ht2_us_total(year: int, measure_id: str) -> int:
    """Historic Table 2's US total for the line, in the fact's unit.

    The total is read from the file. Where a national package builds the year,
    its fact for the line must be that cell too.
    """
    variable = LINES[measure_id].variable
    total = int(_ht2_us_row(year)[variable].replace(",", "")) * _scale(measure_id)
    if year in HT2_PACKAGES:
        record_id = f"irs_soi.ty{year}.historic_table_2.us.all.{measure_id}"
        fact = _facts(HT2_PACKAGES[year], year)[record_id]
        assert fact.layout.source_column_id == variable
        assert fact.value == total, (year, measure_id)
    return total


@pytest.mark.parametrize("year", YEARS)
def test_every_new_fact_is_its_published_cell(year):
    """Exhaustive: eight measures at the 20 all-returns rows of the year."""
    cells, _ = _built("soi-table-1-4", year)
    address_by_key = {build_source_cell_key(cell): cell.address for cell in cells}
    new = [
        fact
        for fact in _facts("soi-table-1-4", year).values()
        if fact.layout.measure_id in LINES
    ]

    assert len(new) == len(LINES) * len(ROWS) == 160
    for row_number, value_id in ROWS.items():
        # After the package's 37 earlier measures, in the file's order.
        for ordinal, (measure_id, line) in enumerate(LINES.items(), start=37):
            fact = _new_fact(year, value_id, measure_id)
            letters = line.columns[year]
            cell = _number(year, row_number, letters)
            # The value cell and the column number the measure guards.
            addresses = {address_by_key[key] for key in fact.source_cell_keys}
            where = f"{year}:{value_id}:{measure_id}"
            assert fact.value == cell * _scale(measure_id), where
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

    The column moves between the TY2021 and TY2022 layouts. Each measure
    guards the column number row 8 prints, so a read of another column fails
    the build. Here the headings tie that number to the line.
    """
    for measure_id, line in LINES.items():
        letters = line.columns[year]
        number = _number(year, COLUMN_NUMBER_ROW, letters)
        assert _header(year, letters) == line.header, (year, measure_id)
        # Column B is number 1, so a column's number is its index from A.
        assert number == _column_index(letters), (year, measure_id)
    assert _sheet(year).cell_value(8, 0) == "All returns, total"
    assert _sheet(year).cell_value(28, 0) == "Taxable returns, total"


@pytest.mark.parametrize("year", YEARS)
def test_table_1_1_taxable_income_is_for_taxable_returns_only(year):
    """Why the all-returns taxable income comes from Table 1.4.

    Table 1.1 prints "Taxable income" (columns K and L) under its "Taxable
    returns" heading, not under "All returns". A return with taxable income
    whose credits remove all its tax is not a taxable return, so Table 1.1's
    count is 0.81 to 0.86 of Table 1.4's all-returns count.
    """
    sheet = _open(TABLE_1_1_DIR / f"{year % 100}in11si.xls")
    assert _heading(sheet, 3, _column_index("B")) == "All returns"
    for letters in ("K", "L"):
        assert _heading(sheet, 3, _column_index(letters)) == "Taxable returns"
        assert _heading(sheet, 4, _column_index(letters)) == "Taxable income"
    assert sheet.cell_value(9, 0) == "All returns"
    all_returns = _number(year, 9, LINES["taxable_income_returns"].columns[year])

    assert 0.80 <= sheet.cell_value(9, _column_index("K")) / all_returns <= 0.87


@pytest.mark.parametrize("year", YEARS)
def test_no_two_measures_read_one_column(year):
    """One id for one column: the package's 45 measures read 45 columns."""
    payload = yaml.safe_load(
        (IRS_SOI_PACKAGES / "table_1_4" / "source_package.yaml").read_text()
    )
    (record_set,) = payload["record_sets"]
    columns: dict[str, str] = {}
    for measure in record_set["measures"]:
        if year not in measure.get("years", YEARS):
            continue
        letters = measure["column_by_year"][year]
        assert letters not in columns, (year, measure["measure_id"], columns[letters])
        columns[letters] = measure["measure_id"]

    assert len(columns) == {2020: 37, 2021: 45, 2022: 45, 2023: 45}[year]
    assert {columns[line.columns[year]] for line in LINES.values()} == set(LINES)


@pytest.mark.parametrize("year", YEARS)
def test_agi_classes_add_up_to_the_all_returns_fact(year):
    """The 19 classes add up to the total within the cells' rounding.

    The publisher rounds each of the 20 cells to a return or to $1,000, so
    the classes can miss the total by half a unit per cell: 10 units. They
    miss by at most 3.
    """
    for measure_id in LINES:
        total = _new_fact(year, "all", measure_id).value
        classes = sum(
            _new_fact(year, value_id, measure_id).value
            for value_id in ROWS.values()
            if value_id != "all"
        )
        assert abs(classes - total) <= 10 * _scale(measure_id), (year, measure_id)


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (
            2020,
            {
                "taxable_interest_returns": 0.9959,
                "taxable_interest_amount": 1.0083,
                "ordinary_dividends_returns": 1.0046,
                "ordinary_dividends_amount": 1.0156,
                "qualified_dividends_returns": 1.0048,
                "qualified_dividends_amount": 1.0161,
                "taxable_income_returns": 1.0023,
                "taxable_income_amount": 1.0028,
            },
        ),
        (
            2021,
            {
                "taxable_interest_returns": 1.0093,
                "taxable_interest_amount": 0.9987,
                "ordinary_dividends_returns": 1.0057,
                "ordinary_dividends_amount": 1.0053,
                "qualified_dividends_returns": 1.0039,
                "qualified_dividends_amount": 1.0076,
                "taxable_income_returns": 1.0031,
                "taxable_income_amount": 1.0008,
            },
        ),
        (
            2022,
            {
                "taxable_interest_returns": 1.0056,
                "taxable_interest_amount": 1.0036,
                "ordinary_dividends_returns": 1.0049,
                "ordinary_dividends_amount": 1.0099,
                "qualified_dividends_returns": 1.0041,
                "qualified_dividends_amount": 1.0125,
                "taxable_income_returns": 1.0058,
                "taxable_income_amount": 1.0030,
            },
        ),
        (
            2023,
            {
                "taxable_interest_returns": 1.0044,
                "taxable_interest_amount": 1.0075,
                "ordinary_dividends_returns": 1.0069,
                "ordinary_dividends_amount": 1.0129,
                "qualified_dividends_returns": 1.0089,
                "qualified_dividends_amount": 1.0168,
                "taxable_income_returns": 1.0045,
                "taxable_income_amount": 1.0033,
            },
        ),
    ],
)
def test_the_new_totals_track_the_historic_table_2_us_row(year, expected):
    """Differential check against the other IRS tabulation of the same line.

    Table 1.4 estimates all returns from the SOI sample; Historic Table 2
    tabulates the state data. For one tax year their totals of each line are
    within 2% of each other: 0.9959 to 1.0168 over the four years.
    """
    ratios = {
        measure_id: round(
            _new_fact(year, "all", measure_id).value / _ht2_us_total(year, measure_id),
            4,
        )
        for measure_id in LINES
    }

    assert ratios == expected
    assert all(0.97 <= ratio <= 1.03 for ratio in ratios.values())


@pytest.mark.parametrize("year", YEARS)
def test_a_column_one_place_over_fails_the_ratio_check(year):
    """A read of either neighbouring column would not track Historic Table 2.

    The ratio of each neighbouring cell to the same Historic Table 2 total
    is outside 0.97 to 1.03; the closest is TY2022's "Other earned income"
    amount beside the taxable interest returns, at 1.0795.
    """
    for measure_id, line in LINES.items():
        ht2 = _ht2_us_total(year, measure_id) / _scale(measure_id)
        index = _column_index(line.columns[year])
        for neighbour in (index - 1, index + 1):
            letters = _column_letters(neighbour)
            ratio = _number(year, 9, letters) / ht2
            assert not 0.97 <= ratio <= 1.03, (year, measure_id, letters, ratio)


def test_the_new_measures_carry_historic_table_2s_identity():
    """Every IRS SOI package declares each line with one id, unit and scale.

    Historic Table 2's national packages declare the line at its variable;
    Table 1.4 now declares it too. The state, district, Table 2.1 and Table
    4.3 packages that read the same lines use the same id, unit, scale and
    label; Table 1.2 labels its taxable income amount otherwise. (The
    filing-season packages use some of these ids for their in-season counts,
    under concepts of their own.)
    """
    declared: dict[str, set[str]] = {measure_id: set() for measure_id in LINES}
    by_concept = {line.concept: measure_id for measure_id, line in LINES.items()}
    for path in sorted(IRS_SOI_PACKAGES.glob("*/source_package.yaml")):
        package_dir = path.parent.name
        for record_set in yaml.safe_load(path.read_text())["record_sets"]:
            for measure in record_set.get("measures", ()):
                if measure.get("concept") not in by_concept:
                    continue
                measure_id = by_concept[measure["concept"]]
                line = LINES[measure_id]
                where = f"{package_dir}:{measure['measure_id']}"
                assert measure["measure_id"] == measure_id, where
                assert measure["label"] == OTHER_LABELS.get(
                    (package_dir, measure_id), line.label
                ), where
                assert measure["unit"] == (
                    "usd" if measure_id.endswith("_amount") else "count"
                ), where
                assert measure.get("value_scale", 1) == _scale(measure_id), where
                if package_dir in HT2_NATIONAL_DIRS:
                    assert measure["source_column_id"] == line.variable, where
                declared[measure_id].add(package_dir)

    for measure_id, packages in declared.items():
        assert HT2_NATIONAL_DIRS | {"table_1_4"} <= packages, measure_id


@pytest.mark.parametrize("year", sorted(HT2_PACKAGES))
def test_seven_classes_share_a_key_with_historic_table_2s_us_row(year):
    """A consumer can join the two tabulations of each line on its key.

    Where a Table 1.4 row has the bounds of a Historic Table 2 class, the two
    facts of a line share a semantic key: 8 lines at 7 classes. Chronicle
    keeps both values, as it does for the lines Table 1.4 already read
    (chronicle#295). No other new fact shares a key with Historic Table 2.
    """
    ht2_keys = {
        build_semantic_fact_key(fact): fact
        for fact in _facts(HT2_PACKAGES[year], year).values()
    }
    shared = {}
    for value_id in ROWS.values():
        for measure_id in LINES:
            fact = _new_fact(year, value_id, measure_id)
            twin = ht2_keys.get(build_semantic_fact_key(fact))
            if twin is not None:
                assert twin.layout.measure_id == measure_id
                assert twin.layout.source_column_id == LINES[measure_id].variable
                shared[(value_id, measure_id)] = twin

    assert len(shared) == len(LINES) * len(CLASSES_IN_BOTH) == 56
    assert {value_id for value_id, _ in shared} == CLASSES_IN_BOTH
