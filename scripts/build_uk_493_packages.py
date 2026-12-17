"""Generate the Welsh band D and council tax base packages for PolicyEngine/chronicle#493.

Run from the repository root:

    uv run python scripts/build_uk_493_packages.py

``--check`` compares the generated YAML with the committed files instead of writing.
Both packages are written from pinned StatsWales CSV exports, read with Chronicle's
own parser, so every virtual row number, column and guard cell below is one the package
parser sees. The publisher's layout and identities are asserted, so a run against
different bytes fails rather than drifting. Nothing is downloaded and no value is
computed.

Item 1 of the issue, for Microcosm's council tax check by authority
(PolicyEngine/microcosm#2116), which moves a published total to a later year by each
authority's own change in band D and tax base:

- welshgov-band-d-council-tax-composition-1993-94-to-2026-27: StatsWales's composition
  of average band D council tax by billing authority, every year it publishes.
- welshgov-council-tax-base-2023-24-to-2026-27: the council tax base for tax-setting
  purposes (CT1 line E5) by billing authority, read from the CT1 export that
  welshgov-council-tax-dwellings-2023-24-to-2026-27 pins.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import textwrap
from dataclasses import dataclass
from pathlib import Path

import yaml
from openpyxl.utils import get_column_letter

from chronicle.sources.cells import SourceArtifactMetadata, source_cells_from_xlsx
from chronicle.sources.rows import (
    source_cells_from_source_rows,
    source_rows_from_delimited_text,
)

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "packages"
DATA = ROOT / "db/data"
EXTRACTED_AT = "2026-12-16"
ISSUE = "PolicyEngine/chronicle#493"
SCRIPT = "scripts/build_uk_493_packages.py"

WALES = {
    "geography_id": "W92000004",
    "geography_level": "country",
    "geography_name": "Wales",
    "geography_vintage": "gss_2023",
}
WALES_ROW = "Total Unitary Authorities"  # StatsWales's name for its Wales row
LEVELS_2026 = "welshgov/council_tax_levels_2026_27"

# ---------------------------------------------------------------- the composition

COMPOSITION_ID = "welshgov-band-d-council-tax-composition-1993-94-to-2026-27"
COMPOSITION_DIR = "welshgov/band_d_council_tax_composition_1993_94_to_2026_27"
COMPOSITION_PAGE = "https://stats.gov.wales/en-GB/3ca971eb-7d9b-4b79-89fa-6d7f77431aad"
COMPOSITION_TITLE = "Composition of average band D council tax by billing authority"
COMPOSITION_HEADER = [
    "Data values",
    "Data description",
    "Row",
    "Year",
    "Authority",
    "Notes",
]
PER_BAND_D = "£ per band D"
PERCENTAGE = "Percentage change"
FIRST_UNITARY_YEAR = 1996  # the 22 authorities took over on 1 April 1996
REDUCTION_YEARS = range(1996, 2001)  # 1996-97 to 2000-01

TOTAL = "Total CT for billing authority area"
COUNTY = "County council CT (exc. community councils)"
COUNTY_INC = "County council CT (inc. community councils)"
COMMUNITY = "Community council CT"
POLICE = "Police council tax within county area"
REDUCTION = "CT Reduction scheme"

COMPOSITION_SOURCE = (
    f"StatsWales, '{COMPOSITION_TITLE}' (Welsh Government; accredited official "
    "statistics from the councils' budget requirement (BR1) returns; revision 2, "
    "published 24 March 2026)"
)
RELEASE_2024 = (
    "Council tax levels in Wales 2024-25 (SFR 20/2024, pinned as "
    "welshgov-council-tax-levels-2024-25)"
)


@dataclass(frozen=True)
class Element:
    row: str  # the CSV's 'Row' value
    measure_id: str
    definition: str

    @property
    def concept(self) -> str:
        return f"welshgov.council_tax.{self.measure_id}"


ELEMENTS = (
    Element(
        TOTAL,
        "average_band_d",
        "The average band D council tax for the billing authority's area: its county "
        "council, community council and police elements together, with the 'CT "
        f"Reduction scheme' row in 1996-97 to 2000-01. {RELEASE_2024} prints it, "
        "rounded to the pound, as 'Average band D', and the 2026-27 workbook as "
        "'Overall average band D'. For 1993-94 to 1995-96, before the 22 authorities "
        "took over on 1 April 1996, StatsWales prints only its Wales row.",
    ),
    Element(
        COUNTY,
        "county_council_element",
        "The county or county borough council's own element, without community "
        "council precepts; the releases call it the 'County council element'. "
        "StatsWales also prints the element with them ('County council CT (inc. "
        "community councils)'), which is this element plus the community council "
        "element.",
    ),
    Element(
        COMMUNITY,
        "community_council_element",
        f"The community council element; {RELEASE_2024} defines it as 'The average "
        "community council element across the county.' Billing authorities collect "
        "council tax on behalf of police authorities and local community councils "
        "(the same release's glossary).",
    ),
    Element(
        POLICE,
        "police_authority_element",
        "The police element in the county's area, which the billing authority "
        f"collects on the police authority's behalf ({RELEASE_2024}, glossary); the "
        "releases call it the 'Police authority element'.",
    ),
    Element(
        REDUCTION,
        "reorganisation_reduction_scheme_element",
        "A row StatsWales prints for 1996-97 to 2000-01 only, zero or negative: the "
        "band D reduction under the Local Government Reorganisation (Wales) (Council "
        "Tax Reduction Scheme) Regulations, which prescribe the reduction by "
        "community area and valuation band for a year after the 1 April 1996 "
        "reorganisation (for example SI 1996/309 for 1996-97 and SI 1997/261 for "
        "1997-98). It is not the council tax reduction scheme for low-income "
        "households that began in April 2013. In those years the other elements add "
        "to the average band D only with this row.",
    ),
)

# ---------------------------------------------------------------- the tax base

TAXBASE_ID = "welshgov-council-tax-base-2023-24-to-2026-27"
TAXBASE_DIR = "welshgov/council_tax_base_2023_24_to_2026_27"
CT1_DIR = "welshgov/council_tax_dwellings_2023_24_to_2026_27"
CT1_PACKAGE_ID = "welshgov-council-tax-dwellings-2023-24-to-2026-27"
CT1_PAGE = "https://stats.gov.wales/en-GB/062488e2-3fd6-4755-9b0b-a64547fc570f"
CT1_TITLE = "Council tax dwellings by authority and band"
CT1_HEADER = [
    "Data values",
    "Data description",
    "Year",
    "Row",
    "Band",
    "Authority",
    "Notes",
]
TAXBASE = "Taxbase"  # the CSV's 'Data description' on the E rows
E1, E3, E4, E5, E6 = (
    "E1 - Total band D equivalent dwellings",
    "E3 - E1x E2",
    "E4 - Class O exempt dwellings",
    "E5 - Tax setting taxbase",
    "E6 - Council taxbase for RSG purposes",
)
E2 = "E2 - Collection rate (percentage)"
C4 = "C4 - Total discounted band D equivalent dwellings"
C8 = "C8 - Band D equivalents excluding long term empty and second homes adjustment"
TAXBASE_YEARS = (2023, 2024, 2025, 2026)  # the CT1 package's four financial years
# Band D ratios (Local Government Finance Act 1992 s5; 'A-' is band A with the
# disability reduction), and the CT1 lines from which C2 is built, by band.
BAND_RATIOS = {
    "A-": 5 / 9,
    "A": 6 / 9,
    "B": 7 / 9,
    "C": 8 / 9,
    "D": 1,
    "E": 11 / 9,
    "F": 13 / 9,
    "G": 15 / 9,
    "H": 18 / 9,
    "I": 21 / 9,
}
CHAIN_LINES = ("A3", "B2a", "B2b", "B4", "B5", "B6", "B7", "C2", "C4")
CTRS_NOTE = (
    "No CT1 line deducts council tax reduction scheme reductions: from the chargeable "
    "dwellings to E5 the lines close without them."
)
E1_DEFINITION = (
    f"StatsWales, '{CT1_TITLE}' (Welsh Government; accredited official statistics "
    "from the councils' council tax dwellings (CT1) returns; revision 4, published 26 "
    "January 2026), row '{row}', band 'Total', {label}. E1 is the band D equivalent "
    "dwellings after discounts, disability reductions and premiums: it equals row 'C4 - "
    "Total discounted band D equivalent dwellings' in every cell ported here. It is "
    "before the authority's collection rate (E2) and the class O contribution (E4): "
    "the dataset's tax base for tax-setting purposes, E5, is E3 + E4, where E3 is E1 x "
    f"E2. {CTRS_NOTE} The survey runs from October to December and reports in early "
    "January, about three months before the financial year whose tax base it records "
    "(dataset summary). Counted in band D equivalents."
)
TAXBASE_DEFINITION = (
    f"StatsWales, '{CT1_TITLE}' (Welsh Government; accredited official statistics "
    "from the councils' council tax dwellings (CT1) returns; revision 4, published 26 "
    "January 2026), row '{row}', band 'Total', {label}. The dataset's row "
    "descriptions define E5 as the council tax base for tax-setting purposes, E3 + "
    "E4: E3 is the band D equivalent dwellings after discounts (E1) adjusted for the "
    "authority's collection rate (E2), and E4 the authority's estimate of what the "
    "Secretary of State for Defence is likely to pay for dwellings in exempt class O "
    "(armed forces accommodation). E1 equals row 'C4 - Total discounted band D "
    "equivalent dwellings' in every cell ported here, so the tax base includes the "
    "long term empty property and second homes adjustment that row 'C8 - Band D "
    "equivalents excluding long term empty and second homes adjustment' leaves out. "
    f"{CTRS_NOTE} The survey runs from October to December and reports in early "
    "January, about three months before the financial year whose tax base it records "
    "(dataset summary). Counted in band D equivalents, as "
    "mhclg.council_tax.council_tax_base is for England."
)


# ---------------------------------------------------------------- YAML


class Flow(dict):
    """A small mapping written on one line, as the occupation packages write guards."""


class PackageDumper(yaml.SafeDumper):
    """Plain YAML with no anchors, so every record set reads on its own."""

    def ignore_aliases(self, data: object) -> bool:
        return True


PackageDumper.add_representer(
    Flow,
    lambda dumper, data: dumper.represent_mapping(
        "tag:yaml.org,2002:map", data, flow_style=True
    ),
)


def render(header: str, payload: dict) -> str:
    """The header's paragraphs, rewrapped as comment lines, then the package."""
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
    comment = "".join(f"# {line}".rstrip() + "\n" for line in lines)
    return comment + yaml.dump(
        payload, Dumper=PackageDumper, sort_keys=False, allow_unicode=True, width=100
    )


