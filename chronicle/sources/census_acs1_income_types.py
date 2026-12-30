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
#: Each dimension's label, in the words of the table's title.
LABELS = {
    "B19052": "Wage or salary income",
    "B19053": "Self-employment income",
    "B19054": "Interest, dividends, or net rental income",
    "B19055": "Social Security income",
    "B19056": "Supplemental Security Income",
    "B19057": "Public assistance income",
    "B19059": "Retirement income",
}
DIMENSIONS = {
    TYPES[table] + "_status": label + " status" for table, label in LABELS.items()
}
#: What the Census Bureau counts, from its 2024 ACS Subject Definitions,
#: "Income in the Past 12 Months".
PERIOD = "Income refers to the past 12 months at the interview"
DOLLARS = ", in 2024 inflation-adjusted dollars"
AGES = "It covers household members aged 15 and over"
REPORTED = "Households report this income. It does not measure agency payments"
NOTES = {
    TYPES["B19053"]: "Self-employment income is net of business expenses, from farm "
    "and nonfarm work. Losses lower the aggregate dollars",
    TYPES["B19054"]: "Interest, dividends, or net rental income form one group, with "
    "net royalties and payments from estates and trusts. "
    "Rental losses reduce net rental income",
    TYPES["B19055"]: "Social Security income includes U.S. Railroad Retirement. "
    + REPORTED,
    TYPES["B19056"]: REPORTED + ". SSI is not federally administered in Puerto Rico, "
    "so answers there probably do not mean the same as in the United States",
    TYPES["B19057"]: "Public assistance covers cash payments, from TANF and general "
    "assistance, and excludes SNAP and SSI",
    TYPES["B19059"]: "Retirement income includes survivor and disability pensions and "
    "regular payments from IRAs and 401(k)s. It excludes Social Security",
}


def notes(table: str) -> str:
    """What the figures of one income table cover."""
    parts = [PERIOD + (DOLLARS if table in AGGREGATES else ""), AGES]
    if INCOME[table] in NOTES:
        parts.append(NOTES[INCOME[table]])
    return ". ".join(parts)


def category(table: str, label: str) -> tuple[str, str]:
    name = TYPES[table]
    prefix = label.split()[0]
    value = {"Total": "all", "With": "with_" + name, "No": "without_" + name}
    return name + "_status", value[prefix]
