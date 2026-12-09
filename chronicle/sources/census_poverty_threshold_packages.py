"""Build annual Census official poverty threshold packages from the workbooks."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_from_string
from openpyxl.worksheet.worksheet import Worksheet

from chronicle.epoch import schema_id
from chronicle.sources.us_poverty_gap_packages import (
    GENERATED_BY,
    REPO_ROOT,
    US_GEOGRAPHY,
    _extracted_date,
    _manifest_file,
)

PACKAGE_PREFIX = "census-poverty-thresholds"
RESOURCE_DIRECTORY = "data/census/poverty_thresholds"
DOMAIN = "census.poverty_thresholds"
FAMILY_SIZE = "us_poverty_thresholds.family_size"
HOUSEHOLDER_AGE = "us_poverty_thresholds.householder_age"
RELATED_CHILDREN = "us_poverty_thresholds.related_children_under_18"
CPS_ASEC = "Current Population Survey Annual Social and Economic Supplement"
WEIGHTED_SOURCE_NOTE_PREFIX = (
    "Note: The source of the weighted average thresholds is the "
)


@dataclass(frozen=True)
class FamilyRow:
    number: int
    heading: str
    size: str
    child_columns: int
    age: str | None = None
    size_heading_row: int | None = None


@dataclass(frozen=True)
class WorkbookLayout:
    sheet: str
    title: str
    source: str
    note: str
    weighted_header: tuple[str, str]
    child_headers: tuple[tuple[str, str], ...]
    family_rows: tuple[FamilyRow, ...]
    note_suffix: str = " (CPS ASEC)."


# The eight workbooks share the table coordinates, including the 2025 file
# whose used range is narrower and whose CPS ASEC note has added disclosures.
BASE_LAYOUT = WorkbookLayout(
    sheet="Sheet1",
    title="A2",
    source="A23",
    note="A24",
    weighted_header=("B5", "Weighted\naverage\nthresholds"),
    child_headers=(
        ("C6", " None"),
        ("D6", "One"),
        ("E6", "Two"),
        ("F6", "Three"),
        ("G6", "Four"),
        ("H6", "Five"),
        ("I6", "Six"),
        ("J6", "Seven"),
        ("K6", "Eight or more"),
    ),
    family_rows=(
        FamilyRow(8, "One person (unrelated individual):", "one_person", 0),
        FamilyRow(9, "Under 65 years......", "one_person", 1, "under_65", 8),
        FamilyRow(10, "65 years and over......", "one_person", 1, "65_and_over", 8),
        FamilyRow(12, "Two people:", "two_people", 0),
        FamilyRow(13, "Householder under 65 years", "two_people", 2, "under_65", 12),
        FamilyRow(
            14,
            "Householder 65 years and over......",
            "two_people",
            2,
            "65_and_over",
            12,
        ),
        FamilyRow(16, "Three people", "three_people", 3),
        FamilyRow(17, "Four people", "four_people", 4),
        FamilyRow(18, "Five people", "five_people", 5),
        FamilyRow(19, "Six people", "six_people", 6),
        FamilyRow(20, "Seven people", "seven_people", 7),
        FamilyRow(21, "Eight people", "eight_people", 8),
        FamilyRow(22, "Nine people or more", "nine_people_or_more", 9),
    ),
)

LAYOUTS = dict.fromkeys(range(2018, 2025), BASE_LAYOUT) | {
    2025: replace(
        BASE_LAYOUT,
        note_suffix=(
            " (CPS ASEC; Data Management System (DMS) number\xa0P-7534374 and "
            "Disclosure Review Board (DRB) approval number: CBDRB-FY26-0280)."
        ),
    ),
}
YEARS = tuple(LAYOUTS)

AGE_LABELS = {"under_65": "Under 65 years", "65_and_over": "65 years and over"}


def build_census_poverty_thresholds_package(
    root: Path = REPO_ROOT, *, year: int
) -> dict[str, Any]:
    """Check the literal layout and select the publisher's whole-dollar cells."""
    layout = LAYOUTS[year]
    entry = _manifest_file(root, RESOURCE_DIRECTORY, year)
    filename = entry["filename"]
    path = root / "db" / RESOURCE_DIRECTORY / filename
    title = (
        f"Poverty Thresholds for {year} by Size of Family and Number of "
        "Related Children Under 18 Years"
    )
    common_guards = [
        _guard_cell(
            "A1",
            "Table with row headings in column A and column headings in rows 5 to 6.",
            "accessibility line",
        ),
        _guard_cell(layout.title, title, "table title"),
        _guard_cell("A3", "(In dollars)", "unit banner"),
        _guard_cell("A5", "Size of family unit", "family size heading"),
        _guard_cell("C5", "Related children under 18 years", "child count heading"),
        _guard_cell(
            layout.source,
            f"Source: U.S. Census Bureau, {year + 1}.",
            "publisher source line",
        ),
        _guard_cell(
            layout.note,
            f"{WEIGHTED_SOURCE_NOTE_PREFIX}{year + 1} {CPS_ASEC}{layout.note_suffix}",
            "weighted average source note",
        ),
    ]
    workbook = load_workbook(path)
    try:
        sheet = workbook[layout.sheet]
        _check_layout(sheet, layout, common_guards)
        source_note = sheet[layout.note].value
        weighted_asec_year = source_note.removeprefix(
            WEIGHTED_SOURCE_NOTE_PREFIX
        ).partition(" ")[0]
    finally:
        workbook.close()

    by_row = {row.number: row for row in layout.family_rows}
    family_labels = {
        row.size: row.heading.removesuffix(":")
        for row in layout.family_rows
        if row.age is None
    }
    children = {
        heading.strip().lower().replace(" ", "_"): heading.strip()
        for _, heading in layout.child_headers
    }
    record_sets = []
    for age in (None, *AGE_LABELS):
        token = "weighted_average" if age is None else f"weighted_average.{age}"
        record_sets.append(
            _record_set(
                year,
                layout.sheet,
                token,
                FAMILY_SIZE,
                rows=[
                    _selector_row(
                        row,
                        value_id=row.size,
                        label=family_labels[row.size],
                        ordinal=ordinal,
                        guards=common_guards,
                        size_heading=by_row.get(row.size_heading_row),
                        filters={FAMILY_SIZE: row.size},
                    )
                    for ordinal, row in enumerate(layout.family_rows)
                    if row.age == age
                ],
                measure=_measure(
                    "weighted_average_annual_threshold",
                    "Weighted average annual poverty threshold",
                    *layout.weighted_header,
                ),
                filters={HOUSEHOLDER_AGE: age} if age is not None else {},
                weighted_asec_year=weighted_asec_year,
            )
        )

    for row in layout.family_rows:
        if not row.child_columns:
            continue
        token = f"by_related_children.{row.size}"
        family_filters = {FAMILY_SIZE: row.size}
        if row.age is not None:
            token = f"{token}.{row.age}"
            family_filters[HOUSEHOLDER_AGE] = row.age
        detail_rows = []
        for ordinal, (child, label) in enumerate(children.items()):
            if ordinal >= row.child_columns:
                break
            address, heading = layout.child_headers[ordinal]
            column, header_row = coordinate_from_string(address)
            detail_rows.append(
                {
                    **_selector_row(
                        row,
                        value_id=child,
                        label=label,
                        ordinal=ordinal,
                        guards=common_guards,
                        size_heading=by_row.get(row.size_heading_row),
                        filters={RELATED_CHILDREN: child},
                    ),
                    "column": column,
                    "source_column_id": child,
                    "expected_column_header_row": header_row,
                    "expected_column_header": heading,
                }
            )
        record_sets.append(
            _record_set(
                year,
                layout.sheet,
                token,
                RELATED_CHILDREN,
                rows=detail_rows,
                measure=_measure(
                    "annual_threshold",
                    "Annual poverty threshold",
                    *layout.child_headers[0],
                ),
                filters=family_filters,
            )
        )

    return {
        "schema_version": schema_id("source_package"),
        "package_id": f"{PACKAGE_PREFIX}-{year}",
        "label": f"U.S. Census Bureau official annual poverty thresholds, {year}",
        "fixture": False,
        "generated_by": GENERATED_BY,
        "dimension_labels": {
            FAMILY_SIZE: "Size of family unit",
            HOUSEHOLDER_AGE: "Age of unrelated individual or householder",
            RELATED_CHILDREN: "Related children under 18 years",
        },
        "dimension_value_labels": {
            FAMILY_SIZE: family_labels,
            HOUSEHOLDER_AGE: AGE_LABELS,
            RELATED_CHILDREN: children,
        },
        "artifact": {
            "source_name": "census",
            "source_table": title,
            "resource_package": "db",
            "resource_directory": RESOURCE_DIRECTORY,
            "manifest": "manifest.yaml",
            "vintage": f"{year}_poverty_thresholds",
            "extracted_at": _extracted_date(entry),
            "extraction_method": (
                f"xlsx_used_range parse of {layout.sheet} in {filename}. Each "
                "selector reads one published annual dollar threshold. Blank "
                "combinations in the related-children matrix give no facts."
            ),
            "parser": "xlsx_used_range",
            "artifact_year": year,
            "sheet_name": layout.sheet,
        },
        "record_sets": record_sets,
    }