def write(directory: str, text: str) -> None:
    path = PACKAGES / directory / "source_package.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def guard(column: str, row: int, value: object, label: str) -> Flow:
    return Flow(column=column, row=row, expected_value=value, label=label)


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


def pinned(directory: str) -> tuple[dict, bytes]:
    """The manifest's one file entry and its bytes, checked against the pinned digest."""
    manifest = yaml.safe_load((DATA / directory / "manifest.yaml").read_text())
    (entry,) = manifest["files"].values()
    content = (DATA / directory / entry["filename"]).read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"], directory
    assert len(content) == entry["size_bytes"], directory
    return entry, content


def csv_rows(directory: str, header: list[str]) -> tuple[dict, list]:
    """The pinned CSV's rows as Chronicle's delimited full-row parser reads them."""
    entry, content = pinned(directory)
    rows = source_rows_from_delimited_text(
        content, metadata(entry["filename"]), sheet_name=entry["filename"]
    )
    assert rows and all(list(row.values) == header for row in rows), directory
    assert all(row.values["Notes"] is None for row in rows), directory
    return entry, rows


def virtual_grid(rows: list, selections: list[dict]) -> dict[tuple[int, str], object]:
    """The cells the package parser builds: row 1 is the header, row r selection r - 2."""
    cells = source_cells_from_source_rows(rows, selected_rows=tuple(selections))
    return {
        (cell.row_number, get_column_letter(cell.column_number)): cell.raw_value
        for cell in cells
    }


