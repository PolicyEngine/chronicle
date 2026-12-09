"""Generate the source packages that fill the US poverty gap list's FNS, SSA and HUD rows.

``chronicle/targets/us_poverty.py`` listed WIC, school meals and HUD assisted
housing as source gaps, and the Poverty Explorer's benchmark script
(PolicyEngine/povcalc#3) read WIC, school meals and SSA Table 5.J1 from their
publishers because Chronicle had no package for them. Each builder here writes
one package from its registered workbook: it reads every row number, row
label, column heading, title and guard value from the workbook's own cells and
maps them to Chronicle selectors. It types no fact value, downloads nothing and
computes nothing: Chronicle's parser reads each value from its cell when the
package is built, and ``value_scale`` only re-expresses the publisher's stated
unit (thousands, millions of dollars) in units.

``chronicle.sources.admin_packages`` registers the builders, so
``uv run python -m chronicle.sources.admin_packages --check`` compares the
committed YAML with what the workbooks give.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from chronicle.epoch import schema_id
from chronicle.yaml_io import safe_load as safe_load_yaml


REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATED_BY = "uv run python -m chronicle.sources.admin_packages"

US_GEOGRAPHY = {
    "geography_id": "0100000US",
    "geography_level": "country",
    "geography_name": "United States",
    "geography_vintage": "current",
}
# SSA's "All areas" adds outlying areas, foreign countries and unknown to the
# states and DC, so it is a statistical scope, not the United States.
SSA_ALL_AREAS_GEOGRAPHY = {
    "geography_id": "ssa:all_areas",
    "geography_level": "statistical_scope",
    "geography_name": (
        "All areas: states, DC, outlying areas, foreign countries and unknown"
    ),
    "geography_vintage": "current",
}

# Federal fiscal year Y has run from 1 October of Y-1 to 30 September of Y
# since fiscal year 1977 (Congressional Budget and Impoundment Control Act of
# 1974). Before it the year ran from 1 July to 30 June, and the transition
# quarter (July to September 1976) belongs to neither. The FNS annual packages
# start at fiscal year 1977 so that every period has one October-to-September
# span.
FIRST_OCTOBER_FISCAL_YEAR = 1977

# The FNS national tables have one row per fiscal year and no geography
# column; every record set groups by this one-value dimension.
FNS_SCOPE_DIMENSION = "usda_fns.national_scope"

WIC_PACKAGE_ID = "usda-fns-wic-program-participation-costs"
WIC_PACKAGE_PATH = Path(
    "packages/usda_fns/wic_program_participation_costs/source_package.yaml"
)
WIC_RESOURCE_DIRECTORY = "data/usda_fns/wic_program_participation_costs"


@dataclass(frozen=True)
class AnnualMeasure:
    """One column of an FNS annual national table."""

    measure_id: str
    label: str
    column: str
    concept: str
    unit: str
    aggregation: str
    value_scale: int = 1
    # The publisher's heading, whitespace normalized; any other heading, a
    # relabelled or rescaled column included, stops the generator.
    heading: str = ""
    # The fiscal years whose cell FNS leaves blank or prints "--"; a gap in
    # any other year stops the generator.
    blank_years: frozenset[int] = frozenset()


@dataclass(frozen=True)
class AnnualRecordSet:
    """A group of FNS columns that share an entity, emitted once per fiscal year."""

    token: str
    spec_token: str
    entity: str
    entity_role: str
    measures: tuple[AnnualMeasure, ...]
    note: str = ""


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as file:
        payload = safe_load_yaml(file)
    if not isinstance(payload, dict):
        raise TypeError(f"Expected a YAML mapping in {path}")
    return payload


def _manifest_file(root: Path, resource_directory: str, year: int) -> dict[str, Any]:
    manifest = _load_yaml(root / "db" / resource_directory / "manifest.yaml")
    files = manifest.get("files", {})
    entry = files.get(year, files.get(str(year)))
    if not isinstance(entry, dict):
        raise ValueError(f"{resource_directory} manifest has no file for {year}")
    return entry


def _extracted_date(entry: dict[str, Any]) -> str:
    fetched_at = str(entry["fetched_at"])
    return fetched_at[:10]


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _fiscal_year_label(value: Any) -> int | None:
    """Return the fiscal year a column-A label names, or None for other rows.

    FNS stores some year labels as numbers and others as text (the WIC sheet
    switches to text at 1989), so both forms are read; nothing looser.
    """
    if _is_number(value) and float(value).is_integer():
        return int(value)
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value)
    return None


def _normalized_heading(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def _footnote_guards(
    worksheet: Any, footnotes: tuple[tuple[str, str], ...]
) -> list[dict[str, Any]]:
    """Guard each footnote the notes paraphrase, found once in column A.

    Each footnote's text, whitespace normalized, must appear exactly once; the
    guard holds the cell as printed, so any later change to a footnote stops
    the generator before a note can go stale.
    """
    guards = []
    for label, text in footnotes:
        rows = [
            cell.row
            for (cell,) in worksheet.iter_rows(min_col=1, max_col=1)
            if isinstance(cell.value, str) and _normalized_heading(cell.value) == text
        ]
        if len(rows) != 1:
            raise ValueError(f"FNS {label} not found exactly once")
        guards.append(
            {
                "column": "A",
                "row": rows[0],
                "expected_value": worksheet[f"A{rows[0]}"].value,
                "label": label,
            }
        )
    return guards


def _fiscal_coverage(year: int, *, notes: str) -> dict[str, str]:
    return {
        "start_date": f"{year - 1}-10-01",
        "end_date": f"{year}-09-30",
        "basis": "fiscal",
        "source_period_label": f"Fiscal Year {year}",
        "notes": notes,
    }


def _annual_national_record_sets(
    worksheet: Any,
    *,
    id_prefix: str,
    domain: str,
    header_row: int,
    record_sets: tuple[AnnualRecordSet, ...],
    guard_cells: list[dict[str, Any]],
    base_note: str,
    year_notes: dict[int, str],
    first_year: int,
    last_year: int,
) -> list[dict[str, Any]]:
    """Map each fiscal-year row of an FNS national table to record sets.

    A record set is emitted for a fiscal year only for the measures whose cell
    in that row holds a number; FNS prints ``--`` or leaves a cell blank where
    it has no value, and those cells give no fact. Only a measure's listed
    blank years may do so; any other non-number cell stops the generator, as
    does a heading other than the measure's or a final year other than
    ``last_year``. Each record set's coverage
    note joins the table's base note, any note for that fiscal year and the
    record set's own note.
    """
    year_rows: dict[int, int] = {}
    for (cell,) in worksheet.iter_rows(min_col=1, max_col=1):
        year = _fiscal_year_label(cell.value)
        if year is None:
            continue
        if year in year_rows:
            raise ValueError(f"Fiscal year {year} appears twice on {worksheet.title}")
        year_rows[year] = cell.row
    years = sorted(year for year in year_rows if year >= first_year)
    if years != list(range(first_year, last_year + 1)):
        raise ValueError(
            f"Fiscal years on {worksheet.title} do not run {first_year} to {last_year}"
        )
    for record_set in record_sets:
        for measure in record_set.measures:
            heading = worksheet[f"{measure.column}{header_row}"].value
            if (
                not isinstance(heading, str)
                or _normalized_heading(heading) != measure.heading
            ):
                raise ValueError(
                    f"{worksheet.title}!{measure.column}{header_row} heading "
                    f"{heading!r} does not match {measure.measure_id}"
                )

    output = []
    for year in years:
        row_number = year_rows[year]
        row_header = worksheet.cell(row=row_number, column=1).value
        for record_set in record_sets:
            measures = []
            for measure in record_set.measures:
                value = worksheet[f"{measure.column}{row_number}"].value
                if not _is_number(value):
                    if year in measure.blank_years and value in (None, "--"):
                        continue
                    raise ValueError(
                        f"{worksheet.title}!{measure.column}{row_number} holds "
                        f"{value!r}, not a number"
                    )
                heading = worksheet[f"{measure.column}{header_row}"].value
                payload: dict[str, Any] = {
                    "measure_id": measure.measure_id,
                    "label": measure.label,
                    "ordinal": len(measures),
                    "column": measure.column,
                    "source_column_id": measure.measure_id,
                    "expected_column_header_row": header_row,
                    "expected_column_header": heading,
                    "concept": measure.concept,
                    "source_concept": measure.concept,
                    "concept_relation": "source_label",
                    "concept_authority": "ledger-us",
                    "unit": measure.unit,
                    "aggregation": measure.aggregation,
                    "expected_cell_type": "number",
                }
                if measure.value_scale != 1:
                    payload["value_scale"] = measure.value_scale
                measures.append(payload)
            if not measures:
                continue
            record_set_id = f"{id_prefix}.fy{year}.{record_set.token}"
            output.append(
                {
                    "record_set_id": record_set_id,
                    "provenance_class": "administrative",
                    "record_set_spec_id": f"{id_prefix}.{record_set.spec_token}.v1",
                    "source_record_id_prefix": record_set_id,
                    "sheet_name": worksheet.title,
                    "period_type": "fiscal_year",
                    "period": year,
                    "period_coverage": _fiscal_coverage(
                        year,
                        notes=" ".join(
                            note
                            for note in (
                                base_note,
                                year_notes.get(year, ""),
                                record_set.note,
                            )
                            if note
                        ),
                    ),
                    **US_GEOGRAPHY,
                    "entity": record_set.entity,
                    "entity_role": record_set.entity_role,
                    "domain": domain,
                    "groupby_dimension": FNS_SCOPE_DIMENSION,
                    "rows": [
                        {
                            "value_id": "united_states",
                            "label": "United States",
                            "ordinal": 0,
                            "row_number": row_number,
                            "expected_row_header_column": "A",
                            "expected_row_header": row_header,
                            "guard_cells": guard_cells,
                            "table_record_kind": "total",
                        }
                    ],
                    "measures": measures,
                }
            )
    return output


WIC_RECORD_SETS = (
    AnnualRecordSet(
        token="participation",
        spec_token="annual_participation",
        entity="person",
        entity_role="wic_participant",
        measures=(
            AnnualMeasure(
                measure_id="average_monthly_participation",
                heading="Total Participation* (Thousands)",
                label="Average monthly participation",
                column="B",
                concept="usda_fns.wic_average_monthly_participation",
                unit="count",
                aggregation="mean",
                value_scale=1000,
            ),
            AnnualMeasure(
                measure_id="average_monthly_food_cost_per_person",
                heading="Average Monthly Food Cost Per Person (Dollars)",
                label="Average monthly food cost per person",
                column="F",
                concept="usda_fns.wic_average_monthly_food_cost_per_person",
                unit="usd_per_month",
                aggregation="mean",
            ),
        ),
        note="Participation is the average of the twelve monthly counts.",
    ),
    AnnualRecordSet(
        token="costs",
        spec_token="annual_costs",
        entity="government",
        entity_role="wic_program",
        note=(
            "Total costs also include program evaluation, the Farmers' Market "
            "Nutrition Program (from fiscal year 1989), special projects and "
            "infrastructure, beyond food and NSA costs (footnote 1). NSA costs "
            "are nutrition services and administrative costs; nutrition "
            "services include nutrition education, preventive and coordination "
            "services such as health care, and promotion of breastfeeding and "
            "immunization (FNS's NSA note)."
        ),
        measures=(
            AnnualMeasure(
                measure_id="food_costs",
                heading="Food Costs (Millions of Dollars)",
                label="Food costs",
                column="C",
                concept="usda_fns.wic_food_cost",
                unit="usd",
                aggregation="sum",
                value_scale=1_000_000,
            ),
            AnnualMeasure(
                measure_id="nsa_costs",
                heading="NSA Costs (Millionsof Dollars)",
                label="Nutrition services and administrative costs",
                column="D",
                concept="usda_fns.wic_nutrition_services_administrative_cost",
                unit="usd",
                aggregation="sum",
                value_scale=1_000_000,
            ),
            AnnualMeasure(
                measure_id="total_costs",
                heading="Total Costs 1] (Millions of Dollars)",
                label="Total costs",
                column="E",
                concept="usda_fns.wic_total_cost",
                unit="usd",
                aggregation="sum",
                value_scale=1_000_000,
            ),
        ),
    ),
)
WIC_SHEET = "Annual Participation and costs"
WIC_TITLE = "WIC PROGRAM PARTICIPATION AND COSTS"
WIC_PRELIMINARY_NOTE = "FY 2025 data are preliminary; all data are subject to revision."
# The sheet's closing notes, as printed (whitespace normalized). The package
# notes paraphrase each one, so each is guarded.
WIC_FOOTNOTES = (
    (
        "participation footnote",
        "* Participation data are annual averages (6 months in FY 1974; 12 "
        "months all subsequent years).",
    ),
    (
        "total costs footnote",
        "1] In addition to food and NSA costs, total expenditures includes "
        "funds for program evaluation, Farmers' Market Nutrition Program (FY "
        "1989 onward), special projects and infrastructure.",
    ),
    (
        "NSA definition",
        "NSA = Nutrition Services and Administrative costs. Nutrition Services "
        "includes nutrition education, preventative and coordination services "
        "(such as health care), and promotion of breastfeeding and "
        "immunization.",
    ),
    ("revision note", WIC_PRELIMINARY_NOTE),
)


def build_usda_fns_wic_package(root: Path = REPO_ROOT) -> dict[str, Any]:
    """Build the WIC annual national package from ``wisummary-11.xlsx``."""
    artifact_year = 2025
    entry = _manifest_file(root, WIC_RESOURCE_DIRECTORY, artifact_year)
    workbook = load_workbook(
        root / "db" / WIC_RESOURCE_DIRECTORY / entry["filename"],
        read_only=False,
        data_only=True,
    )
    worksheet = workbook[WIC_SHEET]
    title = worksheet["A1"].value
    as_of = worksheet["A2"].value
    if title != WIC_TITLE:
        raise ValueError(f"Unexpected WIC title {title!r}")
    if not isinstance(as_of, str) or "Data as of" not in as_of:
        raise ValueError(f"Unexpected WIC data date {as_of!r}")
    guard_cells = [
        {"column": "A", "row": 1, "expected_value": title, "label": "table title"},
        {"column": "A", "row": 2, "expected_value": as_of, "label": "data date"},
        *_footnote_guards(worksheet, WIC_FOOTNOTES),
    ]
    record_sets = _annual_national_record_sets(
        worksheet,
        id_prefix="usda_fns.wic",
        domain="special_supplemental_nutrition_program_wic",
        header_row=3,
        record_sets=WIC_RECORD_SETS,
        guard_cells=guard_cells,
        base_note="Federal fiscal year, October to September.",
        year_notes={
            2025: (
                "FNS marks fiscal year 2025 data preliminary in the sheet's "
                "closing note."
            )
        },
        first_year=FIRST_OCTOBER_FISCAL_YEAR,
        last_year=artifact_year,
    )
    first, last = record_sets[0]["period"], record_sets[-1]["period"]
    return {
        "schema_version": schema_id("source_package"),
        "package_id": WIC_PACKAGE_ID,
        "label": (
            "USDA FNS WIC program participation and costs, fiscal years "
            f"{first} to {last}"
        ),
        "fixture": False,
        "generated_by": GENERATED_BY,
        "dimension_labels": {FNS_SCOPE_DIMENSION: "National scope"},
        "artifact": {
            "source_name": "usda_fns",
            "source_table": "WIC Program Participation and Costs",
            "resource_package": "db",
            "resource_directory": WIC_RESOURCE_DIRECTORY,
            "manifest": "manifest.yaml",
            "vintage": "data_as_of_2026_11_13",
            "extracted_at": _extracted_date(entry),
            "extraction_method": (
                "xlsx_used_range parse of sheet 'Annual Participation and costs' "
                "of FNS's WIC Program Participation and Costs workbook "
                "(wisummary-11.xlsx); participation cells hold thousands and cost "
                "cells millions of dollars, which the measures scale to units"
            ),
            "parser": "xlsx_used_range",
            "artifact_year": artifact_year,
            "sheet_name": WIC_SHEET,
            "sheets": [WIC_SHEET],
        },
        "record_sets": record_sets,
    }


SCHOOL_FOOD_PACKAGE_ID = "usda-fns-school-food-program-costs"
SCHOOL_FOOD_PACKAGE_PATH = Path(
    "packages/usda_fns/school_food_program_costs/source_package.yaml"
)
SCHOOL_FOOD_RESOURCE_DIRECTORY = "data/usda_fns/school_food_program_costs"
SCHOOL_FOOD_SHEET = "NSLP SBP SMP Annual Sum FY69-25"
SCHOOL_FOOD_TITLE = "FEDERAL COST OF SCHOOL FOOD PROGRAMS 1]"
SCHOOL_FOOD_UNITS_ADDRESS = "B7"
SCHOOL_FOOD_SSO_NOTE = (
    "A COVID-19 waiver let schools serve meals through the Seamless Summer "
    "Option and report them separately from school year 2021-22; fiscal year "
    "2021 and 2022 data include those meals, all of which are eligible for "
    "reimbursement as free meals."
)
SCHOOL_FOOD_COVID_NOTE_2021 = (
    "FNS's ** footnote: in school year 2020-21 many schools served meals through "
    "the Summer Food Service Program under COVID-19 waivers. " + SCHOOL_FOOD_SSO_NOTE
)
SCHOOL_FOOD_COVID_NOTE_2022 = "FNS's ** footnote: " + SCHOOL_FOOD_SSO_NOTE
# The sheet's closing notes, as printed (whitespace normalized). The package
# notes paraphrase each one, so each is guarded.
SCHOOL_FOOD_FOOTNOTES = (
    ("revision note", "All data are subject to revision."),
    (
        "footnote 1",
        "1] Does not include payments for the Federal share of State "
        "administrative expenses.",
    ),
    (
        "footnote 2",
        "2] Food distribution costs represent the value of food distributed "
        "during the fiscal year.",
    ),
    ("footnote 3", "3] Excludes start-up costs."),
    ("footnote 4", "4] Includes cash-in-lieu of commodities and Commodity Schools."),
    (
        "COVID-19 meal service footnote",
        "** In SY 2020-2021, many schools served meals through the Summer Food "
        "Service Program (SFSP) due to the COVID-19 waivers. The COVID-19 waiver "
        "which allowed schools to serve meals through the Seamless Summer Option "
        "(SSO) and report separately started in SY 2021-2022. FY 2021 - 2022 "
        "data includes meals served through the SSO. All meals served through "
        "the SSO are eligible for reimbursement as free meals.",
    ),
)


def _school_food_measure(
    measure_id: str,
    label: str,
    column: str,
    concept: str,
    heading: str,
    *,
    blank_years: frozenset[int] = frozenset(),
) -> AnnualMeasure:
    # The B7 banner, guarded and checked below, carries the unit.
    return AnnualMeasure(
        measure_id=measure_id,
        label=label,
        column=column,
        concept=concept,
        unit="usd",
        aggregation="sum",
        value_scale=1_000_000,
        heading=heading,
        blank_years=blank_years,
    )


SCHOOL_FOOD_RECORD_SETS = (
    AnnualRecordSet(
        token="costs",
        spec_token="annual_costs",
        entity="government",
        entity_role="school_food_programs",
        measures=(
            _school_food_measure(
                "nslp_cash_payments",
                "National School Lunch Program cash payments",
                "B",
                "usda_fns.nslp_cash_payments",
                "Cash Payments National School Lunch",
            ),
            _school_food_measure(
                "sbp_cash_payments",
                "School Breakfast Program cash payments",
                "C",
                "usda_fns.sbp_cash_payments",
                "Cash Payments School Breakfast 3]",
            ),
            _school_food_measure(
                "special_milk_cash_payments",
                "Special Milk Program cash payments",
                "D",
                "usda_fns.special_milk_cash_payments",
                "Cash Payments Special Milk",
            ),
            _school_food_measure(
                "cash_payments_total",
                "Cash payments, total",
                "E",
                "usda_fns.school_food_cash_payments_total",
                "Cash Payment Total",
            ),
            _school_food_measure(
                "entitlement_commodity_costs",
                "Commodity costs, entitlement",
                "F",
                "usda_fns.school_food_entitlement_commodity_cost",
                "Commodity Costs Entitlement 4]",
            ),
            _school_food_measure(
                "bonus_commodity_costs",
                "Commodity costs, bonus",
                "G",
                "usda_fns.school_food_bonus_commodity_cost",
                "Commodity Costs Bonus",
                # FNS prints "--" for FY1977 and leaves FY2016, FY2018 and
                # FY2025 blank.
                blank_years=frozenset({1977, 2016, 2018, 2025}),
            ),
            _school_food_measure(
                "commodity_costs_total",
                "Commodity costs, total",
                "H",
                "usda_fns.school_food_commodity_cost_total",
                "Commodity Costs Total 2]",
            ),
            _school_food_measure(
                "total_federal_cost",
                "Total federal cost",
                "I",
                "usda_fns.school_food_total_federal_cost",
                "Total Federal Cost",
            ),
        ),
    ),
)


def build_usda_fns_school_food_package(root: Path = REPO_ROOT) -> dict[str, Any]:
    """Build the school food programs' annual cost package from ``cncost-11.xlsx``."""
    artifact_year = 2025
    entry = _manifest_file(root, SCHOOL_FOOD_RESOURCE_DIRECTORY, artifact_year)
    workbook = load_workbook(
        root / "db" / SCHOOL_FOOD_RESOURCE_DIRECTORY / entry["filename"],
        read_only=False,
        data_only=True,
    )
    worksheet = workbook[SCHOOL_FOOD_SHEET]
    title = worksheet["A1"].value
    as_of = worksheet["A2"].value
    units = worksheet[SCHOOL_FOOD_UNITS_ADDRESS].value
    if title != SCHOOL_FOOD_TITLE:
        raise ValueError(f"Unexpected school food title {title!r}")
    if not isinstance(as_of, str) or not as_of.startswith("Data as of"):
        raise ValueError(f"Unexpected school food data date {as_of!r}")
    # FNS prints the unit between rows of dashes; any other unit stops the
    # generator, since every value is scaled by one million.
    if not isinstance(units, str) or units.strip("-") != "Millions of Dollars":
        raise ValueError(f"Unexpected school food unit banner {units!r}")
    guard_cells = [
        {"column": "A", "row": 1, "expected_value": title, "label": "table title"},
        {"column": "A", "row": 2, "expected_value": as_of, "label": "data date"},
        {
            "column": "B",
            "row": 7,
            "expected_value": units,
            "label": "unit banner",
        },
        *_footnote_guards(worksheet, SCHOOL_FOOD_FOOTNOTES),
    ]
    record_sets = _annual_national_record_sets(
        worksheet,
        id_prefix="usda_fns.school_food",
        domain="child_nutrition_school_food_programs",
        header_row=4,
        record_sets=SCHOOL_FOOD_RECORD_SETS,
        guard_cells=guard_cells,
        base_note=(
            "Federal fiscal year, October to September. Costs exclude the "
            "federal share of state administrative expenses (footnote 1). "
            "Commodity costs are the value of food distributed during the "
            "fiscal year (footnote 2); breakfast cash excludes start-up costs "
            "(footnote 3); entitlement commodities include cash in lieu of "
            "commodities and Commodity Schools (footnote 4)."
        ),
        year_notes={
            2021: SCHOOL_FOOD_COVID_NOTE_2021,
            2022: SCHOOL_FOOD_COVID_NOTE_2022,
        },
        first_year=FIRST_OCTOBER_FISCAL_YEAR,
        last_year=artifact_year,
    )
    first, last = record_sets[0]["period"], record_sets[-1]["period"]
    return {
        "schema_version": schema_id("source_package"),
        "package_id": SCHOOL_FOOD_PACKAGE_ID,
        "label": (
            "USDA FNS federal cost of school food programs, fiscal years "
            f"{first} to {last}"
        ),
        "fixture": False,
        "generated_by": GENERATED_BY,
        "dimension_labels": {FNS_SCOPE_DIMENSION: "National scope"},
        "artifact": {
            "source_name": "usda_fns",
            "source_table": "Federal Cost of School Food Programs",
            "resource_package": "db",
            "resource_directory": SCHOOL_FOOD_RESOURCE_DIRECTORY,
            "manifest": "manifest.yaml",
            "vintage": "data_as_of_2026_11_13",
            "extracted_at": _extracted_date(entry),
            "extraction_method": (
                f"xlsx_used_range parse of sheet '{SCHOOL_FOOD_SHEET}' of FNS's "
                "Federal Cost of School Food Programs workbook (cncost-11.xlsx); "
                "every cell holds millions of dollars, which the measures scale "
                "to dollars"
            ),
            "parser": "xlsx_used_range",
            "artifact_year": artifact_year,
            "sheet_name": SCHOOL_FOOD_SHEET,
            "sheets": [SCHOOL_FOOD_SHEET],
        },
        "record_sets": record_sets,
    }