def _check_layout(
    sheet: Worksheet, layout: WorkbookLayout, common_guards: list[dict[str, Any]]
) -> None:
    for guard in common_guards:
        address = f"{guard['column']}{guard['row']}"
        _require_cell(sheet, address, guard["expected_value"])
    for address, heading in (layout.weighted_header, *layout.child_headers):
        _require_cell(sheet, address, heading)

    weighted_column, _ = coordinate_from_string(layout.weighted_header[0])
    child_columns = [
        coordinate_from_string(address)[0] for address, _ in layout.child_headers
    ]
    for row in layout.family_rows:
        _require_cell(sheet, f"A{row.number}", row.heading)
        _require_threshold(sheet, f"{weighted_column}{row.number}")
        for index, column in enumerate(child_columns):
            address = f"{column}{row.number}"
            if index < row.child_columns:
                _require_threshold(sheet, address)
            else:
                _require_cell(sheet, address, None)


def _require_cell(sheet: Worksheet, address: str, expected: str | None) -> None:
    value = sheet[address].value
    if value != expected:
        raise ValueError(
            f"{sheet.title}!{address}: expected {expected!r}, got {value!r}"
        )


def _require_threshold(sheet: Worksheet, address: str) -> None:
    cell = sheet[address]
    if cell.data_type != "n" or not isinstance(cell.value, int | float):
        raise ValueError(f"{sheet.title}!{address}: expected a numeric threshold")


