"""Generate guarded CPS ASEC PINC-08 packages from the registered workbooks."""

import re
from collections import defaultdict
from functools import partial
from pathlib import Path

from openpyxl import load_workbook

from chronicle.epoch import schema_id
from chronicle.sources.census_p60_packages import _equals, _guards
from chronicle.sources.us_poverty_gap_packages import GENERATED_BY, US_GEOGRAPHY
from chronicle.yaml_io import safe_load

DIRECTORY = "data/census/pinc08_source_of_income"
SOURCE = "income_source"
SEX = {"1": ("all", "Both Sexes"), "2": ("male", "Male"), "3": ("female", "Female")}
AGE = {
    "1": ("15_and_over", "15 Years and Over", "Age 15 and over"),
    "3": ("25_to_64", "25 to 64 Years", "Age 25 to 64"),
    "8": ("65_and_over", "65 Years and Over", "Age 65 and over"),
}
RETIREMENT_PARTS = (
    "..Company or union retirement",
    "..Federal government retirement",
    "..Military retirement",
    "..State or local government retirement",
    "..Railroad retirement",
    "..Annuities",
)
ROWS = (
    "....Total",
    "Earnings",
    "..Wages and salary",
    "..Nonfarm self-employment",
    "..Farm self-employment",
    "Social Security",
    "SSI (Supplemental Security Income)",
    "Public assistance",
    "Veterans' benefits",
    "Survivor benefits",
    "Disability benefits",
    "Unemployment compensation",
    "Workers' compensation",
    "Property income",
    "..Interest",
    "..Dividends",
    "..Rents, royalties, estates or trusts",
    "Retirement income",
    *RETIREMENT_PARTS,
    "..401K, 403b, IRA, Keogh, SEP, other",
    "..Other or don't know",
    "Pension income",
    *RETIREMENT_PARTS,
    "Alimony",
    "Child support",
    "Educational assistance",
    "Financial assistance from outside the household",
    "Other income, N.E.C.",
)
HEADERS = {
    "B10": "Total with income",
    "AR10": "Median income",
    "AR11": "Value   (Dol.)",
    "AS11": "Standard error (Dol.)",
    "AT10": "Mean income",
    "AT11": "Value   (Dol.)",
    "AU11": "Standard error (Dol.)",
    "AV10": "Gini index",
    "AV11": "Ratio",
    "AW11": "Standard error",
}
COLUMNS = {
    "B": ("people_with_income", "count", "sum"),
    "AR": ("median_income", "USD", "median"),
    "AS": ("median_income_standard_error", "USD", "median"),
    "AT": ("mean_income", "USD", "mean"),
    "AU": ("mean_income_standard_error", "USD", "mean"),
    "AV": ("gini_index", "ratio", "ratio"),
    "AW": ("gini_index_standard_error", "ratio", "ratio"),
}
NOTES = (
    "The mean is per person with that income. Counts are in thousands in the "
    "workbook. Income sources overlap, including retirement and pension income. "
    "Do not add rows or population groups. Medians, means, Gini indices and "
    "standard errors are non-additive. No dollar totals are published. "
    "Income bands C:AQ are excluded. The Bureau marks a cell (B) where the "
    "number of people is too small for it to publish a figure."
)


def _measure(column, ordinal):
    name, unit, aggregation = COLUMNS[column]
    concept = f"census_cps_asec.pinc08.{name}"
    statistic = "standard_error" if name.endswith("_standard_error") else "estimate"
    header_row = 10 if column == "B" else 11
    return {
        "measure_id": name,
        "label": name.replace("_", " ").capitalize(),
        "ordinal": ordinal,
        "column": column,
        "source_column_id": column,
        "expected_column_header_row": header_row,
        "expected_column_header": HEADERS[f"{column}{header_row}"],
        "concept": concept,
        "source_concept": concept,
        "concept_relation": "source_label",
        "concept_authority": "census",
        "concept_evidence_notes": NOTES,
        "unit": unit,
        "aggregation": aggregation,
        "value_scale": 1000 if column == "B" else 1,
        "expected_cell_type": "number",
        "filters": {"statistic": statistic},
        "source_column_dimensions": {"statistic": statistic},
        "constraints": [_equals("statistic", statistic, "Statistic")],
    }