SSA_5J1_PACKAGE_ID = "ssa-oasdi-table-5j1-2024"
SSA_5J1_PACKAGE_PATH = Path("packages/ssa/oasdi_table_5j1_2024/source_package.yaml")
SSA_5J1_RESOURCE_DIRECTORY = "data/ssa/oasdi_table_5j1_2024"
SSA_5J1_SHEET = "5.J1"
# The area set and each area's geography come from the Table 7.B7 package, so
# the section 5.J and 7.B packages name All areas, the 50 states and DC the same
# way and the label register keeps one label per area.
SSA_AREA_TEMPLATE_PACKAGE = Path("packages/ssa/ssi_table_7b7_2024/source_package.yaml")
SSA_5J1_HEADER_ROW = 3
SSA_5J1_MEASURES = (
    ("D", "total_oasdi", "Total, OASDI", "ssa.oasdi_estimated_annual_benefits_paid"),
    (
        "E",
        "retirement",
        "Retirement",
        "ssa.oasdi_retirement_estimated_annual_benefits_paid",
    ),
    (
        "F",
        "survivors",
        "Survivors",
        "ssa.oasdi_survivors_estimated_annual_benefits_paid",
    ),
    (
        "G",
        "disability",
        "Disability",
        "ssa.oasdi_disability_estimated_annual_benefits_paid",
    ),
)
SSA_5J1_ROUNDING_NOTE = "Totals do not necessarily equal the sum of rounded components."


