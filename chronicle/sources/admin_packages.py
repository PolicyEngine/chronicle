"""Generate high-cardinality administrative geography source packages.

The county packages are generated from the rows in their registered artifacts.
This keeps the checked-in fixture packages small while letting the exact same
workflow expand to every publisher county row after integration fetches the
real bytes. The generator only maps source columns to Ledger source selectors;
it does not reconcile, age, impute, or otherwise derive fact values.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
from functools import partial
from io import BytesIO, StringIO
from pathlib import Path
import re
from typing import Any, Callable
from zipfile import ZipFile

from openpyxl import load_workbook
import yaml

from chronicle.epoch import schema_id
from chronicle.sources.cells import decode_delimited_text
from chronicle.yaml_io import safe_load as safe_load_yaml


REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATED_BY = "uv run python -m chronicle.sources.admin_packages"

IRS_PACKAGE_ID = "soi-county-2022"
PEP_PACKAGE_ID = "census-pep-county-population-2024"
SNAP_PACKAGE_ID = "usda-snap-fy2025-monthly-state-caseloads"
SNAP_FY2026_PACKAGE_ID = "usda-snap-fy2026-monthly-state-caseloads"

IRS_PACKAGE_PATH = Path("packages/irs_soi/county_2022/source_package.yaml")
PEP_PACKAGE_PATH = Path("packages/census/pep_county_2024/source_package.yaml")
SNAP_PACKAGE_PATH = Path(
    "packages/usda_snap/fy2025_monthly_state_caseloads/source_package.yaml"
)
SNAP_FY2026_PACKAGE_PATH = Path(
    "packages/usda_snap/fy2026_monthly_state_caseloads/source_package.yaml"
)


class _NoAliasDumper(yaml.SafeDumper):
    """Keep generated package YAML explicit instead of emitting anchors."""

    def ignore_aliases(self, data: Any) -> bool:
        return True


def build_irs_soi_county_package(
    root: Path = REPO_ROOT, *, year: int = 2022
) -> dict[str, Any]:
    """Build the annual IRS SOI county package mapping from its CSV rows."""
    data_dir = root / f"db/data/irs_soi/county_{year}"
    manifest = _load_yaml(data_dir / "manifest.yaml")
    artifact = _year_file(manifest, year)
    fixture = bool(artifact.get("fixture"))
    headers, source_rows = _read_csv(data_dir / artifact["filename"])
    _require_headers(
        headers,
        "STATEFIPS",
        "STATE",
        "COUNTYFIPS",
        "COUNTYNAME",
        "N1",
        "A00100",
    )

    selected_rows: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    seen_fips: set[str] = set()
    eligible = []
    for source_row in source_rows:
        county_fips = _county_fips(source_row["STATEFIPS"], source_row["COUNTYFIPS"])
        if county_fips.endswith("000"):
            continue
        if county_fips.endswith("999"):
            raise ValueError(f"Reserved IRS aggregate FIPS row: {county_fips}")
        if "agi_stub" in source_row and _selector_scalar(source_row["agi_stub"]) != 0:
            continue
        _require_numeric(source_row, "N1", "A00100")
        if county_fips in seen_fips:
            raise ValueError(f"Duplicate IRS county FIPS row: {county_fips}")
        seen_fips.add(county_fips)
        eligible.append((county_fips, source_row))
    if not eligible:
        raise ValueError("IRS SOI source has no eligible county rows")
    if not fixture and not 3_000 <= len(eligible) <= 4_000:
        raise ValueError(
            f"Implausible IRS SOI county inventory: {len(eligible)} eligible rows"
        )

    state_column = _excel_column(headers.index("STATEFIPS") + 1)
    county_column = _excel_column(headers.index("COUNTYFIPS") + 1)
    name_column = _excel_column(headers.index("COUNTYNAME") + 1)
    for ordinal, (county_fips, source_row) in enumerate(sorted(eligible)):
        criteria = {
            "STATEFIPS": _selector_scalar(source_row["STATEFIPS"]),
            "COUNTYFIPS": _selector_scalar(source_row["COUNTYFIPS"]),
        }
        if "agi_stub" in source_row:
            criteria["agi_stub"] = _selector_scalar(source_row["agi_stub"])
        selected_rows.append(criteria)
        county_name = source_row["COUNTYNAME"].strip()
        rows.append(
            {
                "value_id": f"county_{county_fips}",
                "label": county_name,
                "ordinal": ordinal,
                "row_number": ordinal + 2,
                "geography_id": f"0500000US{county_fips}",
                "geography_level": "county",
                "geography_name": county_name,
                "geography_vintage": str(year),
                "expected_row_header_column": name_column,
                "expected_row_header": county_name,
                "filters": {"filing_status": "all", "income_range": "all"},
                "guard_cells": [
                    {
                        "column": state_column,
                        "row": "start",
                        "expected_value": criteria["STATEFIPS"],
                        "label": "state FIPS",
                    },
                    {
                        "column": county_column,
                        "row": "start",
                        "expected_value": criteria["COUNTYFIPS"],
                        "label": "county FIPS",
                    },
                ],
                "table_record_kind": "total",
            }
        )

    fixture_prefix = "TEST FIXTURE — " if fixture else ""
    source_name = "test_fixture_irs_soi" if fixture else "irs_soi"
    extraction_method = (
        "TEST FIXTURE ONLY — synthetic county rows, not IRS data; full CSV "
        "row parse with selected county source-row lineage"
        if fixture
        else "full publisher CSV row parse with selected county source-row lineage"
    )
    record_set_id = f"irs_soi.ty{year}.county_totals"
    return {
        "schema_version": schema_id("source_package"),
        "package_id": f"soi-county-{year}",
        "label": f"{fixture_prefix}IRS SOI {year} county return and AGI totals",
        "fixture": fixture,
        "generated_by": GENERATED_BY,
        "dimension_labels": {
            "filing_status": "Filing status",
            "income_range": "Income range",
            "irs_soi.county": "County",
        },
        "dimension_value_labels": {
            "filing_status": {"all": "All filing statuses"},
            "income_range": {"all": "All income ranges"},
        },
        "artifact": {
            "source_name": source_name,
            "source_table": f"{fixture_prefix}IRS SOI County Data {year}",
            "resource_package": "db",
            "resource_directory": f"data/irs_soi/county_{year}",
            "manifest": "manifest.yaml",
            "vintage": f"tax_year_{year}",
            "extracted_at": _artifact_extracted_date(artifact),
            "extraction_method": extraction_method,
            "parser": "delimited_text_full_rows",
            "sheet_name": f"{year % 100:02d}incyallnoagi",
            "selected_rows": selected_rows,
            **({} if fixture else {"artifact_year": year}),
        },
        "record_sets": [
            {
                "record_set_id": record_set_id,
                "provenance_class": "administrative",
                "record_set_spec_id": "irs_soi.county_totals.v1",
                "source_record_id_prefix": record_set_id,
                "sheet_name": f"{year % 100:02d}incyallnoagi",
                "period_type": "tax_year",
                "period": str(year),
                "geography_id": "0100000US",
                "geography_level": "country",
                "geography_name": "United States",
                "geography_vintage": str(year),
                "entity": "tax_unit",
                "entity_role": "filing_unit",
                "domain": "all_individual_income_tax_returns",
                "groupby_dimension": "irs_soi.county",
                "rows": rows,
                "measures": [
                    {
                        "measure_id": "return_count",
                        "label": "Number of returns",
                        "ordinal": 0,
                        "column": _excel_column(headers.index("N1") + 1),
                        "source_column_id": "N1",
                        "expected_column_header_row": 1,
                        "expected_column_header": "N1",
                        "concept": "irs_soi.individual_income_tax_returns",
                        "unit": "count",
                        "aggregation": "sum",
                        "expected_cell_type": "number",
                    },
                    {
                        "measure_id": "adjusted_gross_income",
                        "label": "Adjusted gross income",
                        "ordinal": 1,
                        "column": _excel_column(headers.index("A00100") + 1),
                        "source_column_id": "A00100",
                        "expected_column_header_row": 1,
                        "expected_column_header": "A00100",
                        "concept": "us:statutes/26/62#adjusted_gross_income",
                        "source_concept": "irs_soi.adjusted_gross_income",
                        "concept_relation": "exact",
                        "concept_authority": "ledger-us",
                        "concept_evidence_url": (
                            "https://uscode.house.gov/view.xhtml?"
                            "req=(title:26%20section:62%20edition:prelim)"
                        ),
                        "concept_evidence_notes": (
                            "IRS SOI county files report adjusted gross income "
                            "for individual income tax returns; IRC section 62 "
                            "defines adjusted gross income."
                        ),
                        "legal_vintage": f"tax_year_{year}",
                        "unit": "usd",
                        "aggregation": "sum",
                        "value_scale": 1000,
                        "expected_cell_type": "number",
                    },
                ],
            }
        ],
    }


def build_census_pep_county_package(root: Path = REPO_ROOT) -> dict[str, Any]:
    """Build the Vintage 2024 PEP county package mapping from its CSV rows."""
    data_dir = root / "db/data/census/pep_county_2024"
    manifest = _load_yaml(data_dir / "manifest.yaml")
    artifact = _year_file(manifest, 2024)
    fixture = bool(artifact.get("fixture"))
    headers, source_rows = _read_csv(data_dir / artifact["filename"])
    _require_headers(
        headers,
        "SUMLEV",
        "STATE",
        "COUNTY",
        "STNAME",
        "CTYNAME",
        "POPESTIMATE2024",
    )

    selected_rows: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    seen_fips: set[str] = set()
    eligible = []
    for source_row in source_rows:
        if _selector_scalar(source_row["SUMLEV"]) != 50:
            continue
        county_fips = _county_fips(source_row["STATE"], source_row["COUNTY"])
        if county_fips.endswith("000"):
            continue
        _require_numeric(source_row, "POPESTIMATE2024")
        if county_fips in seen_fips:
            raise ValueError(f"Duplicate Census PEP county FIPS row: {county_fips}")
        seen_fips.add(county_fips)
        eligible.append((county_fips, source_row))
    if not eligible:
        raise ValueError("Census PEP source has no eligible county rows")
    if not fixture and not 3_000 <= len(eligible) <= 4_000:
        raise ValueError(
            f"Implausible Census PEP county inventory: {len(eligible)} eligible rows"
        )

    sumlev_column = _excel_column(headers.index("SUMLEV") + 1)
    state_column = _excel_column(headers.index("STATE") + 1)
    county_column = _excel_column(headers.index("COUNTY") + 1)
    name_column = _excel_column(headers.index("CTYNAME") + 1)
    for ordinal, (county_fips, source_row) in enumerate(sorted(eligible)):
        criteria = {
            "SUMLEV": _selector_scalar(source_row["SUMLEV"]),
            "STATE": _selector_scalar(source_row["STATE"]),
            "COUNTY": _selector_scalar(source_row["COUNTY"]),
        }
        selected_rows.append(criteria)
        county_name = source_row["CTYNAME"].strip()
        rows.append(
            {
                "value_id": f"county_{county_fips}",
                "label": county_name,
                "ordinal": ordinal,
                "row_number": ordinal + 2,
                "geography_id": f"0500000US{county_fips}",
                "geography_level": "county",
                "geography_name": county_name,
                "geography_vintage": "2024",
                "expected_row_header_column": name_column,
                "expected_row_header": county_name,
                "guard_cells": [
                    {
                        "column": sumlev_column,
                        "row": "start",
                        "expected_value": criteria["SUMLEV"],
                        "label": "county summary level",
                    },
                    {
                        "column": state_column,
                        "row": "start",
                        "expected_value": criteria["STATE"],
                        "label": "state FIPS",
                    },
                    {
                        "column": county_column,
                        "row": "start",
                        "expected_value": criteria["COUNTY"],
                        "label": "county FIPS",
                    },
                ],
                "table_record_kind": "total",
            }
        )

    fixture_prefix = "TEST FIXTURE — " if fixture else ""
    source_name = "test_fixture_census_pep" if fixture else "census_pep"
    extraction_method = (
        "TEST FIXTURE ONLY — synthetic county rows, not Census data; full CSV "
        "row parse with selected county source-row lineage"
        if fixture
        else "full publisher CSV row parse with selected county source-row lineage"
    )
    record_set_id = "census_pep.vintage2024.county_population"
    return {
        "schema_version": schema_id("source_package"),
        "package_id": PEP_PACKAGE_ID,
        "label": f"{fixture_prefix}Census PEP Vintage 2024 county population",
        "fixture": fixture,
        "generated_by": GENERATED_BY,
        "dimension_labels": {"census_pep.county": "County"},
        "artifact": {
            "source_name": source_name,
            "source_table": f"{fixture_prefix}Vintage 2024 County Population Totals",
            "resource_package": "db",
            "resource_directory": "data/census/pep_county_2024",
            "manifest": "manifest.yaml",
            "vintage": "vintage_2024",
            "extracted_at": _artifact_extracted_date(artifact),
            "extraction_method": extraction_method,
            "parser": "delimited_text_full_rows",
            "sheet_name": "co-est2024-alldata",
            "selected_rows": selected_rows,
            **({} if fixture else {"artifact_year": 2024}),
        },
        "record_sets": [
            {
                "record_set_id": record_set_id,
                "provenance_class": "census",
                "record_set_spec_id": "census_pep.county_population.v1",
                "source_record_id_prefix": record_set_id,
                "sheet_name": "co-est2024-alldata",
                "period_type": "calendar_year",
                "period": 2024,
                "geography_id": "0100000US",
                "geography_level": "country",
                "geography_name": "United States",
                "geography_vintage": "2024",
                "entity": "person",
                "entity_role": "resident_population",
                "domain": "resident_population",
                "groupby_dimension": "census_pep.county",
                "rows": rows,
                "measures": [
                    {
                        "measure_id": "resident_population",
                        "label": "Resident population",
                        "ordinal": 0,
                        "column": _excel_column(headers.index("POPESTIMATE2024") + 1),
                        "source_column_id": "POPESTIMATE2024",
                        "expected_column_header_row": 1,
                        "expected_column_header": "POPESTIMATE2024",
                        "concept": "census_pep.resident_population",
                        "source_concept": "census_pep.POPESTIMATE2024",
                        "concept_relation": "source_label",
                        "concept_authority": "census",
                        "unit": "count",
                        "aggregation": "sum",
                        "expected_cell_type": "number",
                    }
                ],
            }
        ],
    }


# Monthly SNAP measures, in the order each month's record sets are written:
# (record-set suffix, entity, entity role, column, header row, header,
# measure id, measure label, concept, unit).
_SNAP_MONTHLY_MEASURES = (
    (
        "households",
        "household",
        "snap_household",
        "B",
        7,
        "Household",
        "participating_households",
        "Participating households",
        "usda_snap.monthly_participating_households",
        "count",
    ),
    (
        "persons",
        "person",
        "snap_participant",
        "C",
        7,
        "Persons",
        "participating_persons",
        "Participating persons",
        "usda_snap.monthly_participating_persons",
        "count",
    ),
    (
        "benefits",
        "government",
        "snap_program",
        "D",
        6,
        "Cost",
        "benefits",
        "Benefits",
        "usda_snap.monthly_benefits",
        "usd",
    ),
)
_SNAP_REGION_SHEETS = ("nero", "maro", "sero", "mwro", "swro", "mpro", "wro")
_SNAP_NATIONAL_SHEET = "US Summary"
_SNAP_NATIONAL_HEADING_ROW = 8
# A block on a regional sheet fills 15 rows: its heading, twelve month rows,
# "Total" and one blank row.
_SNAP_BLOCK_ROWS = 15
# The geography blocks on a regional sheet that the FY2024 annual package gives
# no row: the territories that print '--' in every month (MARO!A83, WRO!A23 and
# WRO!A143 in FY25.xlsx and FY26.xlsx). The regional-office block comes after
# every geography block, these included, one block further down for each. The
# annual package's rows alone cannot place it: on WRO the Northern Mariana
# Islands' block follows Washington, the last mapped block. The generator
# counts these names; it does not compare them with the sheet.
_SNAP_UNMAPPED_BLOCKS = {
    "maro": ("Puerto Rico",),
    "wro": ("American Samoa", "Commonwealth of Northern Mariana Islands"),
}


def build_usda_snap_monthly_package(
    root: Path = REPO_ROOT, *, fiscal_year: int = 2025
) -> dict[str, Any]:
    """Build one fiscal year's monthly SNAP selectors from FNS cells.

    Each published month gives, for each of households, persons and benefit
    cost, one record set per regional sheet (its state and territory rows)
    and one record set for the US Summary sheet's national row. Months whose
    cells are not numbers (the publisher's '--') are skipped, and the blocks'
    "Total" rows emit no facts.
    """
    data_dir = root / "db/data/usda_snap/fy69_to_current"
    manifest_name = f"manifest_fy{fiscal_year}_monthly_source_package.yaml"
    manifest = _load_yaml(data_dir / manifest_name)
    artifact = _year_file(manifest, fiscal_year)
    archive_member = f"FY{fiscal_year % 100:02d}.xlsx"
    archive_path = data_dir / artifact["filename"]
    with ZipFile(archive_path) as archive:
        workbook_content = archive.read(archive_member)
    workbook = load_workbook(BytesIO(workbook_content), read_only=True, data_only=True)

    existing = _load_yaml(
        root / "packages/usda_snap/fy69_to_current/source_package.yaml"
    )
    regional_sets = {
        item["sheet_name"].lower(): item
        for item in existing["record_sets"]
        if ".state_average_monthly_households." in item["record_set_id"]
    }
    if set(regional_sets) != set(_SNAP_REGION_SHEETS):
        raise ValueError("Unexpected FY2024 SNAP regional source-package inventory")

    expected_title = (
        "SNAP Monthly State Participation and Benefit Summary "
        f"P-EBT/Other Excluded - Public Data, Fiscal Year {fiscal_year}"
    )
    national_sheet = workbook[_SNAP_NATIONAL_SHEET]
    for worksheet in (
        national_sheet,
        *(
            workbook[regional_sets[region]["sheet_name"]]
            for region in _SNAP_REGION_SHEETS
        ),
    ):
        if worksheet["A2"].value != expected_title:
            raise ValueError(
                f"Unexpected FY{fiscal_year} SNAP title on {worksheet.title}"
            )
    if (
        national_sheet.cell(row=_SNAP_NATIONAL_HEADING_ROW, column=1).value
        != _SNAP_NATIONAL_SHEET
    ):
        raise ValueError("Unexpected SNAP US Summary block heading")
    _snap_require_mapped_blocks(workbook, regional_sets)

    title_guard = {
        "column": "A",
        "row": 2,
        "expected_value": expected_title,
        "label": "table title",
    }
    record_sets = []
    for month_offset in range(1, 13):
        month_periods: set[str] = set()
        for measure in _SNAP_MONTHLY_MEASURES:
            national = _snap_monthly_national_record_set(
                national_sheet, month_offset, measure, title_guard
            )
            if national is not None:
                record_sets.append(national)
                month_periods.add(national["period"])
            for region in _SNAP_REGION_SHEETS:
                regional = _snap_monthly_regional_record_set(
                    workbook[regional_sets[region]["sheet_name"]],
                    regional_sets[region],
                    region,
                    month_offset,
                    measure,
                    title_guard,
                )
                if regional is not None:
                    record_sets.append(regional)
                    month_periods.add(regional["period"])
        if len(month_periods) > 1:
            raise ValueError(f"Inconsistent SNAP month labels: {sorted(month_periods)}")

    if not record_sets:
        raise ValueError(f"FY{fiscal_year} SNAP workbook has no numeric monthly rows")
    latest_period = max(record_set["period"] for record_set in record_sets)
    latest_month = datetime.strptime(latest_period, "%Y-%m").strftime("%B %Y")

    return {
        "schema_version": schema_id("source_package"),
        "package_id": f"usda-snap-fy{fiscal_year}-monthly-state-caseloads",
        "label": (
            f"USDA FNS SNAP FY{fiscal_year} monthly state and national "
            f"participation and benefits through {latest_month}"
        ),
        "fixture": False,
        "generated_by": GENERATED_BY,
        "dimension_labels": {
            "usda_snap.state_or_territory": "State or territory",
            "usda_snap.summary_scope": "SNAP summary scope",
        },
        "artifact": {
            "source_name": "usda_snap",
            "source_table": f"SNAP FY{fiscal_year} Monthly State Participation",
            "resource_package": "db",
            "resource_directory": "data/usda_snap/fy69_to_current",
            "manifest": manifest_name,
            "vintage": (
                f"fiscal_year_{fiscal_year}_through_{latest_period.replace('-', '_')}"
            ),
            "extracted_at": _artifact_extracted_date(artifact),
            "extraction_method": (
                f"ZIP archive FY{fiscal_year % 100:02d} XLSX member "
                "whole-workbook used-range cell parse"
            ),
            "parser": "zip_xlsx_used_range",
            "archive_member": archive_member,
            "artifact_year": fiscal_year,
        },
        "record_sets": record_sets,
    }


def _snap_require_mapped_blocks(
    workbook: Any, regional_sets: dict[str, dict[str, Any]]
) -> None:
    """Fail closed on a number that no mapped block covers.

    On each regional sheet, a number in columns B to D (households, persons,
    cost) may sit only in a mapped block: a geography block at the FY2024
    annual package's row numbers, or the sheet's regional-office block. Within
    a block, that is the twelve month rows and the row after them if column A
    there reads "Total". Any other number raises: a territory that starts to
    publish, a block that moved or a changed layout would otherwise be skipped
    silently. A number is a value openpyxl reads as an int or float; text,
    dates and formulas saved without a cached value are not. Only the seven
    sheets in _SNAP_REGION_SHEETS are scanned.

    The office block is checked before its rows are covered. The sheet has one
    block headed by its name, and that heading sits in the slot after the last
    geography block: the mapped blocks and _SNAP_UNMAPPED_BLOCKS, 15 rows each
    from the first mapped heading. The twelve rows below it read the US Summary
    sheet's month labels, in order, and the row after them reads "Total". Every
    row the sheet stores in ascending order is read, whatever range its
    <dimension> declares. Labels, row and heading identify the office; its
    numbers are not checked. A territory's block that replaced the office's in
    that slot, relabelled as the office, could be read as the office and raise
    nothing.
    """
    national = workbook[_SNAP_NATIONAL_SHEET]
    months = [
        national.cell(row=_SNAP_NATIONAL_HEADING_ROW + offset, column=1).value
        for offset in range(1, 13)
    ]
    for region in _SNAP_REGION_SHEETS:
        template = regional_sets[region]
        sheet_name = template["sheet_name"]
        worksheet = workbook[sheet_name]
        # A read-only sheet otherwise stops at the last row its <dimension>
        # element declares, which a writer can understate.
        worksheet.reset_dimensions()
        rows = [
            (tuple(row) + (None,) * 4)[:4]
            for row in worksheet.iter_rows(
                min_row=1, min_col=1, max_col=4, values_only=True
            )
        ]
        offices = [number for number, row in enumerate(rows, 1) if row[0] == sheet_name]
        if len(offices) != 1:
            raise ValueError(
                f"SNAP sheet {sheet_name} has {len(offices)} regional-office "
                f"blocks headed {sheet_name!r}; expected one"
            )
        headings = sorted(int(row["row_number"]) - 13 for row in template["rows"])
        blocks = len(headings) + len(_SNAP_UNMAPPED_BLOCKS.get(region, ()))
        office = headings[0] + _SNAP_BLOCK_ROWS * blocks
        labels = [row[0] for row in rows[office - 1 : office + 13]]
        if labels != [sheet_name, *months, "Total"]:
            raise ValueError(
                f"SNAP sheet {sheet_name} has no regional-office block at row "
                f"{office}: expected {sheet_name!r} there, the US Summary month "
                "labels in the twelve rows below and 'Total' after them"
            )
        total_rows = [office + 13]
        total_rows += [int(row["row_number"]) for row in template["rows"]]
        covered: set[int] = set()
        for total in total_rows:
            covered.update(range(total - 12, total))
            if total <= len(rows) and rows[total - 1][0] == "Total":
                covered.add(total)
        for number, (label, *values) in enumerate(rows, 1):
            if number in covered or not any(_snap_numeric(v) for v in values):
                continue
            raise ValueError(
                f"SNAP sheet {sheet_name} row {number} ({label!r}) has a number "
                "in columns B to D outside every mapped geography block and the "
                "regional-office block; map the block before generating"
            )


def _snap_monthly_measure(measure: tuple[Any, ...]) -> dict[str, Any]:
    (_, _, _, column, header_row, header, measure_id, label, concept, unit) = measure
    return {
        "measure_id": measure_id,
        "label": label,
        "ordinal": 0,
        "column": column,
        "source_column_id": header,
        "expected_column_header_row": header_row,
        "expected_column_header": header,
        "concept": concept,
        "source_concept": concept,
        "concept_relation": "source_label",
        "concept_authority": "ledger-us",
        "unit": unit,
        "aggregation": "sum",
        "expected_cell_type": "number",
    }


def _snap_monthly_record_set(
    record_set_id: str,
    spec_suffix: str,
    sheet_name: str,
    period: str,
    measure: tuple[Any, ...],
    groupby_dimension: str,
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    entity, entity_role = measure[1], measure[2]
    return {
        "record_set_id": record_set_id,
        "provenance_class": "administrative",
        "record_set_spec_id": f"usda_snap.monthly_{spec_suffix}.v1",
        "source_record_id_prefix": record_set_id,
        "sheet_name": sheet_name,
        "period_type": "month",
        "period": period,
        "geography_id": "0100000US",
        "geography_level": "country",
        "geography_name": "United States",
        "geography_vintage": "current",
        "entity": entity,
        "entity_role": entity_role,
        "domain": "supplemental_nutrition_assistance_program",
        "groupby_dimension": groupby_dimension,
        "rows": rows,
        "measures": [_snap_monthly_measure(measure)],
    }


def _snap_numeric(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _snap_monthly_national_record_set(
    worksheet: Any,
    month_offset: int,
    measure: tuple[Any, ...],
    title_guard: dict[str, Any],
) -> dict[str, Any] | None:
    """The US Summary row of one month, for one measure, if published."""
    month_row = _SNAP_NATIONAL_HEADING_ROW + month_offset
    month_label = worksheet.cell(row=month_row, column=1).value
    period = _snap_month_period(month_label)
    value_column = _column_number(measure[3])
    if not _snap_numeric(worksheet.cell(row=month_row, column=value_column).value):
        return None
    suffix = f"national_{measure[0]}"
    record_set_id = f"usda_snap.month{period.replace('-', '_')}.{suffix}"
    row = {
        "value_id": "national_total",
        "label": "US Summary total",
        "ordinal": 0,
        "row_number": month_row,
        "expected_row_header_column": "A",
        "expected_row_header": str(month_label),
        "guard_cells": [
            dict(title_guard),
            {
                "column": "A",
                "row": _SNAP_NATIONAL_HEADING_ROW,
                "expected_value": _SNAP_NATIONAL_SHEET,
                "label": "geography block",
            },
        ],
        "table_record_kind": "total",
    }
    return _snap_monthly_record_set(
        record_set_id,
        suffix,
        _SNAP_NATIONAL_SHEET,
        period,
        measure,
        "usda_snap.summary_scope",
        [row],
    )


def _snap_monthly_regional_record_set(
    worksheet: Any,
    template: dict[str, Any],
    region: str,
    month_offset: int,
    measure: tuple[Any, ...],
    title_guard: dict[str, Any],
) -> dict[str, Any] | None:
    """One regional sheet's state rows of one month, for one measure.

    Each geography block's heading row sits 13 rows above its "Total" row,
    whose position the FY2024 annual package records; the block's months
    follow the heading. Every mapped block's heading and month label is
    checked, including a month that prints '--' and gives no row.
    """
    rows = []
    period: str | None = None
    value_column = _column_number(measure[3])
    for template_row in template["rows"]:
        heading_row = int(template_row["row_number"]) - 13
        geography_name = template_row["geography_name"]
        if worksheet.cell(row=heading_row, column=1).value != geography_name:
            raise ValueError(
                f"Unexpected geography heading for {geography_name} "
                f"on {worksheet.title} row {heading_row}"
            )
        month_row = heading_row + month_offset
        month_label = worksheet.cell(row=month_row, column=1).value
        row_period = _snap_month_period(month_label)
        if period is not None and period != row_period:
            raise ValueError(f"Inconsistent SNAP month labels on {worksheet.title}")
        period = row_period
        if not _snap_numeric(worksheet.cell(row=month_row, column=value_column).value):
            continue
        rows.append(
            {
                "value_id": template_row["value_id"],
                "label": geography_name,
                "ordinal": len(rows),
                "row_number": month_row,
                "geography_id": template_row["geography_id"],
                "geography_level": "state",
                "geography_name": geography_name,
                "geography_vintage": "current",
                "expected_row_header_column": "A",
                "expected_row_header": str(month_label),
                "guard_cells": [
                    dict(title_guard),
                    {
                        "column": "A",
                        "row": heading_row,
                        "expected_value": geography_name,
                        "label": "geography block",
                    },
                ],
                "table_record_kind": "total",
            }
        )
    if not rows:
        return None
    if period is None:
        raise AssertionError("Nonempty SNAP row set has no period")
    suffix = f"state_{measure[0]}"
    record_set_id = f"usda_snap.month{period.replace('-', '_')}.{suffix}.{region}"
    return _snap_monthly_record_set(
        record_set_id,
        suffix,
        template["sheet_name"],
        period,
        measure,
        "usda_snap.state_or_territory",
        rows,
    )


def _column_number(column: str) -> int:
    number = 0
    for character in column:
        number = number * 26 + ord(character) - 64
    return number


PACKAGE_BUILDERS: dict[str, tuple[Path, Callable[[Path], dict[str, Any]]]] = {
    IRS_PACKAGE_ID: (IRS_PACKAGE_PATH, build_irs_soi_county_package),
    "soi-county-2023": (
        Path("packages/irs_soi/county_2023/source_package.yaml"),
        partial(build_irs_soi_county_package, year=2023),
    ),
    PEP_PACKAGE_ID: (PEP_PACKAGE_PATH, build_census_pep_county_package),
    SNAP_PACKAGE_ID: (SNAP_PACKAGE_PATH, build_usda_snap_monthly_package),
    SNAP_FY2026_PACKAGE_ID: (
        SNAP_FY2026_PACKAGE_PATH,
        partial(build_usda_snap_monthly_package, fiscal_year=2026),
    ),
}


def render_package(payload: dict[str, Any]) -> str:
    """Render a generated package deterministically."""
    return yaml.dump(
        payload,
        Dumper=_NoAliasDumper,
        sort_keys=False,
        allow_unicode=True,
        width=100,
        default_flow_style=False,
    )


def write_packages(
    package_ids: list[str],
    *,
    root: Path = REPO_ROOT,
    check: bool = False,
) -> list[Path]:
    """Write or drift-check the requested generated source packages."""
    changed: list[Path] = []
    for package_id in package_ids:
        relative_path, builder = PACKAGE_BUILDERS[package_id]
        package_path = root / relative_path
        rendered = render_package(builder(root))
        if package_path.exists() and package_path.read_text() == rendered:
            continue
        changed.append(relative_path)
        if not check:
            package_path.parent.mkdir(parents=True, exist_ok=True)
            package_path.write_text(rendered, encoding="utf-8")
    if check and changed:
        listing = ", ".join(str(path) for path in changed)
        raise RuntimeError(f"Generated source packages are stale: {listing}")
    return changed


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as file:
        payload = safe_load_yaml(file)
    if not isinstance(payload, dict):
        raise TypeError(f"Expected a YAML mapping in {path}")
    return payload


def _year_file(manifest: dict[str, Any], year: int) -> dict[str, Any]:
    files = manifest.get("files", {})
    entry = files.get(year, files.get(str(year)))
    if not isinstance(entry, dict):
        raise ValueError(f"Manifest has no file mapping for {year}")
    return entry


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    content = path.read_bytes()
    text = decode_delimited_text(content)
    reader = csv.DictReader(StringIO(text))
    headers = list(reader.fieldnames or ())
    if not headers:
        raise ValueError(f"CSV has no header: {path}")
    rows = [dict(row) for row in reader]
    return headers, rows


def _artifact_extracted_date(artifact: dict[str, Any]) -> str:
    fetched_at = artifact.get("fetched_at")
    if not isinstance(fetched_at, str) or len(fetched_at) < 10:
        raise ValueError("Artifact manifest must provide fetched_at")
    return fetched_at[:10]


def _require_headers(headers: list[str], *required: str) -> None:
    missing = [header for header in required if header not in headers]
    if missing:
        raise ValueError(f"Missing required source columns: {missing}")


def _require_numeric(row: dict[str, str], *columns: str) -> None:
    for column in columns:
        try:
            Decimal(row[column].strip())
        except (InvalidOperation, KeyError):
            raise ValueError(
                f"Expected numeric {column} for source row {row!r}"
            ) from None


def _county_fips(state_value: str, county_value: str) -> str:
    state_text = str(state_value).strip()
    county_text = str(county_value).strip()
    if not re.fullmatch(r"\d{1,2}", state_text):
        raise ValueError(f"State FIPS {state_value!r} is not a 1-2 digit code")
    if not re.fullmatch(r"\d{1,5}", county_text):
        raise ValueError(f"County FIPS {county_value!r} is not a 1-5 digit code")
    state_digits = state_text.zfill(2)
    county_digits = county_text.lstrip("0") or "0"
    if len(county_digits) > 3:
        full_fips = county_text.zfill(5)
        if not full_fips.startswith(state_digits):
            raise ValueError(
                f"County FIPS {county_value!r} does not match state {state_value!r}"
            )
        return full_fips
    return f"{state_digits}{county_digits.zfill(3)}"


def _selector_scalar(value: str) -> int | float | str:
    stripped = str(value).strip()
    if re.fullmatch(r"[+-]?\d+", stripped):
        return int(stripped)
    try:
        return float(stripped)
    except ValueError:
        return stripped


def _excel_column(number: int) -> str:
    name = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        name = f"{chr(65 + remainder)}{name}"
    return name


def _snap_month_period(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError(f"Expected SNAP month label, got {value!r}")
    try:
        parsed = datetime.strptime(value, "%b %Y")
    except ValueError as exc:
        raise ValueError(f"Unsupported SNAP month label: {value!r}") from exc
    return parsed.strftime("%Y-%m")


def main(argv: list[str] | None = None) -> int:
    """Generate or drift-check administrative source packages."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--package",
        action="append",
        choices=sorted(PACKAGE_BUILDERS),
        help="Package to generate; repeat for multiple packages (default: all).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail if checked-in generated packages differ from source artifacts.",
    )
    args = parser.parse_args(argv)
    package_ids = args.package or list(PACKAGE_BUILDERS)
    changed = write_packages(package_ids, check=args.check)
    if not args.check:
        for path in changed:
            print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
