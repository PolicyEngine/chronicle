"""Generate the council tax support packages and rows of PolicyEngine/chronicle#502.

Run from the repository root:

    uv run python scripts/build_uk_council_tax_support_packages.py

``--check`` compares the generated YAML with the committed files instead of writing.
Each package is written from its pinned artifact, read with Chronicle's own parsers, so
every row number, column and guard cell below is one the package parser sees.

- ``mhclg-council-taxbase-support-england-{2023,2024,2025}``: Tables 3.01 to 3.03 and
  3.05 to 3.07 of the Council Tax Support Data worksheet, for the England row and the
  296 billing authorities, in each MHCLG Council Taxbase workbook that
  ``mhclg-council-taxbase-england-{year}`` pins. They are packages of their own over the
  same raw file, so that each fact's source_table names the worksheet it comes from.
- ``welshgov-ctrs-annual-report-{2024-25,2025-26}``: the 22 billing authority rows of
  Table 2, written as a block after each package's own record sets.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import textwrap
from dataclasses import dataclass
from pathlib import Path

import yaml
from openpyxl.utils import column_index_from_string, get_column_letter

from chronicle.sources.cells import (
    SourceArtifactMetadata,
    source_cells_from_ods,
    source_cells_from_pdf_text_numbers,
    source_cells_from_xlsx,
)

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "packages"
DATA = ROOT / "db/data"
EXTRACTED_AT = "2026-12-21"
CTB_NOTES_URL = (
    "https://www.gov.uk/government/publications/council-tax-base-calculation/"
    "council-tax-base-ctb-notes-for-completion"
)
BLOCK_MARKER = (
    "# Record sets below: scripts/build_uk_council_tax_support_packages.py "
    "(PolicyEngine/chronicle#502).\n"
)


# ---------------------------------------------------------------- YAML


class Flow(dict):
    """A small mapping written on one line, as the council taxbase packages write
    constraints."""


class PlainDumper(yaml.SafeDumper):
    """Plain YAML with no anchors, so every record set reads on its own."""

    def ignore_aliases(self, data: object) -> bool:
        return True


class SharedRowsDumper(yaml.SafeDumper):
    """Writes the one list the record sets share, the area rows, once, under a name."""

    anchor = "england_rows"

    def generate_anchor(self, node: yaml.Node) -> str:
        assert not getattr(self, "_named", False), "only the area rows are shared"
        self._named = True
        return self.anchor


for _dumper in (PlainDumper, SharedRowsDumper):
    _dumper.add_representer(
        Flow,
        lambda dumper, data: dumper.represent_mapping(
            "tag:yaml.org,2002:map", data, flow_style=True
        ),
    )


def comment(header: str) -> str:
    """The header's paragraphs, rewrapped as comment lines."""
    lines: list[str] = []
    for paragraph in textwrap.dedent(header).strip().split("\n\n"):
        if lines:
            lines.append("")
        lines += textwrap.wrap(
            " ".join(paragraph.split()),
            width=88,
            break_long_words=False,
            break_on_hyphens=False,
        )
    return "".join(f"# {line}".rstrip() + "\n" for line in lines)


def dump(payload: object, dumper: type[yaml.SafeDumper]) -> str:
    return yaml.dump(
        payload, Dumper=dumper, sort_keys=False, allow_unicode=True, width=100
    )


def write(directory: str, text: str) -> None:
    path = PACKAGES / directory / "source_package.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# ---------------------------------------------------------------- reading


def metadata(filename: str) -> SourceArtifactMetadata:
    return SourceArtifactMetadata(
        source_name="",
        source_table="",
        source_file=filename,
        url=None,
        vintage="",
        sha256="",
        size_bytes=0,
        extracted_at="",
        extraction_method="",
    )