def _ssa_area_template(root: Path) -> list[dict[str, Any]]:
    package = _load_yaml(root / SSA_AREA_TEMPLATE_PACKAGE)
    areas = []
    seen: set[str] = set()
    for row in package["record_sets"][0]["rows"]:
        if row["value_id"] in seen:
            continue
        seen.add(row["value_id"])
        areas.append(
            {
                key: row[key]
                for key in (
                    "value_id",
                    "label",
                    "geography_id",
                    "geography_level",
                    "geography_name",
                    "geography_vintage",
                    "expected_row_header_column",
                    "expected_row_header",
                    "table_record_kind",
                )
            }
        )
    return areas


def build_ssa_oasdi_table_5j1_package(root: Path = REPO_ROOT) -> dict[str, Any]:
    """Build Table 5.J1 (OASDI benefits paid by state, 2024) from ``5j.xlsx``."""
    artifact_year = 2024
    entry = _manifest_file(root, SSA_5J1_RESOURCE_DIRECTORY, artifact_year)
    workbook = load_workbook(
        root / "db" / SSA_5J1_RESOURCE_DIRECTORY / entry["filename"],
        read_only=False,
        data_only=True,
    )
    worksheet = workbook[SSA_5J1_SHEET]
    title = worksheet["A2"].value
    if not isinstance(title, str) or not title.startswith("Table 5.J1\u2014"):
        raise ValueError(f"Unexpected Table 5.J1 title {title!r}")
    if "in millions of\xa0dollars" not in title or "2024" not in title:
        raise ValueError(f"Table 5.J1 title does not state 2024 millions: {title!r}")
    note_rows = [
        cell.row
        for (cell,) in worksheet.iter_rows(min_col=1, max_col=1)
        if cell.value == SSA_5J1_ROUNDING_NOTE
    ]
    if len(note_rows) != 1:
        raise ValueError("Table 5.J1 rounding note not found exactly once")
    guard_cells = [
        {"column": "A", "row": 2, "expected_value": title, "label": "Table 5.J1 title"},
        {
            "column": "A",
            "row": note_rows[0],
            "expected_value": SSA_5J1_ROUNDING_NOTE,
            "label": "rounding note",
        },
    ]

    row_by_label: dict[tuple[str, str], int] = {}
    for row in worksheet.iter_rows(min_row=SSA_5J1_HEADER_ROW + 1, max_col=3):
        for cell in row:
            if isinstance(cell.value, str) and cell.value.strip():
                key = (cell.column_letter, cell.value)
                if key in row_by_label:
                    raise ValueError(f"Table 5.J1 repeats the label {cell.value!r}")
                row_by_label[key] = cell.row

    rows = []
    for area in _ssa_area_template(root):
        key = (area["expected_row_header_column"], area["expected_row_header"])
        if key not in row_by_label:
            raise ValueError(f"Table 5.J1 has no row for {area['label']!r}")
        row_number = row_by_label[key]
        for column, *_ in SSA_5J1_MEASURES:
            if not _is_number(worksheet[f"{column}{row_number}"].value):
                raise ValueError(
                    f"Table 5.J1 {column}{row_number} ({area['label']}) is not a number"
                )
        geography = {
            key: area[key]
            for key in (
                "geography_id",
                "geography_level",
                "geography_name",
                "geography_vintage",
            )
        }
        if area["table_record_kind"] == "total":
            if geography["geography_id"] != US_GEOGRAPHY["geography_id"]:
                raise ValueError(f"Unexpected All areas geography {geography!r}")
            geography = SSA_ALL_AREAS_GEOGRAPHY
        payload = {
            "value_id": area["value_id"],
            "label": area["label"],
            "ordinal": len(rows),
            "row_number": row_number,
            **geography,
            "expected_row_header_column": area["expected_row_header_column"],
            "expected_row_header": area["expected_row_header"],
            "table_record_kind": area["table_record_kind"],
        }
        if area["table_record_kind"] == "total":
            payload["guard_cells"] = guard_cells
        rows.append(payload)

    measures = []
    for column, measure_id, label, concept in SSA_5J1_MEASURES:
        heading = worksheet[f"{column}{SSA_5J1_HEADER_ROW}"].value
        if heading != label:
            raise ValueError(
                f"Table 5.J1 {column}{SSA_5J1_HEADER_ROW} reads {heading!r}"
            )
        measures.append(
            {
                "measure_id": measure_id,
                "label": f"Estimated annual benefits paid: {label}",
                "ordinal": len(measures),
                "column": column,
                "source_column_id": measure_id,
                "expected_column_header_row": SSA_5J1_HEADER_ROW,
                "expected_column_header": heading,
                "concept": concept,
                "source_concept": concept,
                "concept_relation": "source_label",
                "concept_authority": "ledger-us",
                "unit": "usd",
                "aggregation": "sum",
                "expected_cell_type": "number",
                "value_scale": 1_000_000,
            }
        )

    record_set_id = "ssa_supplement.cy2024.oasdi_estimated_benefits_paid.by_area"
    return {
        "schema_version": schema_id("source_package"),
        "package_id": SSA_5J1_PACKAGE_ID,
        "label": (
            "SSA Annual Statistical Supplement 2025 Table 5.J1 estimated OASDI "
            "benefits paid by type of benefit and state, 2024"
        ),
        "fixture": False,
        "generated_by": GENERATED_BY,
        "dimension_labels": {"geography": "Geography"},
        "artifact": {
            "source_name": "ssa",
            "source_table": "SSA Annual Statistical Supplement 2025 Table 5.J1",
            "resource_package": "db",
            "resource_directory": SSA_5J1_RESOURCE_DIRECTORY,
            "manifest": "manifest.yaml",
            "vintage": "annual_statistical_supplement_2025",
            "extracted_at": _extracted_date(entry),
            "extraction_method": (
                "xlsx_used_range parse of sheet 5.J1 of SSA's Annual Statistical "
                "Supplement 2025 section 5.J workbook (5j.xlsx); the cells hold "
                "millions of dollars, which the measures scale to dollars"
            ),
            "parser": "xlsx_used_range",
            "artifact_year": artifact_year,
            "sheet_name": SSA_5J1_SHEET,
            "sheets": [SSA_5J1_SHEET],
        },
        "record_sets": [
            {
                "record_set_id": record_set_id,
                "provenance_class": "administrative",
                "record_set_spec_id": "ssa_supplement.oasdi_estimated_benefits_paid_by_area.v1",
                "source_record_id_prefix": record_set_id,
                "sheet_name": SSA_5J1_SHEET,
                "period_type": "calendar_year",
                "period": 2024,
                "period_coverage": {
                    "start_date": "2024-01-01",
                    "end_date": "2024-12-31",
                    "basis": "calendar",
                    "source_period_label": "2024",
                    "notes": (
                        "Benefits paid during calendar year 2024, estimated by SSA "
                        "from the Master Beneficiary Record; unnegotiated checks "
                        "are not deducted and lump-sum death payments are excluded. "
                        "The All areas row is SSA's total for the table: it "
                        "includes the outlying areas, foreign countries and "
                        "unknown rows, which this package does not emit, so it "
                        "exceeds the sum of the states and DC."
                    ),
                },
                **US_GEOGRAPHY,
                "entity": "person",
                "entity_role": "oasdi_beneficiary",
                "domain": "social_security_and_ssi_payments",
                "groupby_dimension": "geography",
                "rows": rows,
                "measures": measures,
            }
        ],
    }


