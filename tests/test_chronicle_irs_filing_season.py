"""The IRS's in-season returns are distinct, source-backed snapshots.

Weeks 21 and 30 have one package a tax year. Week 47 of tax year 2024 has two:
``soi-filing-season-week47-2024-eitc-total`` came first with the earned income
credit, and ``soi-filing-season-week47-2024`` reads the other lines.
"""

from dataclasses import replace
from functools import cache
from hashlib import sha256

import openpyxl
import pytest
import xlrd

from chronicle.consumer_contract import consumer_fact_rows
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package
from chronicle.sources.cells import validate_source_cells

WEEK_47_EITC = "soi-filing-season-week47-2024-eitc-total"
# Published rows that a week 47 package does not read: two credits that no later
# table prints, and the credit that the first week 47 package reads.
UNREAD_ROWS = {(2023, 47): {121, 122, 123, 124}, (2024, 47): {115, 116}}


def _published(path):
    """The printed table as {(row, column): value}, from .xls or .xlsx."""
    if path.suffix == ".xls":
        sheet = xlrd.open_workbook(path).sheet_by_name("Filing Season")
        values = (sheet.row_values(index) for index in range(sheet.nrows))
    else:
        workbook = openpyxl.load_workbook(path, data_only=True)
        values = workbook["Filing Season"].values
    return {
        (row, column): value
        for row, line in enumerate(values, 1)
        for column, value in enumerate(line, 1)
    }


@cache
def _rows(package_id, year):
    package = load_source_package(package_id)
    facts = package.build_facts(year, cells=package.build_source_cells(year))
    return consumer_fact_rows(facts)


def _by_line(rows):
    """One row per (measure, income class); a second one is an error."""
    lines = {
        (
            row["observed_measure"]["source_measure_id"],
            row["dimensions"]["income_range"],
        ): row
        for row in rows
    }
    assert len(lines) == len(rows)
    return lines


@cache
def _week_47(year):
    rows = _rows(f"soi-filing-season-week47-{year}", year)
    if year == 2024:
        rows = [*rows, *_rows(WEEK_47_EITC, year)]
    return _by_line(rows)