def is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def year_label(opening: int) -> str:
    return f"{opening}-{(opening + 1) % 100:02d}"


def authority_codes() -> dict[str, str]:
    """{StatsWales authority name: W06 code} from welshgov-council-tax-levels-2026-27.

    That package authors each code from the TS041 household-count package, which
    carries name and code together; Chronicle's register must give each code the same
    name.
    """
    package = yaml.safe_load(
        (PACKAGES / LEVELS_2026 / "source_package.yaml").read_text(encoding="utf-8")
    )
    (band_d,) = [
        record_set
        for record_set in package["record_sets"]
        if record_set["record_set_id"] == "welshgov.ct_levels_2026_27.band_d.authority"
    ]
    codes = {row["expected_row_header"]: row["geography_id"] for row in band_d["rows"]}
    register = json.loads(
        (ROOT / "chronicle/geography/uk_canonical_names.json").read_text()
    )["names"]
    assert len(codes) == 22 and len(set(codes.values())) == 22, codes
    for name, code in codes.items():
        assert code.startswith("W06") and register[code] == name, (name, code)
    return codes


def release_2026_tables() -> tuple[dict, dict]:
    """Table 1 ({(area, column header): value}) and Table 3's council tax income.

    Read from the 2026-27 release workbook that welshgov-council-tax-levels-2026-27
    pins; Table 1's 'Wales average' row is kept under the CSV's Wales name.
    """
    entry, content = pinned(LEVELS_2026)
    grid: dict[tuple[str, int, str], object] = {}
    for cell in source_cells_from_xlsx(content, metadata(entry["filename"])):
        if cell.raw_value not in (None, ""):
            grid[
                (cell.sheet_name, cell.row_number, get_column_letter(cell.column_number))
            ] = cell.raw_value
    headers = {
        "B": "Overall average band D",
        "C": "County council element",
        "D": "Community council element",
        "E": "Police authority element",
    }
    assert all(grid[("Table1", 2, c)] == h for c, h in headers.items())
    table_1 = {}
    for row in range(3, 26):
        area = grid[("Table1", row, "A")]
        area = WALES_ROW if area == "Wales average" else area
        for column, header in headers.items():
            table_1[(area, header)] = grid[("Table1", row, column)]
    assert grid[("Table3", 2, "F")] == "Council tax income\n(£m)"
    table_3 = {grid[("Table3", row, "A")]: grid[("Table3", row, "F")] for row in range(3, 25)}
    return table_1, table_3


# ---------------------------------------------------------------- the composition package


def composition_values(rows: list) -> dict[tuple[str, int, str], float]:
    """{(StatsWales row, opening year, authority): £ per band D}, shape asserted."""
    values: dict[tuple[str, int, str], float] = {}
    descriptions = set()
    for row in rows:
        description = row.values["Data description"]
        descriptions.add(description)
        if description != PER_BAND_D:
            continue
        label = row.values["Year"]
        opening = int(label[:4])
        assert label == year_label(opening), label
        key = (row.values["Row"], opening, row.values["Authority"])
        assert key not in values and is_number(row.values["Data values"]), key
        values[key] = row.values["Data values"]
    assert descriptions == {PER_BAND_D, PERCENTAGE}, descriptions
    return values


def composition_areas(values: dict, codes: dict) -> list[str]:
    """Wales first, then the 22 authorities in the CSV's order."""
    order = list(dict.fromkeys(area for (_, _, area) in values))
    assert order[-1] == WALES_ROW and sorted(order[:-1]) == sorted(codes), order
    return [WALES_ROW, *order[:-1]]