HUD_PSH_PACKAGE_ID = "hud-picture-subsidized-households-2024-us"
HUD_PSH_PACKAGE_PATH = Path(
    "packages/hud/picture_subsidized_households_2024_us/source_package.yaml"
)
HUD_PSH_RESOURCE_DIRECTORY = "data/hud/picture_subsidized_households_2024_us"
HUD_PSH_SHEET = "USTotal_Extract31DEC2024"
HUD_PROGRAM_DIMENSION = "us_housing_assistance.hud_program"
# Program codes from the 2024 data dictionary's "program" variable.
HUD_PROGRAM_VALUE_IDS = {
    1: "all_hud_programs",
    2: "public_housing",
    3: "housing_choice_vouchers",
    4: "moderate_rehabilitation",
    5: "project_based_section_8",
    6: "rent_supplement_rap",
    7: "section_236_bmir",
    8: "section_202_prac",
    9: "section_811_prac",
}
# The 2024 U.S. file has one row per program except Rent Supplement/RAP.
HUD_PSH_2024_PROGRAM_CODES = frozenset(HUD_PROGRAM_VALUE_IDS) - {6}
HUD_PSH_EXTRACT_DATE = datetime(2024, 12, 31)
# Program labels as HUD's 2024 U.S. and state files print them (the
# dictionary spells code 4 "Moderate Rehabilitation"). A row whose label
# does not match its code stops the generator.
# HUD's sub_program value for a row that covers its whole program.
HUD_PSH_WHOLE_PROGRAM = "NA"
HUD_PSH_2024_PROGRAM_LABELS = {
    1: "Summary of All HUD Programs",
    2: "Public Housing",
    3: "Housing Choice Vouchers",
    4: "Mod Rehab",
    5: "Project Based Section 8",
    7: "S236/BMIR",
    8: "202/PRAC",
    9: "811/PRAC",
}
# HUD's missing-value codes (dictionary, last page): -1 missing, -4 suppressed,
# -5 non-reporting. A cell holding one of them gives no fact.
HUD_MISSING_VALUE_CODES = frozenset({-1, -4, -5})