def _rows(sheet, guards):
    groups = defaultdict(list)
    unavailable = []
    parent = None
    for index, header in enumerate(ROWS):
        number = index + 12
        label = header.lstrip(".")
        row_guards = guards
        if header.startswith("..") and index:
            label = f"{ROWS[parent]}: {label}"
            row_guards = guards + _guards(sheet, {f"A{parent + 12}": ROWS[parent]})
        else:
            parent = index
        value_id = re.sub("[^a-z0-9]+", "_", label.lower()).strip("_")
        present = []
        for column in COLUMNS:
            cell = sheet[f"{column}{number}"]
            if type(cell.value) in (int, float):
                present.append(column)
            elif cell.value == "(B)":
                unavailable.append(
                    {"address": cell.coordinate, "publisher_code": cell.value}
                )
            else:
                raise ValueError(f"{cell.coordinate}: unexpected {cell.value!r}")
        group = groups[tuple(present)]
        total = index == 0 or (
            parent == index
            and index + 1 < len(ROWS)
            and ROWS[index + 1].startswith("..")
        )
        group.append(
            {
                "value_id": value_id,
                "label": label,
                "ordinal": len(group),
                "row_number": number,
                "expected_row_header_column": "A",
                "expected_row_header": header,
                "guard_cells": row_guards + _guards(sheet, {f"A{number}": header}),
                "filters": {SOURCE: value_id},
                "constraints": [_equals(SOURCE, value_id, "Income source")],
                "table_record_kind": "total" if total else "detail",
            }
        )
    return groups, unavailable


def build_census_pinc08_package(root: Path, *, year: int, code: str):
    directory = root / "db" / DIRECTORY
    filename = f"manifest_{year}_{code}.yaml"
    manifest = safe_load((directory / filename).read_text())
    artifact = manifest["files"][year]
    title = (
        f"PINC-08. Source of Income in {year}--People 15 Years Old and Over by "
        f"Income of Specified Type in {year}, Age, Race, Hispanic Origin, and Sex"
    )
    sex, sex_header = SEX[code[0]]
    age, age_header, age_label = AGE[code[2]]
    workbook = load_workbook(directory / artifact["filename"], data_only=True)
    try:
        sheet = workbook["pinc08"]
        guards = _guards(
            sheet,
            {
                "A2": title,
                "A7": sex_header,
                "A8": age_header,
                "A9": "All Races",
                **HEADERS,
            },
        )
        groups, unavailable = _rows(sheet, guards)
        notes = f"{sheet['A5'].value} {sheet['A6'].value} {NOTES}"
    finally:
        workbook.close()

    filters = {"age_band": age, "sex": sex, "race": "all"}
    dimensions = {"age_band": "Age band", "sex": "Sex", "race": "Race"}
    sets = []
    for columns, rows in groups.items():
        prefix = f"census_cps_asec.pinc08_{year}_{code}.{'_'.join(columns).lower()}"
        sets.append(
            {
                "record_set_id": prefix,
                "record_set_spec_id": f"{prefix}.v1",
                "source_record_id_prefix": prefix,
                "sheet_name": "pinc08",
                "provenance_class": "survey_aggregate",
                "survey_instrument": "CPS ASEC",
                "period_type": "calendar_year",
                "period": year,
                "period_coverage": {
                    "basis": "calendar",
                    "start_date": f"{year}-01-01",
                    "end_date": f"{year}-12-31",
                    "source_period_label": str(year),
                    "notes": notes,
                },
                **US_GEOGRAPHY,
                "entity": "person",
                "domain": "income",
                "groupby_dimension": SOURCE,
                "shared_filters": filters,
                "shared_constraints": [
                    _equals(key, value, dimensions[key])
                    for key, value in filters.items()
                ],
                "rows": rows,
                "measures": [_measure(c, i) for i, c in enumerate(columns)],
            }
        )
    return {
        "schema_version": schema_id("source_package"),
        "package_id": manifest["package_id"],
        "label": f"Census PINC-08 {year}, {sex_header}, {age_header}, All Races",
        "fixture": False,
        "generated_by": GENERATED_BY,
        "notes": notes,
        "unavailable_cells": unavailable,
        "dimension_labels": {
            **dimensions,
            SOURCE: "Income source",
            "statistic": "Statistic",
        },
        "dimension_value_labels": {
            "age_band": {age: age_label},
            "sex": {sex: "All" if sex == "all" else sex_header},
            "race": {"all": "All races"},
            "statistic": {"estimate": "Estimate", "standard_error": "Standard error"},
        },
        "artifact": {
            "source_name": manifest["source_id"],
            "source_table": title,
            "resource_package": "db",
            "resource_directory": DIRECTORY,
            "manifest": filename,
            "vintage": f"cps_asec_{year + 1}",
            "extracted_at": artifact["fetched_at"],
            "extraction_method": "Full sheet parse with guarded summary columns.",
            "parser": "xlsx_used_range",
            "artifact_year": year,
            "sheet_name": "pinc08",
            "sheets": ["pinc08"],
        },
        "record_sets": sets,
    }


CENSUS_PINC08_BUILDERS = {
    f"census-pinc08-{year}-{code.replace('_', '-')}": (
        Path(f"packages/census/pinc08_{year}_{code}/source_package.yaml"),
        partial(build_census_pinc08_package, year=year, code=code),
    )
    for year in (2024, 2025)
    for code in ("1_1_1", "2_1_1", "3_1_1", "1_3_1", "1_8_1")
}
