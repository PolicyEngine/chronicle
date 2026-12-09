"""Generate guarded selectors for FNS's national and state school meal tables."""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_from_string
from openpyxl.worksheet.worksheet import Worksheet

from chronicle.epoch import schema_id
from chronicle.sources.us_poverty_gap_packages import (
    FNS_SCOPE_DIMENSION,
    GENERATED_BY,
    HUD_OUTLYING_AREAS,
    US_POSTAL_CODES,
    _extracted_date,
    _fiscal_coverage,
    _footnote_guards,
    _hud_state_geographies,
    _is_number,
    _manifest_file,
)


DATA_DATE = "Data as of November 13, 2026"
MONTH_ABBREVIATIONS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
COVID_FOOTNOTE = (
    "** In SY 2020-2021, many schools served meals through the Summer Food Service "
    "Program (SFSP) due to the COVID-19 waivers. The COVID-19 waiver which allowed "
    "schools to serve meals through the Seamless Summer Option (SSO) and report "
    "separately started in SY 2021-2022. FY 2021 - 2022 data includes meals "
    "served through the SSO."
)
COVID_NOTE = "FNS includes meals served through the Seamless Summer Option."
SFSP_NOTE = (
    "In SY 2020-2021, many schools served meals through the Summer Food Service "
    "Program (SFSP) due to COVID-19 waivers."
)
MONTHLY_FOOTNOTES = (
    (
        "annual participation and reimbursement rates",
        "Annual participation data are 9-month averages (October-May plus "
        "September). Cash payments are based on per meal reimbursement rates "
        "which are adjusted annually to reflect changes in food prices.",
    ),
    (
        "preliminary and revision note",
        "FY 2026 data are preliminary; all data are subject to revision.",
    ),
    ("COVID-19 meal service footnote", COVID_FOOTNOTE),
)
REIMBURSEMENT_NOTE = (
    "Cash payments are based on per-meal rates adjusted annually for changes in "
    "food prices. All data are subject to revision."
)
DOD_NOTE = (
    "Department of Defense activity represents children of armed forces personnel "
    "attending schools overseas."
)
STATE_PAYMENT_FOOTNOTE = (
    "Payments to State agencies are based on per meal rates which are adjusted "
    "annually to offset changes in food prices. Administrative costs are not included. "
    + DOD_NOTE
)
NSLP_SNACK_FOOTNOTE = (
    "Cash payments include the costs of snacks served under the National School "
    "Lunch Program as well as lunches."
)
FNS_ALL_AREAS_GEOGRAPHY = {
    "geography_id": "usda_fns:all_areas",
    "geography_level": "statistical_scope",
    "geography_name": "All areas: states, DC, territories and Department of Defense",
    "geography_vintage": "current",
}
FNS_ALL_AREAS_VALUE_ID = "fns_all_areas"
NATIONAL_SCOPE_NOTE = (
    "FNS national figures are inferred to cover the same scope as the state cash "
    "table's TOTAL (states, DC, territories and Department of Defense), based on "
    "agreement of the published annual cash payments. They are not a "
    "50-states-plus-DC total."
)
STATE_SCOPE_NOTE = (
    "The published TOTAL covers states, DC, territories and Department of Defense "
    "activity, not just the 50 states and DC. Inferred from the published cells: "
    "TOTAL adds the Dept. of Defense row to the states, DC and territories; "
    "DOD Marines and DOD Navy are not separate addends."
)
STATE_OMITTED_ROWS = {
    "American Samoa",
    "Commonwealth of Northern Mariana Islands",
    "DOD Germany",
}


@dataclass(frozen=True)
class Measure:
    measure_id: str
    label: str
    heading: str
    unit: str = "count"


@dataclass(frozen=True)
class Program:
    code: str
    name: str
    monthly_sheet: str
    monthly_header: int
    annual_summary_row: int
    period_heading: str
    monthly_measures: tuple[Measure, ...]

    @property
    def cash_measure(self) -> Measure:
        return next(
            measure
            for measure in self.monthly_measures
            if measure.measure_id == f"{self.code}_cash_payments"
        )


