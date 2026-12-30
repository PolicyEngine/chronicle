"""Generate ACS 2024 1-year household packages from pinned publisher API bytes.

Also generates national and state B09021, B11007, B12002, owner costs and income by type.
Run ``python -m chronicle.sources.census_acs1_household_type [--check]``. It
declares every estimate and margin-of-error cell of B11001 (household type,
including living alone), B11003 (family type by presence and age of own
children under 18) and B19001 (household income in the past 12 months) for the
United States, and for each state, DC and Puerto Rico, and those of B11001 and
B19001 for each congressional district of the 119th Congress, DC's delegate
district and Puerto Rico's resident commissioner district, from the Census
Bureau's API responses as fetched. It never fetches, sums, imputes, reconciles,
or aligns values to a consumer year.

B11001 and B11003 name household types with the ``household_type`` values the
ACS 5-year county package uses for B11001 (``all``, ``family``, ``nonfamily``),
so a consumer reads one vocabulary across them. B11003's universe is families,
one per family household, so its total is ``household_type`` ``family`` and its
family types are the B11001 family-household types. B19001 takes the county
package's ``income_range`` values and ``household_income`` bounds for the same
sixteen brackets (chronicle#447).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from openpyxl.utils import get_column_letter
import yaml

from chronicle.dimension_labels import canonical_value_label
from chronicle.epoch import schema_id
from chronicle.sources import census_acs1_age_marital_living as demographic
from chronicle.sources import census_acs1_income_types as income
from chronicle.sources import census_acs1_owner_costs as owner
from chronicle.sources.census_acs5_county import INCOME_BRACKETS
from chronicle.yaml_io import safe_load

ROOT = Path(__file__).resolve().parents[2]
YEAR = 2024
TABLES = ("B11001", "B11003", "B19001")
LABEL_TABLES = (*demographic.COUNTS, *owner.COUNTS, *income.COUNTS)
ALL_TABLES = (*TABLES, *LABEL_TABLES)
GEOGRAPHIES = ("national", "state", "district")
#: The geographies each table is packaged at.
TABLE_GEOGRAPHIES = {
    **dict.fromkeys(LABEL_TABLES, ("national", "state")),
    "B11001": ("national", "state", "district"),
    "B11003": ("national", "state"),
    "B19001": ("national", "state", "district"),
}
GENERATED_BY = "python -m chronicle.sources.census_acs1_household_type"
DISTRICT_OF_COLUMBIA_FIPS = "11"
PUERTO_RICO_FIPS = "72"
#: The 50 states' FIPS codes.
STATE_FIPS = frozenset(
    (
        "01", "02", "04", "05", "06", "08", "09", "10", "12", "13",
        "15", "16", "17", "18", "19", "20", "21", "22", "23", "24",
        "25", "26", "27", "28", "29", "30", "31", "32", "33", "34",
        "35", "36", "37", "38", "39", "40", "41", "42", "44", "45",
        "46", "47", "48", "49", "50", "51", "53", "54", "55", "56",
    )
)  # fmt: skip
#: The state rows the ACS 1-year state endpoint returns: the 50 states, DC and
#: Puerto Rico.
STATE_ROW_FIPS = STATE_FIPS | {DISTRICT_OF_COLUMBIA_FIPS, PUERTO_RICO_FIPS}
STATE_ROW_COUNT = len(STATE_ROW_FIPS)
#: The congressional district rows the ACS 1-year district endpoint returns:
#: the 435 districts of the 119th Congress, DC's delegate district and Puerto
#: Rico's resident commissioner district (code 98 for both).
DISTRICT_ROW_COUNT = 437
NON_VOTING_DISTRICT = "98"
AT_LARGE_DISTRICT = "00"
DISTRICT_VINTAGE = "119th_congress"
#: Each geography's API column, record-set dimension and wording.
GEOGRAPHY_KEYS = {
    "national": "us",
    "state": "state",
    "district": "congressional district",
}
GEOGRAPHY_DIMENSIONS = {
    "national": ("census_acs.nation", "Nation"),
    "state": ("census_acs.state", "State"),
    "district": ("census_acs.congressional_district", "Congressional district"),
}
GEOGRAPHY_WORDING = {
    "national": "national",
    "state": "state",
    "district": "congressional district",
}

TABLE_METADATA = {
    "B11001": (
        "Household type (including living alone)",
        "household",
        "household_type",
        "household_count",
    ),
    "B11003": (
        "Family type by presence and age of own children under 18 years",
        "household",
        "family_type",
        "family_count",
    ),
    "B19001": (
        "Household income in the past 12 months (in 2024 inflation-adjusted dollars)",
        "household",
        "household_income",
        "household_count",
    ),
}
#: What each table's categories describe, for the record set's period notes.
TABLE_PERIOD_NOTES = {
    "B11001": "Household and family type describe the household at the interview",
    "B11003": "Household and family type describe the household at the interview",
    "B19001": "Household income refers to the past 12 months at the interview, "
    "in 2024 inflation-adjusted dollars",
}

#: Each ``household_type`` value with the wording the ACS 5-year county
#: package gives it, where that package emits it, and Census's otherwise.
HOUSEHOLD_TYPE_LABELS = {
    "all": "Total",
    "family": "Family households",
    "married_couple_family": "Married-couple family",
    "other_family": "Other family",
    "male_householder_no_spouse": "Male householder, no spouse present",
    "female_householder_no_spouse": "Female householder, no spouse present",
    "nonfamily": "Nonfamily households",
    "householder_living_alone": "Householder living alone",
    "householder_not_living_alone": "Householder not living alone",
}
OWN_CHILDREN_LABELS = {
    "all": "All families",
    "with_own_children_under_18": "With own children of the householder under 18 years",
    "own_children_under_6_only": "Under 6 years only",
    "own_children_under_6_and_6_to_17": "Under 6 years and 6 to 17 years",
    "own_children_6_to_17_only": "6 to 17 years only",
    "no_own_children_under_18": "No own children of the householder under 18 years",
}
#: What a numeric limit adds to its variable's name among a column's dimensions.
#: An exact amount is the variable's own value.
BOUND_SUFFIXES = {
    ">=": "_lower_bound",
    ">": "_lower_bound_exclusive",
    "<": "_upper_bound",
    "==": "",
}
DIMENSION_LABELS = {
    **demographic.DIMENSIONS,
    **owner.DIMENSIONS,
    **income.DIMENSIONS,
    "household_type": "Household type",
    "own_children": "Own children of the householder under 18",
    "income_range": "Income range",
}
#: Bounded dimensions: their categories are constraints on the bounded
#: variable, not equality constraints on the category.
INCOME_RANGE_VARIABLE = "household_income"
INCOME_RANGE_BOUND_LABEL = "Household income in 2024 dollars"


def income_range_categories() -> list[tuple[int, str, str, int | None, int | None]]:
    """B19001's cells: (variable index, income_range, Census label, lower, upper).

    The value ids and labels are the ACS 5-year county package's for the same
    variables, and the bounds are its ``INCOME_BRACKETS``: lower inclusive,
    upper exclusive, the first bracket unbounded below.
    """
    categories: list[tuple[int, str, str, int | None, int | None]] = [
        (1, "all", "Total", None, None)
    ]
    for index, (lower, upper) in enumerate(INCOME_BRACKETS, start=2):
        if lower is None:
            value_id, label = "under_10000", "Less than $10,000"
        elif upper is None:
            value_id, label = "200000_plus", "$200,000 or more"
        else:
            value_id = f"{lower}_to_{upper - 1}"
            label = f"${lower:,} to ${upper - 1:,}"
        categories.append((index, value_id, label, lower, upper))
    return categories


#: B11001 cells in publisher order: (variable index, household_type).
B11001_CELLS = (
    (1, "all"),
    (2, "family"),
    (3, "married_couple_family"),
    (4, "other_family"),
    (5, "male_householder_no_spouse"),
    (6, "female_householder_no_spouse"),
    (7, "nonfamily"),
    (8, "householder_living_alone"),
    (9, "householder_not_living_alone"),
)
#: B11003 cells in publisher order: (variable index, household_type, own_children).
B11003_CELLS = (
    (1, "family", "all"),
    (2, "married_couple_family", "all"),
    (3, "married_couple_family", "with_own_children_under_18"),
    (4, "married_couple_family", "own_children_under_6_only"),
    (5, "married_couple_family", "own_children_under_6_and_6_to_17"),
    (6, "married_couple_family", "own_children_6_to_17_only"),
    (7, "married_couple_family", "no_own_children_under_18"),
    (8, "other_family", "all"),
    (9, "male_householder_no_spouse", "all"),
    (10, "male_householder_no_spouse", "with_own_children_under_18"),
    (11, "male_householder_no_spouse", "own_children_under_6_only"),
    (12, "male_householder_no_spouse", "own_children_under_6_and_6_to_17"),
    (13, "male_householder_no_spouse", "own_children_6_to_17_only"),
    (14, "male_householder_no_spouse", "no_own_children_under_18"),
    (15, "female_householder_no_spouse", "all"),
    (16, "female_householder_no_spouse", "with_own_children_under_18"),
    (17, "female_householder_no_spouse", "own_children_under_6_only"),
    (18, "female_householder_no_spouse", "own_children_under_6_and_6_to_17"),
    (19, "female_householder_no_spouse", "own_children_6_to_17_only"),
    (20, "female_householder_no_spouse", "no_own_children_under_18"),
)


def cells(table: str) -> list[tuple[int, dict[str, str], str]]:
    """Each publisher cell's variable index, category filters and label."""
    if table == "B11001":
        return [
            (index, {"household_type": value}, HOUSEHOLD_TYPE_LABELS[value])
            for index, value in B11001_CELLS
        ]
    if table == "B11003":
        result = []
        for index, household_type, own_children in B11003_CELLS:
            label = HOUSEHOLD_TYPE_LABELS[household_type]
            if own_children != "all":
                label = f"{label}: {OWN_CHILDREN_LABELS[own_children]}"
            result.append(
                (
                    index,
                    {"household_type": household_type, "own_children": own_children},
                    label,
                )
            )
        return result
    if table == "B19001":
        return [
            (index, {"income_range": value}, label)
            for index, value, label, _lower, _upper in income_range_categories()
        ]
    raise ValueError(f"Unsupported ACS household table: {table}")