@dataclass(frozen=True)
class HudMeasure:
    """One Picture of Subsidized Households variable read as a measure."""

    variable: str
    measure_id: str
    label: str
    concept: str
    unit: str
    aggregation: str


@dataclass(frozen=True)
class HudRecordSet:
    """Picture variables that share an entity."""

    token: str
    entity: str
    entity_role: str
    notes: str
    measures: tuple[HudMeasure, ...]


HUD_RECORD_SETS = (
    HudRecordSet(
        token="units",
        entity="dwelling",
        entity_role="subsidized_unit",
        notes=(
            "Units under contract for federal subsidy and available for occupancy "
            "at the Picture's December 2024 extract. HUD's data dictionary defines "
            "the occupied share as occupied units over units available, and "
            "spending per unit-month as federal spending divided by occupied "
            "units: operating subsidy plus capital improvement cost for public "
            "housing, and the housing assistance payment for the voucher, "
            "Moderate Rehabilitation and multifamily programs, with an amount "
            "for administrative cost added for vouchers and Moderate "
            "Rehabilitation."
        ),
        measures=(
            HudMeasure(
                "total_units",
                "subsidized_units_available",
                "Subsidized units available",
                "hud.subsidized_units_available",
                "count",
                "sum",
            ),
            HudMeasure(
                "pct_occupied",
                "occupied_share_of_units_available",
                "Occupied units as a percent of units available",
                "hud.occupied_share_of_subsidized_units_available",
                "percent",
                "share",
            ),
            HudMeasure(
                "spending_per_month",
                "average_hud_expenditure_per_occupied_unit_month",
                "Average HUD expenditure per occupied unit per month",
                "hud.average_federal_spending_per_occupied_unit_month",
                "usd_per_month",
                "mean",
            ),
        ),
    ),
    HudRecordSet(
        token="households",
        entity="household",
        entity_role="assisted_household",
        notes=(
            "Households reported as of December 2024 on forms HUD-50058 and "
            "HUD-50059 with effective dates spanning the prior 18 months. The "
            "rent contribution is the household's gross payment toward rent and "
            "utilities; HUD's average excludes zero and missing values."
        ),
        measures=(
            HudMeasure(
                "number_reported",
                "households_reported",
                "Households reported",
                "hud.assisted_households_reported",
                "count",
                "sum",
            ),
            HudMeasure(
                "rent_per_month",
                "average_household_rent_contribution_per_month",
                "Average gross household contribution towards rent and utilities "
                "per month",
                "hud.average_household_rent_contribution_per_month",
                "usd_per_month",
                "mean",
            ),
            HudMeasure(
                "hh_income",
                "average_household_income_per_year",
                "Average household income per year",
                "hud.average_assisted_household_income_per_year",
                "usd",
                "mean",
            ),
        ),
    ),
    HudRecordSet(
        token="people",
        entity="person",
        entity_role="assisted_person",
        notes=(
            "People in the households reported as of December 2024, whose forms "
            "have effective dates spanning the prior 18 months."
        ),
        measures=(
            HudMeasure(
                "people_total",
                "people_total",
                "Number of people",
                "hud.people_in_reported_households",
                "count",
                "sum",
            ),
        ),
    ),
)


HUD_US_SCOPE_NOTE = (
    "The dictionary groups D.C. and the outlying areas with the states "
    "(summary level 3) and does not say whether the U.S. total includes them. "
    "HUD's state file has all-program rows for the 50 states, D.C., Guam, the "
    "Northern Mariana Islands, Puerto Rico, the U.S. Virgin Islands and state "
    'code XX ("XX Missing"); they add up to this file\'s all-program units, '
    "households and people. Program rows need not add up: in some programs the "
    "state rows' units differ from this file's by up to 2, and their households "
    "and people fall short where the state file withholds a cell as suppressed "
    "(-4) or non-reporting (-5)."
)
HUD_STATE_SCOPE_NOTE = (
    "HUD's state file has rows for the programs each of the 50 states, D.C., "
    "Guam, the Northern Mariana Islands, Puerto Rico and the U.S. Virgin Islands "
    'has, and for state code XX, which HUD names "XX Missing" and its data '
    "dictionary does not define; XX sits at a statistical scope. Their "
    "all-program rows add up to the U.S. file's all-program units, households "
    "and people; program rows need not."
)