NSLP = Program(
    "nslp",
    "National School Lunch Program",
    "NSLP National Monthly Data",
    4,
    6,
    "Fiscal Year",
    (
        Measure("total_participation", "Total participation", "Total Participation"),
        Measure("total_lunches_served", "Total lunches served", "Total Lunches Served"),
        Measure(
            "percent_free",
            "Free lunches as a percent of total lunches",
            "% Free of Total Lunches",
            "percent",
        ),
        Measure(
            "percent_reduced_price",
            "Reduced-price lunches as a percent of total lunches",
            "% RP of Total Lunches",
            "percent",
        ),
        Measure("snacks_served", "Snacks served", "Snacks Served"),
        Measure(
            "nslp_cash_payments",
            "National School Lunch Program cash payments",
            "Cash Payments",
            "usd",
        ),
        Measure(
            "total_commodity_costs",
            "Total commodity costs",
            "Total Commodity Costs",
            "usd",
        ),
    ),
)
SBP = Program(
    "sbp",
    "School Breakfast Program",
    "SBP National-Monthly Data",
    3,
    4,
    "Fiscal\nYear",
    (
        Measure("total_participation", "Total participation", "Total\nParticipation"),
        Measure("free_breakfasts", "Free breakfasts", "Free\nBreakfast"),
        Measure(
            "reduced_price_breakfasts",
            "Reduced-price breakfasts",
            "Red.-Price\nBreakfasts",
        ),
        Measure("total_breakfasts", "Total breakfasts", "Total\nBreakfasts"),
        Measure(
            "percent_free",
            "Free breakfasts as a percent of total breakfasts",
            "Percent\nFree",
            "percent",
        ),
        Measure(
            "percent_reduced_price",
            "Reduced-price breakfasts as a percent of total breakfasts",
            "Percent\nRP",
            "percent",
        ),
        Measure(
            "sbp_cash_payments",
            "School Breakfast Program cash payments",
            "Cash\nPayment",
            "usd",
        ),
    ),
)


def _guard(sheet: Worksheet, address: str, expected: Any, label: str) -> dict[str, Any]:
    value = sheet[address].value
    if value != expected:
        raise ValueError(
            f"{sheet.title}!{address} {label}: expected {expected!r}, got {value!r}"
        )
    column, row = coordinate_from_string(address)
    return {"column": column, "row": row, "expected_value": value, "label": label}


def _read_table(
    root: Path,
    slug: str,
    year: int,
    sheet_name: str,
    label: str,
    table: str,
    units: str,
) -> tuple[Worksheet, dict[str, Any]]:
    directory = f"data/usda_fns/{slug}"
    entry = _manifest_file(root, directory, year)
    filename = entry["filename"]
    with (root / "db" / directory / filename).open("rb") as source:
        workbook = load_workbook(source, data_only=True)
    return workbook[sheet_name], {
        "schema_version": schema_id("source_package"),
        "package_id": f"usda-fns-{slug.replace('_', '-')}",
        "label": label,
        "fixture": False,
        "generated_by": GENERATED_BY,
        "artifact": {
            "source_name": "usda_fns",
            "source_table": table,
            "resource_package": "db",
            "resource_directory": directory,
            "manifest": "manifest.yaml",
            "vintage": "data_as_of_2026_11_13",
            "extracted_at": _extracted_date(entry),
            "extraction_method": f"xlsx_used_range parse of sheet {sheet_name!r} ({filename}). {units}",
            "parser": "xlsx_used_range",
            "artifact_year": year,
            "sheet_name": sheet_name,
            "sheets": [sheet_name],
        },
    }


def _require_number(sheet: Worksheet, address: str, unit: str) -> None:
    cell = sheet[address]
    # These workbooks format counts and dollars with an unscaled number format.
    # Excel's percentage format displays the stored proportion times 100.
    expected_format = "0.0%" if unit == "percent" else "#,##0"
    if not _is_number(cell.value) or cell.number_format != expected_format:
        raise ValueError(
            f"{sheet.title}!{address} must contain a number formatted {expected_format!r}"
        )