def check_composition_shape(values: dict, areas: list[str]) -> list[int]:
    years = sorted({year for (_, year, _) in values})
    assert years == list(range(1993, 2027)), years
    for year in years:
        for element in (*ELEMENTS, Element(COUNTY_INC, "", "")):
            published = [area for area in areas if (element.row, year, area) in values]
            if year < FIRST_UNITARY_YEAR:
                expected = [WALES_ROW] if element.row == TOTAL else []
            elif element.row == REDUCTION:
                expected = areas if year in REDUCTION_YEARS else []
            else:
                expected = areas
            assert published == expected, (element.row, year, published)
    return years


def check_composition_parity(values: dict, areas: list[str], years: list[int]) -> dict:
    """The elements add to the average band D; the county element with community
    councils is the county element plus the community element."""
    checks = {"elements": 0, "county with community": 0}
    for year in years:
        if year < FIRST_UNITARY_YEAR:
            continue
        for area in areas:
            county, community, police, total, county_inc = (
                values[(row, year, area)]
                for row in (COUNTY, COMMUNITY, POLICE, TOTAL, COUNTY_INC)
            )
            reduction = values.get((REDUCTION, year, area), 0)
            assert abs(county + community + police + reduction - total) <= 0.01, (
                year,
                area,
            )
            assert abs(county + community - county_inc) <= 0.01, (year, area)
            checks["elements"] += 1
            checks["county with community"] += 1
    return checks


def check_composition_against_2026_release(values: dict, areas: list[str]) -> int:
    table_1, _ = release_2026_tables()
    columns = {
        TOTAL: "Overall average band D",
        COUNTY: "County council element",
        COMMUNITY: "Community council element",
        POLICE: "Police authority element",
    }
    checks = 0
    for area in areas:
        for row, header in columns.items():
            assert abs(values[(row, 2026, area)] - table_1[(area, header)]) <= 1e-6, (
                area,
                row,
            )
            checks += 1
    return checks


def composition_selections(
    values: dict, areas: list[str], years: list[int]
) -> list[tuple[Element, int, list[tuple[int, str]]]]:
    """Each record set's (element, year, [(virtual row, area)]), in package order."""
    plan = []
    row_number = 2
    for year in years:
        for element in ELEMENTS:
            published = [area for area in areas if (element.row, year, area) in values]
            if not published:
                continue
            plan.append(
                (
                    element,
                    year,
                    [(row_number + i, area) for i, area in enumerate(published)],
                )
            )
            row_number += len(published)
    return plan


def composition_record_set(
    element: Element, year: int, placed: list, codes: dict, filename: str
) -> dict:
    label = year_label(year)
    record_set_id = f"welshgov.band_d_composition.fy{year}.{element.measure_id}"
    rows = []
    for ordinal, (row_number, area) in enumerate(placed):
        if area == WALES_ROW:
            geography = dict(WALES)
            value_id, name = "w92000004", "Wales"
        else:
            code = codes[area]
            geography = {
                "geography_id": code,
                "geography_level": "local_authority",
                "geography_name": area,
                "geography_vintage": "lad_2023",
            }
            value_id, name = code.lower(), area
        rows.append(
            {
                "value_id": value_id,
                "label": name,
                "ordinal": ordinal,
                "row_number": row_number,
                "expected_row_header_column": "E",
                "expected_row_header": area,
                **geography,
                "table_record_kind": "total",
                "guard_cells": [
                    guard("B", row_number, PER_BAND_D, "data description"),
                    guard("C", row_number, element.row, "StatsWales row"),
                    guard("D", row_number, label, "financial year"),
                ],
            }
        )
    return {
        "record_set_id": record_set_id,
        "provenance_class": "administrative",
        "assertion": "observation",
        "record_set_spec_id": (
            "uk.local_geography.council_tax.wales_band_d_composition."
            f"{element.measure_id}.v1"
        ),
        "source_record_id_prefix": record_set_id,
        "sheet_name": filename,
        "period_type": "fiscal_year",
        "period": year,
        "period_coverage": {
            "start_date": f"{year}-04-01",
            "end_date": f"{year + 1}-03-31",
            "basis": "fiscal",
            "source_period_label": label,
            "notes": "period.value stores the opening year of the publisher's "
            "financial-year label.",
        },
        **WALES,
        "entity": "dwelling",
        "entity_role": "chargeable_dwelling",
        "domain": "council_tax",
        "groupby_dimension": "geography",
        "measures": [
            {
                "measure_id": element.measure_id,
                "label": f"{element.row}, {PER_BAND_D} ({label})",
                "ordinal": 0,
                "column": "A",
                "source_column_id": "Data values",
                "expected_column_header_row": 1,
                "expected_column_header": "Data values",
                "concept": element.concept,
                "source_concept": element.concept,
                "concept_relation": "source_label",
                "concept_authority": "welshgov",
                "concept_evidence_url": COMPOSITION_PAGE,
                "concept_evidence_notes": (
                    f"{COMPOSITION_SOURCE}, row '{element.row}', '{PER_BAND_D}', "
                    f"{label}. {element.definition}"
                ),
                "unit": "gbp",
                "aggregation": "mean",
                "expected_cell_type": "number",
            }
        ],
        "rows": rows,
    }