def pinned(directory: str) -> tuple[str, bytes]:
    """The manifest's one file name and its bytes, checked against the pinned digest."""
    manifest = yaml.safe_load((DATA / directory / "manifest.yaml").read_text())
    (entry,) = manifest["files"].values()
    content = (DATA / directory / entry["filename"]).read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"], directory
    assert len(content) == entry["size_bytes"], directory
    return entry["filename"], content


def is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def column(first: str, offset: int) -> str:
    return get_column_letter(column_index_from_string(first) + offset)


def year_label(opening: int) -> str:
    return f"{opening}-{(opening + 1) % 100:02d}"


# ------------------------------------- 1. MHCLG Council Taxbase: council tax support


@dataclass(frozen=True)
class Edition:
    year: int
    published: str
    support_sheet: str
    form_sheet: str
    revision_note: str = ""
    # (ONS code, measure id, line 28 cell, Table 3.07 cell) where the main worksheet's
    # CTB line 28 and Table 3.07 differ, and the header's words for them.
    line_28_differs: tuple = ()
    line_28_extent: str = "in every cell."


EDITIONS = (
    Edition(
        2023,
        "published by DLUHC on 8 November 2023, revised 28 February 2024",
        "Council_Tax_Support_Data",
        "CT_Support",
        line_28_differs=(
            ("E92000001", "band_a_minus", 4578.66, 4578.61),
            ("E92000001", "total", 2537162.84, 2537162.79),
            ("E07000175", "band_a_minus", 26.5, 26.45),
            ("E07000175", "total", 4387.78, 4387.73),
        ),
        line_28_extent=(
            "in every cell but Newark and Sherwood's (E07000175) Band A- cell, which is "
            "0.05 higher in line 28, and the Total and England cells that include it; the "
            "package carries Table 3.07 as published."
        ),
    ),
    Edition(
        2024,
        "published 13 November 2024, revised 13 December 2024 and 7 March 2025",
        "Council_Tax_Support_Data",
        "CT_Support",
    ),
    Edition(
        2025,
        "published 6 November 2025, revised 21 January 2026",
        "Council Tax Support Data",
        "CT Support",
        # The cover: 'One authority submitted corrected data for other reliefs including
        # council tax support'; the worksheet's Notes column flags the rows it moved.
        "The 21 January 2026 revision includes corrected council tax support data from "
        "one authority; the worksheet's Notes column flags the England row and "
        "Hertsmere (E07000098) '[r]' for Tables 3.01 to 3.03 and 3.05 to 3.07, and this "
        "package reads the revised workbook.",
    ),
)


@dataclass(frozen=True)
class SupportTable:
    number: str
    first_column: str
    title: str
    slug: str
    label: str
    amount: (
        bool  # GBP over the fiscal year, else dwelling equivalents at the count date
    )


TABLES = (
    SupportTable(
        "3.01",
        "F",
        "Table 3.01. Council tax foregone due to pensioners claiming council tax "
        "support (£)",
        "council_tax_foregone_pensioners",
        "Council tax foregone due to pensioners claiming council tax support",
        True,
    ),
    SupportTable(
        "3.02",
        "Q",
        "Table 3.02. Council tax foregone due to working age people claiming council "
        "tax support (£)",
        "council_tax_foregone_working_age_people",
        "Council tax foregone due to working age people claiming council tax support",
        True,
    ),
    SupportTable(
        "3.03",
        "AB",
        "Table 3.03. Total council tax forgone for Council Tax Support (£)",
        "council_tax_foregone",
        "Total council tax forgone for Council Tax Support",
        True,
    ),
    SupportTable(
        "3.05",
        "AW",
        "Table 3.05. Reduction in council tax base due to council tax support - "
        "pensioners (dwelling equivalents)",
        "council_tax_base_reduction_pensioners",
        "Reduction in council tax base due to council tax support, pensioners",
        False,
    ),
    SupportTable(
        "3.06",
        "BH",
        "Table 3.06. Reduction in council tax base due to council tax support - "
        "working age people (dwelling equivalents)",
        "council_tax_base_reduction_working_age_people",
        "Reduction in council tax base due to council tax support, working age people",
        False,
    ),
    SupportTable(
        "3.07",
        "BS",
        "Table 3.07. Total reduction in council tax base due to council tax support "
        "(dwelling equivalents)",
        "council_tax_base_reduction",
        "Total reduction in council tax base due to council tax support",
        False,
    ),
)
# Table 3.04, the area's average Band D with parish precepts scaled to each band, sits
# in columns AM to AU and is not ported (see the package header).
TABLE_3_04 = (
    "AM",
    "Table 3.04. Average Band D council tax for area (inc Parish precepts) (£)",
)
# (measure id, council_tax_band filter, label suffix, printed column header), in the
# worksheet's column order. The Total column carries no band filter.
BAND_COLUMNS = (
    ("band_a_minus", "A-", "Band A-", "Band A entitled to disabled relief reduction"),
    *((f"band_{b.lower()}", b, f"Band {b}", f"Band {b}") for b in "ABCDEFGH"),
    ("total", None, "all bands", "Total"),
)
CONCEPT = "mhclg.council_tax_support."
HEADER_ROW = 6
TITLE_ROW = 5
FIRST_ROW = 7  # the England row; the 296 billing authorities follow in rows 8 to 303
LAST_ROW = 303


