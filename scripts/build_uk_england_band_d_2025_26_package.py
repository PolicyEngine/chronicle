"""Generate mhclg-council-tax-levels-england-2025-26 from MHCLG's 2025-26 Table 10.

Run from the repository root:

    uv run python scripts/build_uk_england_band_d_2025_26_package.py

``--check`` compares the generated YAML with the committed file instead of writing.
The package is written from the pinned ODS, read with Chronicle's own parser, so every
row number, column and guard cell below is one the package parser sees. The workbook's
layout and identities are asserted, so a run against different bytes fails rather than
drifting. Nothing is downloaded and no value is computed.

Table 10 prints line 17, the average Band D council tax for the area of the billing
authority with every precept, for its current year only. The 2026-27 table
(mhclg-council-tax-levels-england-2026-27) therefore has no 2025-26 line 17; this package
reads it from the 2025-26 table, for Microcosm's carry of England's 2025-26 council tax
totals to 2026-27 (PolicyEngine/microcosm#2116).
"""

from __future__ import annotations

import argparse
import re
import textwrap
from pathlib import Path

import yaml
from openpyxl.utils import column_index_from_string, get_column_letter

from chronicle.sources.cells import SourceArtifactMetadata, source_cells_from_ods

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "packages"
DATA = ROOT / "db/data"
EXTRACTED_AT = "2026-12-17"
SCRIPT = "scripts/build_uk_england_band_d_2025_26_package.py"

PACKAGE_ID = "mhclg-council-tax-levels-england-2025-26"
DIRECTORY = "mhclg/council_tax_levels_england_2025_26"
LEVELS_2026 = "mhclg/council_tax_levels_england_2026_27"
PAGE = (
    "https://www.gov.uk/government/statistics/"
    "council-tax-levels-set-by-local-authorities-in-england-2025-to-2026"
)
RELEASE = (
    "MHCLG, Council Tax levels set by local authorities in England 2025 to 2026, Table 10 "
    "local authority level data (first published 20 March 2025, revised 25 April 2025 "
    "and 22 April 2026)"
)
SHEET = "Data_Billing"
HEADER_ROW = 5
OPENING_YEAR = 2025
YEAR_LABEL = "2025-26"
RECORD_SET = "mhclg.ct_levels_2025_26.billing_authority.fy2025"
# The 2026-27 package's fy2025 spec id, so one selection gives the 2025-26 levels: the
# tax base and lines 8 and 9 from that package, line 17 from this one.
SPEC = "uk.local_geography.council_tax.levels_england.fy2025.v1"

# Row 4 names the current year; the guard on it is what makes AL 2025-26.
CURRENT_YEAR_NOTE = (
    "The current year that this table refers to relates to financial year 2025-26."
)
REORGANISING_NOTE = (
    "Columns AS to CW are only relevant to authorities that are reorganising. "
    "No authorities are reorganising in 2025-26."
)
REORGANISING = ("AS", "CW")
NOT_RELEVANT = "[z]"
KEY_HEADERS = {
    "A": "E-code",
    "B": "ONS Code",
    "C": "Authority",
    "D": "Region",
    "E": "Class",
}
LINE_17 = "AL"
LINE_17_HEADER = (
    "17. Average (Band D 2 adult equivalent) council tax for area of the billing "
    "authority including both local and major precepts. (Lines 8+ 16(a) + 16(b) + "
    "16(c) +16(d))"
)
MAJOR_PRECEPTS = "16. Average council tax of major precepting authorities in the billing authority's area"
# Line 17's parts, as its header names them: line 8 and lines 16(a) to 16(d).
LINE_17_PARTS = {
    "Z": (
        "8. Average (Band D 2 Adult equivalent) council tax (including Adult Social "
        "Care precept and local precepts) (current year)"
    ),
    "AH": f"{MAJOR_PRECEPTS} (county or GLA)",
    "AI": f"{MAJOR_PRECEPTS} (police)",
    "AJ": f"{MAJOR_PRECEPTS} (fire)",
    "AK": f"{MAJOR_PRECEPTS} (combined authority)",
}
# The class-aggregate rows above the authorities, by ONS code column and name.
CLASS_ROWS = (
    ("TE", "England"),
    ("ILB", "Inner London Boroughs"),
    ("OLB", "Outer London Boroughs"),
    ("MD", "Metropolitan Districts"),
    ("UA", "Unitary Authorities"),
    ("SD", "Shire Districts"),
)
FIRST_CLASS_ROW = 6
FIRST_AUTHORITY_ROW = FIRST_CLASS_ROW + len(CLASS_ROWS)
AUTHORITIES = 296
AUTHORITY_CODE = re.compile(r"E0[6-9]\d{6}")
# Line 17 is the sum of its parts to the publisher's precision.
PARTS_TOLERANCE = 1e-6