def build_composition() -> str:
    entry, rows = csv_rows(COMPOSITION_DIR, COMPOSITION_HEADER)
    codes = authority_codes()
    values = composition_values(rows)
    areas = composition_areas(values, codes)
    years = check_composition_shape(values, areas)
    parity = check_composition_parity(values, areas, years)
    release_checks = check_composition_against_2026_release(values, areas)
    plan = composition_selections(values, areas, years)
    selections = []
    record_sets = []
    for element, year, placed in plan:
        for _, area in placed:
            selections.append(
                Flow(
                    {
                        "Data description": PER_BAND_D,
                        "Row": element.row,
                        "Year": year_label(year),
                        "Authority": area,
                    }
                )
            )
        record_sets.append(
            composition_record_set(element, year, placed, codes, entry["filename"])
        )
    grid = virtual_grid(rows, [dict(selection) for selection in selections])
    for element, year, placed in plan:
        for row_number, area in placed:
            assert grid[(row_number, "A")] == values[(element.row, year, area)]
            assert grid[(row_number, "E")] == area
    facts = sum(len(rs["rows"]) * len(rs["measures"]) for rs in record_sets)
    assert facts == len(selections)
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": COMPOSITION_ID,
        "label": (
            "StatsWales composition of average band D council tax by billing authority: "
            "average band D and its county council, community council and police "
            "elements, 1993-94 to 2026-27"
        ),
        "dimension_labels": {"geography": "Geography"},
        "artifact": {
            "source_name": "welshgov",
            "source_table": f"StatsWales: {COMPOSITION_TITLE}, full-dataset CSV export",
            "resource_package": "db",
            "resource_directory": f"data/{COMPOSITION_DIR}",
            "manifest": "manifest.yaml",
            "vintage": "statswales_band_d_composition_revision_2_2026_03_24",
            "extracted_at": EXTRACTED_AT,
            "extraction_method": (
                "delimited text full-row parse with the '£ per band D' observations "
                "selected by row, financial year and authority"
            ),
            "parser": "delimited_text_full_rows",
            "sheet_name": entry["filename"],
            "artifact_year": 2026,
            "selected_rows": selections,
        },
        "record_sets": record_sets,
    }
    wales = {year: values[(TOTAL, year, WALES_ROW)] for year in (1993, 2024, 2026)}
    header = f"""
    StatsWales, '{COMPOSITION_TITLE}' ({COMPOSITION_PAGE}; Welsh Government accredited
    official statistics from the councils' budget requirement (BR1) returns; revision 2,
    published 24 March 2026), for {ISSUE} item 1 (Microcosm's council tax check by
    authority, PolicyEngine/microcosm#2116). Written by {SCRIPT} from the CSV export
    that chronicle#412 registered raw-only; the API returned the same bytes on
    2026-12-16.

    Ported, in pounds per band D dwelling for every year StatsWales publishes: the
    average band D council tax ('Total CT for billing authority area') and its county
    council element without community councils, its community council element and its
    police element, for Wales ('Total Unitary Authorities') and its 22 billing
    authorities from 1996-97 to 2026-27; and Wales's average band D alone for 1993-94
    to 1995-96, the only cells StatsWales publishes before the 22 authorities took over
    on 1 April 1996. For 1996-97 to 2000-01 the 'CT Reduction scheme' row is ported
    too: the band D reduction under the Local Government Reorganisation (Wales)
    (Council Tax Reduction Scheme) Regulations, zero or negative, without which the
    elements do not add to the total in those years. Each element is its own concept.
    The four that welshgov-council-tax-levels-2026-27 also prints keep its concepts
    (welshgov.council_tax.average_band_d, county_council_element,
    community_council_element and police_authority_element), so its 2026-27 rows and
    these share semantic keys.

    Not ported: 'County council CT (inc. community councils)', which is the county
    element plus the community element (within £0.01 in every cell); and the
    'Percentage change' rows, StatsWales's change on the previous year rather than a
    level (40 of their 3,384 cells differ by more than 0.01 points from the change
    between the published levels, by up to 0.24 points for police in 2012-13).

    Periods: each year is its financial year, stored by its opening year (2026-27 is
    fiscal_year 2026). Geography: StatsWales names its authorities and carries no
    code. The W06 codes come from welshgov-council-tax-levels-2026-27, which authors
    them from the TS041 package, and Chronicle's register gives every code the
    StatsWales name. As in scotgov-band-d-council-tax-rates-2026-27, every year carries
    today's codes (lad_2023). Every row is a geography-only total.

    Parity, asserted by the generator and the tests: in every year and area from
    1996-97, the county, community council and police elements, with the reduction
    scheme row where printed, add to the average band D within £0.01
    ({parity["elements"]} checks); and the 2026-27 cells equal Table 1 of the
    2026-27 release workbook (welshgov-council-tax-levels-2026-27) within £0.000001 for
    the 22 authorities and the Wales average ({release_checks} checks). Wales's average
    band D: £{wales[1993]:,.2f} in 1993-94, £{wales[2024]:,.2f} in 2024-25 and
    £{wales[2026]:,.2f} in 2026-27. {facts:,} facts.
    """
    return render(header, payload)


# ---------------------------------------------------------------- the tax base package