def ctb_directory(year: int) -> str:
    return f"mhclg/council_taxbase_england_{year}"


def support_directory(year: int) -> str:
    return f"mhclg/council_taxbase_support_england_{year}"


def ctb_grid(edition: Edition, main_sheet: str) -> dict[tuple[str, int, str], object]:
    """The support worksheet, the CT Support form and the main worksheet the CTB line
    package reads, as the package parser reads them."""
    filename, content = pinned(ctb_directory(edition.year))
    sheets = (edition.support_sheet, edition.form_sheet, main_sheet)
    if filename.endswith(".ods"):
        cells = source_cells_from_ods(content, metadata(filename))
    else:
        cells = source_cells_from_xlsx(content, metadata(filename), sheets=sheets)
    return {
        (cell.sheet_name, cell.row_number, get_column_letter(cell.column_number)): (
            cell.raw_value
        )
        for cell in cells
        if cell.sheet_name in sheets
    }


def form_text(grid: dict, edition: Edition, start: str) -> str:
    (text,) = [
        value
        for (sheet, _row, letter), value in grid.items()
        if sheet == edition.form_sheet
        and letter == "B"
        and isinstance(value, str)
        and value.startswith(start)
    ]
    return text


def fiscal_year(grid: dict, edition: Edition) -> int:
    """The year the CT Support form prints for the amounts foregone."""
    text = form_text(grid, edition, "The amount of council tax expected to be foregone")
    match = re.search(r"foregone in (\d{4})-(\d{2}) as a result of dwellings", text)
    assert match, text
    opening = int(match.group(1))
    assert year_label(opening) == f"{match.group(1)}-{match.group(2)}", text
    assert opening == edition.year, text
    return opening


def printed(value: object) -> str:
    """Cell text as the package parser compares it: whitespace runs as one space."""
    return " ".join(str(value).split())


def check_layout(grid: dict, edition: Edition, rows: list[dict]) -> None:
    sheet = edition.support_sheet
    for table in TABLES:
        assert printed(grid[(sheet, TITLE_ROW, table.first_column)]) == table.title, (
            table
        )
        for offset, (_id, _band, _suffix, header) in enumerate(BAND_COLUMNS):
            letter = column(table.first_column, offset)
            assert printed(grid[(sheet, HEADER_ROW, letter)]) == header, (table, letter)
            for row in rows:
                value = grid[(sheet, row["row_number"], letter)]
                assert is_number(value), (table, letter, row["row_number"], value)
    assert printed(grid[(sheet, TITLE_ROW, TABLE_3_04[0])]) == TABLE_3_04[1]
    assert [row["row_number"] for row in rows] == list(range(FIRST_ROW, LAST_ROW + 1))
    for row in rows:
        number = row["row_number"]
        assert grid[(sheet, number, "B")] == row["expected_row_header"], number
        (name_guard,) = row["guard_cells"]
        assert name_guard["column"] == "D" and name_guard["row"] == number
        assert grid[(sheet, number, "D")] == name_guard["expected_value"], number
    bottom_line = form_text(grid, edition, "The figures in the bottom line")
    assert bottom_line == (
        "The figures in the bottom line are transferred to line 28 of part 2 of the main "
        f"CTB(October {edition.year}) form"
    ), bottom_line