HEADER = f"""
{RELEASE}, worksheet '{SHEET}': line 17, the average Band D council tax for the area of
each of the {AUTHORITIES} billing authorities, {YEAR_LABEL}. Written by {SCRIPT}. GOV.UK's
change note for the 22 April 2026 revision is the latest; the file it serves was uploaded
on 12 May 2026.

Line 17 is the billing authority's average Band D council tax with the adult social care
precept and local (parish) precepts, line 8, plus the average council tax of the major
precepting authorities in its area, lines 16(a) to 16(d): the county council or the
Greater London Authority, police, fire and the combined authority. Its header says so, and
the generator and the tests assert the sum in every row, within 1e-6 GBP. The
worksheet prints lines 16 and 17 for the current year only, so the 2026-27 Table 10
(mhclg-council-tax-levels-england-2026-27) has no {YEAR_LABEL} line 17. Stored as
fiscal_year {OPENING_YEAR} under that package's fy2025 spec id ({SPEC}), so one selection
gives the {YEAR_LABEL} levels: the tax base and lines 8 and 9 from that package, line 17
from this one.

Only line 17 is ported. Lines 7 to 9 for {YEAR_LABEL} are in
mhclg-council-tax-levels-england-2026-27, whose table prints them as its previous year;
the tests assert that the two workbooks agree exactly in every row. Not ported: the
previous-year (2024-25) columns; the class-aggregate rows (England, inner and outer London
boroughs, metropolitan districts, unitary authorities and shire districts); the
'Re-organising authorities' block, columns AS to CW, which is '{NOT_RELEVANT}' in every
row because no authority reorganised in {YEAR_LABEL}; and the precepting authorities'
worksheets.

Codes as printed in column B, with the name in column C as a guard. The rows, codes and
names are those of mhclg-council-tax-levels-england-2026-27, so Barnsley and Sheffield
carry E08000038 and E08000039. The notes column flags Medway's line 17 as revised in April
2026 ('[r2]'). The Band D measure aggregates as a mean: it is an average per Band D
dwelling, not a total. {AUTHORITIES} facts.
"""


class PackageDumper(yaml.SafeDumper):
    """Plain YAML with no anchors, so every record set reads on its own."""

    def ignore_aliases(self, data: object) -> bool:
        return True


def render(header: str, payload: dict) -> str:
    """The header's paragraphs, rewrapped as comment lines, then the package."""
    lines: list[str] = []
    for paragraph in textwrap.dedent(header).strip().split("\n\n"):
        if lines:
            lines.append("")
        lines += textwrap.wrap(
            " ".join(paragraph.split()), width=88, break_on_hyphens=False
        )
    comment = "".join(f"# {line}".rstrip() + "\n" for line in lines)
    return comment + yaml.dump(
        payload, Dumper=PackageDumper, sort_keys=False, allow_unicode=True, width=100
    )