def ct1_values(rows: list, codes: dict) -> dict[tuple[str, int, str], float]:
    """{(CT1 row, opening year, authority): value} for C4, C8 and E1 to E6, band
    Total."""
    values: dict[tuple[str, int, str], float] = {}
    for row in rows:
        if row.values["Row"] not in (C4, C8, E1, E2, E3, E4, E5, E6):
            continue
        assert row.values["Data description"] == TAXBASE, row.values
        if row.values["Row"] in (C4, C8) and row.values["Band"] != "Total":
            continue  # C4 and C8 are also published by band
        assert row.values["Band"] == "Total", row.values
        label = row.values["Year"]
        opening = int(label[:4])
        assert label == year_label(opening), label
        key = (row.values["Row"], opening, row.values["Authority"])
        assert key not in values and is_number(row.values["Data values"]), key
        values[key] = row.values["Data values"]
    areas = {area for (_, _, area) in values}
    assert areas == {WALES_ROW, *codes}, areas
    return values


def ct1_band_values(rows: list) -> dict[tuple[str, int, str, str], float]:
    """{(CT1 line code, opening year, band, authority): value} for the lines that build
    C4 from the chargeable dwellings, by band, in the ported years."""
    values: dict[tuple[str, int, str, str], float] = {}
    for row in rows:
        code = row.values["Row"].split(" - ")[0]
        if code not in CHAIN_LINES or row.values["Band"] not in BAND_RATIOS:
            continue
        opening = int(row.values["Year"][:4])
        if opening not in TAXBASE_YEARS:
            continue
        key = (code, opening, row.values["Band"], row.values["Authority"])
        assert key not in values and is_number(row.values["Data values"]), key
        values[key] = row.values["Data values"]
    return values


def check_taxbase(
    values: dict, bands: dict, areas: list[str], composition: dict
) -> dict:
    """E5 = E3 + E4, E3 = E1 x E2 and E1 = C4, so E5 carries the long term empty and
    second homes adjustment, which E6 = C8 + E4 leaves out; C4 is C2 in band D
    equivalents, and C2 is built from the chargeable dwellings, their discounts and
    their premiums, with no council tax reduction scheme line; the authorities add to
    Wales; E5 x the county band D with community councils gives Table 3's council tax
    income in 2026-27."""
    _, table_3 = release_2026_tables()
    checks = {
        "E5 = E3 + E4": 0,
        "E3 = E1 x E2": 0,
        "E1 = C4": 0,
        "C4 from C2": 0,
        "C2 from the B lines": 0,
        "E6 = C8 + E4": 0,
        "authority sums": 0,
        "council tax income": 0,
    }
    largest_gap, largest_ratio, largest_c4 = 0.0, 0.0, 0.0

    def band(code: str, year: int, band_name: str, area: str) -> float:
        # StatsWales prints no 'A-' cell for some B lines: none counts as zero.
        return bands.get((code, year, band_name, area), 0.0)

    for year in TAXBASE_YEARS:
        for area in areas:
            e5 = values[(E5, year, area)]
            e3 = values[(E3, year, area)]
            e4 = values.get((E4, year, area), 0)
            assert e5 > 0 and abs(e3 + e4 - e5) <= 0.011, (year, area)
            checks["E5 = E3 + E4"] += 1
            e1, e2 = values[(E1, year, area)], values[(E2, year, area)]
            # E2 is printed to two decimals of a percentage point.
            assert abs(e3 - e1 * e2 / 100) <= e1 * 0.005 / 100 + 0.011, (year, area)
            checks["E3 = E1 x E2"] += 1
            assert abs(e1 - values[(C4, year, area)]) <= 0.011
            checks["E1 = C4"] += 1
            c4 = sum(
                ratio * band("C2", year, b, area) for b, ratio in BAND_RATIOS.items()
            )
            # Each of the ten C2 cells is printed to 0.01.
            gap = abs(c4 - values[(C4, year, area)])
            assert gap <= 0.07, (year, area, gap)
            largest_c4 = max(largest_c4, gap)
            checks["C4 from C2"] += 1
            for b in BAND_RATIOS:
                assert band("B4", year, b, area) == band("A3", year, b, area)
                built = (
                    band("B4", year, b, area)
                    - 0.25 * band("B2a", year, b, area)
                    - 0.5 * band("B2b", year, b, area)
                    - band("B5", year, b, area)
                    - band("B6", year, b, area)
                    + band("B7", year, b, area)
                )
                assert abs(built - band("C2", year, b, area)) <= 0.001, (year, b, area)
                checks["C2 from the B lines"] += 1
            e6, c8 = values[(E6, year, area)], values[(C8, year, area)]
            assert abs(c8 + e4 - e6) <= 0.011, (year, area)
            checks["E6 = C8 + E4"] += 1
        for line in (E5, E1):
            total = sum(
                values[(line, year, area)] for area in areas if area != WALES_ROW
            )
            gap = abs(total - values[(line, year, WALES_ROW)])
            assert gap <= 0.5, (line, year, gap)
            largest_gap = max(largest_gap, gap)
            checks["authority sums"] += 1
    for area, income in table_3.items():
        band_d = composition[(COUNTY_INC, 2026, area)]
        ratio = abs(values[(E5, 2026, area)] * band_d / 1e6 / income - 1)
        assert ratio <= 1e-5, (area, ratio)
        largest_ratio = max(largest_ratio, ratio)
        checks["council tax income"] += 1
    checks["largest sum gap"] = largest_gap
    checks["largest income ratio"] = largest_ratio
    checks["largest C4 gap"] = largest_c4
    return checks


