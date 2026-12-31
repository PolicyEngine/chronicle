"""Categories and dollar intervals in the 2024 ACS owner-cost tables."""

import re

from chronicle.sources import census_acs1_utilities_heating as utilities

COUNTS = {
    "B25003": 3,
    "B25081": 9,
    "B25090": 3,
    "B25102": 15,
    "B25141": 27,
    "B25142": 16,
    **utilities.COUNTS,
}
AMOUNTS = {
    "B25102": "annual_real_estate_taxes",
    "B25141": "annual_homeowners_insurance",
    "B25142": "monthly_association_or_condominium_fee",
    **utilities.AMOUNTS,
}
DIMENSIONS = {
    **utilities.DIMENSIONS,
    "housing_tenure": "Housing tenure",
    "mortgage_status": "Mortgage status",
    "mortgage_type": "Mortgage type",
    "multiple_mortgage_type": "Multiple mortgage type",
    "fee_requirement": "Association or condominium fee requirement",
    **{
        field + "_band": field.replace("_", " ").capitalize() + " band"
        for field in AMOUNTS.values()
    },
}
STATUS = {
    "with_debt": "Housing units with a mortgage, contract to purchase, or similar debt",
    "without_mortgage": "Housing units without a mortgage",
}
NOTES = {
    **{
        table: utilities.COSTS if table in utilities.UTILITIES else utilities.HEATING
        for table in utilities.COUNTS
    },
    "B25090": (
        "The table says units with a mortgage and units without a mortgage; "
        "their mortgage_status values carry B25081's wording"
    ),
    "B25102": (
        "No real estate taxes paid is a line of its own. Chronicle infers from it "
        "that this line's amount is zero and that Less than $800 starts above zero; "
        "the Bureau prints neither. The table says With a mortgage and Not "
        "mortgaged; their mortgage_status values carry B25081's wording"
    ),
    "B25141": (
        "Less than $100 includes homes paying no insurance. The table says With a "
        "mortgage and Not mortgaged; their mortgage_status values carry B25081's "
        "wording"
    ),
    "B25142": "Housing units with no fee required is separate from Less than $25",
}


def category(table: str, label: str, depth: int) -> tuple[str, str]:
    if table in ("B25003", "B25117") and depth == 1:
        return "housing_tenure", label.lower().replace(" ", "_")
    if table in utilities.COUNTS and (depth == 1 or table == "B25117"):
        return utilities.category(table, label)
    if depth == 1:
        if table == "B25142":
            return "fee_requirement", "none" if "no fee" in label else "required"
        without = "without" in label or label == "Not mortgaged"
        return "mortgage_status", "without_mortgage" if without else "with_debt"
    if table == "B25081":
        dimension = "mortgage_type" if depth == 2 else "multiple_mortgage_type"
        return dimension, re.sub(r"[^a-z]+", "_", label.lower())
    band = label.replace("$", "").replace(",", "").lower().replace(" ", "_")
    return AMOUNTS[table] + "_band", band


def bounds(table: str, categories: dict[str, str]):
    """Yield the band's amount as (field, operator, dollars)."""
    field = AMOUNTS.get(table)
    band = categories.get(f"{field}_band")
    if not band:
        return
    if band == "no_real_estate_taxes_paid":
        yield field, "==", 0
    elif band.startswith("less_than_"):
        if table == "B25102":
            yield field, ">", 0
        yield field, "<", int(band.removeprefix("less_than_"))
    elif band.endswith("_or_more"):
        yield field, ">=", int(band.removesuffix("_or_more"))
    else:
        low, high = band.split("_to_")
        yield field, ">=", int(low)
        yield field, "<", int(high) + 1