def _income_bounds(index: int) -> tuple[int | None, int | None]:
    """A B19001 cell's household income bounds; (None, None) for the total."""
    for cell, _value, _label, lower, upper in income_range_categories():
        if cell == index:
            return lower, upper
    raise ValueError(f"Unknown B19001 cell: {index}")


def _measure(
    table: str,
    index: int,
    categories: dict[str, str],
    label: str,
    suffix: str,
    columns: dict[str, str],
    title: str,
    concept: str,
) -> dict[str, Any]:
    variable = f"{table}_{index:03d}{suffix}"
    is_moe = suffix == "M"
    statistic = "margin_of_error" if is_moe else "estimate"
    filters: dict[str, str] = {"statistic": statistic, **categories}
    constraints = [
        {
            "variable": "statistic",
            "operator": "==",
            "value": statistic,
            "label": "Statistic",
        }
    ]
    for dimension, value in categories.items():
        if value != "all" and dimension != "income_range":
            constraints.append(
                {
                    "variable": dimension,
                    "operator": "==",
                    "value": value,
                    "label": DIMENSION_LABELS[dimension],
                }
            )
    # In a wide publisher table the categories and numeric bounds belong to
    # the guarded variable column, rather than to the geography row.
    column_dimensions: dict[str, Any] = dict(filters)
    bounds = []
    if table == "B19001":
        # As the ACS 5-year county package declares the same brackets: bounds
        # on household income, not an equality on the income_range value.
        lower, upper = _income_bounds(index)
        for operator, bound in ((">=", lower), ("<", upper)):
            bounds.append(
                (
                    INCOME_RANGE_VARIABLE,
                    operator,
                    bound,
                    "USD",
                    INCOME_RANGE_BOUND_LABEL,
                )
            )
    elif table in owner.COUNTS:
        for field, operator, bound in owner.bounds(table, categories):
            bounds.append(
                (field, operator, bound, "USD", field.replace("_", " ").capitalize())
            )
    elif table in demographic.COUNTS:
        for field, lower, upper in demographic.bounds(table, categories):
            unit = "years" if field == "age" else "count"
            for operator, bound in ((">=", lower), ("<", upper)):
                bounds.append(
                    (field, operator, bound, unit, field.replace("_", " ").capitalize())
                )
    for field, operator, bound, unit, bound_label in bounds:
        if bound is not None:
            constraints.append(
                {
                    "variable": field,
                    "operator": operator,
                    "value": bound,
                    "unit": unit,
                    "label": bound_label,
                }
            )
            column_dimensions[f"{field}{BOUND_SUFFIXES[operator]}"] = bound
    return {
        "measure_id": variable,
        "label": f"{label}: {'Margin of error' if is_moe else 'Estimate'}",
        "ordinal": (index - 1) * 2 + int(is_moe),
        "column": columns[variable],
        "source_column_id": variable,
        "source_column_dimensions": column_dimensions,
        "expected_column_header_row": 1,
        "expected_column_header": variable,
        "concept": f"census_acs.{concept}{'_margin_of_error' if is_moe else ''}",
        "source_concept": f"{title}: {label} ({statistic})",
        "concept_relation": "source_label",
        "concept_evidence_url": (
            f"https://api.census.gov/data/{YEAR}/acs/acs1/groups/{table}.html"
        ),
        "concept_evidence_notes": (
            "Publisher margin of error at the ACS 90% confidence level. "
            "Each MOE selects one publisher cell with scale 1; "
            "MOEs must not be added across categories or geographies."
            if is_moe
            else "Publisher estimate, without period alignment or adjustment."
        ),
        "unit": "USD" if table == "B25090" or table in income.AGGREGATES else "count",
        # The fact format requires an aggregation method. Chronicle uses "sum"
        # to label counts and dollar totals, never to combine these
        # single-cell MOEs.
        "aggregation": "sum",
        "expected_cell_type": "number",
        "filters": filters,
        "constraints": constraints,
    }


