"""Census ACS 2024 house heating fuel and utility charge categories."""

import re

COUNTS = {
    "B25040": 10,
    "B25117": 21,
    "B25132": 9,
    "B25133": 9,
    "B25134": 9,
    "B25135": 6,
}
UTILITIES = {
    "B25132": "electricity",
    "B25133": "gas",
    "B25134": "water_and_sewer",
    "B25135": "other_fuel",
}
AMOUNTS = {
    table: ("monthly_" if table in ("B25132", "B25133") else "annual_")
    + utility
    + "_cost"
    for table, utility in UTILITIES.items()
}
DIMENSIONS = {
    "house_heating_fuel": "House heating fuel",
    **{
        utility + "_charge_status": utility.replace("_", " ").capitalize()
        + " charge status"
        for utility in UTILITIES.values()
    },
}
HEATING = (
    "House heating fuel is the fuel used most to heat the home. No fuel used "
    "includes homes without heating equipment. The table does not say who pays"
)
COSTS = (
    "Costs paid by or billed to the occupants, a welfare agency, relatives or "
    "friends count. Costs paid by the landlord or included in rent or the "
    "condominium fee don't count. Line 2 does not measure homes without service. "
    "The 2024 ACS asks about the cost of electricity and gas last month and "
    "the cost of water and sewer services and of oil, coal, kerosene, wood and "
    "other fuels in the past 12 months. The questions do not ask how fuel is "
    "used, so no line counts homes that pay for heating or cooling"
)


def category(table: str, label: str) -> tuple[str, str]:
    if table not in UTILITIES:
        return "house_heating_fuel", re.sub(r"[^a-z]+", "_", label.lower()).strip("_")
    status = UTILITIES[table] + "_charge_status"
    if label.startswith("Charged for "):
        return status, "charged"
    if label.startswith("Not charged"):
        if "not used" in label:
            return status, "not_charged_not_used_or_in_other_fees"
        return status, "not_charged_or_in_other_fees"
    raise ValueError(f"Unknown charge status for {table}: {label}")
