"""Monthly SNAP participation and benefits for fiscal years 2025 and 2026.

- ``usda-snap-fy2025-monthly-state-caseloads`` now reads FY25.xlsx in the
  publisher's ``snap-zip-fy69tocurrent-11.zip`` (sheets dated 11/13/2026), in
  place of FY25.xlsx in the ``-6`` zip (sheets dated 06/13/2025), which held
  October 2024 to March 2025 and printed '--' for the later months. It now
  covers all twelve months, October 2024 to September 2025.
- ``usda-snap-fy2026-monthly-state-caseloads`` reads FY26.xlsx in the same zip:
  October 2025 to August 2026. September 2026 prints '--'.

Each package emits, for every published month, the households (column B),
persons (column C) and benefit cost (column D) of the 50 states, DC, Guam and
the Virgin Islands, and the same three cells of the US Summary sheet's row.
The geography blocks' "Total" rows emit no facts: for fiscal year 2026 they
cover the published months only.

The cell, completeness and guard tests read the publisher workbooks directly
with zipfile and openpyxl and find the geography blocks by their names, not
through Chronicle's parsers or the packages' row numbers. The revision test
finds the -6 cells by the packages' own addresses, after checking that the
layout is the same, and the differential test compares the two package YAMLs.
The guard tests edit copies of FY25.xlsx; none edits FY26.xlsx.
"""

from __future__ import annotations

import hashlib
import io
import re
import shutil
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest
import yaml

from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.core import validate_facts
from chronicle.source_package import SOURCE_PACKAGE_ALIASES, load_source_package
from chronicle.sources.admin_packages import (
    PACKAGE_BUILDERS,
    SNAP_FY2026_PACKAGE_ID,
    SNAP_PACKAGE_ID,
    build_usda_snap_monthly_package,
)
from chronicle.sources.cells import validate_source_cells
from chronicle.suite import build_source_suite

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "db" / "data" / "usda_snap" / "fy69_to_current"
PACKAGES_ROOT = REPO_ROOT / "packages"
ZIP = DATA_DIR / "snap-zip-fy69tocurrent-11.zip"
EARLIER_ZIP = DATA_DIR / "snap-zip-fy69tocurrent-6.zip"
SHA256 = "3feaab40ff04c232351fb5cd4f74378cd071c061f87c5e71e4c2e0b1f601a611"
SIZE = 1_662_747
SOURCE_URL = (
    "https://www.fna.usda.gov/sites/default/files/resource-files/"
    "snap-zip-fy69tocurrent-11.zip"
)

FY2025 = SNAP_PACKAGE_ID
FY2026 = SNAP_FY2026_PACKAGE_ID
# package -> (fiscal year, workbook member, manifest, published months)
PACKAGES = {
    FY2025: (
        2025,
        "FY25.xlsx",
        DATA_DIR / "manifest_fy2025_monthly_source_package.yaml",
        ("2024-10", "2024-11", "2024-12")
        + tuple(f"2025-{month:02d}" for month in range(1, 10)),
    ),
    FY2026: (
        2026,
        "FY26.xlsx",
        DATA_DIR / "manifest_fy2026_monthly_source_package.yaml",
        ("2025-10", "2025-11", "2025-12")
        + tuple(f"2026-{month:02d}" for month in range(1, 9)),
    ),
}
# concept -> (column, header cell, header text, unit, entity, entity role)
CONCEPTS = {
    "usda_snap.monthly_participating_households": (
        "B",
        "B7",
        "Household",
        "count",
        "household",
        "snap_household",
    ),
    "usda_snap.monthly_participating_persons": (
        "C",
        "C7",
        "Persons",
        "count",
        "person",
        "snap_participant",
    ),
    "usda_snap.monthly_benefits": (
        "D",
        "D6",
        "Cost",
        "usd",
        "government",
        "snap_program",
    ),
}
RECORD_SET_SPECS = {
    f"usda_snap.monthly_{scope}_{measure}.v1"
    for scope in ("state", "national")
    for measure in ("households", "persons", "benefits")
}
REGION_SHEETS = ("NERO", "MARO", "SERO", "MWRO", "SWRO", "MPRO", "WRO")
US_SUMMARY = "US Summary"
# Blocks that print '--' in every month of both files.
UNPUBLISHED_BLOCKS = {
    "Puerto Rico",
    "American Samoa",
    "Commonwealth of Northern Mariana Islands",
}
GUAM, VIRGIN_ISLANDS = "0400000US66", "0400000US78"
# 53 geographies x 3 measures + 3 national cells, per published month.
FACTS_PER_MONTH = 53 * 3 + 3