def directory(table: str, geography: str) -> str:
    """The package's directory name under db/data/census and packages/census."""
    return f"acs1_{table.lower()}_{geography}_{YEAR}"


def package_id(table: str, geography: str) -> str:
    """The package's stable id."""
    return f"census-acs1-{table.lower()}-{geography}-{YEAR}"


def _geography_key(geography: str) -> str:
    return GEOGRAPHY_KEYS[geography]


def _expected_geo_id(geography: str, source: dict[str, Any]) -> str:
    if geography == "national":
        return "0100000US"
    if geography == "district":
        return f"5001900US{source['state']}{source['congressional district']}"
    return f"0400000US{source['state']}"


def _check_district_rows(table: str, source_rows: list[dict[str, Any]]) -> None:
    """The district rows are the 119th Congress plan, DC and Puerto Rico, once each.

    Each of the 50 states has either one at-large row (code 00) or districts
    numbered 01 to n without a gap; DC and Puerto Rico have one row each with
    code 98. The plan's apportionment is not restated here: the tests compare
    the GEO_IDs with the ACS S0101 and S2201 district packages.
    """
    if len(source_rows) != DISTRICT_ROW_COUNT:
        raise ValueError(
            f"Expected {DISTRICT_ROW_COUNT} congressional district rows (435 "
            "districts, DC and Puerto Rico) in "
            f"{table}; got {len(source_rows)}"
        )
    codes: dict[str, list[str]] = {}
    for source in source_rows:
        codes.setdefault(source["state"], []).append(source["congressional district"])
    if set(codes) != STATE_ROW_FIPS:
        raise ValueError(
            f"District rows of {table} do not cover the 50 states, DC and Puerto "
            f"Rico once each: missing {sorted(STATE_ROW_FIPS - set(codes))}, "
            f"unexpected {sorted(set(codes) - STATE_ROW_FIPS)}"
        )
    for state, state_codes in codes.items():
        state_codes = sorted(state_codes)
        if state in (DISTRICT_OF_COLUMBIA_FIPS, PUERTO_RICO_FIPS):
            expected = [NON_VOTING_DISTRICT]
        elif state_codes == [AT_LARGE_DISTRICT]:
            expected = [AT_LARGE_DISTRICT]
        else:
            expected = [f"{number:02d}" for number in range(1, len(state_codes) + 1)]
        if state_codes != expected:
            raise ValueError(
                f"Unexpected district codes for state {state} in {table}: {state_codes}"
            )