@pytest.mark.parametrize(
    ("year", "week", "cutoff", "digest"),
    [
        (
            2023,
            47,
            "2024-11-21",
            "ae5ba048953051a4d290950567b050e52dcddf5c058e3b5cda96afedc371a40c",
        ),
        (
            2024,
            47,
            "2025-11-20",
            "5b8f05734ec3f4ad68c51ee8add91510ce209492c301786f17f50b22cc00adb3",
        ),
        (
            2024,
            21,
            "2025-05-22",
            "4a20b0c67e9296c2c401b43deb7bcc4f7fa54925266f43d72e379687e2d57051",
        ),
        (
            2024,
            30,
            "2025-07-24",
            "59bcc4f111cd7ef51bd3a5c36442d0d6c87f5f269399154bb0a0a20e4cc49387",
        ),
        (
            2025,
            21,
            "2026-05-28",
            "c2bb465f6c12eaa5d1eb8cfb9132b8c14b5619655d5e9c5810fb45b5d763312c",
        ),
        (
            2025,
            30,
            "2026-07-30",
            "c36eda3e737c0b9b77e0c46f53e134158b4e1584fdb7d9968d8a82bf0416035c",
        ),
    ],
)
def test_published_cells_and_partial_return_universe(year, week, cutoff, digest):
    package = load_source_package(f"soi-filing-season-week{week}-{year}")
    filename = f"{year - 1999}inweek{week}.{'xls' if year == 2023 else 'xlsx'}"
    root = package.package_path.parents[2]
    path = root / "db" / package.artifact.resource_directory / filename
    assert sha256(path.read_bytes()).hexdigest() == digest
    sheet = _published(path)

    cells = package.build_source_cells(year)
    assert validate_source_cells(cells).valid
    facts = package.build_facts(year, cells=cells)
    assert validate_facts(facts).valid
    rows = consumer_fact_rows(facts)
    # The lines run from row 11 to the note on combined cells, and every one is
    # read except the declared rows.
    note_row = next(
        row
        for (row, column), value in sheet.items()
        if column == 1 and str(value).startswith("** Data combined")
    )
    unread = UNREAD_ROWS.get((year, week), set())
    sheet_rows = [row for row in range(11, note_row) if row not in unread]
    assert len(sheet_rows) == (114 if (year, week) == (2024, 47) else 116)
    assert len({r["aggregate_fact_key"] for r in rows}) == len(rows)
    assert len(rows) == len(sheet_rows) * 17
    # Footnote [1] says which returns the table leaves out.
    (footnote,) = (
        " ".join(value.split())
        for value in sheet.values()
        if str(value).startswith("[1]")
    )

    # The title names the week and the day that the table runs to.
    title = " ".join(sheet[1, 1].split())

    # Every file publishes the rectangle in the same order.
    # Read the money/count captions independently of Chronicle's selectors.
    for record_index, row in enumerate(rows):
        line_index, column_offset = divmod(record_index, 17)
        sheet_row = sheet_rows[line_index]
        column = column_offset + 2
        heading = sheet[sheet_row, 1].strip()
        is_dollars = (
            heading == "Adjusted gross income"
            or heading == "Amount"
            or heading.endswith(": Amount")
        )
        scale = 1000 if is_dollars else 1
        assert row["value"] == sheet[sheet_row, column] * scale
        assert row["observed_measure"]["unit"] == ("usd" if is_dollars else "count")
        assert row["source"]["url"] == f"https://www.irs.gov/pub/irs-soi/{filename}"
        assert digest in row["source"]["raw_r2_uri"]
        assert row["period"] == {"type": "tax_year", "value": year}
        assert row["dimensions"]["filing_season_week"] == week
        assert row["dimensions"]["processing_cutoff"] == cutoff
        # The label's own words name the same week and day.
        assert f"filing season week={week}," in row["label"]
        assert f"processing cutoff={cutoff.replace('-', ' ')})" in row["label"]
        period_label = row["period_coverage"]["source_period_label"]
        assert f"(through {period_label})" in title
        assert row["period_coverage"]["notes"] == footnote
        assert row["period_coverage"]["basis"] == "tax"
        assert bool(row["lineage"]["source_cell_keys"])
        assert (row["dimensions"]["income_range"] == "all") == (column == 2)
        assert (row["layout"]["table_record_kind"] == "total") == (column == 2)

    # Pin the comparison's central series; SALT is an amount-only row.
    national = {
        r["observed_measure"]["source_measure_id"]: r
        for r in rows
        if r["dimensions"]["income_range"] == "all"
    }
    for measure, number in {
        "return_count": 11,
        "standard_deduction_returns": 54,
        "standard_deduction_amount": 55,
        "total_itemized_deductions_returns": 60,
        "total_itemized_deductions_amount": 61,
        "limited_state_local_taxes_amount": 64,
        "charitable_amount": 70,
    }.items():
        expected = sheet[number, 2]
        if measure.endswith("_amount"):
            expected *= 1000
        assert national[measure]["value"] == expected
    assert "limited_state_local_taxes_returns" not in national
    if (year, week) == (2025, 30):
        assert national["return_count"]["value"] == 147_524_776
        assert national["total_itemized_deductions_returns"]["value"] == 16_223_991


def test_week_47_gives_the_same_lines_and_classes_in_both_years():
    """Each fact of one year has one fact of the other to compare it with."""
    lines_2023, lines_2024 = _week_47(2023), _week_47(2024)
    assert set(lines_2023) == set(lines_2024)
    assert len(lines_2023) == 116 * 17
    for line, row in lines_2023.items():
        other = lines_2024[line]
        for field in ("source_concept", "unit"):
            assert row["observed_measure"][field] == other["observed_measure"][field]
        assert row["geography"] == other["geography"]
        assert row["entity"] == other["entity"]


