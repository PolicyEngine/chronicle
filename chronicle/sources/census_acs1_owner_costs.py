"""Categories and dollar intervals in the 2024 ACS owner-cost tables."""

import re

COUNTS = {
    "B25003": 3,
    "B25081": 9,
    "B25090": 3,
    "B25102": 15,
    "B25141": 27,
    "B25142": 16,
}
AMOUNTS = {
    "B25102": "annual_real_estate_taxes",
    "B25141": "annual_homeowners_insurance",
    "B25142": "monthly_association_or_condominium_fee",
}
DIMENSIONS = {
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
    "B25102": "No real estate taxes paid is separate from Less than $800",
    "B25141": "Less than $100 includes homes paying no insurance",
    "B25142": "Housing units with no fee required is separate from Less than $25",
}


def category(table: str, label: str, depth: int) -> tuple[str, str]:
    if table == "B25003":
        return "housing_tenure", label.lower().replace(" ", "_")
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
    field = AMOUNTS.get(table)
    if not field:
        return
    band = categories.get(field + "_band")
    if not band or band == "no_real_estate_taxes_paid":
        return
    if band.startswith("less_than_"):
        yield field, None, int(band.removeprefix("less_than_"))
    elif band.endswith("_or_more"):
        yield field, int(band.removesuffix("_or_more")), None
    else:
        low, high = band.split("_to_")
        yield field, int(low), int(high) + 1