REDUCTION_ROUNDING = 0.015  # dwelling equivalents in a billing authority's band cell
LINE_28 = "Reduction in taxbase as a result of local council tax support (Line 28)"


def check_reductions(grid: dict, edition: Edition) -> None:
    """Tables 3.05 to 3.07 are Tables 3.01 to 3.03 over Table 3.04's band charge, rounded.

    Table 3.04 prints '[z]' on the England row, so the billing authority rows are checked.
    """
    sheet = edition.support_sheet
    for amount, reduction in zip(TABLES[:3], TABLES[3:], strict=True):
        assert (amount.amount, reduction.amount) == (True, False)
        for number in range(FIRST_ROW + 1, LAST_ROW + 1):
            for offset in range(len(BAND_COLUMNS) - 1):
                charge = grid[(sheet, number, column(TABLE_3_04[0], offset))]
                gbp = grid[(sheet, number, column(amount.first_column, offset))]
                dwellings = grid[
                    (sheet, number, column(reduction.first_column, offset))
                ]
                assert is_number(charge), (number, offset, charge)
                quotient = gbp / charge if charge else 0
                assert abs(dwellings - quotient) <= REDUCTION_ROUNDING, (
                    reduction.number,
                    number,
                    offset,
                )


def check_line_28(grid: dict, edition: Edition, main_sheet: str) -> str:
    """Table 3.07 restates CTB line 28, which the main worksheet prints as a table of
    its own; returns that table's number."""
    (first,) = [
        letter
        for (sheet, row, letter), value in grid.items()
        if sheet == main_sheet
        and row == TITLE_ROW
        and isinstance(value, str)
        and printed(value).endswith(f". {LINE_28}")
    ]
    differs = []
    for number in range(FIRST_ROW, LAST_ROW + 1):
        code = grid[(edition.support_sheet, number, "B")]
        assert grid[(main_sheet, number, "B")] == code, number
        for offset, (measure_id, _band, _suffix, header) in enumerate(BAND_COLUMNS):
            assert (
                printed(grid[(main_sheet, HEADER_ROW, column(first, offset))]) == header
            )
            line_28 = grid[(main_sheet, number, column(first, offset))]
            table_3_07 = grid[
                (edition.support_sheet, number, column(TABLES[-1].first_column, offset))
            ]
            if abs(line_28 - table_3_07) > 1e-6:
                differs.append((code, measure_id, line_28, table_3_07))
    assert tuple(differs) == edition.line_28_differs, differs
    return printed(grid[(main_sheet, TITLE_ROW, first)]).split(". ")[0]