def worksheet() -> dict[tuple[int, str], object]:
    """The pinned workbook's Data_Billing cells, by (row, column letter)."""
    manifest = yaml.safe_load(
        (DATA / DIRECTORY / "manifest.yaml").read_text(encoding="utf-8")
    )
    ((_, entry),) = manifest["files"].items()
    content = (DATA / DIRECTORY / entry["filename"]).read_bytes()
    metadata = SourceArtifactMetadata(
        source_name="",
        source_table="",
        source_file=entry["filename"],
        url=None,
        vintage="",
        sha256="",
        size_bytes=0,
        extracted_at="",
        extraction_method="",
    )
    return {
        (cell.row_number, get_column_letter(cell.column_number)): cell.raw_value
        for cell in source_cells_from_ods(content, metadata)
        if cell.sheet_name == SHEET
    }


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def authority_rows(cells: dict[tuple[int, str], object]) -> list[tuple[int, str, str]]:
    """(row, code as printed, name) of each billing authority, asserting the layout."""
    assert str(cells[(4, "A")]).startswith(CURRENT_YEAR_NOTE), cells[(4, "A")]
    assert REORGANISING_NOTE in str(cells[(2, "A")]), cells[(2, "A")]
    for column, header in {
        **KEY_HEADERS,
        **LINE_17_PARTS,
        LINE_17: LINE_17_HEADER,
    }.items():
        assert cells[(HEADER_ROW, column)] == header, (
            column,
            cells[(HEADER_ROW, column)],
        )
    for row, (code, name) in enumerate(CLASS_ROWS, start=FIRST_CLASS_ROW):
        assert (cells[(row, "B")], cells[(row, "C")]) == (code, name), row
    reorganising = range(
        column_index_from_string(REORGANISING[0]),
        column_index_from_string(REORGANISING[1]) + 1,
    )
    rows = []
    for row in range(FIRST_AUTHORITY_ROW, max(row for row, _ in cells) + 1):
        code, name = cells.get((row, "B")), cells.get((row, "C"))
        assert isinstance(code, str) and AUTHORITY_CODE.fullmatch(code), (row, code)
        assert isinstance(name, str) and name and name == name.strip(), (row, name)
        assert all(
            cells.get((row, get_column_letter(index))) == NOT_RELEVANT
            for index in reorganising
        ), (row, code)
        rows.append((row, code, name))
    assert len(rows) == AUTHORITIES == len({code for _, code, _ in rows})
    return rows


def assert_line_17_adds_up(
    cells: dict[tuple[int, str], object], rows: list[tuple[int, str, str]]
) -> None:
    """Line 17 is line 8 plus lines 16(a) to 16(d) in every authority's row."""
    for row, code, _ in rows:
        total = cells[(row, LINE_17)]
        parts = [cells[(row, column)] for column in LINE_17_PARTS]
        assert _number(total) and total > 0, (code, total)
        assert all(_number(part) for part in parts), (code, parts)
        assert abs(total - sum(parts)) <= PARTS_TOLERANCE, (code, total, parts)


def levels_2026_rows() -> list[tuple[int, str, str]]:
    """(row, code, name) of the 2026-27 package's fy2025 record set."""
    package = yaml.safe_load(
        (PACKAGES / LEVELS_2026 / "source_package.yaml").read_text(encoding="utf-8")
    )
    (record_set,) = [
        record_set
        for record_set in package["record_sets"]
        if record_set["period"] == OPENING_YEAR
    ]
    return [
        (row["row_number"], row["geography_id"], row["geography_name"])
        for row in record_set["rows"]
    ]