# The two CT1 lines ported, in the order their rows sit in the virtual grid: E5's
# record sets keep the ids and row numbers they had before E1 joined them.
TAXBASE_LINES = {
    E5: {
        "slug": "e5_tax_setting_taxbase",
        "measure_id": "council_tax_base",
        "concept": "welshgov.council_tax.council_tax_base",
        "definition": TAXBASE_DEFINITION,
    },
    E1: {
        "slug": "e1_total_band_d_equivalent_dwellings",
        "measure_id": "band_d_equivalents_after_discounts",
        "concept": "welshgov.council_tax.band_d_equivalents_after_discounts",
        "definition": E1_DEFINITION,
    },
}


def taxbase_record_set(
    line: str, year: int, placed: list, codes: dict, filename: str
) -> dict:
    spec = TAXBASE_LINES[line]
    label = year_label(year)
    record_set_id = f"welshgov.ct1.fy{year}.{spec['slug']}"
    rows = []
    for ordinal, (row_number, area) in enumerate(placed):
        if area == WALES_ROW:
            geography = dict(WALES)
            value_id, name = "w92000004", "Wales"
        else:
            code = codes[area]
            geography = {
                "geography_id": code,
                "geography_level": "local_authority",
                "geography_name": area,
                "geography_vintage": "lad_2023",
            }
            value_id, name = code.lower(), area
        rows.append(
            {
                "value_id": value_id,
                "label": name,
                "ordinal": ordinal,
                "row_number": row_number,
                "expected_row_header_column": "F",
                "expected_row_header": area,
                **geography,
                "table_record_kind": "total",
                "guard_cells": [
                    guard("B", row_number, TAXBASE, "data description"),
                    guard("C", row_number, label, "financial year"),
                    guard("D", row_number, line, "CT1 row"),
                    guard("E", row_number, "Total", "council tax band"),
                ],
            }
        )
    return {
        "record_set_id": record_set_id,
        "provenance_class": "administrative",
        "assertion": "observation",
        "record_set_spec_id": (
            f"uk.local_geography.council_tax.wales_ct1.{spec['slug']}.v1"
        ),
        "source_record_id_prefix": record_set_id,
        "sheet_name": filename,
        "period_type": "fiscal_year",
        "period": year,
        "period_coverage": {
            "start_date": f"{year}-04-01",
            "end_date": f"{year + 1}-03-31",
            "basis": "fiscal",
            "source_period_label": label,
            "notes": "period.value stores the opening year of the financial year whose "
            "tax base the CT1 return records; councils make the return in the autumn "
            "before it.",
        },
        **WALES,
        "entity": "dwelling",
        "entity_role": "chargeable_dwelling",
        "domain": "council_tax",
        "groupby_dimension": "geography",
        "measures": [
            {
                "measure_id": spec["measure_id"],
                "label": f"{line} ({label})",
                "ordinal": 0,
                "column": "A",
                "source_column_id": "Data values",
                "expected_column_header_row": 1,
                "expected_column_header": "Data values",
                "concept": spec["concept"],
                "source_concept": spec["concept"],
                "concept_relation": "source_label",
                "concept_authority": "welshgov",
                "concept_evidence_url": CT1_PAGE,
                "concept_evidence_notes": spec["definition"].format(
                    row=line, label=label
                ),
                "unit": "count",
                "aggregation": "sum",
                "expected_cell_type": "number",
            }
        ],
        "rows": rows,
    }