def support_measure(
    table: SupportTable, edition: Edition, offset: int, grid: dict
) -> dict:
    measure_id, band, suffix, header = BAND_COLUMNS[offset]
    letter = column(table.first_column, offset)
    # The guard compares the cell exactly, so the header is written as printed (the
    # 2025 worksheet ends its 'Band A entitled ...' headers with a space).
    printed_header = grid[(edition.support_sheet, HEADER_ROW, letter)]
    tag = table.number.replace(".", "_")
    spec: dict = {
        "measure_id": measure_id,
        "label": f"{table.label} (CTB Table {table.number}), {suffix}",
        "ordinal": offset,
        "column": letter,
        "source_column_id": f"table_{tag}_{measure_id}",
    }
    if band is not None:
        spec["source_column_dimensions"] = {"council_tax_band": band}
        spec["filters"] = {"council_tax_band": band}
        spec["constraints"] = [
            Flow(
                variable="council_tax_band",
                operator="==",
                value=band,
                label="council tax band",
            )
        ]
    if table.amount:
        basis = (
            "The CT Support form prints these as the amount of council tax expected to "
            f"be foregone in {year_label(edition.year)} as a result of dwellings "
            "receiving council tax support, which billing authorities reported in the "
            f"Council Taxbase collection of October {edition.year}."
        )
    else:
        basis = (
            "The CT Support form calculates these in dwelling equivalents (the band's "
            "amount foregone over Table 3.04's band charge) and transfers the bottom "
            "line, Table 3.07, to line 28 of part 2 of the main "
            f"CTB(October {edition.year}) form."
        )
    spec.update(
        {
            "expected_column_header_row": HEADER_ROW,
            "expected_column_header": printed_header,
            "concept": CONCEPT + table.slug,
            "source_concept": CONCEPT + table.slug,
            "concept_relation": "source_label",
            "concept_authority": "mhclg",
            "concept_evidence_url": CTB_NOTES_URL,
            "concept_evidence_notes": (
                f"MHCLG Council Taxbase {edition.year}, worksheet "
                f"{edition.support_sheet}: {table.title} Column: {header}. {basis}"
            ),
            "unit": "gbp" if table.amount else "count",
            "aggregation": "sum",
            "expected_cell_type": "number",
        }
    )
    return spec


def support_record_set(
    table: SupportTable,
    edition: Edition,
    ctb: dict,
    count_month: dict,
    rows: list[dict],
    grid: dict,
) -> dict:
    tag = table.number.replace(".", "_")
    record_set_id = f"mhclg.ctb{edition.year}.table_{tag}.{table.slug}"
    record: dict = {
        "record_set_id": record_set_id,
        "provenance_class": "administrative",
        "record_set_spec_id": (
            f"uk.local_geography.council_tax.england_ctb.table_{tag}_{table.slug}.v1"
        ),
        "source_record_id_prefix": record_set_id,
        "sheet_name": edition.support_sheet,
    }
    if table.amount:
        record.update(
            {
                "period_type": "fiscal_year",
                "period": edition.year,
                "period_coverage": {
                    "start_date": f"{edition.year}-04-01",
                    "end_date": f"{edition.year + 1}-03-31",
                    "basis": "fiscal",
                    "source_period_label": year_label(edition.year),
                },
            }
        )
    else:
        record.update(
            {
                "period_type": count_month["period_type"],
                "period": count_month["period"],
            }
        )
    for key in (
        "geography_id",
        "geography_level",
        "geography_name",
        "geography_vintage",
    ):
        record[key] = ctb["record_sets"][0][key]
    if table.amount:
        record.update(
            {
                "entity": "government",
                "entity_role": "billing_authority",
                "domain": "council_tax_reduction",
            }
        )
    else:
        record.update(
            {
                "entity": "dwelling",
                "entity_role": "chargeable_dwelling",
                "domain": "council_tax_reduction",
            }
        )
    record["groupby_dimension"] = "geography"
    record["measures"] = [
        support_measure(table, edition, offset, grid)
        for offset in range(len(BAND_COLUMNS))
    ]
    record["rows"] = rows
    return record