def build_package(table: str, geography: str, root: Path = ROOT) -> dict[str, Any]:
    """Declare every numeric E/M cell of one table at one geography level."""
    if table not in ALL_TABLES:
        raise ValueError(f"Unsupported ACS household table: {table}")
    if geography not in TABLE_GEOGRAPHIES[table]:
        raise ValueError(f"Unsupported ACS geography for {table}: {geography}")
    data_dir = root / "db/data/census" / directory(table, geography)
    manifest = safe_load((data_dir / "manifest.yaml").read_text())
    artifact = manifest["files"][YEAR]
    content = (data_dir / artifact["filename"]).read_bytes()
    if hashlib.sha256(content).hexdigest() != artifact["sha256"]:
        raise ValueError(f"Publisher SHA-256 mismatch for {table} {geography}")
    if len(content) != artifact["size_bytes"]:
        raise ValueError(f"Publisher size mismatch for {table} {geography}")
    raw_table = json.loads(content)
    raw_header = raw_table[0]
    # get=NAME,group(...) repeats NAME. The row parser keeps its first column
    # position and the last identical value; guard that equivalence explicitly.
    header = list(dict.fromkeys(raw_header))
    columns = {name: get_column_letter(i) for i, name in enumerate(header, start=1)}
    extra_labels = {}
    if table in LABEL_TABLES:
        title, table_cells, extra_labels = demographic.lines(root, table)
        notes = f"Universe: {next(iter(extra_labels['acs_universe'].values()))}"
    if table in income.COUNTS:
        entity = "household"
        name = income.INCOME[table]
        domain = f"household_{name}"
        concept = (
            f"aggregate_{domain}" if table in income.AGGREGATES else "household_count"
        )
        notes += ". " + income.notes(table)
    elif table in owner.COUNTS:
        entity = "dwelling"
        domain = "housing"
        concept = (
            "aggregate_real_estate_taxes_paid"
            if table == "B25090"
            else "housing_unit_count"
        )
        if table in owner.NOTES:
            notes += ". " + owner.NOTES[table]
    elif table in demographic.COUNTS:
        entity = "household" if table == "B11007" else "person"
        concept = f"{entity}_count"
        domain = {
            "B09021": "living_arrangement",
            "B11007": "household_type",
            "B12002": "marital_status",
        }[table]
    else:
        title, entity, domain, concept = TABLE_METADATA[table]
        notes = TABLE_PERIOD_NOTES[table]
        table_cells = cells(table)
    variables = [
        f"{table}_{index:03d}{suffix}"
        for index, _, _ in table_cells
        for suffix in ("E", "M")
    ]
    required = {"GEO_ID", "NAME", _geography_key(geography)}
    required.update(variables)
    required.update(variable + "A" for variable in variables)
    missing = required - set(header)
    extra = {
        name for name in header if re.fullmatch(rf"{table}_[0-9]{{3}}[EM]", name)
    } - set(variables)
    if missing or extra:
        raise ValueError(
            f"Unexpected source columns in {table}: "
            f"missing={sorted(missing)}, extra={sorted(extra)}"
        )
    # The label-driven tables also refuse any other or repeated column.
    if table in LABEL_TABLES and sorted(raw_header) != sorted([*required, "NAME"]):
        raise ValueError(f"Unexpected source columns in {table}")
    measures = [
        _measure(table, index, categories, label, suffix, columns, title, concept)
        for index, categories, label in table_cells
        for suffix in ("E", "M")
    ]

    source_rows = []
    for raw_row in raw_table[1:]:
        if len(raw_row) != len(raw_header):
            raise ValueError(f"Ragged source row in {table}")
        source = dict(zip(raw_header, raw_row, strict=True))
        if any(
            source[name] != value
            for name, value in zip(raw_header, raw_row, strict=True)
        ):
            raise ValueError(f"Conflicting duplicate source columns in {table}")
        if source["GEO_ID"] != _expected_geo_id(geography, source):
            raise ValueError(
                f"GEO_ID does not match its geography in {table}: {source['GEO_ID']}"
            )
        source_rows.append(source)
    source_rows.sort(key=lambda row: row["GEO_ID"])
    geo_ids = [row["GEO_ID"] for row in source_rows]
    if len(geo_ids) != len(set(geo_ids)):
        raise ValueError(f"Duplicate geography rows in {table} {geography}")
    if geography == "national" and geo_ids != ["0100000US"]:
        raise ValueError(f"Expected one United States row in {table}")
    if geography == "state":
        expected = {f"0400000US{fips}" for fips in STATE_ROW_FIPS}
        if set(geo_ids) != expected:
            raise ValueError(
                f"Expected {STATE_ROW_COUNT} state rows (50 states, DC and Puerto "
                f"Rico) in {table}; missing {sorted(expected - set(geo_ids))}, "
                f"unexpected {sorted(set(geo_ids) - expected)}"
            )
    if geography == "district":
        _check_district_rows(table, source_rows)

    rows = []
    level = {
        "national": "country",
        "state": "state",
        "district": "congressional_district",
    }[geography]
    for ordinal, source in enumerate(source_rows):
        for variable in variables:
            raw = source[variable]
            annotation = source[variable + "A"]
            # These tables publish every cell for the nation, the states and
            # the congressional districts. A future vintage's suppression code
            # or annotation must be added here on purpose, so an unknown
            # encoding fails closed.
            if raw is None or int(raw) < 0 or annotation is not None:
                raise ValueError(
                    f"Unknown suppression in {table} {source['GEO_ID']}: "
                    f"{variable}={raw!r} annotation={annotation!r}"
                )
        if geography == "national":
            value_id = "us"
        elif geography == "district":
            value_id = source["state"] + source["congressional district"]
        else:
            value_id = source["state"]
        rows.append(
            {
                "value_id": value_id,
                "label": source["NAME"],
                "ordinal": ordinal,
                "row_number": ordinal + 2,
                "geography_id": source["GEO_ID"],
                "geography_level": level,
                "geography_name": source["NAME"],
                "geography_vintage": (
                    DISTRICT_VINTAGE if geography == "district" else str(YEAR)
                ),
                "expected_row_header_column": columns["NAME"],
                "expected_row_header": source["NAME"],
                "guard_cells": [
                    {
                        "column": columns["GEO_ID"],
                        "expected_value": source["GEO_ID"],
                        "label": "GEO_ID",
                    }
                ],
                "table_record_kind": "total",
            }
        )

    groupby, groupby_label = GEOGRAPHY_DIMENSIONS[geography]
    record_set_id = f"census_acs.acs1_{YEAR}.{table.lower()}.{geography}"
    period_notes = (
        f"Single-year estimate from interviews throughout {YEAR}. "
        f"{notes}; "
        "Puerto Rico's estimate is separate from the United States total."
    )
    if geography == "district":
        period_notes += (
            f" Districts are those of the 119th Congress, as {YEAR} ACS tabulates."
        )
    record_set = {
        "record_set_id": record_set_id,
        "provenance_class": "survey_aggregate",
        "survey_instrument": "ACS 1-year",
        "record_set_spec_id": f"census_acs.acs1.{table.lower()}.{geography}.v1",
        "source_record_id_prefix": record_set_id,
        "sheet_name": "api_response",
        "period_type": "calendar_year",
        "period": YEAR,
        "period_coverage": {
            "start_date": f"{YEAR}-01-01",
            "end_date": f"{YEAR}-12-31",
            "basis": "survey_reference",
            "source_period_label": f"{YEAR} ACS 1-year",
            "notes": period_notes,
        },
        "geography_id": "0100000US",
        "geography_level": "country",
        "geography_name": "United States",
        "geography_vintage": str(YEAR),
        "entity": entity,
        "domain": domain,
        "groupby_dimension": groupby,
        "rows": rows,
        "measures": measures,
    }
    dimensions = {
        groupby: groupby_label,
        "statistic": "Statistic",
    }
    values: dict[str, dict[str, str]] = {
        "statistic": {"estimate": "Estimate", "margin_of_error": "Margin of error"}
    }
    category_labels = {
        "household_type": HOUSEHOLD_TYPE_LABELS,
        "own_children": OWN_CHILDREN_LABELS,
        "income_range": {
            value: label
            for _index, value, label, _lower, _upper in income_range_categories()
        },
    }
    category_labels.update(extra_labels)
    for _index, categories, _label in table_cells:
        for dimension, value in categories.items():
            dimensions[dimension] = DIMENSION_LABELS[dimension]
            # A value Chronicle's label register lists is declared with the
            # register's label (chronicle#376); Census's own text stays in the
            # measure labels and the source cells.
            values.setdefault(dimension, {})[value] = (
                canonical_value_label(dimension, value)
                or category_labels[dimension][value]
            )
    scope = {
        "national": "the United States row",
        "state": "all 52 rows (50 states, DC and Puerto Rico)",
        "district": f"all {DISTRICT_ROW_COUNT} rows (the 435 districts of the 119th "
        "Congress, DC's delegate district and Puerto Rico's resident commissioner "
        "district)",
    }[geography]
    payload = {
        "schema_version": schema_id("source_package"),
        "package_id": package_id(table, geography),
        "label": f"Census ACS {YEAR} 1-year {GEOGRAPHY_WORDING[geography]} {table}: "
        f"{title}",
        "generated_by": GENERATED_BY,
        "dimension_labels": dimensions,
        "dimension_value_labels": values,
        "source_geography_count": len(source_rows),
        "artifact": {
            "source_name": "census_acs",
            "source_table": f"ACS {YEAR} 1-year {table}: {title}",
            "resource_package": "db",
            "resource_directory": f"data/census/{directory(table, geography)}",
            "manifest": "manifest.yaml",
            "vintage": f"acs_1_year_{YEAR}",
            # The day the publisher bytes were fetched, from the manifest.
            "extracted_at": str(artifact["fetched_at"]),
            "extraction_method": "Full publisher JSON row parse with guarded E/M source "
            f"cells; {scope} retained; the generator fails on any suppression code "
            "or annotation instead of emitting it",
            "parser": "json_table_full_rows",
            "sheet_name": "api_response",
            "selected_rows": [{"GEO_ID": row["GEO_ID"]} for row in source_rows],
        },
        "record_sets": [record_set],
    }
    if table == "B19001":
        # The ACS 5-year county package states the same brackets this way.
        payload["income_brackets"] = [
            {
                "variable_id": f"B19001_{index:03d}E",
                "lower_bound": lower,
                "upper_bound": upper,
                "lower_inclusive": lower is not None,
                "upper_inclusive": False,
                "unit": "USD",
                "dollar_year": YEAR,
            }
            for index, _value, _label, lower, upper in income_range_categories()
            if index != 1
        ]
    return payload