def measure() -> dict:
    return {
        "measure_id": "average_band_d_billing_authority_area",
        "label": "Average Band D council tax for the area of the billing authority",
        "ordinal": 0,
        "column": LINE_17,
        "source_column_id": "average_band_d_billing_authority_area",
        "expected_column_header_row": HEADER_ROW,
        "expected_column_header": LINE_17_HEADER,
        "concept": "mhclg.council_tax.average_band_d_billing_authority_area",
        "source_concept": "mhclg.council_tax.average_band_d_billing_authority_area",
        "concept_relation": "source_label",
        "concept_authority": "mhclg",
        "concept_evidence_url": PAGE,
        "concept_evidence_notes": (
            f"{RELEASE}, worksheet '{SHEET}', column {LINE_17} '{LINE_17_HEADER}', "
            f"{YEAR_LABEL}. Line 8 is the billing authority's average Band D council "
            "tax including the adult social care precept and local (parish) precepts; "
            "lines 16(a) to 16(d) are the average council tax of the major precepting "
            "authorities in its area: the county council or the Greater London "
            "Authority, police, fire and the combined authority. The worksheet prints "
            "lines 16 and 17 for the current year only. GBP for a Band D dwelling "
            "occupied by two adults."
        ),
        "unit": "gbp",
        "aggregation": "mean",
        "expected_cell_type": "number",
    }


def area_row(ordinal: int, row: int, code: str, name: str) -> dict:
    return {
        "value_id": code.lower(),
        "label": name,
        "ordinal": ordinal,
        "row_number": row,
        "expected_row_header_column": "B",
        "expected_row_header": code,
        "geography_id": code,
        "geography_level": "local_authority",
        "geography_name": name,
        "geography_vintage": "lad_2023",
        "table_record_kind": "total",
        "guard_cells": [
            {
                "column": "C",
                "row": row,
                "expected_value": name,
                "label": "authority name",
            }
        ],
    }


def build() -> str:
    cells = worksheet()
    rows = authority_rows(cells)
    assert_line_17_adds_up(cells, rows)
    # The same authorities, codes and names, at the same rows, as the 2026-27 table.
    assert rows == levels_2026_rows()
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": PACKAGE_ID,
        "label": (
            "MHCLG council tax levels, England 2025-26 (revised Table 10): average Band D "
            "council tax for the area of each billing authority"
        ),
        "dimension_labels": {"geography": "Geography"},
        "artifact": {
            "source_name": "mhclg",
            "source_table": (
                "Council Tax levels set by local authorities in England 2025 to 2026, "
                "Table 10 local authority level data (revised)"
            ),
            "resource_package": "db",
            "resource_directory": f"data/{DIRECTORY}",
            "manifest": "manifest.yaml",
            "vintage": "council_tax_levels_2025_26_revised",
            "extracted_at": EXTRACTED_AT,
            "extraction_method": f"ods used-range cell parse of the {SHEET} worksheet",
            "parser": "ods_used_range",
            "sheet_name": SHEET,
            "artifact_year": 2026,
        },
        "record_sets": [
            {
                "record_set_id": RECORD_SET,
                "provenance_class": "administrative",
                "assertion": "observation",
                "record_set_spec_id": SPEC,
                "source_record_id_prefix": RECORD_SET,
                "sheet_name": SHEET,
                "period_type": "fiscal_year",
                "period": OPENING_YEAR,
                "period_coverage": {
                    "start_date": f"{OPENING_YEAR}-04-01",
                    "end_date": f"{OPENING_YEAR + 1}-03-31",
                    "basis": "fiscal",
                    "source_period_label": YEAR_LABEL,
                },
                "geography_id": "E92000001",
                "geography_level": "country",
                "geography_name": "England",
                "geography_vintage": "gss_2023",
                "entity": "dwelling",
                "entity_role": "chargeable_dwelling",
                "domain": "council_tax",
                "groupby_dimension": "geography",
                "measures": [measure()],
                "rows": [
                    area_row(ordinal, row, code, name)
                    for ordinal, (row, code, name) in enumerate(rows)
                ],
            }
        ],
    }
    return render(HEADER, payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare the generated YAML with the committed file instead of writing",
    )
    args = parser.parse_args()
    text = build()
    path = PACKAGES / DIRECTORY / "source_package.yaml"
    if args.check:
        committed = path.read_text(encoding="utf-8") if path.exists() else None
        if committed != text:
            raise SystemExit(f"{path.relative_to(ROOT)} differs from the generator")
        print(f"{path.relative_to(ROOT)} matches the generator")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