HUD_PSH_STATE_PACKAGE_ID = "hud-picture-subsidized-households-2024-state"
HUD_PSH_STATE_PACKAGE_PATH = Path(
    "packages/hud/picture_subsidized_households_2024_state/source_package.yaml"
)
HUD_PSH_STATE_RESOURCE_DIRECTORY = "data/hud/picture_subsidized_households_2024_state"
HUD_PSH_STATE_SHEET = "State_Extract31DEC2024"
# The outlying areas in HUD's state file, named as other Chronicle packages
# name them (USDA SNAP names 0400000US78 "Virgin Islands").
# FIPS code -> (row value id, Chronicle name, HUD's name after the postal code).
HUD_OUTLYING_AREAS = {
    "66": ("guam", "Guam", "Guam"),
    "69": (
        "northern_mariana_islands",
        "Northern Mariana Islands",
        "Northern Mariana Islands",
    ),
    "72": ("puerto_rico", "Puerto Rico", "Puerto Rico"),
    "78": ("virgin_islands", "Virgin Islands", "U.S. Virgin Islands"),
}
# USPS postal codes by FIPS code. HUD names each jurisdiction "<postal>
# <name>" and repeats the postal code in its State column; both must match.
US_POSTAL_CODES = {
    "01": "AL",
    "02": "AK",
    "04": "AZ",
    "05": "AR",
    "06": "CA",
    "08": "CO",
    "09": "CT",
    "10": "DE",
    "11": "DC",
    "12": "FL",
    "13": "GA",
    "15": "HI",
    "16": "ID",
    "17": "IL",
    "18": "IN",
    "19": "IA",
    "20": "KS",
    "21": "KY",
    "22": "LA",
    "23": "ME",
    "24": "MD",
    "25": "MA",
    "26": "MI",
    "27": "MN",
    "28": "MS",
    "29": "MO",
    "30": "MT",
    "31": "NE",
    "32": "NV",
    "33": "NH",
    "34": "NJ",
    "35": "NM",
    "36": "NY",
    "37": "NC",
    "38": "ND",
    "39": "OH",
    "40": "OK",
    "41": "OR",
    "42": "PA",
    "44": "RI",
    "45": "SC",
    "46": "SD",
    "47": "TN",
    "48": "TX",
    "49": "UT",
    "50": "VT",
    "51": "VA",
    "53": "WA",
    "54": "WV",
    "55": "WI",
    "56": "WY",
    "66": "GU",
    "69": "MP",
    "72": "PR",
    "78": "VI",
}
# The jurisdictions HUD's 2024 state file has no row for, by program code.
# Every other jurisdiction must have a row, so a lost row stops the generator.
HUD_PSH_2024_STATE_PROGRAM_GAPS = {
    1: frozenset(),
    2: frozenset({"69", "XX"}),
    3: frozenset({"XX"}),
    4: frozenset(
        {"01", "10", "16", "19", "20", "28", "32", "35", "66", "69", "78", "XX"}
    ),
    5: frozenset(),
    7: frozenset(
        {
            "01",
            "02",
            "05",
            "10",
            "11",
            "13",
            "16",
            "18",
            "20",
            "22",
            "23",
            "27",
            "28",
            "30",
            "31",
            "32",
            "33",
            "35",
            "38",
            "39",
            "40",
            "41",
            "44",
            "45",
            "46",
            "47",
            "49",
            "50",
            "51",
            "53",
            "54",
            "55",
            "56",
            "66",
            "69",
            "72",
            "78",
        }
    ),
    8: frozenset({"66", "69"}),
    9: frozenset({"66", "69", "XX"}),
}
# HUD's state file has rows under state code XX, named "XX Missing"; the
# data dictionary does not say what they hold, so the scope keeps HUD's label.
HUD_STATE_MISSING_CODE = "XX"
HUD_STATE_MISSING_NAME = "XX Missing"
HUD_STATE_MISSING_GEOGRAPHY = {
    "geography_id": "hud:state_missing",
    "geography_level": "statistical_scope",
    "geography_name": 'State code XX ("XX Missing" in HUD\'s state file)',
    "geography_vintage": "current",
}


def _hud_header(worksheet: Any, required: tuple[str, ...]) -> dict[str, str]:
    """Map each row-1 variable name to its column; reject repeats and gaps."""
    header: dict[str, str] = {}
    for cell in worksheet[1]:
        if not isinstance(cell.value, str):
            continue
        if cell.value in header:
            raise ValueError(f"Picture header repeats the {cell.value!r} column")
        header[cell.value] = cell.column_letter
    for variable in (
        *required,
        *(m.variable for rs in HUD_RECORD_SETS for m in rs.measures),
    ):
        if variable not in header:
            raise ValueError(f"Picture header has no {variable!r} column")
    return header


def _hud_program_code(worksheet: Any, header: dict[str, str], row_number: int):
    """The row's program code, or None for an empty row; reject anything else."""
    code = worksheet[f"{header['program']}{row_number}"].value
    if code is None:
        if any(cell.value is not None for cell in worksheet[row_number]):
            raise ValueError(f"Picture row {row_number} has no program code")
        return None
    if worksheet[f"{header['Quarter']}{row_number}"].value != HUD_PSH_EXTRACT_DATE:
        raise ValueError(f"Picture row {row_number} is not the December 2024 extract")
    if isinstance(code, bool) or code not in HUD_PSH_2024_PROGRAM_CODES:
        raise ValueError(f"Unexpected Picture program code {code!r}")
    label = worksheet[f"{header['program_label']}{row_number}"].value
    if label != HUD_PSH_2024_PROGRAM_LABELS[code]:
        raise ValueError(
            f"Picture row {row_number} labels program code {code} {label!r}"
        )
    # The dictionary defines sub-programs only for project-level rows; every
    # U.S. and state row covers its whole program, so it holds "NA".
    sub_program = worksheet[f"{header['sub_program']}{row_number}"].value
    if sub_program != HUD_PSH_WHOLE_PROGRAM:
        raise ValueError(
            f"Picture row {row_number} gives sub-program {sub_program!r}, "
            "not a whole program"
        )
    return code


def _hud_present_measures(
    worksheet: Any, header: dict[str, str], row_number: int, record_set: HudRecordSet
) -> list[HudMeasure]:
    """The record set's measures whose cell in this row holds a value.

    HUD's missing-value codes give no fact; any other negative or any
    non-number stops the generator.
    """
    present = []
    for measure in record_set.measures:
        address = f"{header[measure.variable]}{row_number}"
        value = worksheet[address].value
        if not _is_number(value):
            raise ValueError(f"Picture {address} holds {value!r}, not a number")
        if value in HUD_MISSING_VALUE_CODES:
            continue
        if value < 0:
            raise ValueError(f"Picture {address} holds an unlisted negative code")
        present.append(measure)
    return present


def _hud_measure_payloads(
    header: dict[str, str], measures: list[HudMeasure]
) -> list[dict[str, Any]]:
    return [
        {
            "measure_id": measure.measure_id,
            "label": measure.label,
            "ordinal": ordinal,
            "column": header[measure.variable],
            "source_column_id": measure.variable,
            "expected_column_header_row": 1,
            "expected_column_header": measure.variable,
            "concept": measure.concept,
            "source_concept": measure.concept,
            "concept_relation": "source_label",
            "concept_authority": "ledger-us",
            "unit": measure.unit,
            "aggregation": measure.aggregation,
            "expected_cell_type": "number",
        }
        for ordinal, measure in enumerate(measures)
    ]


def _hud_program_filter(value_id: str) -> dict[str, Any]:
    return {
        "filters": {HUD_PROGRAM_DIMENSION: value_id},
        "constraints": [
            {
                "variable": HUD_PROGRAM_DIMENSION,
                "operator": "==",
                "value": value_id,
                "label": "HUD program",
            }
        ],
    }


