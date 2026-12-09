"""Generate Census P60 poverty table selectors from the publisher workbooks."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_from_string, get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from chronicle.epoch import schema_id
from chronicle.sources.us_poverty_gap_packages import GENERATED_BY, US_GEOGRAPHY
from chronicle.yaml_io import safe_load as safe_load_yaml

AGE_BANDS = {
    "all": "All ages",
    "under_18": "Age under 18",
    "18_to_64": "Age 18 to 64",
    "65_and_over": "Age 65 and over",
}
AGE_HEADERS = ("Under 18 years", "18 to 64 years", "65 years and older")
STATISTICS = {"estimate": "Estimate", "margin_of_error": "Margin of error"}
ELEMENT_DIMENSION = "census_cps_spm.element"
Z_NOTE = "Z Rounds to zero."
ROUNDING_NOTE = (
    "Estimates may differ from previous publications due to additional rounding "
    "implemented to protect respondent privacy."
)
STAR_NOTE = (
    "* An asterisk preceding an estimate indicates change is statistically "
    "different from zero at the 90 percent confidence level."
)
MOE_NOTE = (
    "A margin of error (MOE) is a measure of an estimate's variability. "
    "The larger the MOE in relation to the size of the estimate, the less reliable "
    "the estimate. This number, when added to and subtracted from the estimate, "
    "forms the 90 percent confidence interval. MOEs shown in this table are based "
    "on standard errors calculated using replicate weights."
)
VINTAGE_2024_NOTE = (
    "Due to the implementation of the Vintage 2024 population estimates, comparisons "
    "of the estimated change in number of people between 2023 and 2024 reflect both "
    "demographic change and methodological updates"
)
VINTAGE_2025_NOTE = (
    "Estimates for 2024 may not match those published last year due to the "
    "implementation of Vintage 2025 population controls."
)
REFUNDABLE_CREDITS = (
    "Refundable tax credits include the Earned Income Tax Credit (EITC) and the "
    "refundable portion of the Child Tax Credit."
)
REFUNDABLE_CHILD_TAX_CREDIT_LABEL_NOTE = (
    'P60-290 Table 6 prints "Child Tax Credit (refundable portion)" and P60-287 '
    'Table B-7 prints "Refundable Child Tax Credit". Both use the element ID '
    "refundable_child_tax_credit."
)
PROGRAM_ACRONYMS = (
    "SNAP is the Supplemental Nutrition Assistance Program; SSI is Supplemental "
    "Security Income; TANF is Temporary Assistance for Needy Families; WIC is the "
    "Special Supplemental Nutrition Program for Women, Infants, and Children; "
    "FICA is the Federal Insurance Contributions Act."
)
UTILITY_ASSISTANCE = (
    "Utility Assistance includes the Affordable Connectivity Program and other "
    "noncash energy benefits."
)
SUBTRACTION_LABELS = (
    "Child support paid",
    "Federal income tax",
    "Work expenses",
    "FICA",
    "Medical expenses",
)


@dataclass(frozen=True)
class Table:
    report: int
    year: int
    table: str
    kind: str
    sheet: str

    @property
    def alias(self) -> str:
        return f"census-p60-{self.report}-table-{self.table}-{self.kind}"

    @property
    def package_path(self) -> Path:
        return Path(f"census/p60_{self.report}_{self.table}")

    @property
    def resource_directory(self) -> str:
        return f"data/census/p60_{self.report}_poverty_{self.year}"

    @property
    def manifest(self) -> str:
        return f"manifest_{self.table}.yaml"

    def title(self) -> str:
        table_number = {"a1": "A-1", "b2": "B-2", "b7": "B-7"}.get(
            self.table, self.table
        )
        prefix = f"Table {table_number}.\n"
        if self.kind == "opm":
            subject = {
                2022: "People in Poverty by Selected Characteristics",
                2023: "People in Poverty by Selected Characteristics",
                2024: "Number and Percentage of People Using the Official Poverty Measure",
                2025: "Number and Percentage of People in Poverty Using the Official Poverty Measure",
            }[self.year]
        elif self.table == "b2":
            return prefix + (
                "Number and Percentage of People in Poverty Using the Supplemental "
                f"Poverty Measure by Age, Race, and Hispanic Origin: 2009 to {self.year}"
            )
        elif self.table == "4":
            subject = (
                "Number and Percentage of People in Poverty Using the Supplemental "
                "Poverty Measure"
            )
        elif self.year == 2022:
            subject = (
                "Effect of Individual Elements on Supplemental Poverty Measure Rates"
            )
        else:
            subject = (
                "Effect of Individual Elements on the Number of Individuals in Poverty "
                "Using the Supplemental Poverty Measure"
            )
        return f"{prefix}{subject}: {self.year - 1} and {self.year}"

    def units_banner(self) -> str:
        if self.kind == "opm":
            units = "Population in thousands. Margin of error in thousands or percentage points as appropriate."
            population = "Population"
        elif self.table == "b2":
            population_units = {
                2022: "Populations in thousands. ",
                2023: "Population in thousands.  ",
                2024: "Population in thousands. ",
            }[self.year]
            units = population_units + (
                "Margins of error in thousands or percentage points as appropriate."
            )
            population = "Population"
        elif self.table == "4":
            units = "Numbers in thousands. Margin of error in thousands or percentage points as appropriate."
            population = "People"
        else:
            units = (
                "Margins of error in percentage points."
                if self.year == 2022
                else "Numbers and margin of error in thousands."
            )
            population = "People"
        return (
            f"({units} {population} as of March of the following year. Information "
            "on confidentiality protection, sampling error, nonsampling error, and "
            "definitions is available at <https://www2.census.gov/programs-surveys/"
            f"cps/techdocs/cpsmar{(self.year + 1) % 100}.pdf>)"
        )


TABLES = (
    Table(280, 2022, "a1", "opm", "Table 1"),
    Table(280, 2022, "b2", "spm", "TableB-2"),
    Table(280, 2022, "b7", "spm-elements", "TableB-7"),
    Table(283, 2023, "a1", "opm", "Table 1"),
    Table(283, 2023, "b2", "spm", "TableB-2"),
    Table(283, 2023, "b7", "spm-elements", "TableB-7"),
    Table(287, 2024, "a1", "opm", "Table 1"),
    Table(287, 2024, "b2", "spm", "TableB-2"),
    Table(287, 2024, "b7", "spm-elements", "TableB-7"),
    Table(290, 2025, "1", "opm", "Table 1"),
    Table(290, 2025, "4", "spm", "Table 4"),
    Table(290, 2025, "6", "spm-elements", "Table 6"),
)


@dataclass(frozen=True)
class Measure:
    column: str
    header_row: int
    header: str
    concept: str
    label: str
    unit: str
    statistic: str = "estimate"
    scale: int = 1

    def payload(self, ordinal: int) -> dict[str, Any]:
        concept = self.concept
        label = self.label
        evidence = {}
        if self.statistic == "margin_of_error":
            concept += "_margin_of_error"
            label += " (margin of error)"
            evidence["concept_evidence_notes"] = (
                "Census publishes this margin of error at the 90 percent "
                "confidence level. Margins of error must not be added across rows."
            )
        return {
            "measure_id": concept.rsplit(".", 1)[1],
            "label": label,
            "ordinal": ordinal,
            "column": self.column,
            "source_column_id": self.column,
            "expected_column_header_row": self.header_row,
            "expected_column_header": self.header,
            "concept": concept,
            "source_concept": concept,
            "concept_relation": "source_label",
            "concept_authority": "census",
            **evidence,
            "unit": self.unit,
            "aggregation": "share" if self.unit == "percent" else "sum",
            "value_scale": self.scale,
            "expected_cell_type": "number",
            "filters": {"statistic": self.statistic},
            "source_column_dimensions": {"statistic": self.statistic},
            "constraints": [_equals("statistic", self.statistic, "Statistic")],
        }


@dataclass(frozen=True)
class Row:
    number: int
    header: str | int
    value_id: str
    label: str


def _equals(variable: str, value: str, label: str) -> dict[str, str]:
    return {"variable": variable, "operator": "==", "value": value, "label": label}


def _guards(sheet: Worksheet, expected: dict[str, str | int]) -> list[dict[str, Any]]:
    guards = []
    for address, value in expected.items():
        actual = sheet[address].value
        if actual != value or type(actual) is not type(value):
            raise ValueError(
                f"{sheet.title}!{address}: expected {value!r}, got {actual!r}"
            )
        column, row = coordinate_from_string(address)
        guards.append({"column": column, "row": row, "expected_value": value})
    return guards


def _record_sets(
    table: Table,
    sheet: Worksheet,
    *,
    suffix: str,
    rows: Iterable[Row],
    measures: tuple[Measure, ...],
    expected: dict[str, str | int],
    notes: str,
    age_band: str | None = None,
) -> list[dict[str, Any]]:
    """Emit one rectangle per observed measure combination."""
    common_guards = _guards(
        sheet,
        {"A2": table.title(), "A3": table.units_banner(), **expected},
    )
    for measure in measures:
        _guards(sheet, {f"{measure.column}{measure.header_row}": measure.header})
    groups: dict[tuple[Measure, ...], list[dict[str, Any]]] = defaultdict(list)
    is_element_table = table.kind == "spm-elements"
    dimension = ELEMENT_DIMENSION if is_element_table else "age_band"
    dimension_label = "SPM element" if is_element_table else "Age band"
    for row in rows:
        address = f"A{row.number}"
        _guards(sheet, {address: row.header})
        present = []
        for measure in measures:
            cell = sheet[f"{measure.column}{row.number}"]
            if type(cell.value) in (int, float):
                present.append(measure)
            elif cell.value != "Z" or not is_element_table:
                raise ValueError(
                    f"{sheet.title}!{cell.coordinate}: unexpected value {cell.value!r}"
                )
        if not present:
            continue
        group = groups[tuple(present)]
        group.append(
            {
                "value_id": row.value_id,
                "label": row.label,
                "ordinal": len(group),
                "row_number": row.number,
                "expected_row_header": row.header,
                "guard_cells": common_guards,
                "filters": {dimension: row.value_id},
                "constraints": [_equals(dimension, row.value_id, dimension_label)],
                "table_record_kind": (
                    "total" if row.value_id in {"all", "baseline"} else "detail"
                ),
            }
        )

    prefix = f"census_cps_asec.p60_{table.report}.table_{table.table}.{suffix}"
    sets = []
    for present, group in groups.items():
        record_set_id = prefix
        if present != measures:
            populated = "_".join(measure.statistic for measure in present)
            record_set_id = f"{prefix}.{populated}_only"
        sets.append(
            {
                "record_set_id": record_set_id,
                "record_set_spec_id": f"{record_set_id}.v1",
                "source_record_id_prefix": record_set_id,
                "sheet_name": table.sheet,
                "provenance_class": "survey_aggregate",
                "survey_instrument": "CPS ASEC",
                "period_type": "calendar_year",
                "period": table.year,
                "period_coverage": {
                    "basis": "calendar",
                    "start_date": f"{table.year}-01-01",
                    "end_date": f"{table.year}-12-31",
                    "source_period_label": str(table.year),
                    "notes": (
                        "CPS ASEC income year. The population is as of March of the "
                        f"following year ({table.year + 1}). {notes}"
                    ),
                },
                **US_GEOGRAPHY,
                "entity": "person",
                "domain": "poverty",
                "groupby_dimension": dimension,
                "shared_filters": {"age_band": age_band} if is_element_table else {},
                "shared_constraints": (
                    [_equals("age_band", age_band, "Age band")] if age_band else []
                ),
                "rows": group,
                "measures": [m.payload(i) for i, m in enumerate(present)],
            }
        )
    return sets


def _age_rows(first: int, all_label: str, age_start: int) -> tuple[Row, ...]:
    return tuple(
        Row(number, header, age, label)
        for number, header, (age, label) in zip(
            (first, age_start, age_start + 1, age_start + 2),
            (all_label, *AGE_HEADERS),
            AGE_BANDS.items(),
            strict=True,
        )
    )


def _poverty_measures(
    method: str,
    start: int,
    *,
    header_row: int,
    moe_note: int,
    population: bool,
) -> tuple[Measure, ...]:
    concept = f"census_cps_{method}"
    moe = f"Margin of error{moe_note} (±)"
    columns = iter(get_column_letter(i) for i in range(start, start + 5))
    measures = []
    if population:
        measures.append(
            Measure(
                next(columns),
                header_row - 1,
                "Total",
                f"{concept}.population",
                "Population",
                "count",
                scale=1000,
            )
        )
    for metric, label, unit, heading, scale in (
        ("people_below_poverty", "People below poverty", "count", "Number", 1000),
        ("poverty_rate", "Percent below poverty", "percent", "Percent", 1),
    ):
        measures.extend(
            (
                Measure(
                    next(columns),
                    header_row,
                    heading,
                    f"{concept}.{metric}",
                    label,
                    unit,
                    scale=scale,
                ),
                Measure(
                    next(columns),
                    header_row,
                    moe,
                    f"{concept}.{metric}",
                    label,
                    unit,
                    statistic="margin_of_error",
                    scale=scale,
                ),
            )
        )
    return tuple(measures)


def _opm(table: Table, sheet: Worksheet) -> list[dict[str, Any]]:
    year = table.year
    moe_note = 1 if year <= 2023 else 2
    expected = {
        "A4": "Characteristic",
        "B4": "20241" if year == 2025 else year - 1,
        "G4": "20241" if year == 2024 else year,
        "H5": "Below poverty",
        "A7": "PEOPLE",
        "A20": "Age",
        "A55": STAR_NOTE,
        "A56": "N Not applicable." if year == 2025 else Z_NOTE,
        f"A{56 + moe_note}": f"{moe_note} {MOE_NOTE}",
    }
    if year == 2024:
        expected["A57"] = (
            f"1 {VINTAGE_2024_NOTE} and are therefore not shown in this table. "
        )
    elif year == 2025:
        expected["A57"] = f"1 {VINTAGE_2025_NOTE}"
    else:
        wording = "because of" if year == 2022 else "due to"
        expected["A61"] = (
            f"Note: Details may not sum to totals {wording} rounding. {ROUNDING_NOTE}"
        )
    return _record_sets(
        table,
        sheet,
        suffix="people",
        rows=_age_rows(8, "....Total", 21),
        measures=_poverty_measures(
            "opm", 7, header_row=6, moe_note=moe_note, population=True
        ),
        expected=expected,
        notes="Official Poverty Measure estimates and 90% margins of error.",
    )


def _spm_history(table: Table, sheet: Worksheet) -> list[dict[str, Any]]:
    year = table.year
    moe_note, moe_row = {2022: (1, 223), 2023: (2, 236), 2024: (2, 248)}[year]
    expected = {
        "A4": "Race, Hispanic origin, and year" + ("1" if year >= 2023 else ""),
        "A7": "ALL RACES",
        f"A{moe_row}": f"{moe_note} {MOE_NOTE}",
    }
    if year == 2024:
        expected["A249"] = f"3 {VINTAGE_2024_NOTE}. "
    else:
        note_row = 235 if year == 2022 else 243
        expected[f"A{note_row}"] = (
            f"Note: Details may not sum to totals due to rounding. {ROUNDING_NOTE}"
        )
    record_sets = []
    for (age, label), column, header in zip(
        AGE_BANDS.items(),
        (2, 7, 12, 17),
        ("All People", *AGE_HEADERS[:2], "65 years and over"),
        strict=True,
    ):
        record_sets.extend(
            _record_sets(
                table,
                sheet,
                suffix=age,
                rows=(Row(8, "20243" if year == 2024 else year, age, label),),
                measures=_poverty_measures(
                    "spm", column, header_row=6, moe_note=moe_note, population=True
                ),
                expected={
                    **expected,
                    f"{get_column_letter(column)}4": header,
                    f"{get_column_letter(column + 1)}5": "Below Poverty",
                },
                notes="Supplemental Poverty Measure, all races. Margins of error use 90% confidence.",
            )
        )
    return record_sets


def _spm_current(table: Table, sheet: Worksheet) -> list[dict[str, Any]]:
    return _record_sets(
        table,
        sheet,
        suffix="people",
        rows=_age_rows(6, "............All people", 11),
        measures=_poverty_measures(
            "spm", 6, header_row=5, moe_note=2, population=False
        ),
        expected={
            "A4": "Characteristic",
            "B4": "SPM 20241",
            "F4": "SPM 2025",
            "A10": "Age",
            "A67": STAR_NOTE,
            "A68": Z_NOTE,
            "A69": f"1 {VINTAGE_2025_NOTE}",
            "A70": f"2 {MOE_NOTE}",
        },
        notes="Supplemental Poverty Measure estimates and 90% margins of error.",
    )


# Ordered row labels after removing presentation dots and the footnote suffixes
# declared below. Spelling and case are kept in the literal row guards.
EFFECT_ADDITIONS = {
    2022: (
        "Social Security",
        "Refundable tax credits",
        "SNAP3 and school lunch",
        "SNAP",
        "Housing subsidies",
        "SSI",
        "Refundable Child Tax Credit",
        "School lunch",
        "TANF/general assistance",
        "Child support received",
        "Unemployment insurance",
        "Utility assistance",
        "Energy assistance",
        "Workers' compensation",
        "WIC",
        "Broadband assistance",
    ),
    2023: (
        "Social Security",
        "Refundable tax credits",
        "SNAP",
        "Housing subsidies",
        "SSI",
        "Refundable Child Tax Credit",
        "School lunch",
        "Child support received",
        "TANF/general assistance",
        "Unemployment insurance",
        "Utility assistance",
        "Workers' compensation",
        "WIC",
        "Energy assistance",
        "Broadband assistance",
    ),
    2024: (
        "Social Security",
        "Refundable tax credits",
        "SNAP",
        "SSI",
        "Refundable Child Tax Credit",
        "Housing subsidies",
        "School lunch",
        "Child support received",
        "Unemployment insurance",
        "TANF/general assistance",
        "WIC",
        "Utility assistance",
        "Energy assistance",
        "Workers' compensation",
        "Broadband Assistance",
    ),
    2025: (
        "Social Security",
        "Refundable tax credits",
        "Earned Income Tax Credit (EITC)",
        "SNAP",
        "Child Tax Credit (refundable portion)",
        "SSI",
        "Housing subsidies",
        "School lunch",
        "Child support received",
        "TANF/general assistance",
        "Unemployment insurance",
        "Energy assistance",
        "WIC",
        "Workers' compensation",
    ),
}
EFFECT_LABEL_VARIANTS = {
    "SNAP3 and school lunch": "SNAP and school lunch",
    "Broadband Assistance": "Broadband assistance",
    "Child Tax Credit (refundable portion)": "Refundable Child Tax Credit",
}


def _element_rows(year: int, credit_note: int) -> tuple[Row, ...]:
    acronym_note = credit_note + 1
    markers = dict.fromkeys(
        ("SNAP", "SSI", "TANF/general assistance", "WIC", "FICA"), str(acronym_note)
    )
    markers["Refundable tax credits"] = str(credit_note)
    markers["Utility assistance"] = str(acronym_note + 1)
    baseline = (
        "............All people" if year <= 2023 else "Number of people in SPM poverty"
    )
    additions = EFFECT_ADDITIONS[year]
    rows = [Row(7, baseline, "baseline", "All people")]
    for start, labels in ((9, additions), (10 + len(additions), SUBTRACTION_LABELS)):
        for number, text in enumerate(labels, start=start):
            label = EFFECT_LABEL_VARIANTS.get(text, text)
            value_id = re.sub(r"[^a-z0-9]+", "_", label.lower().replace("'", "")).strip(
                "_"
            )
            rows.append(Row(number, text + markers.get(text, ""), value_id, label))
    return tuple(rows)


def _spm_elements(
    table: Table, sheet: Worksheet
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    year = table.year
    rate_effects = year == 2022
    credit_note = 3 if year == 2024 else 2
    rows = _element_rows(year, credit_note)
    baseline, *effects = rows
    end = rows[-1].number
    next_header = end + 1
    prior_year_label = "20244" if year == 2025 else str(year - 1)
    z_row = {2022: 59, 2023: 56, 2024: 56, 2025: 54}[year]
    credit_text = REFUNDABLE_CREDITS
    if rate_effects:
        credit_text = (
            "In 2022, the refundable tax credits included the Earned Income Tax "
            "Credit (EITC) and the refundable portion of the Child Tax Credit. In "
            "2021, refundable tax credits included the Earned Income Tax Credit "
            "(EITC), Child Tax Credit, and the Child and Dependent Care Credit."
        )
    expected = {
        "A4": "Element",
        "A6": "." * 28 + ("20242" if year == 2024 else str(year)),
        "A8": "ADDITIONS" if year <= 2023 else "Effect of Additions",
        f"A{9 + len(EFFECT_ADDITIONS[year])}": (
            "SUBTRACTIONS" if year <= 2023 else "Effect of Subtractions"
        ),
        f"A{next_header}": "Element",
        f"A{next_header + 2}": "." * 28 + prior_year_label,
        f"A{z_row}": Z_NOTE,
        f"A{z_row + 1}": f"1 {MOE_NOTE}",
        f"A{z_row + credit_note}": f"{credit_note} {credit_text}",
        f"A{z_row + credit_note + 1}": f"{credit_note + 1} {PROGRAM_ACRONYMS}",
    }
    if year == 2024:
        expected[f"A{z_row + 2}"] = (
            f"2 {VINTAGE_2024_NOTE} and are therefore not shown in this table. "
        )
    if year == 2025:
        expected[f"A{z_row + 4}"] = f"4 {VINTAGE_2025_NOTE}"
        expected["A59"] = (
            "Note: Details may not sum to totals due to rounding. Estimates are not "
            "mutually exclusive, so the components of refundable tax credits, other "
            "cash benefits, and other noncash benefits will not sum to the combined "
            "estimate shown in this table. "
        )
    else:
        utility = (
            "Utility Assistance includes the Affordable Connectivity Program and "
            "other energy noncash benefits."
            if rate_effects
            else UTILITY_ASSISTANCE
        )
        expected[f"A{z_row + credit_note + 2}"] = f"{credit_note + 2} {utility}"
        if year in (2022, 2023):
            rounding_row = 66 if rate_effects else 61
            expected[f"A{rounding_row}"] = (
                f"Note: Details may not sum to totals due to rounding. {ROUNDING_NOTE}"
            )

    if rate_effects:
        concept = "census_cps_spm.element_effect_rate"
        label = "Effect on SPM poverty rate"
        baseline_concept = "census_cps_spm.poverty_rate"
        baseline_label = "Percent below poverty"
        heading, unit, scale = "Estimate", "percent", 1
        notes = "Element effects are percentage points."
        baseline_notes = "Baseline SPM poverty rates are percentages."
    else:
        concept = "census_cps_spm.element_effect"
        label = "Effect on number of people in SPM poverty"
        baseline_concept = "census_cps_spm.people_below_poverty"
        baseline_label = "People below poverty"
        heading, unit, scale = "Number", "count", 1000
        notes = "Element effects are published in thousands of people."
        baseline_notes = (
            "Baseline SPM poverty counts are published in thousands of people."
        )
    notes += (
        " Element effects retain the publisher's signs. The Z marker means "
        "rounds to zero and supplies no fact."
    )
    shared_notes = " Margins of error use 90% confidence."
    if year == 2025:
        table_note = str(sheet["A59"].value).strip()
        shared_notes += f" {REFUNDABLE_CHILD_TAX_CREDIT_LABEL_NOTE} {table_note}"

    record_sets = []
    for age, column, header in zip(
        AGE_BANDS, (2, 4, 6, 8), ("All people", *AGE_HEADERS), strict=True
    ):
        estimate = get_column_letter(column)
        moe = get_column_letter(column + 1)
        measures = (
            Measure(estimate, 5, heading, concept, label, unit, scale=scale),
            Measure(
                moe,
                5,
                "Margin of error1 (±)",
                concept,
                label,
                unit,
                statistic="margin_of_error",
                scale=scale,
            ),
        )
        age_guards = {**expected, f"{estimate}4": header}
        record_sets.extend(
            _record_sets(
                table,
                sheet,
                suffix=age,
                rows=effects,
                measures=measures,
                expected=age_guards,
                notes=notes + shared_notes,
                age_band=age,
            )
        )
        record_sets.extend(
            _record_sets(
                table,
                sheet,
                suffix=f"{age}.baseline",
                rows=(baseline,),
                measures=tuple(
                    replace(measure, concept=baseline_concept, label=baseline_label)
                    for measure in measures
                ),
                expected=age_guards,
                notes=baseline_notes + shared_notes,
                age_band=age,
            )
        )
    return record_sets, {row.value_id: row.label for row in rows}


def build_census_p60_package(root: Path, *, table: Table) -> dict[str, Any]:
    """Map a registered P60 workbook to one income year's published cells."""
    data_dir = root / "db" / table.resource_directory
    with (data_dir / table.manifest).open(encoding="utf-8") as stream:
        manifest = safe_load_yaml(stream)
    artifact = manifest["files"][table.year]
    workbook = load_workbook(data_dir / artifact["filename"], data_only=True)
    dimension_labels = {"age_band": "Age band", "statistic": "Statistic"}
    value_labels = {"age_band": AGE_BANDS, "statistic": STATISTICS}
    try:
        sheet = workbook[table.sheet]
        if table.kind == "opm":
            record_sets = _opm(table, sheet)
        elif table.table == "b2":
            record_sets = _spm_history(table, sheet)
        elif table.table == "4":
            record_sets = _spm_current(table, sheet)
        else:
            record_sets, elements = _spm_elements(table, sheet)
            dimension_labels[ELEMENT_DIMENSION] = "SPM element"
            value_labels[ELEMENT_DIMENSION] = elements
    finally:
        workbook.close()

    title = table.title().replace("\n", " ")
    package = {
        "schema_version": schema_id("source_package"),
        "package_id": table.alias,
        "label": f"Census P60-{table.report} {title}",
        "fixture": False,
        "generated_by": GENERATED_BY,
        "dimension_labels": dimension_labels,
        "dimension_value_labels": value_labels,
        "artifact": {
            "source_name": manifest["source_id"],
            "source_table": f"P60-{table.report} {title}",
            "resource_package": "db",
            "resource_directory": table.resource_directory,
            "manifest": table.manifest,
            "vintage": f"p60_{table.report}",
            "extracted_at": str(artifact["fetched_at"])[:10],
            "extraction_method": (
                f"Full xlsx_used_range parse of sheet {table.sheet!r}; guarded "
                f"cell selection for the {table.year} CPS ASEC income year."
            ),
            "parser": "xlsx_used_range",
            "artifact_year": table.year,
            "sheet_name": table.sheet,
            "sheets": [table.sheet],
        },
        "record_sets": record_sets,
    }
    if table.table == "6":
        package["notes"] = REFUNDABLE_CHILD_TAX_CREDIT_LABEL_NOTE
    return package


CENSUS_P60_BUILDERS = {
    table.alias: (
        Path("packages") / table.package_path / "source_package.yaml",
        partial(build_census_p60_package, table=table),
    )
    for table in TABLES
}