@pytest.mark.parametrize("year", [2023, 2024])
def test_week_47_uses_the_ids_and_wording_of_week_30(year):
    """Only the year, the week, the cutoff and the wages caption differ."""
    week_30 = _by_line(_rows("soi-filing-season-week30-2024", 2024))
    week_47 = _by_line(_rows(f"soi-filing-season-week47-{year}", year))
    credit = {line for line in week_30 if "total_earned_income_credit" in line[0]}
    assert len(credit) == 2 * 17
    assert set(week_47) == set(week_30) - (credit if year == 2024 else set())
    replaced = {
        "filing_season_week": 47,
        "processing_cutoff": {2023: "2024-11-21", 2024: "2025-11-20"}[year],
    }

    for line, row in week_47.items():
        other = week_30[line]
        assert row["lineage"]["source_record_id"] == (
            other["lineage"]["source_record_id"]
            .replace("ty2024", f"ty{year}")
            .replace("week30", "week47")
        )
        assert (
            row["layout"]["record_set_spec_id"]
            == (other["layout"]["record_set_spec_id"])
        )
        assert (
            row["dimension_value_labels"]["income_range"]
            == (other["dimension_value_labels"]["income_range"])
        )
        assert row["dimension_value_labels"]["filing_season_week"] == {"47": "47"}
        assert row["provenance_class"] == other["provenance_class"]
        assert row["assertion"] == other["assertion"]
        # The domain and the income bounds are week 30's.
        universe = other["universe_constraints"]
        assert row["universe_constraints"] == {
            **universe,
            "constraints": [
                {**limit, "value": replaced.get(limit["variable"], limit["value"])}
                for limit in universe["constraints"]
            ],
        }
        label = other["layout"]["measure_label"]
        if year == 2023:
            # The IRS renamed this line for tax year 2024.
            label = label.replace("Total wages", "Salaries and wages")
        assert row["layout"]["measure_label"] == label


@pytest.mark.parametrize("year", [2023, 2024])
def test_the_income_classes_add_up_to_the_total(year):
    """To within the IRS's rounding: 3 returns, or 3 of its thousands of dollars."""
    lines = _week_47(year)
    for measure in {measure for measure, _ in lines}:
        classes = [
            row["value"]
            for (other, band), row in lines.items()
            if other == measure and band != "all"
        ]
        unit = 1000 if measure.endswith(("_amount", "_gross_income")) else 1
        assert len(classes) == 16
        assert abs(sum(classes) - lines[measure, "all"]["value"]) <= 3 * unit, measure


@pytest.mark.parametrize(
    ("measures", "growth"),
    [
        (("adjusted_gross_income",), 8.8),
        (("limited_state_local_taxes_amount",), -1.2),
        (("taxable_interest_amount",), 33.7),
        (("total_earned_income_credit_amount",), 8.8),
        (
            (
                "nonrefundable_child_tax_credit_and_or_credit_for_other_dependents"
                "_amount",
                "refundable_child_tax_credit_or_additional_child_tax_credit_amount",
            ),
            -0.1,
        ),
    ],
)
def test_published_growth_between_the_two_years(measures, growth):
    """A reader who divides one year's fact by the other's gets the IRS's growth."""
    before, after = (
        sum(_week_47(year)[measure, "all"]["value"] for measure in measures)
        for year in (2023, 2024)
    )
    assert round(100 * (after / before - 1), 1) == growth


@pytest.mark.parametrize(
    ("address", "text"),
    [
        ("A1", "Table 1.  All Individual Returns, Tax Year 2024"),
        ("A2", "(Money amounts are in millions of dollars)"),
        ("C4", "$1 under\n$5,000"),
        ("A16", "Total wages:\n    Number of returns"),
        # An amount row is only "Amount": the line above names it.
        ("A63", "Personal property taxes deduction:\n    Number of returns"),
        ("A125", "Total overpayments:\n    Number of returns"),
    ],
)
def test_a_changed_heading_stops_the_2023_build(address, text):
    package = load_source_package("soi-filing-season-week47-2023")
    cells = package.build_source_cells(2023)
    changed = [
        replace(cell, raw_value=text, display_value=text)
        if cell.address == address
        else cell
        for cell in cells
    ]
    assert changed != cells
    with pytest.raises(ValueError, match="expected"):
        package.build_facts(2023, cells=changed)


def test_the_2024_rows_do_not_fit_the_2023_workbook():
    """Four rows more in the 2023 table: 2024's row numbers would read others."""
    package = load_source_package("soi-filing-season-week47-2024")
    # Put 2024's title and wages caption on the 2023 table: the other guards hold.
    headings = {
        cell.address: cell.raw_value
        for cell in package.build_source_cells(2024)
        if cell.address in ("A1", "A16")
    }
    cells = [
        replace(cell, raw_value=headings.get(cell.address, cell.raw_value))
        for cell in load_source_package(
            "soi-filing-season-week47-2023"
        ).build_source_cells(2023)
    ]
    with pytest.raises(ValueError, match="Tax due at time of filing"):
        package.build_facts(2024, cells=cells)