def _hud_row_guards(
    header: dict[str, str], row_number: int, gsl: str, sumlevel: int, code: int
) -> list[dict[str, Any]]:
    return [
        {
            "column": header["gsl"],
            "row": row_number,
            "expected_value": gsl,
            "label": "geographic summary level",
        },
        {
            "column": header["sumlevel"],
            "row": row_number,
            "expected_value": sumlevel,
            "label": "summary level code",
        },
        {
            "column": header["program"],
            "row": row_number,
            "expected_value": code,
            "label": "program code",
        },
        {
            "column": header["program_label"],
            "row": row_number,
            "expected_value": HUD_PSH_2024_PROGRAM_LABELS[code],
            "label": "program label",
        },
        {
            "column": header["sub_program"],
            "row": row_number,
            "expected_value": HUD_PSH_WHOLE_PROGRAM,
            "label": "sub-program",
        },
        {
            "column": header["Quarter"],
            "row": row_number,
            "expected_value": HUD_PSH_EXTRACT_DATE.isoformat(),
            "label": "extract date",
        },
    ]


def _hud_period_fields(scope_note: str, record_set: HudRecordSet) -> dict[str, Any]:
    return {
        "period_type": "month",
        "period": "2024-12",
        "period_coverage": {
            "start_date": "2024-12-01",
            "end_date": "2024-12-31",
            "basis": "calendar",
            "source_period_label": (
                "Picture of Subsidized Households: 2024 (extract of 31 December 2024)"
            ),
            "notes": f"{record_set.notes} {scope_note}",
        },
    }


def _hud_artifact(
    entry: dict[str, Any], resource_directory: str, table: str, sheet: str, method: str
) -> dict[str, Any]:
    return {
        "source_name": "hud",
        "source_table": table,
        "resource_package": "db",
        "resource_directory": resource_directory,
        "manifest": "manifest.yaml",
        "vintage": "2024_census_2020_geographies",
        "extracted_at": _extracted_date(entry),
        "extraction_method": method,
        "parser": "xlsx_used_range",
        "artifact_year": 2024,
        "sheet_name": sheet,
        "sheets": [sheet],
    }


def build_hud_picture_subsidized_households_package(
    root: Path = REPO_ROOT,
) -> dict[str, Any]:
    """Build the 2024 Picture of Subsidized Households U.S. package."""
    artifact_year = 2024
    entry = _manifest_file(root, HUD_PSH_RESOURCE_DIRECTORY, artifact_year)
    workbook = load_workbook(
        root / "db" / HUD_PSH_RESOURCE_DIRECTORY / entry["filename"],
        read_only=False,
        data_only=True,
    )
    worksheet = workbook[HUD_PSH_SHEET]
    header = _hud_header(
        worksheet,
        ("gsl", "sumlevel", "program_label", "program", "sub_program", "Quarter"),
    )

    record_sets = []
    seen_programs: set[int] = set()
    for row_number in range(2, worksheet.max_row + 1):
        code = _hud_program_code(worksheet, header, row_number)
        if code is None:
            continue
        if worksheet[f"{header['gsl']}{row_number}"].value != "U.S. Total":
            raise ValueError(f"Picture row {row_number} is not a U.S. total row")
        sumlevel = worksheet[f"{header['sumlevel']}{row_number}"].value
        if isinstance(sumlevel, bool) or sumlevel != 1:
            raise ValueError(f"Picture row {row_number} is not summary level 1")
        # _hud_program_code has rejected any code outside the 2024 file's.
        if code in seen_programs:
            raise ValueError(f"Picture repeats program code {code!r}")
        seen_programs.add(code)
        label = worksheet[f"{header['program_label']}{row_number}"].value
        value_id = HUD_PROGRAM_VALUE_IDS[code]
        row = {
            "value_id": value_id,
            "label": label,
            "ordinal": 0,
            "row_number": row_number,
            "expected_row_header_column": header["program_label"],
            "expected_row_header": label,
            "guard_cells": _hud_row_guards(header, row_number, "U.S. Total", 1, code),
            **_hud_program_filter(value_id),
            "table_record_kind": "total" if code == 1 else "detail",
        }
        for record_set in HUD_RECORD_SETS:
            measures = _hud_present_measures(worksheet, header, row_number, record_set)
            if not measures:
                continue
            record_set_id = f"hud.psh2024.us.{value_id}.{record_set.token}"
            record_sets.append(
                {
                    "record_set_id": record_set_id,
                    "provenance_class": "administrative",
                    "record_set_spec_id": f"hud.psh.us_{record_set.token}.v1",
                    "source_record_id_prefix": record_set_id,
                    "sheet_name": HUD_PSH_SHEET,
                    **_hud_period_fields(HUD_US_SCOPE_NOTE, record_set),
                    **US_GEOGRAPHY,
                    "entity": record_set.entity,
                    "entity_role": record_set.entity_role,
                    "domain": "housing_assistance",
                    "groupby_dimension": HUD_PROGRAM_DIMENSION,
                    "rows": [row],
                    "measures": _hud_measure_payloads(header, measures),
                }
            )
    if seen_programs != HUD_PSH_2024_PROGRAM_CODES:
        missing = sorted(HUD_PSH_2024_PROGRAM_CODES - seen_programs)
        raise ValueError(f"Picture lacks the rows for program codes {missing}")

    return {
        "schema_version": schema_id("source_package"),
        "package_id": HUD_PSH_PACKAGE_ID,
        "label": (
            "HUD Picture of Subsidized Households 2024, U.S. totals by program: "
            "units, occupancy, households, people and average spending, rent and "
            "income"
        ),
        "fixture": False,
        "generated_by": GENERATED_BY,
        "dimension_labels": {HUD_PROGRAM_DIMENSION: "HUD program"},
        "artifact": _hud_artifact(
            entry,
            HUD_PSH_RESOURCE_DIRECTORY,
            "Picture of Subsidized Households: 2024, U.S. total",
            HUD_PSH_SHEET,
            (
                f"xlsx_used_range parse of sheet {HUD_PSH_SHEET} of HUD's Picture "
                "of Subsidized Households 2024 U.S. file (US_2024_2020census.xlsx); "
                "columns are found by their variable names in row 1, and cells "
                "holding HUD's missing-value codes give no fact"
            ),
        ),
        "record_sets": record_sets,
    }


def _hud_state_geographies(
    root: Path,
) -> dict[str, tuple[str, dict[str, str], str, str]]:
    """FIPS code -> (row value id, geography, postal code, HUD name) for each
    jurisdiction in the file.

    The states and D.C. take their ids and names from the SSA 7.B7 package, so
    the bundle names each one geography as every other US package does. HUD's
    name for each is its postal code and name ("CA California").
    """
    geographies: dict[str, tuple[str, dict[str, str], str, str]] = {}
    for area in _ssa_area_template(root):
        if area["geography_level"] != "state":
            continue
        fips = area["geography_id"].removeprefix("0400000US")
        postal = US_POSTAL_CODES[fips]
        geographies[fips] = (
            area["value_id"],
            {
                "geography_id": area["geography_id"],
                "geography_level": "state",
                "geography_name": area["geography_name"],
                "geography_vintage": area["geography_vintage"],
            },
            postal,
            f"{postal} {area['geography_name']}",
        )
    if len(geographies) != 51:
        raise ValueError("The SSA 7.B7 template no longer lists 50 states and DC")
    for fips, (value_id, name, hud_name) in HUD_OUTLYING_AREAS.items():
        postal = US_POSTAL_CODES[fips]
        geographies[fips] = (
            value_id,
            {
                "geography_id": f"0400000US{fips}",
                "geography_level": "state",
                "geography_name": name,
                "geography_vintage": "current",
            },
            postal,
            f"{postal} {hud_name}",
        )
    geographies[HUD_STATE_MISSING_CODE] = (
        "state_missing",
        HUD_STATE_MISSING_GEOGRAPHY,
        HUD_STATE_MISSING_CODE,
        HUD_STATE_MISSING_NAME,
    )
    return geographies


