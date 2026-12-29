"""Household income domains shared by ACS receipt and aggregate tables."""

TYPES = {
    "B19052": "wage_or_salary_income",
    "B19053": "self_employment_income",
    "B19054": "interest_dividends_or_net_rental_income",
    "B19055": "social_security_income",
    "B19056": "supplemental_security_income",
    "B19057": "public_assistance_income",
    "B19059": "retirement_income",
}
AGGREGATES = {"B1906" + table[-1]: name for table, name in TYPES.items()}
INCOME = TYPES | AGGREGATES
COUNTS = dict.fromkeys(TYPES, 3) | dict.fromkeys(AGGREGATES, 1)
DIMENSIONS = {
    name + "_status": name.replace("_", " ").capitalize() + " status"
    for name in TYPES.values()
}
REPORTED = "Households report this income. It does not measure agency payments"
NOTES = {
    TYPES["B19054"]: "Interest, dividends, or net rental income form one group. "
    "Rental losses reduce net rental income",
    TYPES["B19055"]: REPORTED,
    TYPES["B19056"]: REPORTED,
    TYPES["B19057"]: "Public assistance covers cash payments and excludes SNAP",
}


def category(table: str, label: str) -> tuple[str, str]:
    name = TYPES[table]
    prefix = label.split()[0]
    value = {"Total": "all", "With": "with_" + name, "No": "without_" + name}
    return name + "_status", value[prefix]