def build_taxbase() -> str:
    entry, rows = csv_rows(CT1_DIR, CT1_HEADER)
    codes = authority_codes()
    values = ct1_values(rows, codes)
    _, composition_rows = csv_rows(COMPOSITION_DIR, COMPOSITION_HEADER)
    composition = composition_values(composition_rows)
    areas = composition_areas(composition, codes)
    checks = check_taxbase(values, ct1_band_values(rows), areas, composition)
    selections = []
    record_sets = []
    row_number = 2
    for line in TAXBASE_LINES:
        for year in TAXBASE_YEARS:
            placed = [(row_number + i, area) for i, area in enumerate(areas)]
            row_number += len(areas)
            for _, area in placed:
                selections.append(
                    Flow(
                        {
                            "Year": year_label(year),
                            "Row": line,
                            "Band": "Total",
                            "Authority": area,
                        }
                    )
                )
            record_sets.append(
                taxbase_record_set(line, year, placed, codes, entry["filename"])
            )
    grid = virtual_grid(rows, [dict(selection) for selection in selections])
    for index, selection in enumerate(selections, start=2):
        year = int(selection["Year"][:4])
        key = (selection["Row"], year, selection["Authority"])
        assert grid[(index, "A")] == values[key]
        assert grid[(index, "F")] == selection["Authority"]
    facts = sum(len(rs["rows"]) * len(rs["measures"]) for rs in record_sets)
    assert facts == len(selections) == 184
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": TAXBASE_ID,
        "label": (
            "StatsWales council tax dwellings (CT1): council tax base for tax-setting "
            "purposes (line E5) and band D equivalent dwellings (line E1) by billing "
            "authority, 2023-24 to 2026-27"
        ),
        "dimension_labels": {"geography": "Geography"},
        "artifact": {
            "source_name": "welshgov",
            "source_table": (
                "StatsWales: Council tax dwellings by authority and band (CT1 returns), "
                "full-dataset CSV export"
            ),
            "resource_package": "db",
            "resource_directory": f"data/{CT1_DIR}",
            "manifest": "manifest.yaml",
            "vintage": "statswales_ct1_revision_4_2026_01_26",
            "extracted_at": EXTRACTED_AT,
            "extraction_method": (
                "delimited text full-row parse with the CT1 line E5 and E1 observations "
                "selected for financial years 2023-24 to 2026-27"
            ),
            "parser": "delimited_text_full_rows",
            "sheet_name": entry["filename"],
            "artifact_year": 2026,
            "selected_rows": selections,
        },
        "record_sets": record_sets,
    }
    wales = {
        (line, year): values[(line, year, WALES_ROW)]
        for line in (E5, E1)
        for year in (2023, 2026)
    }
    header = f"""
    StatsWales, '{CT1_TITLE}' ({CT1_PAGE}; Welsh Government accredited official
    statistics from the councils' council tax dwellings (CT1) returns; revision 4,
    published 26 January 2026): line E5, the council tax base for tax-setting purposes,
    and line E1, the band D equivalent dwellings it is built from, for {ISSUE} item 1
    (Microcosm's council tax check by authority, PolicyEngine/microcosm#2116). Written
    by {SCRIPT}. The CSV is the one {CT1_PACKAGE_ID} pins (sha256
    {entry["sha256"][:8]}…; the API returned the same bytes on 2026-12-16). That package
    leaves out the band D equivalent and tax base rows; this one reads lines E5 and E1
    for the same four financial years.

    Ported, in band D equivalent dwellings, for Wales ('Total Unitary Authorities') and
    its 22 billing authorities, 2023-24 to 2026-27: 'E5 - Tax setting taxbase', as
    welshgov.council_tax.council_tax_base, the Welsh counterpart of England's
    mhclg.council_tax.council_tax_base ('Council tax base for council tax setting
    purposes'); and 'E1 - Total band D equivalent dwellings', as
    welshgov.council_tax.band_d_equivalents_after_discounts. The dataset defines E5 as
    E3 + E4: E3 is E1 times the authority's collection rate (E2), and E4 the
    authority's estimate of what the Secretary of State for Defence is likely to pay for
    class O dwellings. So E1 is the band D equivalents after discounts, disability
    reductions and premiums, before the collection rate and the class O contribution.
    E1 equals line C4 (total discounted band D equivalent dwellings) in every ported
    cell, so E1 and E5 include the long-term empty property and second homes
    adjustment, the discounts and premiums, that line C8 leaves out.

    {CTRS_NOTE} The CT1 survey runs from October to December and reports in early
    January, about three months before the financial year whose tax base it records;
    each year is stored by that financial year's opening year.

    Not ported: lines E2 to E4; line E6, the 100% tax base for revenue support grant,
    which the dataset defines as E1 + E4 but which in every ported cell equals C8 + E4,
    without the long-term empty property and second homes adjustment; and lines E1 and
    E5 before 2023-24, which {ISSUE} does not ask for. Codes and names as in
    {COMPOSITION_ID}; every row is a geography-only total.

    Parity, asserted by the generator and the tests, in every ported cell: E5 = E3 + E4
    and E1 = C4 within 0.011 ({checks["E5 = E3 + E4"]} checks each), and E6 = C8 + E4
    as well; E3 = E1 x E2 within the rounding of E2 to two decimals
    ({checks["E3 = E1 x E2"]} checks); C4 is C2 in band D equivalents, with band ratios
    5/9 to 21/9, within {checks["largest C4 gap"]:.2f} ({checks["C4 from C2"]} checks);
    and, in every band, C2 = B4 - 0.25 x B2a - 0.5 x B2b - B5 - B6 + B7, where B4
    equals A3, the chargeable dwellings after disability reductions
    ({checks["C2 from the B lines"]} checks). For E5 and for E1, the 22 authorities add
    to the Wales row within {checks["largest sum gap"]:.2f} in each year
    ({checks["authority sums"]} checks). In 2026-27 each authority's E5 times its band D
    county council element with community councils ({COMPOSITION_ID}) gives the council
    tax income of Table 3 in welshgov-council-tax-levels-2026-27 to within a relative
    {checks["largest income ratio"]:.1e} ({checks["council tax income"]} checks). The
    tests also check 2024-25 against Table 3 of the 2024-25 release
    (welshgov-council-tax-levels-2024-25), printed to £0.1m. Wales: E5
    {wales[(E5, 2023)]:,.2f} band D equivalents in 2023-24 and {wales[(E5, 2026)]:,.2f}
    in 2026-27; E1 {wales[(E1, 2023)]:,.2f} and {wales[(E1, 2026)]:,.2f}. {facts} facts.
    """
    return render(header, payload)


BUILDERS = {COMPOSITION_DIR: build_composition, TAXBASE_DIR: build_taxbase}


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