def build_hud_picture_subsidized_households_state_package(
    root: Path = REPO_ROOT,
) -> dict[str, Any]:
    """Build the 2024 Picture of Subsidized Households state package.

    Each record set holds one program's rows for one group of variables. A
    row whose cell holds a missing-value code for some of the group's
    variables goes to a sibling record set without them, named for the
    variables HUD left out, since a record set reads every measure in every
    row.
    """
    artifact_year = 2024
    entry = _manifest_file(root, HUD_PSH_STATE_RESOURCE_DIRECTORY, artifact_year)
    workbook = load_workbook(
        root / "db" / HUD_PSH_STATE_RESOURCE_DIRECTORY / entry["filename"],
        read_only=False,
        data_only=True,
    )
    worksheet = workbook[HUD_PSH_STATE_SHEET]
    header = _hud_header(
        worksheet,
        (
            "gsl",
            "sumlevel",
            "program_label",
            "program",
            "sub_program",
            "Quarter",
            "name",
            "code",
            "State",
        ),
    )
    geographies = _hud_state_geographies(root)

    groups: dict[tuple[int, str, tuple[str, ...]], list[dict[str, Any]]] = {}
    present_measures: dict[tuple[int, str, tuple[str, ...]], list[HudMeasure]] = {}
    seen: set[tuple[str, int]] = set()
    for row_number in range(2, worksheet.max_row + 1):
        code = _hud_program_code(worksheet, header, row_number)
        if code is None:
            continue
        if worksheet[f"{header['gsl']}{row_number}"].value != "state":
            raise ValueError(f"Picture row {row_number} is not a state row")
        sumlevel = worksheet[f"{header['sumlevel']}{row_number}"].value
        if isinstance(sumlevel, bool) or sumlevel != 3:
            raise ValueError(f"Picture row {row_number} is not summary level 3")
        fips = worksheet[f"{header['code']}{row_number}"].value
        if fips not in geographies:
            raise ValueError(f"Unexpected Picture state code {fips!r}")
        if (fips, code) in seen:
            raise ValueError(f"Picture repeats program {code} for state {fips}")
        seen.add((fips, code))
        name = worksheet[f"{header['name']}{row_number}"].value
        postal = worksheet[f"{header['State']}{row_number}"].value
        value_id, geography, expected_postal, expected_name = geographies[fips]
        if name != expected_name:
            raise ValueError(f"Picture row {row_number} names {name!r} for {fips}")
        if postal != expected_postal:
            raise ValueError(
                f"Picture row {row_number} gives postal code {postal!r} for {fips}"
            )
        row = {
            "value_id": value_id,
            "label": name,
            "row_number": row_number,
            **geography,
            "expected_row_header_column": header["name"],
            "expected_row_header": name,
            "guard_cells": [
                *_hud_row_guards(header, row_number, "state", 3, code),
                {
                    "column": header["code"],
                    "row": row_number,
                    "expected_value": fips,
                    "label": "state code",
                },
                {
                    "column": header["State"],
                    "row": row_number,
                    "expected_value": postal,
                    "label": "postal code",
                },
            ],
            **_hud_program_filter(HUD_PROGRAM_VALUE_IDS[code]),
            "table_record_kind": "detail",
        }
        for record_set in HUD_RECORD_SETS:
            measures = _hud_present_measures(worksheet, header, row_number, record_set)
            if not measures:
                continue
            omitted = tuple(
                measure.variable
                for measure in record_set.measures
                if measure not in measures
            )
            key = (code, record_set.token, omitted)
            groups.setdefault(key, []).append(dict(row))
            present_measures[key] = measures

    jurisdictions = {fips for fips, _ in seen}
    if jurisdictions != set(geographies):
        missing = sorted(set(geographies) - jurisdictions)
        raise ValueError(f"Picture state file lacks the rows for {missing}")
    if {fips for fips, code in seen if code == 1} != jurisdictions:
        raise ValueError("Picture state file lacks an all-program row")
    if {code for _, code in seen} != HUD_PSH_2024_PROGRAM_CODES:
        raise ValueError("Picture state file lacks a program")
    for code, gaps in HUD_PSH_2024_STATE_PROGRAM_GAPS.items():
        present = {fips for fips, program in seen if program == code}
        expected = set(geographies) - gaps
        if present - expected:
            raise ValueError(
                f"Picture program {code} has rows for {sorted(present - expected)}, "
                "which the 2024 file does not"
            )
        if expected - present:
            raise ValueError(
                f"Picture program {code} lacks rows for {sorted(expected - present)}"
            )

    record_sets = []
    tokens = [record_set.token for record_set in HUD_RECORD_SETS]
    for key in sorted(groups, key=lambda k: (k[0], tokens.index(k[1]), k[2])):
        code, token, omitted = key
        record_set = HUD_RECORD_SETS[tokens.index(token)]
        suffix = f".without_{'_'.join(omitted)}" if omitted else ""
        record_set_id = (
            f"hud.psh2024.state.{HUD_PROGRAM_VALUE_IDS[code]}.{token}{suffix}"
        )
        rows = [{**row, "ordinal": ordinal} for ordinal, row in enumerate(groups[key])]
        record_sets.append(
            {
                "record_set_id": record_set_id,
                "provenance_class": "administrative",
                "record_set_spec_id": (
                    f"hud.psh.state_{token}{suffix.replace('.', '_')}.v1"
                ),
                "source_record_id_prefix": record_set_id,
                "sheet_name": HUD_PSH_STATE_SHEET,
                **_hud_period_fields(HUD_STATE_SCOPE_NOTE, record_set),
                **US_GEOGRAPHY,
                "entity": record_set.entity,
                "entity_role": record_set.entity_role,
                "domain": "housing_assistance",
                "groupby_dimension": "geography",
                "rows": rows,
                "measures": _hud_measure_payloads(header, present_measures[key]),
            }
        )

    return {
        "schema_version": schema_id("source_package"),
        "package_id": HUD_PSH_STATE_PACKAGE_ID,
        "label": (
            "HUD Picture of Subsidized Households 2024, states, outlying areas "
            "and HUD's XX rows by program: units, occupancy, households, people "
            "and average spending, rent and income"
        ),
        "fixture": False,
        "generated_by": GENERATED_BY,
        "dimension_labels": {
            "geography": "Geography",
            HUD_PROGRAM_DIMENSION: "HUD program",
        },
        "dimension_value_labels": {
            # The register labels the states and D.C. by their geography
            # names; the other rows take theirs here, so no label keeps HUD's
            # postal-code prefix.
            "geography": {
                value_id: geography["geography_name"]
                for fips, (value_id, geography, _, _) in sorted(geographies.items())
                if fips in HUD_OUTLYING_AREAS or fips == HUD_STATE_MISSING_CODE
            },
            HUD_PROGRAM_DIMENSION: {
                HUD_PROGRAM_VALUE_IDS[code]: label
                for code, label in sorted(HUD_PSH_2024_PROGRAM_LABELS.items())
            },
        },
        "artifact": _hud_artifact(
            entry,
            HUD_PSH_STATE_RESOURCE_DIRECTORY,
            "Picture of Subsidized Households: 2024, states",
            HUD_PSH_STATE_SHEET,
            (
                f"xlsx_used_range parse of sheet {HUD_PSH_STATE_SHEET} of HUD's "
                "Picture of Subsidized Households 2024 state file "
                "(STATE_2024_2020census.xlsx); columns are found by their "
                "variable names in row 1, and cells holding HUD's missing-value "
                "codes give no fact"
            ),
        ),
        "record_sets": record_sets,
    }


__all__ = [
    "HUD_PSH_PACKAGE_ID",
    "HUD_PSH_PACKAGE_PATH",
    "HUD_PSH_STATE_PACKAGE_ID",
    "HUD_PSH_STATE_PACKAGE_PATH",
    "SCHOOL_FOOD_PACKAGE_ID",
    "SCHOOL_FOOD_PACKAGE_PATH",
    "SSA_5J1_PACKAGE_ID",
    "SSA_5J1_PACKAGE_PATH",
    "WIC_PACKAGE_ID",
    "WIC_PACKAGE_PATH",
    "build_hud_picture_subsidized_households_package",
    "build_hud_picture_subsidized_households_state_package",
    "build_ssa_oasdi_table_5j1_package",
    "build_usda_fns_school_food_package",
    "build_usda_fns_wic_package",
]