def _measure(
    program: Program,
    measure: Measure,
    header: dict[str, Any],
    ordinal: int,
    *,
    average: bool = False,
) -> dict[str, Any]:
    concept = f"usda_fns.{measure.measure_id}"
    if not measure.measure_id.startswith(f"{program.code}_"):
        concept = f"usda_fns.{program.code}_{measure.measure_id}"
    payload = {
        "measure_id": measure.measure_id,
        "label": measure.label,
        "ordinal": ordinal,
        "column": header["column"],
        "source_column_id": measure.measure_id,
        "expected_column_header_row": header["row"],
        "expected_column_header": header["expected_value"],
        "concept": concept,
        "source_concept": concept,
        "concept_relation": "source_label",
        "concept_authority": "ledger-us",
        "unit": measure.unit,
        "aggregation": "mean" if average else "sum",
        "expected_cell_type": "number",
    }
    if measure.unit == "percent":
        payload.update(aggregation="share", value_scale=100)
    return payload


def _record_set(
    record_set_id: str,
    spec_id: str,
    sheet: Worksheet,
    period: int | str,
    coverage: dict[str, str],
    geography: dict[str, str],
    dimension: str,
    *,
    entity: str = "government",
    entity_role: str = "school_food_programs",
) -> dict[str, Any]:
    return {
        "record_set_id": record_set_id,
        "provenance_class": "administrative",
        "record_set_spec_id": spec_id,
        "source_record_id_prefix": record_set_id,
        "sheet_name": sheet.title,
        "period_type": "fiscal_year" if isinstance(period, int) else "month",
        "period": period,
        "period_coverage": coverage,
        **geography,
        "entity": entity,
        "entity_role": entity_role,
        "domain": "child_nutrition_school_food_programs",
        "groupby_dimension": dimension,
    }


def _monthly_rows(
    sheet: Worksheet, annual_section: dict[str, Any], monthly_section: dict[str, Any]
) -> Iterator[tuple[dict[str, Any], int, dict[str, Any], dict[str, Any] | None]]:
    for offset, year in enumerate(range(2025, 2021, -1), start=1):
        address = f"A{annual_section['row'] + offset}"
        yield (
            _guard(sheet, address, f"FY {year}", "fiscal year"),
            year,
            annual_section,
            None,
        )

    row = monthly_section["row"] + 1
    for year in range(2023, 2027):
        heading = _guard(sheet, f"A{row}", f"FY {year}", "monthly fiscal-year heading")
        months = (10, 11, 12, *range(1, 9 if year == 2026 else 10))
        for month in months:
            row += 1
            calendar_year = year - (month >= 10)
            abbreviation = MONTH_ABBREVIATIONS[month - 1]
            guard = _guard(sheet, f"A{row}", f"{abbreviation} {calendar_year}", "month")
            yield guard, year, monthly_section, heading
        row += 1
    if sheet[f"A{row}"].value is not None:
        raise ValueError(f"Expected separator after August 2026 on {sheet.title}")