def _title(fiscal_year: int) -> str:
    return (
        "SNAP Monthly State Participation and Benefit Summary P-EBT/Other "
        f"Excluded - Public Data, Fiscal Year {fiscal_year}"
    )


def _book(member: str, path: Path = ZIP):
    with zipfile.ZipFile(path) as archive:
        content = archive.read(member)
    return openpyxl.load_workbook(io.BytesIO(content), data_only=True)


def _is_number(value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _month_label(period: str) -> str:
    return datetime.strptime(period, "%Y-%m").strftime("%b %Y")


def _blocks(book) -> dict[str, tuple[str, int]]:
    """Every geography block, by name: (sheet, heading row). A block is a name
    in column A followed by twelve month rows and a "Total" row. The regional
    sheets' own totals (a block named after its sheet, such as "NERO") are
    left out; the US Summary sheet's one block is the national row."""
    blocks: dict[str, tuple[str, int]] = {}
    for sheet_name in (*REGION_SHEETS, US_SUMMARY):
        sheet = book[sheet_name]
        for row in range(1, sheet.max_row - 12):
            name = sheet.cell(row, 1).value
            if (
                isinstance(name, str)
                and sheet.cell(row + 13, 1).value == "Total"
                and name not in REGION_SHEETS
            ):
                assert name not in blocks, name
                blocks[name] = (sheet_name, row)
    return blocks


def _month_row(sheet, heading_row: int, period: str) -> int:
    rows = [
        row
        for row in range(heading_row + 1, heading_row + 13)
        if sheet.cell(row, 1).value == _month_label(period)
    ]
    assert len(rows) == 1, (sheet.title, heading_row, period)
    return rows[0]


def _block_name(fact) -> str:
    return US_SUMMARY if fact.geography.level == "country" else fact.geography.name


@pytest.fixture(scope="module")
def built():
    built_packages = {}
    for package_id, (fiscal_year, _, _, _) in PACKAGES.items():
        package = load_source_package(package_id)
        cells = package.build_source_cells(fiscal_year)
        records = package.build_source_records(fiscal_year, cells=cells)
        facts = package.build_facts(fiscal_year, cells=cells)
        assert validate_source_cells(cells).valid
        assert validate_facts(facts).valid
        assert validate_consumer_fact_contract(facts).valid
        built_packages[package_id] = (
            cells,
            {record.source_record_id: record for record in records},
            facts,
        )
    return built_packages


@pytest.fixture(scope="module")
def books():
    return {
        package_id: _book(member) for package_id, (_, member, _, _) in PACKAGES.items()
    }


def test_both_packages_are_generated_and_aliased():
    for package_id in PACKAGES:
        assert package_id in PACKAGE_BUILDERS
        assert (PACKAGES_ROOT / SOURCE_PACKAGE_ALIASES[package_id]).joinpath(
            "source_package.yaml"
        ) == REPO_ROOT / PACKAGE_BUILDERS[package_id][0]


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_manifest_registers_the_11_zip(package_id):
    """Both manifests register the -11 zip under the R2 object that the
    FY2024 annual package's manifest records for the same bytes
    (chronicle#243 asks whether a package may cite a sibling's object)."""
    fiscal_year, _, manifest_path, _ = PACKAGES[package_id]
    manifest = yaml.safe_load(manifest_path.read_text())
    sibling = yaml.safe_load((DATA_DIR / "manifest.yaml").read_text())
    entry = manifest["files"][fiscal_year]
    sibling_r2 = sibling["files"][2024]["storage"]["r2"]

    assert manifest["package_id"] == package_id
    assert list(manifest["files"]) == [fiscal_year]
    assert hashlib.sha256(ZIP.read_bytes()).hexdigest() == SHA256
    assert entry["filename"] == ZIP.name
    assert entry["source_url"] == SOURCE_URL
    assert entry["sha256"] == SHA256 == sibling["files"][2024]["sha256"]
    assert entry["size_bytes"] == SIZE == ZIP.stat().st_size
    assert entry["fetched_at"] == "2026-11-26T14:04:23+00:00"
    assert entry["storage"]["r2"] == sibling_r2
    assert entry["storage"]["r2"]["key"].endswith(f"/{SHA256}/{ZIP.name}")


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_counts_measures_and_provenance(built, package_id):
    cells, _, facts = built[package_id]
    fiscal_year, member, manifest_path, months = PACKAGES[package_id]
    entry = yaml.safe_load(manifest_path.read_text())["files"][fiscal_year]
    with zipfile.ZipFile(ZIP) as archive:
        member_sha256 = hashlib.sha256(archive.read(member)).hexdigest()
    declarations = yaml.safe_load(
        (REPO_ROOT / PACKAGE_BUILDERS[package_id][0]).read_text()
    )

    assert len(cells) == 6_288
    assert len(facts) == FACTS_PER_MONTH * len(months)
    assert len(facts) == {FY2025: 1_944, FY2026: 1_782}[package_id]
    assert {item["record_set_spec_id"] for item in declarations["record_sets"]} == (
        RECORD_SET_SPECS
    )
    assert tuple(sorted({fact.period.value for fact in facts})) == months
    assert {fact.period.type for fact in facts} == {"month"}
    assert {fact.provenance_class for fact in facts} == {"administrative"}
    assert {fact.aggregation.method for fact in facts} == {"sum"}
    assert Counter(fact.measure.concept for fact in facts) == {
        concept: len(facts) // 3 for concept in CONCEPTS
    }
    assert Counter(fact.geography.level for fact in facts) == {
        "state": 53 * 3 * len(months),
        "country": 3 * len(months),
    }
    for fact in facts:
        _, _, _, unit, entity, role = CONCEPTS[fact.measure.concept]
        assert (fact.measure.unit, fact.entity.name, fact.entity.role) == (
            unit,
            entity,
            role,
        ), fact.source_record_id
        assert fact.source.source_file == f"{ZIP.name}!{member}"
        assert fact.source.source_sha256 == member_sha256
        assert fact.source.url == SOURCE_URL
        assert fact.source.raw_r2_uri == entry["storage"]["r2"]["uri"]
        assert fact.source.vintage == (
            f"fiscal_year_{fiscal_year}_through_{months[-1].replace('-', '_')}"
        )
        assert fact.source_cell_keys
    for period in months:
        for concept in CONCEPTS:
            assert (
                sum(
                    fact.period.value == period
                    and fact.measure.concept == concept
                    and fact.geography.level == "state"
                    for fact in facts
                )
                == 53
            )


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_every_fact_is_its_cell(built, books, package_id):
    """Each fact is the cell of its geography block (found by name) in the
    row of its month (found by label) and its measure's column."""
    _, records, facts = built[package_id]
    fiscal_year = PACKAGES[package_id][0]
    book = books[package_id]
    blocks = _blocks(book)
    for sheet in book.worksheets:
        assert sheet["A2"].value == _title(fiscal_year)
        assert sheet["F1"].value == "11/13/2026"
        for column, address, header, *_ in CONCEPTS.values():
            assert sheet[address].value == header, (sheet.title, address)

    for fact in facts:
        sheet_name, heading_row = blocks[_block_name(fact)]
        sheet = book[sheet_name]
        row = _month_row(sheet, heading_row, fact.period.value)
        column = CONCEPTS[fact.measure.concept][0]
        record = records[fact.source_record_id]

        assert fact.value == sheet[f"{column}{row}"].value, fact.source_record_id
        assert record.source_cell_addresses[0] == f"{column}{row}"
        assert sheet.cell(row, 1).value != "Total"


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_every_published_cell_is_a_fact(built, books, package_id):
    """Completeness: every numeric household, person or cost cell in a month
    row of a geography block or the US Summary block is exactly one fact, and
    no '--' cell is one. The seven regional-office blocks are left out here and
    emit no facts."""
    _, _, facts = built[package_id]
    book = books[package_id]
    blocks = _blocks(book)
    by_cell = Counter(
        (_block_name(fact), fact.period.value, fact.measure.concept) for fact in facts
    )
    published = 0

    assert len(blocks) == 53 + len(UNPUBLISHED_BLOCKS) + 1
    for name, (sheet_name, heading_row) in blocks.items():
        sheet = book[sheet_name]
        for row in range(heading_row + 1, heading_row + 13):
            period = datetime.strptime(sheet.cell(row, 1).value, "%b %Y").strftime(
                "%Y-%m"
            )
            for concept, (column, *_) in CONCEPTS.items():
                value = sheet[f"{column}{row}"].value
                key = (name, period, concept)
                if _is_number(value):
                    published += 1
                    assert by_cell[key] == 1, key
                else:
                    assert value == "--", key
                    assert key not in by_cell
                    if name not in UNPUBLISHED_BLOCKS:
                        # Only September 2026 is unpublished outside the three
                        # territories that print no months.
                        assert (package_id, period) == (FY2026, "2026-09"), key
    assert published == len(facts) == sum(by_cell.values())
    assert UNPUBLISHED_BLOCKS.isdisjoint(fact.geography.name for fact in facts)
    assert {"0400000US60", "0400000US69", "0400000US72"}.isdisjoint(
        fact.geography.id for fact in facts
    )
    assert {GUAM, VIRGIN_ISLANDS, "0400000US11"} <= {
        fact.geography.id for fact in facts
    }


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_states_sum_to_the_us_summary_row(built, package_id):
    """The 53 geographies' cells of a month add up exactly to the US Summary
    cell of that month, in each of the three columns."""
    _, _, facts = built[package_id]
    states: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    national: dict[tuple[str, str], Decimal] = {}
    for fact in facts:
        key = (fact.period.value, fact.measure.concept)
        if fact.geography.level == "country":
            assert fact.geography.id == "0100000US"
            national[key] = Decimal(str(fact.value))
        else:
            states[key] += Decimal(str(fact.value))

    assert len(national) == 3 * len(PACKAGES[package_id][3])
    assert dict(states) == national


def test_each_month_of_2025_is_published_once(built):
    """January to September 2025 are in FY25.xlsx and October to December in
    FY26.xlsx. Across the two packages each of those months has exactly one
    month's facts, as published."""
    counts = Counter(
        fact.period.value
        for package_id in PACKAGES
        for fact in built[package_id][2]
        if fact.period.value.startswith("2025-")
    )

    assert counts == {f"2025-{month:02d}": FACTS_PER_MONTH for month in range(1, 13)}


def test_fy2026_total_row_and_september_are_not_facts(built, books):
    """FY26.xlsx's "Total" rows average or add the eleven published months;
    the package emits no fact from them or from September 2026's '--'."""
    _, _, facts = built[FY2026]
    sheet = books[FY2026][US_SUMMARY]

    assert sheet["A20"].value == "Sep 2026"
    assert [sheet[f"{column}20"].value for column in "BCD"] == ["--"] * 3
    assert sheet["A21"].value == "Total"
    totals = [sheet[f"{column}21"].value for column in "BCD"]
    assert totals == [
        pytest.approx(20_524_160.2727),
        pytest.approx(37_840_558.0909),
        78_578_233_078,
    ]
    assert "2026-09" not in {fact.period.value for fact in facts}
    national = [fact.value for fact in facts if fact.geography.level == "country"]
    assert not {round(value, 4) for value in national} & {
        round(value, 4) for value in totals
    }


def test_fy2025_revision_from_the_6_zip(built):
    """FY25.xlsx of the -6 zip (sheets dated 06/13/2025) against the -11 zip
    (11/13/2026): the same sheets, sizes and text, except the sheet date in F1
    and the April to September 2025 cells, which were '--' and are numbers
    now. USDA changed numbers in every month from October 2024 to March 2025:
    55 of the 636 household and person facts the package emitted before, in 9
    geographies, and 160 of the 972 facts whose cells were numbers in -6."""
    old = _book("FY25.xlsx", EARLIER_ZIP)
    new = _book("FY25.xlsx")
    filled = Counter()

    assert old.sheetnames == new.sheetnames
    for old_sheet in old.worksheets:
        new_sheet = new[old_sheet.title]
        assert (old_sheet.max_row, old_sheet.max_column) == (
            new_sheet.max_row,
            new_sheet.max_column,
        )
        assert old_sheet["F1"].value == datetime(2025, 6, 13)
        for old_row, new_row in zip(
            old_sheet.iter_rows(), new_sheet.iter_rows(), strict=True
        ):
            for old_cell, new_cell in zip(old_row, new_row, strict=True):
                if old_cell.coordinate == "F1":
                    continue
                if _is_number(old_cell.value):
                    assert _is_number(new_cell.value), old_cell.coordinate
                elif old_cell.value == "--" and _is_number(new_cell.value):
                    filled[old_row[0].value] += 1
                else:
                    assert old_cell.value == new_cell.value, (
                        old_sheet.title,
                        old_cell.coordinate,
                    )
    assert set(filled) == {_month_label(f"2025-{month:02d}") for month in range(4, 10)}

    _, records, facts = built[FY2025]
    old_blocks = _blocks(old)
    before = changed_before = numeric = changed = 0
    changed_geographies = set()
    changed_months = set()
    for fact in facts:
        # The layout is unchanged, so the fact's cell address names the same
        # cell in the -6 workbook.
        address = records[fact.source_record_id].source_cell_addresses[0]
        old_value = old[old_blocks[_block_name(fact)][0]][address].value
        if not _is_number(old_value):
            assert old_value == "--"
            assert fact.period.value >= "2025-04", fact.source_record_id
            continue
        numeric += 1
        changed += old_value != fact.value
        if old_value != fact.value:
            changed_months.add(fact.period.value)
        if (
            fact.geography.level == "state"
            and fact.measure.concept != "usda_snap.monthly_benefits"
        ):
            before += 1
            if old_value != fact.value:
                changed_before += 1
                changed_geographies.add(fact.geography.id)
    assert (before, changed_before, len(changed_geographies)) == (636, 55, 9)
    assert (numeric, changed) == (972, 160)
    assert changed_months == {
        "2024-10",
        "2024-11",
        "2024-12",
        "2025-01",
        "2025-02",
        "2025-03",
    }


def _root_with_fy2025(tmp_path, book, edit=None) -> Path:
    """A root that holds the committed FY2025 manifest and FY2024 annual
    package, and a zip whose FY25.xlsx is the given workbook. ``edit``, if
    given, takes each part of the saved workbook, by name and bytes, and
    returns the bytes to store."""
    data_dir = tmp_path / "db" / "data" / "usda_snap" / "fy69_to_current"
    template_dir = tmp_path / "packages" / "usda_snap" / "fy69_to_current"
    data_dir.mkdir(parents=True)
    template_dir.mkdir(parents=True)
    shutil.copy(DATA_DIR / "manifest_fy2025_monthly_source_package.yaml", data_dir)
    shutil.copy(
        PACKAGES_ROOT / "usda_snap" / "fy69_to_current" / "source_package.yaml",
        template_dir,
    )
    content = io.BytesIO()
    book.save(content)
    workbook = content.getvalue()
    if edit is not None:
        with zipfile.ZipFile(io.BytesIO(workbook)) as source:
            parts = [(item, source.read(item)) for item in source.infolist()]
        edited = io.BytesIO()
        with zipfile.ZipFile(edited, "w") as target:
            for item, data in parts:
                target.writestr(item, edit(item.filename, data))
        workbook = edited.getvalue()
    with zipfile.ZipFile(data_dir / ZIP.name, "w") as archive:
        archive.writestr("FY25.xlsx", workbook)
    return tmp_path


def _maro_heading(book, name: str) -> int:
    sheet_name, heading_row = _blocks(book)[name]
    assert sheet_name == "MARO"
    return heading_row


def _office_heading(sheet) -> int:
    """The heading row of the sheet's regional-office block: the sheet's name
    in column A, with "Total" 13 rows below."""
    rows = [
        row
        for row in range(1, sheet.max_row + 1)
        if sheet.cell(row, 1).value == sheet.title
    ]
    assert len(rows) == 1, rows
    assert sheet.cell(rows[0] + 13, 1).value == "Total"
    return rows[0]


def _move_block(sheet, source: int, target: int, *, swap: bool) -> None:
    """Copy or swap a block's 14 rows, from its heading to its "Total" row."""
    for offset in range(14):
        for column in range(1, sheet.max_column + 1):
            here = sheet.cell(source + offset, column)
            there = sheet.cell(target + offset, column)
            if swap:
                here.value, there.value = there.value, here.value
            else:
                there.value = here.value


@pytest.mark.parametrize(
    ("block", "column"),
    (
        ("Puerto Rico", "B"),
        ("American Samoa", "C"),
        ("Commonwealth of Northern Mariana Islands", "D"),
    ),
)
def test_generator_refuses_a_published_block_without_a_geography_row(
    tmp_path, block, column
):
    """The geography rows come from the FY2024 annual package, which has none
    for the three territories that print '--'. If a later workbook prints a
    number in one of their blocks, the generator raises rather than skip it.
    The copy here differs from FY25.xlsx in one month cell of that block."""
    book = _book("FY25.xlsx")
    sheet_name, heading_row = _blocks(book)[block]
    address = f"{column}{heading_row + 1}"
    assert book[sheet_name][address].value == "--"
    book[sheet_name][address] = 1

    with pytest.raises(
        ValueError,
        match=re.escape(f"SNAP sheet {sheet_name} row {heading_row + 1} "),
    ):
        build_usda_snap_monthly_package(_root_with_fy2025(tmp_path, book))


@pytest.mark.parametrize(
    ("edits", "message"),
    (
        ({("A", 13): "Totals"}, "SNAP sheet MARO row {month_row} "),
        ({("A", 0): "MARO"}, "SNAP sheet MARO has 2 regional-office blocks"),
        ({("A", 0): "Delaware"}, "SNAP sheet MARO row {month_row} "),
        (
            {("A", 0): None, ("B", 0): "Puerto Rico"},
            "SNAP sheet MARO row {month_row} ",
        ),
    ),
    ids=(
        "total-renamed",
        "heading-is-the-sheet-name",
        "heading-is-a-mapped-state",
        "heading-out-of-column-a",
    ),
)
def test_generator_refuses_a_number_in_a_changed_block(tmp_path, edits, message):
    """Puerto Rico's block on MARO gets a number in its first month, as above,
    and one layout change, keyed by column and by offset from the heading row.
    A check that looked for an unmapped heading with "Total" 13 rows below let
    each of these through and dropped the number. The number is still outside
    every mapped block, or the sheet now has two regional-office headings, and
    the generator raises."""
    book = _book("FY25.xlsx")
    heading_row = _maro_heading(book, "Puerto Rico")
    sheet = book["MARO"]
    assert sheet[f"A{heading_row + 13}"].value == "Total"
    sheet[f"B{heading_row + 1}"] = 1
    for (column, offset), value in edits.items():
        sheet[f"{column}{heading_row + offset}"] = value

    with pytest.raises(
        ValueError, match=re.escape(message.format(month_row=heading_row + 1))
    ):
        build_usda_snap_monthly_package(_root_with_fy2025(tmp_path, book))


@pytest.mark.parametrize("label", ("Totals", "Oct 2025"))
def test_generator_refuses_a_total_row_without_its_label(tmp_path, label):
    """Virginia's "Total" row on MARO, which has numbers, gets another label.
    A block's last row is covered only while column A reads "Total", so the
    generator raises."""
    book = _book("FY25.xlsx")
    total_row = _maro_heading(book, "Virginia") + 13
    sheet = book["MARO"]
    assert sheet[f"A{total_row}"].value == "Total"
    assert _is_number(sheet[f"B{total_row}"].value)
    sheet[f"A{total_row}"] = label

    with pytest.raises(
        ValueError, match=re.escape(f"SNAP sheet MARO row {total_row} ({label!r})")
    ):
        build_usda_snap_monthly_package(_root_with_fy2025(tmp_path, book))


def test_generator_refuses_swapped_blocks(tmp_path):
    """Puerto Rico's and Virginia's blocks on MARO swap places. Virginia's
    numbers then sit in Puerto Rico's rows, which no mapped block covers, and
    the generator raises."""
    book = _book("FY25.xlsx")
    puerto_rico = _maro_heading(book, "Puerto Rico")
    virginia = _maro_heading(book, "Virginia")
    _move_block(book["MARO"], puerto_rico, virginia, swap=True)

    with pytest.raises(
        ValueError,
        match=re.escape(
            f"SNAP sheet MARO row {puerto_rico + 1} ('Oct 2024') has a number"
        ),
    ):
        build_usda_snap_monthly_package(_root_with_fy2025(tmp_path, book))


def test_generator_checks_every_block_heading(tmp_path):
    """Puerto Rico's block, '--' in every month, is copied over Virginia's. No
    number is left outside a mapped block, and Virginia's slot gives no row in
    any month, but its heading no longer reads "Virginia" and the generator
    raises."""
    book = _book("FY25.xlsx")
    puerto_rico = _maro_heading(book, "Puerto Rico")
    virginia = _maro_heading(book, "Virginia")
    _move_block(book["MARO"], puerto_rico, virginia, swap=False)

    with pytest.raises(
        ValueError,
        match=re.escape(
            f"Unexpected geography heading for Virginia on MARO row {virginia}"
        ),
    ):
        build_usda_snap_monthly_package(_root_with_fy2025(tmp_path, book))


def test_generator_refuses_a_shortened_office_block(tmp_path):
    """MARO's regional-office block ends three rows early, with "Total" ten
    rows below its heading, and Puerto Rico's block moves from its own slot to
    the rows after it, with a number in its first month. That number sits in
    the twelve rows below the office's heading, which a check that found the
    office by its heading alone covered, so the number was dropped. Those rows
    no longer read the twelve months and "Total", and the generator raises."""
    book = _book("FY25.xlsx")
    sheet = book["MARO"]
    office = _office_heading(sheet)
    puerto_rico = _maro_heading(book, "Puerto Rico")
    # The footnote below the office block is a merged range; Puerto Rico's
    # block is copied over it.
    for merged in list(sheet.merged_cells.ranges):
        if merged.max_row >= office:
            sheet.unmerge_cells(merged.coord)
    _move_block(sheet, puerto_rico, office + 11, swap=False)
    for row in range(puerto_rico, puerto_rico + 14):
        for column in range(1, sheet.max_column + 1):
            sheet.cell(row, column).value = None
    sheet[f"A{office + 10}"] = "Total"
    assert sheet[f"A{office + 12}"].value == "Oct 2024"
    assert sheet[f"B{office + 12}"].value == "--"
    sheet[f"B{office + 12}"] = 1
    message = f"SNAP sheet MARO has no regional-office block at row {office}"

    with pytest.raises(ValueError, match=re.escape(message)):
        build_usda_snap_monthly_package(_root_with_fy2025(tmp_path, book))


def test_generator_refuses_a_renamed_block_in_place_of_the_office(tmp_path):
    """MARO's regional-office block is cleared and Puerto Rico's heading reads
    "MARO", with a number in Puerto Rico's first month. The sheet still has one
    block headed "MARO", which a check that found the office by its heading
    alone covered, so the number was dropped. That block is not in the
    office's slot, after every geography block, and the generator raises."""
    book = _book("FY25.xlsx")
    sheet = book["MARO"]
    office = _office_heading(sheet)
    puerto_rico = _maro_heading(book, "Puerto Rico")
    for row in range(office, office + 14):
        for column in range(1, sheet.max_column + 1):
            sheet.cell(row, column).value = None
    sheet[f"A{puerto_rico}"] = "MARO"
    sheet[f"B{puerto_rico + 1}"] = 1
    message = f"SNAP sheet MARO has no regional-office block at row {office}"

    with pytest.raises(ValueError, match=re.escape(message)):
        build_usda_snap_monthly_package(_root_with_fy2025(tmp_path, book))


def test_generator_reads_rows_past_the_declared_dimension(tmp_path):
    """MARO gets a number in B151, five rows below the range that FY25.xlsx's
    MARO sheet declares (A1:F146), and the copy's <dimension> element keeps
    declaring that range. A read-only sheet stops at its declared last row
    unless its dimensions are reset, so a check that trusted the declaration
    never read the row. The generator reads the row and raises."""
    book = _book("FY25.xlsx")
    sheet = book["MARO"]
    sheet["B151"] = 1
    declared = sheet.calculate_dimension()
    planted = f'<dimension ref="{declared}"'.encode()
    restated = []

    def restate(name: str, data: bytes) -> bytes:
        if not name.startswith("xl/worksheets/") or planted not in data:
            return data
        restated.append(name)
        return data.replace(planted, b'<dimension ref="A1:F146"')

    root = _root_with_fy2025(tmp_path, book, edit=restate)
    with zipfile.ZipFile(root / ZIP.relative_to(REPO_ROOT)) as archive:
        content = archive.read("FY25.xlsx")
    streamed = openpyxl.load_workbook(io.BytesIO(content), read_only=True)["MARO"]
    loaded = openpyxl.load_workbook(io.BytesIO(content))["MARO"]

    assert len(restated) == 1
    assert streamed.max_row == 146
    assert len(list(streamed.iter_rows(min_row=1, max_col=4, values_only=True))) == 146
    assert loaded["B151"].value == 1
    with pytest.raises(ValueError, match=re.escape("SNAP sheet MARO row 151 ")):
        build_usda_snap_monthly_package(root)


def _leaves(node, path=()):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _leaves(value, (*path, key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _leaves(value, (*path, index))
    else:
        yield path, node


def test_fy2026_record_sets_mirror_fy2025():
    """Differential: each FY2026 record set equals the FY2025 record set of
    the same calendar month a year earlier, apart from its ids, period, month
    labels and title guard. Every row number, geography, column and header
    row is the same. Both packages take their regional rows from the FY2024
    package, so this comparison alone cannot show that no cell moved between
    FY25.xlsx and FY26.xlsx; the cell test and the generator's heading and
    month-label checks do."""

    def _record_sets(package_id):
        path = REPO_ROOT / PACKAGE_BUILDERS[package_id][0]
        return {
            item["record_set_id"]: item
            for item in yaml.safe_load(path.read_text())["record_sets"]
        }

    old_sets, new_sets = _record_sets(FY2025), _record_sets(FY2026)
    matched = set()
    for record_set_id, new_set in new_sets.items():
        year, month = new_set["period"].split("-")
        old_period = f"{int(year) - 1}-{month}"
        old_id = record_set_id.replace(
            f"month{year}_{month}", f"month{int(year) - 1}_{month}"
        )
        old = dict(_leaves(old_sets[old_id]))
        new = dict(_leaves(new_set))
        matched.add(old_id)

        assert old.keys() == new.keys(), record_set_id
        for path in old:
            if path in {("record_set_id",), ("source_record_id_prefix",)}:
                assert new[path] == record_set_id
            elif path == ("period",):
                assert (old[path], new[path]) == (old_period, new_set["period"])
            elif path[-1] == "expected_row_header":
                assert (old[path], new[path]) == (
                    _month_label(old_period),
                    _month_label(new_set["period"]),
                )
            elif path[-1] == "expected_value" and path[-2] == 0:
                assert (old[path], new[path]) == (_title(2025), _title(2026))
            else:
                assert old[path] == new[path], (record_set_id, path)
    assert {
        old_sets[record_set_id]["period"] for record_set_id in set(old_sets) - matched
    } == {"2025-09"}


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_building_at_another_year_does_not_relabel_the_files(built, package_id):
    package = load_source_package(package_id)
    other = package.build_facts(2023)
    _, _, facts = built[package_id]

    assert sorted(
        (fact.source_record_id, fact.value, fact.period.value) for fact in other
    ) == sorted(
        (fact.source_record_id, fact.value, fact.period.value) for fact in facts
    )


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_source_suite_passes_agent_acceptance(package_id, tmp_path):
    suite = build_source_suite(
        package_id, tmp_path / package_id, year=PACKAGES[package_id][0]
    )

    assert suite.agent_acceptance.valid
    assert suite.agent_acceptance.counts["row_semantic_error_count"] == 0
