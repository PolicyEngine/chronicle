"""Generate the UK firm source packages of PolicyEngine/chronicle#483, wave 1.

Run from the repository root:

    uv run python scripts/build_uk_firm_wave1_packages.py

``--check`` compares the generated manifests and package YAML with the committed
files instead of writing. Each package is written from its pinned artifact, read with
Chronicle's own parsers, so every row number, column and guard cell below is one the
package parser sees, and every label written into a guard is the cell as parsed.

- ONS UK Business: activity, size and location 2025 (one pinned workbook), Tables 12,
  13 and 15: enterprises by legal status crossed with broad industry group and
  employment size band, broad industry group and turnover size band, and region and
  turnover size band.
- ONS supply and use tables 1997 to 2024 (Blue Book 2026), 2024: the account rows under
  Table 2's combined use matrix for every industry, and Table 1's distributors' trading
  margins for every product.
- ONS public sector employment: Table 2, by industry, from the June 2026 edition that
  ``ons-public-sector-employment-june-2026`` already pins (no new file). The March 2025
  edition is not registered: Chronicle keeps each reference period from the newest
  release that publishes it, and the June 2026 edition revises March 2025.
- ONS ASHE ad hoc 004960: median and mean gross weekly pay by employer size band, United
  Kingdom, 2003 to 2015, for full-time and for all employees.

Chronicle stores the published cells only. Sums, shares, ratios and any mapping of
these rows onto the firm model's categories are consumer work (Microcosm).
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

import yaml
from openpyxl.utils import column_index_from_string, get_column_letter

from chronicle.geography_names import (
    canonical_geography_level,
    canonical_geography_name,
)
from chronicle.sources.cells import (
    SourceArtifactMetadata,
    source_cells_from_xls,
    source_cells_from_xlsx,
)

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "packages"
DATA = ROOT / "db/data"
EXTRACTED_AT = "2026-12-14"
ISSUE = "PolicyEngine/chronicle#483"
OGL = "Open Government Licence v3.0"
OGL_URL = "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
ONS_LICENCE_EVIDENCE = (
    "ONS pages state: 'All content is available under the Open Government Licence "
    "v3.0, except where otherwise stated.'"
)
UK = {
    "geography_id": "K02000001",
    "geography_level": "country",
    "geography_name": "United Kingdom",
    "geography_vintage": "current",
}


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


def dump(payload: dict) -> str:
    return yaml.dump(
        payload, Dumper=PackageDumper, sort_keys=False, allow_unicode=True, width=88
    )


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


def grid_of(cells) -> dict[tuple[str, int, str], object]:
    """Index parsed cells by (sheet, row, column letter)."""
    return {
        (cell.sheet_name, cell.row_number, get_column_letter(cell.column_number)): (
            cell.raw_value
        )
        for cell in cells
    }


def slug(text: object) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", str(text).lower())).strip("_")


def clean(text: object) -> str:
    """A printed label with its run-on spaces and line breaks closed up."""
    return " ".join(str(text).replace("\xa0", " ").split())


def constraints_for(filters: dict, labels: dict[str, str]) -> list[dict]:
    return [
        {"variable": key, "operator": "==", "value": value, "label": labels[key]}
        for key, value in filters.items()
    ]


def guard(column: str, row: int, value: object, label: str) -> dict:
    return {"column": column, "row": row, "expected_value": value, "label": label}


# ------------------------------------------------------------------ pinned artifacts


@dataclass(frozen=True)
class Artifact:
    directory: str
    filename: str
    sha256: str
    size_bytes: int
    year: int
    package_id: str
    source_url: str
    source_page: str
    table: str
    attribution: str
    fetched_at: str
    provenance_notes: str
    source_id: str = "ons"
    license_evidence: str | None = None

    @property
    def path(self) -> Path:
        return DATA / self.directory / self.filename

    def read(self) -> bytes:
        content = self.path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        if digest != self.sha256 or len(content) != self.size_bytes:
            raise SystemExit(
                f"{self.path}: sha256 {digest}, {len(content)} bytes; expected "
                f"{self.sha256}, {self.size_bytes} bytes"
            )
        return content

    def manifest(self) -> str:
        entry = {
            "filename": self.filename,
            "source_url": self.source_url,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "fetched_at": self.fetched_at,
        }
        # chronicle publish-raw adds the R2 storage block to the committed manifest;
        # keep it while it names these bytes, so a regeneration does not strip it.
        committed = DATA / self.directory / "manifest.yaml"
        if committed.exists():
            previous = yaml.safe_load(committed.read_text(encoding="utf-8"))
            old = (previous.get("files") or {}).get(self.year) or {}
            if old.get("sha256") == self.sha256 and "storage" in old:
                entry["storage"] = old["storage"]
        return dump(
            {
                "source_id": self.source_id,
                "package_id": self.package_id,
                "dataset": f"{self.source_id}_{self.package_id}",
                "source_page": self.source_page,
                "table": self.table,
                "license": OGL,
                "license_url": OGL_URL,
                "attribution": self.attribution,
                "license_evidence": self.license_evidence
                or f"{ONS_LICENCE_EVIDENCE} (dataset page {self.source_page})",
                "license_verified_at": EXTRACTED_AT,
                "files": {self.year: entry},
                "registration_kind": "source_facts",
                "provenance_notes": self.provenance_notes,
            }
        )


UK_BUSINESS_PAGE = (
    "https://www.ons.gov.uk/businessindustryandtrade/business/activitysizeandlocation/"
    "datasets/ukbusinessactivitysizeandlocation"
)
UK_BUSINESS = Artifact(
    directory="ons/uk_business_2025",
    filename="ukbusinessworkbook2025new.xlsx",
    sha256="5e51666eb97e6170051154aa09181fc785558712fa66816d2590aef998a09b6b",
    size_bytes=1050564,
    year=2025,
    package_id="ons-uk-business-2025",
    source_url=UK_BUSINESS_PAGE,
    source_page=UK_BUSINESS_PAGE,
    table="UK business: activity, size and location, 2025 (published 24 September 2025)",
    attribution=(
        "Source: Office for National Statistics, UK business: activity, size and "
        "location, 2025. Contains public sector information licensed under the Open "
        "Government Licence v3.0."
    ),
    fetched_at="2026-06-21",
    provenance_notes=(
        "Not fetched for this registration. The bytes are the 2025 edition's workbook as "
        "PolicyEngine/firm-microsim-paper tracks it (data/raw/ons/"
        "ukbusinessworkbook2025new.xlsx, added in commit 68e9b96 on 21 June 2026 and "
        "unchanged since), and the sha256 matches the pin in Microcosm's UK firm fixtures "
        "(firm_attributes_2025 and firm_2024_25). Neither records the file's own link, "
        "so source_url is the dataset page. No download time was recorded; fetched_at is "
        "the date of that first commit."
    ),
)
SUT = Artifact(
    directory="ons/supply_use_tables_bb26",
    filename="supublicationtablesbb26.xlsx",
    sha256="716c9e023e95cad60d3ca6affb058540887f436ad21a2f3c0f8f01eec0bbeaa8",
    size_bytes=3160155,
    year=2024,
    package_id="ons-supply-use-tables-bb26",
    source_url=(
        "https://www.ons.gov.uk/file?uri=/economy/nationalaccounts/supplyandusetables/"
        "datasets/inputoutputsupplyandusetables/current/supublicationtablesbb26.xlsx"
    ),
    source_page=(
        "https://www.ons.gov.uk/economy/nationalaccounts/supplyandusetables/datasets/"
        "inputoutputsupplyandusetables"
    ),
    table=(
        "Input-output supply and use tables, 1997 to 2024 (consistent with UK National "
        "Accounts, the Blue Book 2026), released October 2026"
    ),
    attribution=(
        "Source: Office for National Statistics, Input-output supply and use tables, "
        "1997 to 2024 (Blue Book 2026). Contains public sector information licensed "
        "under the Open Government Licence v3.0."
    ),
    fetched_at="2026-11-22",
    provenance_notes=(
        "Not fetched for this registration. The bytes are a local copy saved as "
        "sut_bb26.xlsx and committed here under the publisher's file name; the sha256 "
        "and size match the pin in Microcosm's UK firm fixtures (firm_supply_use_2024 "
        "and firm_sut_industry_2024), whose provenance records the access date 22 "
        "November 2026."
    ),
)
PSE_PAGE = (
    "https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/publicsectorpersonnel/"
    "datasets/publicsectoremploymentreferencetable"
)
PSE_JUNE_2026_DIRECTORY = "ons/public_sector_employment_june_2026"
PSE_JUNE_2026_FILE = "datasets3.xlsx"
ASHE_SIZE = Artifact(
    directory="ons/ashe_pay_by_employer_size_2003_2015",
    filename="earningsbyemployersizeband20032015_tcm77-425890.xls",
    sha256="45f2b05e7623971bbd264f5336123248ee6bbdd13fc3bbd784702d7f54247541",
    size_bytes=78336,
    year=2015,
    package_id="ons-ashe-pay-by-employer-size-2003-2015",
    source_url=(
        "https://www.ons.gov.uk/file?uri=/employmentandlabourmarket/peopleinwork/"
        "earningsandworkinghours/adhocs/004960annualsurveyofhoursandearningsashe2003"
        "to2015estimatesofweeklygrossearningsbyemployersizebanduk/earningsbyemployer"
        "sizeband20032015_tcm77-425890.xls"
    ),
    source_page=(
        "https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/"
        "earningsandworkinghours/adhocs/004960annualsurveyofhoursandearningsashe2003"
        "to2015estimatesofweeklygrossearningsbyemployersizebanduk"
    ),
    table=(
        "ASHE 2003 to 2015: estimates of weekly gross earnings by employer size band, "
        "UK (user requested data 004960, released 27 November 2015)"
    ),
    attribution=(
        "Source: Office for National Statistics, Annual Survey of Hours and Earnings, "
        "user requested data 004960. Contains public sector information licensed under "
        "the Open Government Licence v3.0."
    ),
    fetched_at="2026-12-09T10:21:26+00:00",
    provenance_notes=(
        "Not fetched for this registration. The bytes were downloaded from source_url "
        "on 9 December 2026 (HTTP 200, no redirect) for Microcosm's UK firm build "
        "(the firm_pay_by_size_2015 fixture), and the sha256 and size match that "
        "download's record."
    ),
)


# ------------------------------------------------------------------ measures, rows


def measure(
    measure_id: str,
    label: str,
    column: str,
    *,
    concept: str,
    evidence_url: str,
    notes: str,
    unit: str,
    aggregation: str,
    ordinal: int,
    header: object,
    header_row: int,
    labels: dict[str, str],
    filters: dict | None = None,
    value_scale: int | None = None,
    source_concept: str | None = None,
    authority: str = "ons",
) -> dict:
    spec = {
        "measure_id": measure_id,
        "label": label,
        "ordinal": ordinal,
        "column": column,
        "source_column_id": measure_id,
    }
    if filters:
        spec["source_column_dimensions"] = dict(filters)
    spec.update(
        {
            "expected_column_header_row": header_row,
            "expected_column_header": header,
            "concept": concept,
            "source_concept": source_concept or concept,
            "concept_relation": "source_label",
            "concept_authority": authority,
            "concept_evidence_url": evidence_url,
            "concept_evidence_notes": notes,
            "unit": unit,
            "aggregation": aggregation,
        }
    )
    if value_scale is not None:
        spec["value_scale"] = value_scale
    if filters:
        spec["filters"] = dict(filters)
        spec["constraints"] = constraints_for(filters, labels)
    spec["expected_cell_type"] = "number"
    return spec


def table_row(
    value_id: str,
    label: str,
    row: int,
    header_column: str,
    header: object,
    *,
    ordinal: int,
    labels: dict[str, str],
    filters: dict | None = None,
    geography: dict | None = None,
    guards: list[dict] | None = None,
    kind: str | None = None,
) -> dict:
    spec = {
        "value_id": value_id,
        "label": label,
        "ordinal": ordinal,
        "row_number": row,
        "expected_row_header_column": header_column,
        "expected_row_header": header,
    }
    if geography:
        spec.update(geography)
    spec["table_record_kind"] = kind or ("detail" if filters else "total")
    if filters:
        spec["filters"] = dict(filters)
        spec["constraints"] = constraints_for(filters, labels)
    if guards:
        spec["guard_cells"] = guards
    return spec


def record_set(
    record_set_id: str,
    *,
    provenance_class: str,
    sheet_name: str,
    period_type: str,
    period: int | str,
    entity: str,
    entity_role: str,
    domain: str,
    groupby_dimension: str,
    rows: list[dict],
    measures: list[dict],
    labels: dict[str, str],
    period_coverage: dict | None = None,
    survey_instrument: str | None = None,
    shared_filters: dict | None = None,
) -> dict:
    record = {"record_set_id": record_set_id, "provenance_class": provenance_class}
    if survey_instrument is not None:
        record["survey_instrument"] = survey_instrument
    record.update(
        {
            "assertion": "observation",
            "record_set_spec_id": f"{record_set_id}.v1",
            "source_record_id_prefix": record_set_id,
            "sheet_name": sheet_name,
            "period_type": period_type,
            "period": period,
        }
    )
    if period_coverage is not None:
        record["period_coverage"] = period_coverage
    record.update(UK)
    record.update(
        {
            "entity": entity,
            "entity_role": entity_role,
            "domain": domain,
            "groupby_dimension": groupby_dimension,
        }
    )
    if shared_filters:
        record["shared_filters"] = dict(shared_filters)
        record["shared_constraints"] = constraints_for(shared_filters, labels)
    record["rows"] = rows
    record["measures"] = measures
    return record


def artifact_block(
    source: Artifact,
    source_table: str,
    vintage: str,
    parser: str,
    extraction_method: str,
    *,
    directory: str | None = None,
    sheets: tuple[str, ...] = (),
) -> dict:
    block = {
        "source_name": source.source_id,
        "source_table": source_table,
        "resource_package": "db",
        "resource_directory": f"data/{directory or source.directory}",
        "manifest": "manifest.yaml",
        "vintage": vintage,
        "extracted_at": EXTRACTED_AT,
        "extraction_method": extraction_method,
        "parser": parser,
        "artifact_year": source.year,
    }
    if sheets:
        block["sheets"] = list(sheets)
    return block


# ------------------------------------------------- 1. UK Business 2025, Tables 12-15

UKB_LABELS = {
    "uk.firm.legal_status": "Legal status",
    "uk.firm.broad_industry_group": "Broad industry group",
    # The curated ons-uk-business-firm-targets-2025 packages' labels: a bundle refuses
    # two packages that label one dimension differently.
    "uk.firm.employment_band": "Employment band",
    "uk.firm.turnover_band": "Annual turnover band",
}
# The legal status codes and labels as Tables 12, 13 and 15 print them in row 4.
LEGAL_STATUSES = (
    ("1", "company", "Company (incl. Building Society)"),
    ("2", "sole_proprietor", "Sole Proprietor"),
    ("3", "partnership", "Partnership"),
    ("4", "public_corporation", "Public Corporation/Nationalised Body"),
    ("5", "central_government", "Central Government"),
    ("6", "local_authority", "Local Authority"),
    ("7", "non_profit", "Non-profit Body or Mutual Association"),
)
# Employment size band as printed -> uk.firm.employment_band value, as the curated
# ons-uk-business-firm-targets-2025 package names the same bands.
EMPLOYMENT_BANDS = {
    "0-4": "0_4",
    "5-9": "5_9",
    "10-19": "10_19",
    "20-49": "20_49",
    "50-99": "50_99",
    "100-249": "100_249",
    "250+": "250_plus",
}
# Turnover size band as printed (GBP thousand) -> uk.firm.turnover_band value; the
# first five are the curated package's values for the same bands.
TURNOVER_BANDS = {
    "0-49": "0_49k",
    "50-99": "50_99k",
    "100-249": "100_249k",
    "250-499": "250_499k",
    "500-999": "500_999k",
    "1000-1999": "1000_1999k",
    "2000-4999": "2000_4999k",
    "5000-9999": "5000_9999k",
    "10000-49999": "10000_49999k",
    "50000+": "50000k_plus",
}


@dataclass(frozen=True)
class UKBusinessTable:
    number: int
    package_id: str
    directory: str
    title: str
    bands: dict[str, str]
    band_dimension: str
    band_note: str
    by_region: bool
    overlap_note: str


UKB_TABLES = (
    UKBusinessTable(
        number=12,
        package_id="ons-uk-business-legal-status-industry-employment-2025",
        directory="ons/uk_business_legal_status_industry_employment_2025",
        title="legal status, broad industry group and employment size band",
        bands=EMPLOYMENT_BANDS,
        band_dimension="uk.firm.employment_band",
        band_note=(
            "Employment is mainly from the Business Register Employment Survey; for "
            "the smallest units it is PAYE jobs or employment imputed from VAT turnover "
            "(note 5)."
        ),
        by_region=False,
        overlap_note=(
            "Each block's Total column counts the same enterprises as Table 13's Total "
            "column; 24 of its 144 cells differ from Table 13's, by at most 5."
        ),
    ),
    UKBusinessTable(
        number=13,
        package_id="ons-uk-business-legal-status-industry-turnover-2025",
        directory="ons/uk_business_legal_status_industry_turnover_2025",
        title="legal status, broad industry group and turnover size band (GBP thousand)",
        bands=TURNOVER_BANDS,
        band_dimension="uk.firm.turnover_band",
        band_note=(
            "Turnover bands are in GBP thousand. For most traders turnover is from VAT "
            "returns for a 12-month period, for 2025 the financial year 2023/2024; it "
            "generally excludes VAT and includes other taxes (note 4)."
        ),
        by_region=False,
        overlap_note=(
            "Each block's Total column counts the same enterprises as Table 12's, and "
            "the Total row the same as Table 15's United Kingdom row. 24 of the 144 "
            "Total column cells differ from Table 12's, by at most 5."
        ),
    ),
    UKBusinessTable(
        number=15,
        package_id="ons-uk-business-legal-status-region-turnover-2025",
        directory="ons/uk_business_legal_status_region_turnover_2025",
        title="legal status, region and turnover size band (GBP thousand)",
        bands=TURNOVER_BANDS,
        band_dimension="uk.firm.turnover_band",
        band_note=(
            "Turnover bands are in GBP thousand. For most traders turnover is from VAT "
            "returns for a 12-month period, for 2025 the financial year 2023/2024; it "
            "generally excludes VAT and includes other taxes (note 4). An enterprise "
            "is placed at its main operating site or head office (note 3)."
        ),
        by_region=True,
        overlap_note=(
            "The United Kingdom row counts the same enterprises as Table 13's Total "
            "row, and its Total column as Table 12's grand totals. 19 of its 88 cells "
            "differ from those tables' cells, by at most 10."
        ),
    ),
)
# Table 15's rows that print the sum of other rows: the UK, Great Britain, England and
# Wales, and England. The nine regions, Wales, Scotland and Northern Ireland are parts.
UKB_AGGREGATE_AREAS = {"K02000001", "K03000001", "K04000001", "E92000001"}
UKB_COMMON_NOTE = (
    "VAT and/or PAYE based enterprises on a snapshot of the Inter-Departmental Business "
    "Register. Counts are control rounded to base 5 (the table's Units line); values may "
    "be rounded down to zero, so zeros are not necessarily true zeros, and totals across "
    "tables may differ by minor amounts due to the disclosure control methods used "
    "(note 7)."
)


def _ukb_industry_value(header: str) -> tuple[str, str]:
    code, _, label = header.partition(" : ")
    return slug(code), clean(label)


def build_uk_business(table: UKBusinessTable, grid: dict) -> str:
    sheet = f"Table {table.number}"
    width = len(table.bands) + 1
    columns = [*table.bands.items(), ("Total", None)]
    title = grid[(sheet, 1, "A")]
    units = grid[(sheet, 3, "A")]
    if units != "Units: Counts (control rounded to base 5)":
        raise SystemExit(f"{sheet}!A3 is {units!r}")
    first_row, last_row = (
        6,
        max(row for (name, row, column) in grid if name == sheet and column == "A"),
    )
    data_rows = [
        row
        for row in range(first_row, last_row + 1)
        if isinstance(grid.get((sheet, row, "A")), str)
        and isinstance(grid.get((sheet, row, "B")), (int, float))
    ]
    industry_labels: dict[str, str] = {}
    blocks = [(code, value, label) for code, value, label in LEGAL_STATUSES] + [
        (None, None, "Total")
    ]
    record_sets = []
    for block_index, (code, value, printed) in enumerate(blocks):
        start = 2 + block_index * width
        block_header = f"{code} - {printed}" if code else "Total"
        if grid.get((sheet, 4, get_column_letter(start))) != block_header:
            raise SystemExit(f"{sheet}: block {block_header!r} not at column {start}")
        measures = []
        for offset, (printed_band, band) in enumerate(columns):
            column = get_column_letter(start + offset)
            header = grid.get((sheet, 5, column))
            if header != printed_band:
                raise SystemExit(
                    f"{sheet}!{column}5 is {header!r}, not {printed_band!r}"
                )
            band_text = (
                f"{printed_band} employment"
                if table.band_dimension == "uk.firm.employment_band"
                else f"turnover GBP {printed_band} thousand"
            )
            measures.append(
                measure(
                    "total" if band is None else f"band_{band}",
                    (
                        f"Enterprises, {printed}, all size bands"
                        if band is None
                        else f"Enterprises, {printed}, {band_text}"
                    ).replace(
                        "Enterprises, Total,", "Enterprises, all legal statuses,"
                    ),
                    column,
                    concept="ons.idbr_enterprise_count",
                    evidence_url=UK_BUSINESS_PAGE,
                    notes=(
                        f"UK business: activity, size and location 2025, {sheet} "
                        f"({table.title}), column {column}: block '{block_header}', "
                        f"band '{printed_band}'. {UKB_COMMON_NOTE} {table.band_note}"
                    ),
                    unit="count",
                    aggregation="sum",
                    ordinal=offset,
                    header=printed_band,
                    header_row=5,
                    labels=UKB_LABELS,
                    filters=None if band is None else {table.band_dimension: band},
                )
            )
        rows = []
        for ordinal, row in enumerate(data_rows):
            header = grid[(sheet, row, "A")]
            guards = (
                [
                    guard("A", 1, title, "table title"),
                    guard("A", 3, units, "units"),
                    guard(get_column_letter(start), 4, block_header, "legal status"),
                ]
                if ordinal == 0
                else None
            )
            if table.by_region:
                geography_code, _, _ = clean(header).partition(" : ")
                rows.append(
                    table_row(
                        slug(geography_code),
                        canonical_geography_name(geography_code),
                        row,
                        "A",
                        header,
                        ordinal=ordinal,
                        labels=UKB_LABELS,
                        kind=(
                            "total"
                            if geography_code in UKB_AGGREGATE_AREAS
                            else "detail"
                        ),
                        geography={
                            "geography_id": geography_code,
                            "geography_level": canonical_geography_level(
                                geography_code
                            ),
                            "geography_name": canonical_geography_name(geography_code),
                            "geography_vintage": "current",
                        },
                        guards=guards,
                    )
                )
            elif header == "Total":
                rows.append(
                    table_row(
                        "all_industries",
                        "All broad industry groups",
                        row,
                        "A",
                        header,
                        ordinal=ordinal,
                        labels=UKB_LABELS,
                        guards=guards,
                    )
                )
            else:
                industry, label = _ukb_industry_value(header)
                industry_labels[industry] = label
                rows.append(
                    table_row(
                        industry,
                        label,
                        row,
                        "A",
                        header,
                        ordinal=ordinal,
                        labels=UKB_LABELS,
                        filters={"uk.firm.broad_industry_group": industry},
                        guards=guards,
                    )
                )
        record_sets.append(
            record_set(
                f"ons.uk_business_2025.table{table.number}.{value or 'all_legal_statuses'}",
                provenance_class="administrative",
                sheet_name=sheet,
                period_type="calendar_year",
                period=2025,
                period_coverage={
                    "basis": "calendar",
                    "source_period_label": "2025",
                    "notes": (
                        "A snapshot of the Inter-Departmental Business Register for "
                        "the 2025 edition, published 24 September 2025; the workbook "
                        "does not state the snapshot date. Turnover for most traders "
                        "relates to the financial year 2023/2024 (note 4)."
                    ),
                },
                entity="firm",
                entity_role="enterprise",
                domain="uk_business_enterprises",
                groupby_dimension=(
                    "geography" if table.by_region else "uk.firm.broad_industry_group"
                ),
                rows=rows,
                measures=measures,
                labels=UKB_LABELS,
                shared_filters={"uk.firm.legal_status": value} if value else None,
            )
        )
    dimension_labels = {
        "uk.firm.legal_status": UKB_LABELS["uk.firm.legal_status"],
        table.band_dimension: UKB_LABELS[table.band_dimension],
    }
    value_labels = {
        "uk.firm.legal_status": {value: label for _, value, label in LEGAL_STATUSES}
    }
    if table.by_region:
        dimension_labels["geography"] = "Geography"
    else:
        dimension_labels["uk.firm.broad_industry_group"] = UKB_LABELS[
            "uk.firm.broad_industry_group"
        ]
        value_labels["uk.firm.broad_industry_group"] = industry_labels
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": table.package_id,
        "label": (
            f"ONS UK business: activity, size and location 2025, Table {table.number}: "
            f"enterprises by {table.title}"
        ),
        "dimension_labels": dimension_labels,
        "dimension_value_labels": value_labels,
        "artifact": artifact_block(
            UK_BUSINESS,
            (
                f"UK business: activity, size and location 2025, Table {table.number}: "
                f"number of VAT and/or PAYE based enterprises by {table.title}"
            ),
            "uk_business_2025",
            "xlsx_used_range",
            f"xlsx used-range cell parse of sheet '{sheet}'",
            sheets=(sheet,),
        ),
        "record_sets": record_sets,
    }
    facts = sum(len(rs["rows"]) * len(rs["measures"]) for rs in record_sets)
    header = f"""
        ONS, UK business: activity, size and location 2025 (published 24 September
        2025), Table {table.number}: the number of VAT and/or PAYE based enterprises by
        {table.title}, for {ISSUE}. Written by scripts/build_uk_firm_wave1_packages.py
        from the pinned workbook, which ons-uk-business-legal-status-industry-employment-2025,
        ons-uk-business-legal-status-industry-turnover-2025 and
        ons-uk-business-legal-status-region-turnover-2025 share.

        One record set per legal status block of the sheet (the seven statuses and the
        Total block, which carries no legal status filter). Each row is a
        {"geography as printed (UK, Great Britain, England and Wales, England, the nine English regions, Wales, Scotland and Northern Ireland; the aggregates and their parts are all kept, so never sum across rows)" if table.by_region else "broad industry group, or the Total row"};
        each measure a size band column or the block's Total column. {facts} facts.

        Tables 12, 13 and 15 overlap. {table.overlap_note} Note 7: "Totals across tables
        may differ by minor amounts due to the disclosure control methods used."
        Chronicle keeps every printed cell and does not reconcile them; the
        semantic keys of the overlapping cells repeat across the three packages, and a
        consumer chooses one table for each use.

        {UKB_COMMON_NOTE} {table.band_note} The packages
        ons-uk-business-firm-targets-2025 and ons-uk-business-firm-sector-targets-2025
        (Tables 8 and 3, read from this workbook) carry other tables of the same
        edition.
    """
    return render(header, payload)


def ukb_shared_cells_line_up(grid: dict) -> int:
    """Check that the cells Tables 12, 13 and 15 share line up.

    Table 13's block Total column against Table 12's, row for row, and Table 15's
    United Kingdom row against Table 13's Total row, band for band, with its Total
    column against Table 12's grand totals. The counts are control rounded to base 5,
    and note 7 says totals across tables may differ by minor amounts, so a pair may
    differ, but only by a multiple of 5 and by at most 10; a
    larger gap means a misaligned row or column. Returns the number of pairs that
    differ.
    """

    def rows_by_header(sheet: str) -> dict[str, int]:
        return {
            clean(value): row
            for (name, row, column), value in grid.items()
            if name == sheet and column == "A" and isinstance(value, str) and row >= 6
        }

    def cell(table: UKBusinessTable, block: int, offset: int, row: int) -> object:
        start = 2 + block * (len(table.bands) + 1)
        return grid.get(
            (f"Table {table.number}", row, get_column_letter(start + offset))
        )

    t12, t13, t15 = UKB_TABLES
    rows12, rows13, rows15 = (rows_by_header(f"Table {t.number}") for t in UKB_TABLES)
    if rows12.keys() != rows13.keys():
        raise SystemExit("Tables 12 and 13 do not print the same industry rows")
    (uk_header,) = [h for h in rows15 if h.startswith("K02000001 ")]
    differ = 0

    def check(where: str, kept: object, other: object) -> int:
        gap = abs(kept - other)
        if gap % 5 or gap > 10:
            raise SystemExit(f"{where}: {other} against {kept}")
        return int(gap > 0)

    for block in range(len(LEGAL_STATUSES) + 1):
        for header in rows12:
            differ += check(
                f"Table 13 Total {header!r} block {block}",
                cell(t12, block, len(t12.bands), rows12[header]),
                cell(t13, block, len(t13.bands), rows13[header]),
            )
        for offset in range(len(t15.bands) + 1):
            twin = t12 if offset == len(t15.bands) else t13
            row = rows12["Total"] if twin is t12 else rows13["Total"]
            differ += check(
                f"Table 15 UK column {offset} block {block}",
                cell(twin, block, len(twin.bands) if twin is t12 else offset, row),
                cell(t15, block, offset, rows15[uk_header]),
            )
    return differ


# ------------------------------------- 1b. UK Business 2025, Tables 3 and 8 (sector)

SECTOR_PACKAGE_DIRECTORY = "ons/uk_business_firm_sector_targets_2025"
SECTOR_EXTRACTED_AT = "2026-12-18"


@dataclass(frozen=True)
class SectorTable:
    sheet: str
    record_set_id: str
    band_dimension: str
    band_label: str
    # Band as printed -> (value id, label, lower bound, upper bound or None).
    bands: dict[str, tuple[str, str, int, int | None]]
    bound_variable: str
    bound_unit: str
    bound_noun: str
    evidence_note: str


SECTOR_TABLES = (
    SectorTable(
        sheet="Table 8",
        record_set_id="ons.uk_business.cy2025.enterprise_count.by_sic_turnover_band",
        band_dimension="uk.firm.turnover_band",
        band_label="Annual turnover band",
        bands={
            "0-49": ("0_49k", "GBP 0 to GBP 49,999 annual turnover", 0, 50_000),
            "50-99": (
                "50_99k",
                "GBP 50,000 to GBP 99,999 annual turnover",
                50_000,
                100_000,
            ),
            "100-249": (
                "100_249k",
                "GBP 100,000 to GBP 249,999 annual turnover",
                100_000,
                250_000,
            ),
            "250-499": (
                "250_499k",
                "GBP 250,000 to GBP 499,999 annual turnover",
                250_000,
                500_000,
            ),
            "500-999": (
                "500_999k",
                "GBP 500,000 to GBP 999,999 annual turnover",
                500_000,
                1_000_000,
            ),
            "1000-4999": (
                "1000_4999k",
                "GBP 1,000,000 to GBP 4,999,999 annual turnover",
                1_000_000,
                5_000_000,
            ),
            "5000+": (
                "5000k_plus",
                "GBP 5,000,000 or more annual turnover",
                5_000_000,
                None,
            ),
        },
        bound_variable="uk.firm.annual_turnover",
        bound_unit="gbp",
        bound_noun="Annual turnover",
        evidence_note=(
            "ONS UK Business publishes enterprise counts by SIC division and annual "
            "turnover band; Ledger represents these cells as firm calibration count facts."
        ),
    ),
    SectorTable(
        sheet="Table 3",
        record_set_id="ons.uk_business.cy2025.enterprise_count.by_sic_employment_band",
        band_dimension="uk.firm.employment_band",
        band_label="Employment band",
        bands={
            "0-4": ("0_4", "0 to 4 employees", 0, 5),
            "5-9": ("5_9", "5 to 9 employees", 5, 10),
            "10-19": ("10_19", "10 to 19 employees", 10, 20),
            "20-49": ("20_49", "20 to 49 employees", 20, 50),
            "50-99": ("50_99", "50 to 99 employees", 50, 100),
            "100-249": ("100_249", "100 to 249 employees", 100, 250),
            "250+": ("250_plus", "250 or more employees", 250, None),
        },
        bound_variable="uk.firm.employees",
        bound_unit="count",
        bound_noun="Employee",
        evidence_note=(
            "ONS UK Business publishes enterprise counts by SIC division and employment "
            "size band; Ledger represents these cells as firm calibration count facts."
        ),
    ),
)
SECTOR_TITLES = {
    "Table 8": (
        "Table 8 - Number of VAT and/or PAYE based enterprises within region by Standard "
        "Industrial Classification (SIC) division, turnover sizebands (£000's) and region "
        "[note 1] [note 2] [note 3] [note 4] [note 6] [note 7]"
    ),
    "Table 3": (
        "Table 3 - Number of VAT and/or PAYE based enterprises within region by Standard "
        "Industrial Classification (SIC) division, employment sizebands and region "
        "[note 1] [note 2] [note 3] [note 5] [note 6] [note 7]"
    ),
}
SECTOR_FIRST_ROW, SECTOR_LAST_ROW = 6, 93


def _sector_divisions(grid: dict, sheet: str) -> list[tuple[int, str, str, str]]:
    """(row, five-digit SIC code, division name, printed header) for rows 6 to 93."""
    divisions = []
    for row in range(SECTOR_FIRST_ROW, SECTOR_LAST_ROW + 1):
        header = grid[(sheet, row, "A")]
        match = re.fullmatch(r"(\d{2}) : (.+)", str(header))
        if match is None:
            raise SystemExit(f"{sheet}!A{row} is {header!r}, not a SIC division")
        divisions.append((row, match.group(1).zfill(5), match.group(2), header))
    if grid.get((sheet, SECTOR_LAST_ROW + 1, "A")) != "Total":
        raise SystemExit(f"{sheet}!A{SECTOR_LAST_ROW + 1} is not the Total row")
    return divisions


def _sector_record_set(table: SectorTable, grid: dict) -> dict:
    sheet = table.sheet
    for row, column, expected, label in (
        (1, "A", SECTOR_TITLES[sheet], "table title"),
        (3, "A", "Units: Counts (control rounded to base 5)", "units"),
        (4, "B", "K02000001 : United Kingdom", "geography block"),
        (5, "I", "Total", "block total column"),
    ):
        if clean(grid.get((sheet, row, column))) != clean(expected):
            raise SystemExit(
                f"{sheet}!{column}{row} is {grid.get((sheet, row, column))!r}"
            )
    columns = []
    for offset, printed in enumerate(table.bands):
        column = get_column_letter(2 + offset)
        if grid.get((sheet, 5, column)) != printed:
            raise SystemExit(f"{sheet}!{column}5 is not band {printed!r}")
        columns.append((column, printed))
    rows = []
    for division_index, (row, code, name, header) in enumerate(
        _sector_divisions(grid, sheet)
    ):
        for band_index, (column, printed) in enumerate(columns):
            value_id, band_text, lower, upper = table.bands[printed]
            if not isinstance(grid.get((sheet, row, column)), int | float):
                raise SystemExit(f"{sheet}!{column}{row} is not a number")
            filters = {"uk.firm.sic_code": code, table.band_dimension: value_id}
            constraints = [
                {
                    "variable": "uk.firm.sic_code",
                    "operator": "==",
                    "value": code,
                    "label": "SIC code",
                },
                {
                    "variable": table.band_dimension,
                    "operator": "==",
                    "value": value_id,
                    "label": table.band_label,
                },
                {
                    "variable": table.bound_variable,
                    "operator": ">=",
                    "value": lower,
                    "unit": table.bound_unit,
                    "label": f"{table.bound_noun} lower bound",
                },
            ]
            if upper is not None:
                constraints.append(
                    {
                        "variable": table.bound_variable,
                        "operator": "<",
                        "value": upper,
                        "unit": table.bound_unit,
                        "label": f"{table.bound_noun} upper bound",
                    }
                )
            spec = {
                "value_id": f"sic_{code}__{value_id}",
                "label": f"SIC {code} {name} - {band_text}",
                "ordinal": division_index * len(columns) + band_index,
                "row_number": row,
                "column": column,
                "expected_column_header_row": 5,
                "expected_column_header": printed,
                "expected_row_header_column": "A",
                "expected_row_header": header,
                "filters": filters,
                "constraints": constraints,
            }
            if not rows:
                spec["guard_cells"] = [
                    guard("A", 1, grid[(sheet, 1, "A")], "table title"),
                    guard("A", 3, grid[(sheet, 3, "A")], "units"),
                    guard("B", 4, grid[(sheet, 4, "B")], "geography block"),
                ]
            rows.append(spec)
    return {
        "record_set_id": table.record_set_id,
        "provenance_class": "administrative",
        "record_set_spec_id": table.record_set_id.replace(".cy2025", "") + ".v1",
        "source_record_id_prefix": table.record_set_id,
        "sheet_name": sheet,
        "period_type": "calendar_year",
        "period": 2025,
        **UK,
        "entity": "firm",
        "entity_role": "enterprise",
        "domain": "uk_business_enterprises",
        "groupby_dimension": "uk.firm.sic_code",
        "rows": rows,
        "measures": [
            {
                "measure_id": "enterprise_count",
                "label": "ONS enterprise count",
                "ordinal": 0,
                "column": "B",
                "source_column_id": "enterprise_count",
                "expected_column_header_row": 5,
                "expected_column_header": columns[0][1],
                "concept": "uk.firm.count",
                "source_concept": "ons.uk_business.enterprise_count",
                "concept_relation": "approximate",
                "concept_authority": "ledger-uk",
                "concept_evidence_url": UK_BUSINESS_PAGE,
                "concept_evidence_notes": table.evidence_note,
                "unit": "count",
                "aggregation": "sum",
                "expected_cell_type": "number",
            }
        ],
    }


def build_ukb_sector_targets(grid: dict) -> str:
    """ons-uk-business-firm-sector-targets-2025, read from the published workbook."""
    turnover, employment = SECTOR_TABLES
    if [d[:3] for d in _sector_divisions(grid, turnover.sheet)] != [
        d[:3] for d in _sector_divisions(grid, employment.sheet)
    ]:
        raise SystemExit("Tables 3 and 8 do not print the same SIC divisions")
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": "ons-uk-business-firm-sector-targets-2025",
        "label": "ONS UK Business 2025 detailed firm calibration targets",
        "artifact": artifact_block(
            UK_BUSINESS,
            "UK business: activity, size and location 2025, Tables 3 and 8: number of VAT "
            "and/or PAYE based enterprises by SIC division and employment or turnover size "
            "band, United Kingdom",
            "uk_business_2025",
            "xlsx_used_range",
            "xlsx used-range cell parse of sheets 'Table 8' and 'Table 3', United Kingdom "
            "block (columns B to H)",
            sheets=(turnover.sheet, employment.sheet),
        ),
        "record_sets": [_sector_record_set(table, grid) for table in SECTOR_TABLES],
    }
    payload["artifact"]["extracted_at"] = SECTOR_EXTRACTED_AT
    header = """
        ONS, UK business: activity, size and location 2025 (published 24 September
        2025), Tables 8 and 3: the number of VAT and/or PAYE based enterprises in the
        United Kingdom by SIC 2007 division (88 rows) and turnover size band (GBP
        thousand) or employment size band. Written by scripts/build_uk_firm_wave1_packages.py from the pinned workbook
        that the ons-uk-business-legal-status-* packages share.

        Re-extracted for PolicyEngine/chronicle#486. This package came from #67, which
        read a curated CSV of the firm paper's processed 2024-25 sector matrices, and
        549 of its 1,232 values differed from the workbook, by up to 30 enterprises. It
        now reads the published cells: each fact is the United Kingdom block's cell for
        its division row and band column. The record sets, row value ids, measure,
        filters and constraints are unchanged, so consumers select the same facts.

        One record set per table: Table 8 by turnover band, Table 3 by employment band.
        The tables' Total row and Total columns are not read. Counts are control rounded
        to base 5 (the Units line); values may be rounded down to zero, and totals
        across tables may differ by minor amounts due to the disclosure control methods
        used (note 7). For most traders turnover is from VAT returns for a 12-month
        period, for 2025 the financial year 2023/2024 (note 4).
    """
    return render(header, payload)


# --------------------------------------------- 2. Supply and use tables, 2024 (BB26)

SUT_LABELS = {
    "sut_industry": "Supply and use industry",
    "sut_product": "Supply and use product (CPA)",
}
SUT_INT_CON = "Table 2 - Int Con 2024"
SUT_SUPPLY = "Table 1 - Supply 2024"
# The account rows under Table 2's combined use matrix, as printed in column B.
SUT_ACCOUNTS = (
    (
        "Total intermediate consumption at purchasers' prices",
        "intermediate_consumption",
        "ons.sut_intermediate_consumption_purchasers_prices",
    ),
    (
        "Taxes less subsidies on production",
        "taxes_less_subsidies_on_production",
        "ons.sut_taxes_less_subsidies_on_production",
    ),
    (
        "Compensation of employees",
        "compensation_of_employees",
        "ons.sut_compensation_of_employees",
    ),
    (
        "Gross operating surplus and mixed income",
        "gross_operating_surplus_and_mixed_income",
        "ons.sut_gross_operating_surplus_and_mixed_income",
    ),
    (
        "Gross valued added at basic prices",
        "gross_value_added",
        "ons.sut_gross_value_added_basic_prices",
    ),
    ("Total output at basic prices", "output", "ons.sut_output_basic_prices"),
)
SUT_NOTE = (
    "GBP million at current prices, as published. Gross operating surplus includes "
    "mixed income, which the table does not split."
)


def build_sut(grid: dict) -> str:
    title = grid[(SUT_INT_CON, 1, "B")]
    columns = sorted(
        (
            column
            for (sheet, row, column) in grid
            if sheet == SUT_INT_CON and row == 4 and column not in {"A", "B"}
        ),
        key=lambda letter: (len(letter), letter),
    )
    industries = [
        (column, grid[(SUT_INT_CON, 4, column)], clean(grid[(SUT_INT_CON, 5, column)]))
        for column in columns
        if grid.get((SUT_INT_CON, 4, column))
    ]
    total_column = get_column_letter(
        max(
            column_index_from_string(column)
            for (sheet, row, column) in grid
            if sheet == SUT_INT_CON and row == 5
        )
    )
    total_header = grid[(SUT_INT_CON, 5, total_column)]
    if clean(total_header) != "Total intermediate demand":
        raise SystemExit(f"{SUT_INT_CON}!{total_column}5 is {total_header!r}")
    account_rows = {
        clean(grid.get((SUT_INT_CON, row, "B"))): row
        for (sheet, row, column) in grid
        if sheet == SUT_INT_CON and column == "B" and row > 100
    }
    industry_labels = {slug(code): label for _, code, label in industries}
    record_sets = []
    for printed, account, concept in SUT_ACCOUNTS:
        row = account_rows[printed]
        measures = [
            measure(
                f"industry_{slug(code)}",
                f"{printed}, {label} ({code})",
                column,
                concept=concept,
                evidence_url=SUT.source_page,
                notes=(
                    f"Supply and use tables, Blue Book 2026, sheet '{SUT_INT_CON}', row "
                    f"'{printed}', industry column {code}. {SUT_NOTE}"
                ),
                unit="gbp",
                aggregation="sum",
                ordinal=ordinal,
                header=code,
                header_row=4,
                labels=SUT_LABELS,
                filters={"sut_industry": slug(code)},
                value_scale=1_000_000,
            )
            for ordinal, (column, code, label) in enumerate(industries)
        ]
        measures.append(
            measure(
                "all_industries",
                f"{printed}, all industries",
                total_column,
                concept=concept,
                evidence_url=SUT.source_page,
                notes=(
                    f"Supply and use tables, Blue Book 2026, sheet '{SUT_INT_CON}', row "
                    f"'{printed}', the total column (headed 'Total intermediate "
                    f"demand' for the product rows above). {SUT_NOTE}"
                ),
                unit="gbp",
                aggregation="sum",
                ordinal=len(industries),
                header=total_header,
                header_row=5,
                labels=SUT_LABELS,
                value_scale=1_000_000,
            )
        )
        record_sets.append(
            record_set(
                f"ons.sut_bb26.2024.industry_accounts.{account}",
                provenance_class="model_output",
                sheet_name=SUT_INT_CON,
                period_type="calendar_year",
                period=2024,
                entity="firm",
                entity_role="industry",
                domain="supply_and_use_tables",
                groupby_dimension="sut_industry",
                rows=[
                    table_row(
                        account,
                        printed,
                        row,
                        "B",
                        grid[(SUT_INT_CON, row, "B")],
                        ordinal=0,
                        labels=SUT_LABELS,
                        guards=[
                            guard("B", 1, title, "table title"),
                            guard("J", 2, "£ million", "units"),
                        ],
                    )
                ],
                measures=measures,
                labels=SUT_LABELS,
            )
        )

    supply_title = grid[(SUT_SUPPLY, 1, "B")]
    for sheet, cell in ((SUT_SUPPLY, (1, "K")), (SUT_INT_CON, (2, "J"))):
        if grid.get((sheet, *cell)) != "£ million":
            raise SystemExit(f"{sheet}!{cell[1]}{cell[0]} is not '£ million'")
    margin_header = grid[(SUT_SUPPLY, 3, "I")]
    if clean(margin_header) != "Distributors' Trading Margins":
        raise SystemExit(f"{SUT_SUPPLY}!I3 is {margin_header!r}")
    product_rows = [
        row
        for (sheet, row, column) in grid
        if sheet == SUT_SUPPLY
        and column == "A"
        and str(grid[(sheet, row, column)]).startswith("CPA_")
    ]
    product_labels = {}
    rows = []
    for ordinal, row in enumerate(sorted(product_rows)):
        code = grid[(SUT_SUPPLY, row, "A")]
        product = slug(code)
        product_labels[product] = clean(grid[(SUT_SUPPLY, row, "B")])
        rows.append(
            table_row(
                product,
                f"{product_labels[product]} ({code})",
                row,
                "A",
                code,
                ordinal=ordinal,
                labels=SUT_LABELS,
                filters={"sut_product": product},
                guards=[
                    guard("B", 1, supply_title, "table title"),
                    guard("K", 1, "£ million", "units"),
                ]
                if not ordinal
                else None,
            )
        )
    total_row = max(product_rows) + 1
    if grid.get((SUT_SUPPLY, total_row, "B")) != "Total":
        raise SystemExit(f"{SUT_SUPPLY}!B{total_row} is not 'Total'")
    rows.append(
        table_row(
            "all_products",
            "All products",
            total_row,
            "B",
            "Total",
            ordinal=len(rows),
            labels=SUT_LABELS,
        )
    )
    record_sets.append(
        record_set(
            "ons.sut_bb26.2024.distributors_trading_margins",
            provenance_class="model_output",
            sheet_name=SUT_SUPPLY,
            period_type="calendar_year",
            period=2024,
            entity="firm",
            entity_role="product_supply",
            domain="supply_and_use_tables",
            groupby_dimension="sut_product",
            rows=rows,
            measures=[
                measure(
                    "distributors_trading_margins",
                    "Distributors' trading margins",
                    "I",
                    concept="ons.sut_distributors_trading_margins",
                    evidence_url=SUT.source_page,
                    notes=(
                        f"Supply and use tables, Blue Book 2026, sheet '{SUT_SUPPLY}', "
                        "column I, one combined column for wholesale, retail and motor "
                        "trade. The margins are negative on the trade products "
                        "CPA_G45, CPA_G46 and CPA_G47 and positive on the products "
                        "they are spread over, and the Total row prints zero. GBP "
                        "million at current prices."
                    ),
                    unit="gbp",
                    aggregation="sum",
                    ordinal=0,
                    header=margin_header,
                    header_row=3,
                    labels=SUT_LABELS,
                    value_scale=1_000_000,
                )
            ],
            labels=SUT_LABELS,
        )
    )
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": "ons-supply-use-industry-accounts-margins-2024",
        "label": (
            "ONS supply and use tables (Blue Book 2026), 2024: industry accounts and "
            "distributors' trading margins"
        ),
        "dimension_labels": dict(SUT_LABELS),
        "dimension_value_labels": {
            "sut_industry": industry_labels,
            "sut_product": product_labels,
        },
        "artifact": artifact_block(
            SUT,
            (
                "Supply and use tables 1997 to 2024 (Blue Book 2026), 2024: Table 1 "
                "supply of products and Table 2 combined use matrix"
            ),
            "sut_bb26",
            "xlsx_used_range",
            f"xlsx used-range cell parse of sheets '{SUT_SUPPLY}' and '{SUT_INT_CON}'",
            sheets=(SUT_SUPPLY, SUT_INT_CON),
        ),
        "record_sets": record_sets,
    }
    facts = sum(len(rs["rows"]) * len(rs["measures"]) for rs in record_sets)
    header = f"""
        ONS input-output supply and use tables, 1997 to 2024, consistent with the Blue
        Book 2026 (released October 2026), year 2024, for {ISSUE}. Written by
        scripts/build_uk_firm_wave1_packages.py from the pinned workbook; only the two
        2024 sheets it reads are parsed.

        Industry accounts: the six account rows under Table 2's combined use matrix
        (intermediate consumption at purchasers' prices, taxes less subsidies on
        production, compensation of employees, gross operating surplus and mixed income,
        gross value added and output at basic prices), one record set each, with a
        measure for each of the {len(industries)} industry columns and the total column.
        Distributors' trading margins: Table 1's column I for each of the
        {len(product_rows)} products and the Total row. {facts} facts.

        {SUT_NOTE} Chronicle stores the printed cells and computes neither the national
        accounts identities between these rows nor any input ratio, which are consumer
        work.
    """
    return render(header, payload)


# ------------------------------------------------- 3. Public sector employment (PSE)

PSE_LABELS: dict[str, str] = {}
# Table 2 CDID -> (measure id, label). Its last column, G7AU (total public sector), is
# Table 1's series and is ported from Table 1 only.
PSE_TABLE2 = (
    ("G7ER", "construction", "Construction"),
    ("G7EU", "hm_forces", "HM Forces"),
    ("G7EX", "police", "Police (including civilians)"),
    ("G7F2", "public_administration", "Public administration"),
    ("G7F5", "education", "Education"),
    ("G7FG", "national_health_service", "National Health Service"),
    ("G7FJ", "other_health_and_social_work", "Other health and social work"),
    ("G7FM", "other_public_sector", "Other public sector"),
)
PSE_NOTES = {
    "Table 2": (
        "UK headcounts by industry in thousands, seasonally adjusted. Each series is "
        "seasonally adjusted on its own, so the industries need not sum to the total "
        "public sector (footnote 7). England and Wales police headcounts are based on "
        "projections (footnote 4); HM Forces and the National Health Service carry "
        "footnotes 3 and 5."
    ),
}
QUARTER_END = {"03": "31", "06": "30", "09": "30", "12": "31"}
# Footnote 3: "From June 2008 onwards March = 1 April, June = 1 July, September = 1
# October, December = 1 January." The HM Forces figure's own date, by quarter month.
HM_FORCES_DATE = {"03": "1 April", "06": "1 July", "09": "1 October", "12": "1 January"}
MONTHS = {"Mar": "03", "Jun": "06", "Sep": "09", "Dec": "12"}


def _pse_record_set(
    grid: dict,
    *,
    sheet: str,
    prefix: str,
    edition: str,
    row: int,
    columns: tuple[tuple[str, str, str], ...],
) -> dict:
    printed = grid[(sheet, row, "A")]
    month_name, year = clean(printed).replace("[r]", "").split()
    month = MONTHS[month_name]
    by_cdid = {grid.get((sheet, 8, column)): column for column in "BCDEFGHIJ"}
    measures = []
    for ordinal, (cdid, measure_id, label) in enumerate(columns):
        measures.append(
            measure(
                measure_id,
                f"Public sector employment headcount, {label}, {month_name} {year}",
                by_cdid[cdid],
                concept=f"ons.pse_headcount_{measure_id}",
                source_concept=f"ons.{cdid.lower()}",
                evidence_url=PSE_PAGE,
                notes=(
                    f"{edition}, {sheet}, {clean(printed)}, series {cdid}. "
                    f"{PSE_NOTES[sheet]}"
                    + (
                        " Footnote 3: 'From June 2008 onwards March = 1 April, June = "
                        "1 July, September = 1 October, December = 1 January', so this "
                        f"figure is at {HM_FORCES_DATE[month]} "
                        f"{int(year) + (month == '12')}, not the quarter end the period "
                        "records."
                        if measure_id == "hm_forces"
                        else ""
                    )
                ),
                unit="count",
                aggregation="sum",
                ordinal=ordinal,
                header=cdid,
                header_row=8,
                labels=PSE_LABELS,
                value_scale=1000,
            )
        )
    period = f"{year}-{month}"
    return record_set(
        f"{prefix}.{sheet.lower().replace(' ', '')}.{year}_{month}",
        provenance_class="survey_aggregate",
        survey_instrument="Quarterly Public Sector Employment Survey",
        sheet_name=sheet,
        period_type="month",
        period=period,
        period_coverage={
            "start_date": f"{period}-{QUARTER_END[month]}",
            "end_date": f"{period}-{QUARTER_END[month]}",
            "basis": "calendar",
            "source_period_label": clean(printed),
            "notes": (
                "Quarter-end headcount, thousands, seasonally adjusted"
                + (", revised ([r])" if "[r]" in str(printed) else "")
                + f", as the {edition} prints it."
            ),
        },
        entity="person",
        entity_role="public_sector_employee",
        domain="public_sector_employment",
        groupby_dimension="ons.pse_industry",
        rows=[
            table_row(
                f"{month}_{year}",
                f"{month_name} {year}",
                row,
                "A",
                printed,
                ordinal=0,
                labels=PSE_LABELS,
                guards=[
                    guard(by_cdid[cdid], 8, cdid, "series identifier")
                    for cdid, _, _ in columns[:1]
                ]
                + [guard("A", 1, grid[(sheet, 1, "A")], "table title")],
            )
        ],
        measures=measures,
        labels=PSE_LABELS,
    )


def _pse_rows(grid: dict, sheet: str, labels: tuple[str, ...]) -> dict[str, int]:
    found = {}
    for (name, row, column), value in grid.items():
        if name == sheet and column == "A" and isinstance(value, str):
            text = clean(value).replace(" [r]", "")
            if text in labels and row > 100:
                found[text] = row
    missing = set(labels) - set(found)
    if missing:
        raise SystemExit(f"{sheet}: rows {sorted(missing)} not found")
    return found


def build_pse_june_2026_by_industry(grid: dict) -> str:
    edition = "Public sector employment, UK: June 2026 (released 15 September 2026)"
    rows = _pse_rows(grid, "Table 2", ("Mar 2025", "Jun 2025", "Sep 2025", "Dec 2025"))
    record_sets = [
        _pse_record_set(
            grid,
            sheet="Table 2",
            prefix="ons.pse_june2026",
            edition=edition,
            row=rows[label],
            columns=PSE_TABLE2,
        )
        for label in ("Mar 2025", "Jun 2025", "Sep 2025", "Dec 2025")
    ]
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": "ons-public-sector-employment-by-industry-june-2026",
        "label": (
            "ONS public sector employment, June 2026 edition: March, June, September and "
            "December 2025 headcounts by industry"
        ),
        # The rows are reference dates, as ons-public-sector-employment-june-2026 labels
        # its own row dimension.
        "dimension_labels": {"ons.pse_industry": "Reference date"},
        "artifact": {
            "source_name": "ons",
            "source_table": (
                "ONS public sector employment reference table, June 2026 edition, Table 2"
            ),
            "resource_package": "db",
            "resource_directory": f"data/{PSE_JUNE_2026_DIRECTORY}",
            "manifest": "manifest.yaml",
            "vintage": "pse_june_2026_2026_09_15",
            "extracted_at": EXTRACTED_AT,
            "extraction_method": "xlsx used-range cell parse of sheet 'Table 2'",
            "parser": "xlsx_used_range",
            "artifact_year": 2026,
            "sheets": ["Table 2"],
        },
        "record_sets": record_sets,
    }
    header = f"""
        ONS public sector employment reference table, June 2026 edition (released 15
        September 2026), Table 2: headcount by industry for March, June, September and
        December 2025, for {ISSUE}. Written by scripts/build_uk_firm_wave1_packages.py.
        A sibling of ons-public-sector-employment-june-2026, which ports Table 1 of the
        same workbook: it reads that package's pinned file through its manifest, so no
        file is added and that package is unchanged.

        Eight industry series per quarter, 32 facts. Table 2's total column is series
        G7AU, which the Table 1 package already ports, so it is left out here.
    """
    return render(header, payload)


# ------------------------------------------------- 4. ASHE pay by employer size band

ASHE_LABELS = {
    "ashe_employer_size_band": "Employer size band (employees in the enterprise)",
    "ashe_series_column": "ASHE series column",
    "statistic": "Statistic",
    "working_pattern": "Working pattern",
    "publication_status": "Publication status",
}
ASHE_SIZE_BANDS = {
    "Below 20": "below_20",
    "20-49": "20_49",
    "50-99": "50_99",
    "100-249": "100_249",
    "250-499": "250_499",
    "500-999": "500_999",
    "1,000 and above": "1000_plus",
}
# The Notes sheet's descriptions of the columns printed beside a series break.
ASHE_COLUMN_NOTES = {
    "2004 exc.": "2004 results excluding supplementary information",
    "2004": "2004 results reworked to be compatible with 2005 and 2006 results",
    "2006*": "2006 using 2007 methodology",
    "2011 soc00": "2011 provisional results on a SOC 2000 basis",
    "2011 soc10": "2011 revised results on a SOC 2010 basis",
    "2015p": "provisional: the Notes sheet says the latest year's data are provisional",
}
ASHE_TABLES = (
    ("Table A - Full-time", "full_time", "Full-time employees"),
    ("Table B - All", "all", "All employees"),
)
ASHE_BLOCKS = (
    ("Median gross weekly earnings (£)", "median"),
    ("Mean gross weekly earnings (£)", "mean"),
)


def _ashe_columns(grid: dict, sheet: str) -> list[tuple[str, str, int]]:
    """(column, printed header, year) for every year column of row 3."""
    columns = []
    for (name, row, column), value in grid.items():
        if name != sheet or row != 3 or value in (None, ""):
            continue
        text = str(int(value)) if isinstance(value, float) else str(value)
        match = re.match(r"(\d{4})", text)
        if match and "jobs" not in text:
            columns.append((column, text, int(match.group(1))))
    return sorted(columns, key=lambda item: column_index_from_string(item[0]))


def _ashe_series(printed: str) -> str:
    """The column's printed label as an id: '2003' is 'cy2003', '2006*' is 'cy2006_star'.

    The prefix keeps every id a string; the loader reads a digit-only id as a number.
    """
    return "cy" + slug(printed.replace("*", " star"))


def build_ashe_size(grid: dict) -> str:
    record_sets = []
    total_facts = 0
    for sheet, pattern, pattern_label in ASHE_TABLES:
        title = grid[(sheet, 1, "B")]
        block_rows = {
            value: row
            for (name, row, column), value in grid.items()
            if name == sheet and column == "D" and value in dict(ASHE_BLOCKS)
        }
        for block_header, statistic in ASHE_BLOCKS:
            first = block_rows[block_header] + 2
            band_rows = [(first, "All", None)]
            for printed, band in ASHE_SIZE_BANDS.items():
                row = next(
                    row
                    for (name, row, column), value in grid.items()
                    if name == sheet
                    and column == "A"
                    and value == printed
                    and first < row < first + 16
                )
                band_rows.append((row, printed, band))
            if grid[(sheet, first, "A")] != "All":
                raise SystemExit(f"{sheet}!A{first} is not 'All'")
            for column, printed_year, year in _ashe_columns(grid, sheet):
                series = _ashe_series(printed_year)
                filters = {
                    "working_pattern": pattern,
                    "statistic": statistic,
                    "ashe_series_column": series,
                }
                if printed_year in {"2015p", "2011 soc00"}:
                    filters["publication_status"] = "provisional"
                rows = [
                    table_row(
                        "all" if band is None else band,
                        "All employer sizes"
                        if band is None
                        else f"Employer size {printed}",
                        row,
                        "A",
                        printed,
                        ordinal=ordinal,
                        labels=ASHE_LABELS,
                        filters=None
                        if band is None
                        else {"ashe_employer_size_band": band},
                        guards=[
                            guard("B", 1, title, "table title"),
                            guard(
                                "D", block_rows[block_header], block_header, "statistic"
                            ),
                        ]
                        if ordinal == 0
                        else None,
                    )
                    for ordinal, (row, printed, band) in enumerate(band_rows)
                ]
                note = ASHE_COLUMN_NOTES.get(printed_year, "")
                record_sets.append(
                    record_set(
                        f"ons.ashe_adhoc_004960.{pattern}.{statistic}.{series}",
                        provenance_class="survey_aggregate",
                        survey_instrument="Annual Survey of Hours and Earnings",
                        sheet_name=sheet,
                        period_type="calendar_year",
                        period=year,
                        period_coverage={
                            "basis": "survey_reference",
                            "source_period_label": f"April {printed_year}",
                            "notes": (
                                "Pay period that included a specified date in April "
                                f"of the year (Notes sheet); column '{printed_year}'"
                                + (f": {note}" if note else "")
                                + "."
                            ),
                        },
                        entity="person",
                        entity_role="employee_job",
                        domain="employment_earnings",
                        groupby_dimension="ashe_employer_size_band",
                        rows=rows,
                        measures=[
                            measure(
                                "gross_weekly_pay",
                                f"{statistic.title()} gross weekly pay, {pattern_label}, "
                                f"{printed_year}",
                                column,
                                concept="ons.ashe_gross_weekly_pay",
                                evidence_url=ASHE_SIZE.source_page,
                                notes=(
                                    f"ASHE ad hoc 004960, sheet '{sheet}', block "
                                    f"'{block_header}', column '{printed_year}'. "
                                    f"{pattern_label} on adult rates whose pay was "
                                    "unaffected by absence; size is the number of "
                                    "employees in the enterprise on the IDBR; rounded "
                                    "to one decimal place. ASHE "
                                    "covers employee jobs, not the self-employed."
                                    + (
                                        " Full-time is more than 30 paid hours a week "
                                        "(25 or more for teaching professions)."
                                        if pattern == "full_time"
                                        else ""
                                    )
                                ),
                                unit="gbp",
                                aggregation=statistic,
                                ordinal=0,
                                header=grid[(sheet, 3, column)],
                                header_row=3,
                                labels=ASHE_LABELS,
                            )
                        ],
                        labels=ASHE_LABELS,
                        shared_filters=filters,
                    )
                )
                total_facts += len(rows)
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": ASHE_SIZE.package_id,
        "label": (
            "ONS ASHE 2003 to 2015: median and mean gross weekly pay by employer size "
            "band, UK (ad hoc 004960)"
        ),
        "dimension_labels": {
            key: ASHE_LABELS[key]
            for key in ("ashe_employer_size_band", "ashe_series_column")
        },
        "dimension_value_labels": {
            "ashe_employer_size_band": {
                band: printed for printed, band in ASHE_SIZE_BANDS.items()
            },
            "ashe_series_column": {
                _ashe_series(printed): printed
                for printed in dict.fromkeys(
                    text for _, text, _ in _ashe_columns(grid, ASHE_TABLES[0][0])
                )
            },
        },
        "artifact": artifact_block(
            ASHE_SIZE,
            (
                "ASHE 2003 to 2015: estimates of weekly gross earnings by employer size "
                "band, UK (ad hoc 004960), Tables A and B"
            ),
            "ashe_adhoc_004960_2015_11_27",
            "xls_used_range",
            "xlrd whole-workbook used-range cell parse",
        ),
        "record_sets": record_sets,
    }
    header = f"""
        ONS user requested data 004960, Annual Survey of Hours and Earnings (ASHE) 2003
        to 2015: estimates of weekly gross earnings by employer size band, UK (released
        27 November 2015), for {ISSUE}. Written by
        scripts/build_uk_firm_wave1_packages.py from the pinned workbook.

        Tables A (full-time employees) and B (all employees): median and mean gross
        weekly pay for all employer sizes and seven enterprise size bands, one record set
        per table, statistic and printed year column. {total_facts} facts. Every printed
        column is kept as published: at the series breaks of 2004, 2006 and 2011 the table
        prints a year on both bases, and each column carries its printed label as the
        ashe_series_column filter, so the two bases never share an identity. 2015p and
        2011 soc00 are provisional and carry publication_status: provisional. The '%
        annual change' rows and the '% of all jobs (2015)' column are parsed but not
        ported.

        This is weekly pay, 2003 to 2015, by employer size band; it is not annual pay.
    """
    return render(header, payload)


# ------------------------------------------------------------------ main


def outputs() -> dict[Path, str]:
    ukb_grid = grid_of(
        source_cells_from_xlsx(
            UK_BUSINESS.read(),
            metadata(UK_BUSINESS.filename),
            sheets=tuple(f"Table {table.number}" for table in UKB_TABLES)
            + tuple(table.sheet for table in SECTOR_TABLES),
        )
    )
    sut_grid = grid_of(
        source_cells_from_xlsx(
            SUT.read(), metadata(SUT.filename), sheets=(SUT_SUPPLY, SUT_INT_CON)
        )
    )
    june_path = DATA / PSE_JUNE_2026_DIRECTORY / PSE_JUNE_2026_FILE
    june_manifest = yaml.safe_load(
        (DATA / PSE_JUNE_2026_DIRECTORY / "manifest.yaml").read_text(encoding="utf-8")
    )
    (june_entry,) = june_manifest["files"].values()
    june_bytes = june_path.read_bytes()
    if hashlib.sha256(june_bytes).hexdigest() != june_entry["sha256"]:
        raise SystemExit(f"{june_path}: sha256 does not match its manifest")
    june_grid = grid_of(
        source_cells_from_xlsx(
            june_bytes, metadata(PSE_JUNE_2026_FILE), sheets=("Table 2",)
        )
    )
    ashe_grid = grid_of(
        source_cells_from_xls(ASHE_SIZE.read(), metadata(ASHE_SIZE.filename))
    )
    if ukb_shared_cells_line_up(ukb_grid) != 24 + 19:
        raise SystemExit(
            "Tables 12, 13 and 15: the count of differing shared cells moved"
        )
    files: dict[Path, str] = {}
    for source in (UK_BUSINESS, SUT, ASHE_SIZE):
        files[DATA / source.directory / "manifest.yaml"] = source.manifest()
    for table in UKB_TABLES:
        files[PACKAGES / table.directory / "source_package.yaml"] = build_uk_business(
            table, ukb_grid
        )
    files[PACKAGES / SECTOR_PACKAGE_DIRECTORY / "source_package.yaml"] = (
        build_ukb_sector_targets(ukb_grid)
    )
    files[
        PACKAGES / "ons/supply_use_industry_accounts_margins_2024/source_package.yaml"
    ] = build_sut(sut_grid)
    files[
        PACKAGES
        / "ons/public_sector_employment_by_industry_june_2026/source_package.yaml"
    ] = build_pse_june_2026_by_industry(june_grid)
    files[PACKAGES / "ons/ashe_pay_by_employer_size_2003_2015/source_package.yaml"] = (
        build_ashe_size(ashe_grid)
    )
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare the generated files with the committed ones instead of writing",
    )
    args = parser.parse_args(argv)
    stale = []
    for path, text in outputs().items():
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(path.relative_to(ROOT))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    if stale:
        print("Out of date:", *stale, sep="\n  ")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