SUPPORT_HEADER = """
MHCLG Council Taxbase {year} in England, local authority level data ({published}): the
Council Tax Support Data worksheet ('{sheet}'), for each of the 296 billing authorities
and the England row the worksheet prints above them (PolicyEngine/chronicle#502). The raw
file is the workbook that mhclg-council-taxbase-england-{year} pins and reads its CTB
lines from, in the '{data_sheet}' worksheet; this package reads the support worksheet,
so that each fact's source_table names the worksheet it comes from.

One record set per table: Table 3.01, council tax foregone due to pensioners claiming
council tax support (GBP); Table 3.02, the same for working age people; Table 3.03, the
total council tax forgone for Council Tax Support; Table 3.05, the reduction in council
tax base due to council tax support for pensioners (dwelling equivalents); Table 3.06, the
same for working age people; Table 3.07, the total reduction.

Band is a filter dimension, council_tax_band 'A-' (the 'Band A entitled to disabled relief
reduction' column) and 'A' to 'H', on each band column; the Total column carries no band
filter. The measure ids follow mhclg-council-taxbase-england-{year} (band_a_minus,
band_a ... band_h, total), and so do the rows: the same ONS codes, names and row numbers.

Period: the CT Support form ('{form}') prints the amounts as 'the amount of council tax
expected to be foregone in {label} as a result of dwellings receiving council tax
support', and billing authorities reported them in the Council Taxbase collection of
October {year}. Tables 3.01 to 3.03 are therefore an October estimate of the year's
amount, not outturn, and are stamped fiscal_year {year}. The form calculates Tables 3.05
to 3.07 in dwelling equivalents and transfers Table 3.07 to line 28 of part 2 of the main
CTB(October {year}) form, so they carry the CTB count month, {month}, as lines 22 and 24
do in mhclg-council-taxbase-england-{year}.

Checks: the billing authority rows sum to the England row in every column, the bands sum
to the Total column, and Table 3.03 is Table 3.01 plus Table 3.02. Tables 3.05 to 3.07
are Tables 3.01 to 3.03 over Table 3.04's band charge, rounded (Table 3.07 to 2 decimal
places), so Table 3.07 and Table 3.05 plus Table 3.06 differ by up to {rounding} dwelling
equivalents in a billing authority's band cell (the worksheet's note: totals may not sum
exactly due to rounding). All are carried as published. Table 3.07 restates CTB line 28,
which the main worksheet prints as {line_28_table} and
mhclg-council-taxbase-england-{year} leaves out, {line_28_extent} {revision}

Excluded: Table 3.04, the area's average Band D council tax including parish precepts
scaled to each band, which is a charge rather than a reduction and prints '[z]' (not
applicable) on the England row. The worksheet prints no count of claimants.
"""


def build_support(year: int) -> str:
    (edition,) = [edition for edition in EDITIONS if edition.year == year]
    ctb = yaml.safe_load(
        (PACKAGES / ctb_directory(year) / "source_package.yaml").read_text(
            encoding="utf-8"
        )
    )
    (count_month,) = [
        record
        for record in ctb["record_sets"]
        if record["record_set_id"] == f"mhclg.ctb{year}.line_22.dwelling_equivalents"
    ]
    assert count_month["period_type"] == "month", count_month["period"]
    rows = copy.deepcopy(ctb["record_sets"][0]["rows"])
    artifact = ctb["artifact"]
    data_sheet = artifact["sheet_name"]
    grid = ctb_grid(edition, data_sheet)
    check_layout(grid, edition, rows)
    check_reductions(grid, edition)
    line_28_table = check_line_28(grid, edition, data_sheet)
    assert fiscal_year(grid, edition) == year
    assert artifact["source_table"].endswith(f", {data_sheet} worksheet"), artifact
    parser = artifact["parser"]
    method = parser.split("_")[0]
    block: dict = {
        "source_name": artifact["source_name"],
        "source_table": artifact["source_table"].replace(
            f", {data_sheet} worksheet", f", {edition.support_sheet} worksheet"
        ),
        "resource_package": artifact["resource_package"],
        "resource_directory": artifact["resource_directory"],
        "manifest": artifact["manifest"],
        "vintage": artifact["vintage"],
        "extracted_at": EXTRACTED_AT,
        "extraction_method": (
            f"{method} used-range cell parse of the {edition.support_sheet} worksheet"
        ),
        "parser": parser,
    }
    if "sheets" in artifact:
        block["sheets"] = [edition.support_sheet]
    block["sheet_name"] = edition.support_sheet
    block["artifact_year"] = artifact["artifact_year"]
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": f"mhclg-council-taxbase-support-england-{year}",
        "label": (
            f"MHCLG Council Taxbase {year}: council tax support, CTB Tables 3.01 to 3.03 "
            "and 3.05 to 3.07, England and billing authorities"
        ),
        "dimension_labels": ctb["dimension_labels"],
        "dimension_value_labels": ctb["dimension_value_labels"],
        "artifact": block,
        "record_sets": [
            support_record_set(table, edition, ctb, count_month, rows, grid)
            for table in TABLES
        ],
    }
    header = SUPPORT_HEADER.format(
        year=year,
        published=edition.published,
        sheet=edition.support_sheet,
        data_sheet=data_sheet,
        form=edition.form_sheet,
        label=year_label(year),
        month=count_month["period"],
        rounding=REDUCTION_ROUNDING,
        line_28_table=line_28_table,
        line_28_extent=edition.line_28_extent,
        revision=edition.revision_note,
    )
    return comment(header) + dump(payload, SharedRowsDumper)