def build_fns_national_monthly_package(
    root: Path, *, program: Program
) -> dict[str, Any]:
    """Map the labeled annual and monthly rows of a national FNS workbook."""
    slug = f"{program.code}_national_monthly"
    omitted_columns = (
        " Unlabeled columns I and J are excluded." if program == NSLP else ""
    )
    sheet, package = _read_table(
        root,
        slug,
        2026,
        program.monthly_sheet,
        f"USDA FNS {program.name}, national annual summaries and monthly data",
        f"{program.name} national monthly data",
        "Counts and unscaled dollars use the stored numbers. Percentage cells "
        "are converted from Excel proportions to percent." + omitted_columns,
    )
    header_row = program.monthly_header
    annual_section = _guard(
        sheet, f"A{program.annual_summary_row}", "ANNUAL SUMMARY", "section"
    )
    monthly_section = _guard(
        sheet, f"A{annual_section['row'] + 5}", "MONTHLY DATA", "section"
    )
    table_guards = [
        _guard(sheet, "A1", program.name.upper(), "table title"),
        _guard(sheet, "A2", DATA_DATE, "data date"),
        _guard(
            sheet, f"A{header_row}", program.period_heading, "period column heading"
        ),
        *_footnote_guards(sheet, MONTHLY_FOOTNOTES),
    ]
    if program == NSLP:
        for column in "IJ":
            _guard(sheet, f"{column}{header_row}", None, "unlabeled column")
    columns = [
        (
            measure,
            _guard(sheet, f"{column}{header_row}", measure.heading, "measure heading"),
        )
        for column, measure in zip("BCDEFGH", program.monthly_measures, strict=True)
    ]
    record_sets = []
    for row, fiscal_year, section, heading in _monthly_rows(
        sheet, annual_section, monthly_section
    ):
        row_number = row["row"]
        period_label = row["expected_value"]
        guards = [*table_guards, section]
        notes = f"{REIMBURSEMENT_NOTE} {NATIONAL_SCOPE_NOTE}"
        if heading is None:
            notes += " Annual participation is the nine-month average of October through May and September."
            if fiscal_year == 2022:
                notes += f" {COVID_NOTE}"
            period = int(period_label.removeprefix("FY "))
            coverage = _fiscal_coverage(period, notes=notes)
            coverage["source_period_label"] = period_label
            token = f"fy{period}"
            frequency = "annual"
        else:
            guards.append(heading)
            abbreviation, year_label = period_label.split()
            month = MONTH_ABBREVIATIONS.index(abbreviation) + 1
            period = f"{year_label}-{month:02}"
            last_day = monthrange(int(year_label), month)[1]
            if fiscal_year == 2026:
                notes += " FY 2026 data are preliminary."
            coverage = {
                "start_date": f"{period}-01",
                "end_date": f"{period}-{last_day:02}",
                "basis": "calendar",
                "source_period_label": period_label,
                "notes": notes,
            }
            token = f"month{period.replace('-', '')}"
            frequency = "monthly"
        program_measures = []
        participation_measures = []
        for measure, header in columns:
            address = f"{header['column']}{row_number}"
            if sheet[address].value == "--":
                guards.append(_guard(sheet, address, "--", "unreported measure"))
                continue
            _require_number(sheet, address, measure.unit)
            is_participation = measure.measure_id == "total_participation"
            measures = participation_measures if is_participation else program_measures
            measures.append(
                _measure(
                    program,
                    measure,
                    header,
                    len(measures),
                    average=heading is None and is_participation,
                )
            )
        for measures, entity, role, suffix, spec_suffix in (
            (program_measures, "government", "school_food_programs", "", ""),
            (
                participation_measures,
                "person",
                f"{program.code}_participant",
                ".participation",
                "_participation",
            ),
        ):
            if not measures:
                continue
            record_sets.append(
                {
                    **_record_set(
                        f"usda_fns.{program.code}.national.{token}{suffix}",
                        f"usda_fns.{program.code}.national_{frequency}{spec_suffix}.v1",
                        sheet,
                        period,
                        coverage,
                        FNS_ALL_AREAS_GEOGRAPHY,
                        FNS_SCOPE_DIMENSION,
                        entity=entity,
                        entity_role=role,
                    ),
                    "rows": [
                        {
                            "value_id": FNS_ALL_AREAS_VALUE_ID,
                            "label": FNS_ALL_AREAS_GEOGRAPHY["geography_name"],
                            "ordinal": 0,
                            "row_number": row_number,
                            "expected_row_header_column": "A",
                            "expected_row_header": period_label,
                            "guard_cells": guards,
                            "table_record_kind": "total",
                        }
                    ],
                    "measures": measures,
                }
            )
    package["dimension_labels"] = {FNS_SCOPE_DIMENSION: "National scope"}
    package["record_sets"] = record_sets
    return package


def _state_geographies(root: Path) -> dict[str, tuple[str, dict[str, str]]]:
    hud = _hud_state_geographies(root)
    geographies = {}
    for fips in US_POSTAL_CODES:
        value_id, geography, _, _ = hud[fips]
        name = geography["geography_name"]
        if fips == "69":
            name = "Commonwealth of Northern Mariana Islands"
        geographies[name] = (value_id, geography)
    scopes = (
        ("Dept. of Defense", "dod", "Department of Defense"),
        ("DOD Marines", "dod_marines", "DOD Marines"),
        ("DOD Navy", "dod_navy", "DOD Navy"),
    )
    for row_label, token, name in scopes:
        geographies[row_label] = (
            f"fns_{token}",
            {
                "geography_id": f"usda_fns:{token}",
                "geography_level": "statistical_scope",
                "geography_name": name,
                "geography_vintage": "current",
            },
        )
    geographies["  TOTAL"] = (FNS_ALL_AREAS_VALUE_ID, FNS_ALL_AREAS_GEOGRAPHY)
    return geographies