def _guard_cell(address: str, expected: str, label: str) -> dict[str, Any]:
    column, row = coordinate_from_string(address)
    return {"column": column, "row": row, "expected_value": expected, "label": label}


def _constraints(filters: dict[str, str]) -> list[dict[str, str]]:
    return [
        {"variable": dimension, "operator": "==", "value": value}
        for dimension, value in filters.items()
    ]


def _selector_row(
    row: FamilyRow,
    *,
    value_id: str,
    label: str,
    ordinal: int,
    guards: list[dict[str, Any]],
    size_heading: FamilyRow | None,
    filters: dict[str, str],
) -> dict[str, Any]:
    if size_heading is not None:
        guards = [
            *guards,
            _guard_cell(
                f"A{size_heading.number}",
                size_heading.heading,
                "enclosing family size heading",
            ),
        ]
    return {
        "value_id": value_id,
        "label": label,
        "ordinal": ordinal,
        "row_number": row.number,
        "source_row_id": f"{row.size}.{row.age}" if row.age else row.size,
        "expected_row_header_column": "A",
        "expected_row_header": row.heading,
        "guard_cells": guards,
        "filters": filters,
        "constraints": _constraints(filters),
    }


def _measure(measure_id: str, label: str, header: str, heading: str) -> dict[str, Any]:
    column, row = coordinate_from_string(header)
    concept = f"{DOMAIN}.{measure_id}"
    return {
        "measure_id": measure_id,
        "label": label,
        "ordinal": 0,
        "column": column,
        "expected_column_header_row": row,
        "expected_column_header": heading,
        "concept": concept,
        "source_concept": concept,
        "concept_relation": "source_label",
        "concept_authority": "ledger-us",
        "unit": "usd",
        # The matrix assigns one fixed threshold within each category, so its
        # category mean is that same threshold. No calculation is performed.
        "aggregation": "mean",
        "expected_cell_type": "number",
    }


def _record_set(
    year: int,
    sheet: str,
    token: str,
    groupby: str,
    *,
    rows: list[dict[str, Any]],
    measure: dict[str, Any],
    filters: dict[str, str],
    weighted_asec_year: str | None = None,
) -> dict[str, Any]:
    record_set_id = f"{DOMAIN}.{year}.{token}"
    weighted_metadata = {}
    if weighted_asec_year is not None:
        weighted_metadata = {
            "survey_instrument": f"{CPS_ASEC} (CPS ASEC)",
            "period_coverage": {
                "start_date": f"{year}-01-01",
                "end_date": f"{year}-12-31",
                "basis": "calendar",
                "source_period_label": (
                    f"{year} poverty thresholds; weighted averages from "
                    f"the {weighted_asec_year} CPS ASEC"
                ),
            },
        }
    return {
        "record_set_id": record_set_id,
        "record_set_spec_id": f"{DOMAIN}.{token.split('.')[0]}.v1",
        "source_record_id_prefix": record_set_id,
        "sheet_name": sheet,
        "period_type": "calendar_year",
        "period": year,
        **US_GEOGRAPHY,
        "entity": "family",
        "entity_role": "poverty_threshold_family_unit",
        "domain": "poverty_thresholds",
        "provenance_class": "survey_aggregate"
        if weighted_metadata
        else "administrative",
        **weighted_metadata,
        "groupby_dimension": groupby,
        "shared_filters": filters,
        "shared_constraints": _constraints(filters),
        "rows": rows,
        "measures": [measure],
    }