# ------------------------- 2. Welsh Government CTRS annual reports: Table 2 by authority

WELSH_REPORTS = {
    "welshgov/ctrs_annual_report_2024_25": 2023,
    "welshgov/ctrs_annual_report_2025_26": 2024,
}
WELSH_TITLE = "Table 2: Total value of CTRS awards in Wales"


def welsh_codes() -> dict[str, str]:
    """Each Welsh billing authority's code by its ONS name, from the geography register."""
    register = json.loads(
        (ROOT / "chronicle/geography/uk_canonical_names.json").read_text()
    )
    return {
        name: code for code, name in register["names"].items() if code.startswith("W06")
    }


def slug(text: str) -> str:
    return (
        "".join(c if c.isalnum() else "_" for c in text.lower())
        .strip("_")
        .replace("__", "_")
        .replace("__", "_")
    )


def package_prefix(directory: str) -> tuple[str, dict]:
    """The committed package text before this script's block, and its parse."""
    path = PACKAGES / directory / "source_package.yaml"
    prefix = path.read_text(encoding="utf-8").split(BLOCK_MARKER)[0]
    assert prefix.endswith("\n")
    return prefix, yaml.safe_load(prefix)


def pdf_lines(directory: str) -> dict[int, dict[int, object]]:
    filename, content = pinned(directory)
    rows: dict[int, dict[int, object]] = {}
    for cell in source_cells_from_pdf_text_numbers(content, metadata(filename)):
        rows.setdefault(cell.row_number, {})[cell.column_number] = cell.raw_value
    return rows


def authority_lines(
    pdf: dict[int, dict[int, object]], title_row: int, wales_row: int
) -> list[tuple[str, int]]:
    """Table 2's 22 authority lines: (ONS name, the row of the line's first number).

    Each line prints the authority, its two totals and the '% change', and the parser
    gives each of the three numbers a row of its own, in that order.
    """
    codes = welsh_codes()
    lines = []
    for number in range(title_row + 1, wales_row):
        cells = pdf[number]
        before = pdf.get(number - 1, {})
        if (before.get(1), before.get(2)) == (cells[1], cells[2]):
            continue  # a later number of a line already seen
        name = re.sub(r"( [\d,.]+){3}$", "", cells[3])
        if name not in codes:
            continue
        numbers = [pdf[number + offset] for offset in range(3)]
        assert all(
            (n[1], n[2], n[3]) == (cells[1], cells[2], cells[3]) for n in numbers
        )
        assert cells[3] == " ".join([name, *(n[4] for n in numbers)]), cells[3]
        lines.append((name, number))
    assert sorted(name for name, _number in lines) == sorted(codes), lines
    return lines


