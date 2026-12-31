"""Interpret the Census line hierarchy for 2024 ACS detailed tables."""

import csv
import re
from pathlib import Path

from chronicle.sources import census_acs1_income_types as income
from chronicle.sources import census_acs1_owner_costs as owner
from chronicle.sources import census_acs1_utilities_heating as utilities

COUNTS = {"B09021": 28, "B11007": 11, "B12002": 187}
DIMENSIONS = {
    "acs_universe": "ACS universe",
    "acs_line_kind": "ACS line kind",
    "sex": "Sex",
    "marital_status": "Marital status",
    "spouse_presence": "Spouse presence",
    "spouse_absence_type": "Spouse absence type",
    "living_arrangement": "Living arrangement",
    "people_65_plus": "Presence of people 65 years and over",
    "household_type": "Household type",
    "household_size_band": "Household size",
    "acs_age_band": "Age band",
}
MARITAL = {
    "Male": ("sex", "male"),
    "Female": ("sex", "female"),
    "Never married": ("marital_status", "never_married"),
    "Now married": ("marital_status", "now_married"),
    "Widowed": ("marital_status", "widowed"),
    "Divorced": ("marital_status", "divorced"),
    "Married, spouse present": ("spouse_presence", "present"),
    "Married, spouse absent": ("spouse_presence", "absent"),
    "Separated": ("spouse_absence_type", "separated"),
    "Other": ("spouse_absence_type", "other"),
}
HOUSEHOLD = {
    "Households with one or more people 65 years and over": (
        "people_65_plus",
        "present",
    ),
    "Households with no people 65 years and over": ("people_65_plus", "absent"),
    "1-person household": ("household_size_band", "one"),
    "1-person households": ("household_size_band", "one"),
    "2-or-more-person household": ("household_size_band", "two_or_more"),
    "Family households": ("household_type", "family"),
    "Nonfamily households": ("household_type", "nonfamily"),
}
AGE = re.compile(r"(\d+)(?: (?:to|and) (\d+) years| years and over)")


def category(table: str, label: str) -> tuple[str, str]:
    if AGE.fullmatch(label):
        return "acs_age_band", label.replace(" ", "_")
    if table == "B09021":
        return "living_arrangement", label.lower().replace(" ", "_")
    return (HOUSEHOLD if table == "B11007" else MARITAL)[label]


def lines(root: Path, table: str):
    """Walk the indentation stack, retaining every ancestor of each line."""
    housing = table in owner.COUNTS
    family = "owner_costs" if housing else "age_marital_living"
    counts = owner.COUNTS if housing else COUNTS
    if table in utilities.COUNTS:
        family = "utilities_and_heating"
    if table in income.COUNTS:
        family, counts = "income_types", income.COUNTS
    path = root / f"db/data/census/acs1_{family}_2024/table_labels.txt"
    with path.open(encoding="utf-8") as file:
        rows = [
            r for r in csv.DictReader(file, delimiter="|") if r["Table ID"] == table
        ]
    if len(rows) != counts[table]:
        raise ValueError(f"Unexpected label count for {table}")
    cells = []
    labels = {}
    stack = []
    for index, row in enumerate(rows, 1):
        depth = int(row["Indent"])
        if depth > len(stack) or row["Unique ID"] != f"{table}_{index:03d}":
            raise ValueError(f"Invalid label hierarchy at {row['Unique ID']}")
        stack[depth:] = [row["Label"].rstrip(":")]
        parent = index < len(rows) and int(rows[index]["Indent"]) > depth
        # B09021 gives each arrangement for all adults and again in each age
        # group, so its lines for all adults are sums of published lines too.
        repeated = table == "B09021" and depth == 1
        kind = "total" if not depth else "subtotal" if parent or repeated else "detail"
        universe = row["Universe"]
        filters = {}

        def add(dimension, value, label):
            filters[dimension] = value
            labels.setdefault(dimension, {}).setdefault(value, label)

        universe_value = re.sub(r"[ -]", "_", universe.lower())
        add("acs_universe", universe_value, universe)
        add("acs_line_kind", kind, kind.title())
        # Receipt tables give the total its own status ("all").
        categories = stack[-1:] if table in income.TYPES else stack[1:]
        for level, label in enumerate(categories, 1):
            if table in income.TYPES:
                add(*income.category(table, label), label)
            elif housing:
                dimension, value = owner.category(table, label, level)
                # Keep the table wording in the measure path, and B25081's
                # broader description on the shared mortgage dimension.
                if dimension == "mortgage_status":
                    label = owner.STATUS[value]
                add(dimension, value, label)
            else:
                add(*category(table, label), label)
        cells.append((index, filters, ": ".join(stack[1:] or stack)))
    return rows[0]["Title"], cells, labels


def bounds(table: str, categories: dict[str, str]):
    """Return inclusive lower and exclusive upper bounds, including universe ages."""
    if table == "B11007":
        size = categories.get("household_size_band")
        if size:
            yield (
                "household_size",
                1 if size == "one" else 2,
                2 if size == "one" else None,
            )
        return
    band = categories.get("acs_age_band")
    if band:
        low, high = AGE.fullmatch(band.replace("_", " ")).groups()
        yield "age", int(low), int(high) + 1 if high else None
    else:
        yield "age", 15 if table == "B12002" else 18, None