def render_package(table: str, geography: str, root: Path = ROOT) -> str:
    """Render the deterministic declarative package with explicit YAML."""

    class Dumper(yaml.SafeDumper):
        def ignore_aliases(self, data):
            return True

    return f"# Generated by {GENERATED_BY}.\n" + yaml.dump(
        build_package(table, geography, root),
        Dumper=Dumper,
        sort_keys=False,
        width=88,
        allow_unicode=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--table", choices=ALL_TABLES, action="append")
    parser.add_argument("--geography", choices=GEOGRAPHIES, action="append")
    args = parser.parse_args()
    stale = []
    for table in args.table or ALL_TABLES:
        for geography in args.geography or GEOGRAPHIES:
            if geography not in TABLE_GEOGRAPHIES[table]:
                continue
            output = (
                ROOT
                / "packages/census"
                / directory(table, geography)
                / "source_package.yaml"
            )
            rendered = render_package(table, geography)
            if args.check:
                if not output.exists() or output.read_text() != rendered:
                    stale.append(str(output.relative_to(ROOT)))
            else:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(rendered, encoding="utf-8", newline="\n")
            print(f"{table} {geography}: {'checked' if args.check else 'generated'}")
    if stale:
        parser.exit(1, f"Stale generated packages: {', '.join(stale)}\n")


if __name__ == "__main__":
    main()