def build_fns_state_cash_payments_package(
    root: Path, *, program: Program
) -> dict[str, Any]:
    """Map FNS's fiscal-year cash payments by state, territory and program scope."""
    slug = f"{program.code}_state_cash_payments"
    sheet, package = _read_table(
        root,
        slug,
        2025,
        f"{program.code.upper()} Cash Payments",
        f"USDA FNS {program.name} cash payments by state and other areas, FY 2021 to FY 2025",
        f"{program.name} cash payments by state and territory",
        "Cash cells hold unscaled dollars. Cells marked '--' give no fact.",
    )
    payment_footnote = STATE_PAYMENT_FOOTNOTE
    if program == NSLP:
        payment_footnote += f" {NSLP_SNACK_FOOTNOTE}"
    table_guards = [
        _guard(sheet, "A1", f"{program.name.upper()}:  CASH PAYMENTS", "table title"),
        _guard(sheet, "A2", DATA_DATE, "data date"),
        _guard(sheet, "A3", "State/Territory", "jurisdiction heading"),
        _guard(sheet, "F4", "Preliminary", "fiscal year 2025 preliminary label"),
        *_footnote_guards(
            sheet,
            (
                ("cash payments and scope footnote", payment_footnote),
                ("revision note", "All data are subject to revision."),
                ("COVID-19 meal service footnote", COVID_FOOTNOTE),
            ),
        ),
    ]
    geographies = _state_geographies(root)
    source_rows = {sheet[f"A{row}"].value: row for row in range(5, 66)}
    if (
        set(source_rows) != geographies.keys() | STATE_OMITTED_ROWS
        or source_rows.get("  TOTAL") != 65
    ):
        raise ValueError(f"Unexpected jurisdiction inventory on {sheet.title}")
    record_sets = []
    for column, year in zip("BCDEF", range(2021, 2026), strict=True):
        header = _guard(sheet, f"{column}3", f"FY {year}", "fiscal year heading")
        missing_rows = STATE_OMITTED_ROWS
        if program == SBP and year >= 2023:
            missing_rows = missing_rows | {"DOD Marines"}
        guards = list(table_guards)
        rows = []
        for name, row_number in source_rows.items():
            address = f"{column}{row_number}"
            if name in missing_rows:
                guards.append(
                    _guard(sheet, f"A{row_number}", name, "unreported jurisdiction")
                )
                guards.append(_guard(sheet, address, "--", "unreported cash payments"))
                continue
            _require_number(sheet, address, "usd")
            value_id, geography = geographies[name]
            rows.append(
                {
                    "value_id": value_id,
                    "label": geography["geography_name"],
                    "ordinal": len(rows),
                    "row_number": row_number,
                    **geography,
                    "expected_row_header_column": "A",
                    "expected_row_header": name,
                    "table_record_kind": "total" if name == "  TOTAL" else "detail",
                }
            )
        rows[-1]["guard_cells"] = guards
        notes = f"{REIMBURSEMENT_NOTE} Administrative costs are excluded. {DOD_NOTE} {STATE_SCOPE_NOTE}"
        if program == NSLP:
            notes += f" {NSLP_SNACK_FOOTNOTE}"
        if year in (2021, 2022):
            notes += f" {COVID_NOTE}"
        if year == 2021:
            notes += f" {SFSP_NOTE}"
        if year == 2025:
            notes += " FY 2025 data are preliminary."
        coverage = _fiscal_coverage(year, notes=notes)
        coverage["source_period_label"] = header["expected_value"]
        record_sets.append(
            {
                **_record_set(
                    f"usda_fns.{program.code}.state_cash.fy{year}",
                    f"usda_fns.{program.code}.state_cash.v1",
                    sheet,
                    year,
                    coverage,
                    geographies["  TOTAL"][1],
                    "geography",
                ),
                "rows": rows,
                "measures": [_measure(program, program.cash_measure, header, 0)],
            }
        )
    package["dimension_labels"] = {"geography": "Geography"}
    outlying_ids = {item[0] for item in HUD_OUTLYING_AREAS.values()}
    package["dimension_value_labels"] = {
        "geography": {
            value_id: geography["geography_name"]
            for name, (value_id, geography) in geographies.items()
            if (value_id in outlying_ids and name not in STATE_OMITTED_ROWS)
            or geography["geography_level"] == "statistical_scope"
        },
    }
    package["record_sets"] = record_sets
    return package