def welsh_record_set(
    wales: dict,
    opening: int,
    lines: list[tuple[str, int]],
    offset: int,
    pdf: dict[int, dict[int, object]],
) -> dict:
    """One year's 22 authority rows, with the pinned Wales row's measure and keys."""
    codes = welsh_codes()
    (wales_row,) = wales["rows"]
    (title,) = [
        guard
        for guard in wales_row["guard_cells"]
        if guard["label"] == "table title line"
    ]
    rows = []
    for ordinal, (name, first_number) in enumerate(lines):
        number = first_number + offset
        cells = pdf[number]
        rows.append(
            {
                "value_id": slug(f"{codes[name]} {name}"),
                "label": name,
                "ordinal": ordinal,
                "row_number": number,
                "expected_row_header_column": "C",
                "expected_row_header": cells[3],
                "geography_id": codes[name],
                "geography_level": "local_authority",
                "geography_name": name,
                "geography_vintage": "lad_2023",
                # Each row is the whole authority, as in the Welsh collection packages'
                # billing authority rows (chronicle#408).
                "table_record_kind": "total",
                "guard_cells": [
                    {
                        "column": "A",
                        "expected_value": cells[1],
                        "label": "PDF page number",
                    },
                    {
                        "column": "B",
                        "expected_value": cells[2],
                        "label": "PDF extracted line number",
                    },
                    {
                        "column": "D",
                        "expected_value": cells[4],
                        "label": "source number text",
                    },
                    dict(title),
                ],
            }
        )
    (measure,) = wales["measures"]
    year = year_label(opening + offset)
    measure = {
        **measure,
        "label": f"Total value of CTRS awards, billing authority, {year} (GBP thousands)",
        "concept_evidence_notes": re.sub(
            r"Wales row \('[^']*'\), column '([^']*)', number text '[^']*'\.",
            r"the 22 billing authority rows (each line prints the authority, its two "
            r"totals and the % change), column '\1'.",
            measure["concept_evidence_notes"],
        ),
    }
    assert measure["concept_evidence_notes"].count("22 billing authority rows") == 1
    assert f"Total {year}" in measure["concept_evidence_notes"], measure
    record_set_id = wales["record_set_id"].replace(
        ".total_value_of_awards.", ".total_value_of_awards.billing_authorities."
    )
    assert record_set_id != wales["record_set_id"]
    return {
        **{
            key: value
            for key, value in wales.items()
            if key not in {"rows", "measures"}
        },
        "record_set_id": record_set_id,
        "record_set_spec_id": f"{record_set_id}.v1",
        "source_record_id_prefix": record_set_id,
        "rows": rows,
        "measures": [measure],
    }


def build_welsh(directory: str) -> str:
    opening = WELSH_REPORTS[directory]
    prefix, package = package_prefix(directory)
    walses = package["record_sets"]
    assert [record["period"] for record in walses] == [opening, opening + 1]
    pdf = pdf_lines(directory)
    first_wales_row = walses[0]["rows"][0]["row_number"]
    (title,) = [
        guard
        for guard in walses[0]["rows"][0]["guard_cells"]
        if guard["label"] == "table title line"
    ]
    assert pdf[title["row"]][3] == WELSH_TITLE
    lines = authority_lines(pdf, title["row"], first_wales_row)
    record_sets = [
        welsh_record_set(wales, opening, lines, offset, pdf)
        for offset, wales in enumerate(walses)
    ]
    return prefix + BLOCK_MARKER + dump(record_sets, PlainDumper)


BUILDERS = {
    **{
        support_directory(edition.year): (lambda year=edition.year: build_support(year))
        for edition in EDITIONS
    },
    **{
        directory: (lambda directory=directory: build_welsh(directory))
        for directory in WELSH_REPORTS
    },
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="Compare the generated YAML with the committed files instead of writing.",
    )
    args = parser.parse_args()
    stale = []
    for directory, build_package in BUILDERS.items():
        text = build_package()
        path = PACKAGES / directory / "source_package.yaml"
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(directory)
        else:
            write(directory, text)
    for directory in stale:
        print(f"stale: packages/{directory}/source_package.yaml")
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
