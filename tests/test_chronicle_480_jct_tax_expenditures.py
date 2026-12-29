"""``jct-tax-expenditures-2026``: JCX-56-26, the edition after JCX-45-25
(chronicle#480).

The package reads a CSV extract of three parts of "Estimates of Federal Tax
Expenditures for Fiscal Years 2026-2030" (JCX-56-26, December 8, 2026):

- 25 lines of Table 1, the fiscal year 2026 column of the Individuals block, in
  billions of dollars: the 13 lines of its predecessor, with the predecessor's
  declarations, and 12 more;
- the fiscal year 2026 Individuals entries of footnote 2 of Table 1, the outlay
  effects of the refundable credits on five of those lines;
- every cell of Table 3, the distribution of ten items by income class
  at 2026 rates and income levels (returns in thousands, amounts in millions of
  dollars), with one fact for each cell that holds a number.

The publisher PDF is registered raw-only beside the package. These tests read
its text with pypdf, not through Chronicle's parsers, and check each CSV value
against its table line. pypdf breaks this PDF's lines inside words and inside
"---", so a page's lines are joined without separators and a label is matched
with optional whitespace between its characters.
"""

from __future__ import annotations

import csv
import hashlib
import re
from decimal import Decimal
from pathlib import Path

import pytest
import yaml
from pypdf import PdfReader

from chronicle.core import AggregateConstraint, validate_facts
from chronicle.source_package import SOURCE_PACKAGE_ALIASES, load_source_package
from chronicle.sources.cells import validate_source_cells

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA = REPO_ROOT / "db" / "data" / "jct"
PACKAGES_ROOT = REPO_ROOT / "packages"
PACKAGE = "jct-tax-expenditures-2026"
PREDECESSOR = "jct-tax-expenditures-2025"
CSV_PATH = DATA / "tax_expenditures_2026" / "jct_tax_expenditures_2026.csv"
CSV_SHA256 = "a6e945418f145c9c00df56cfe25d16dcbb54aa1f6d3d0e292eba82572526ffeb"
CSV_SIZE = 24_856
RAW_ONLY = DATA / "tax_expenditures_2026_raw_only"
PDF = RAW_ONLY / "x-56-26.pdf"
PDF_SHA256 = "0875d7d7690c56e3c57e02f5ede1d020ab9387ea562b88fa978413d315bec626"
PDF_SIZE = 1_562_128
PUBLICATION_PAGE = "https://www.jct.gov/publications/2026/jcx-56-26/"
BILLION = Decimal(10) ** 9

# One printed entry of a Table 1 row: no estimate, "[3]" (a positive tax
# expenditure of less than $50 million) or a number with one decimal.
TABLE_1_ENTRY = r"---|\[3\]|-?\s?[\d,]+\.\s?\d"
# One printed entry of a Table 3 row: no estimate, "[4]" (a positive tax
# expenditure of less than $500,000), "[6]" (less than 500 returns) or a whole
# number, the first amount of a column with a dollar sign.
TABLE_3_ENTRY = r"---|\[4\]|\[6\]|\$?\d{1,3}(?:,\d{3})*(?![\d,])"
MARKERS = {"---", "[4]", "[6]"}

# Row -> (PDF page, printed page, the line's label as Table 1 prints it,
# fiscal year 2026 Individuals entry in billions of dollars, and the line's
# fiscal year 2026 Individuals outlay effect in footnote 2, if any).
TABLE_1_ROWS = {
    "salt_deduction": (
        35,
        33,
        "Deduction of nonbusiness State and local government taxes",
        "59.1",
        None,
    ),
    "medical_expense_deduction": (
        33,
        31,
        "Deduction for medical expenses and long-term care expenses",
        "15.7",
        None,
    ),
    "charitable_deduction_other_than_education_and_health": (
        32,
        30,
        "Deduction for charitable contributions, other than for education and "
        "health [12]",
        "46.2",
        None,
    ),
    "charitable_deduction_education": (
        31,
        29,
        "Deduction for charitable contributions to educational institutions",
        "9.8",
        None,
    ),
    "charitable_deduction_health": (
        33,
        31,
        "Deduction for charitable contributions to health organizations",
        "17.6",
        None,
    ),
    "deductible_mortgage_interest": (
        27,
        25,
        "Deduction for mortgage interest on owner-occupied residences",
        "52.9",
        None,
    ),
    "qualified_business_income_deduction": (
        28,
        26,
        "Deduction for qualified business income",
        "79.2",
        None,
    ),
    "self_employed_health_insurance_deduction": (
        33,
        31,
        "Deduction for health insurance premiums and long-term care insurance "
        "premiums by the self-employed",
        "11.5",
        None,
    ),
    "health_savings_account_deduction": (
        33,
        31,
        "Health savings accounts [14]",
        "13.9",
        None,
    ),
    "student_loan_interest_deduction": (
        31,
        29,
        "Deduction for interest on student loans",
        "2.5",
        None,
    ),
    "self_employed_pension_contribution_deduction": (
        34,
        32,
        "Net exclusion of pension contributions and earnings: Plans covering "
        'partners and sole proprietors (sometimes referred to as "Keogh plans")',
        "15.9",
        None,
    ),
    "traditional_ira_deduction": (
        34,
        32,
        "Individual retirement arrangements: Traditional IRAs",
        "18.7",
        None,
    ),
    "cdcc_and_employer_child_care_exclusion": (
        32,
        30,
        "Credit for child and dependent care and exclusion of employer-provided "
        "child care [2][11]",
        "6.5",
        "0.9",
    ),
    "tips_deduction": (27, 25, "Deduction for tips", "8.5", None),
    "overtime_pay_deduction": (27, 25, "Deduction for overtime pay", "27.2", None),
    "personal_vehicle_loan_interest_deduction": (
        29,
        27,
        "Deduction for interest on personal vehicle loans",
        "3.8",
        None,
    ),
    "enhanced_senior_deduction": (
        33,
        31,
        "Enhanced deduction for seniors",
        "22.3",
        None,
    ),
    "child_tax_credit": (
        32,
        30,
        "Credit for children and other dependents [2]",
        "128.3",
        "46.6",
    ),
    "earned_income_credit": (33, 31, "Earned income credit [2]", "67.2", "56.5"),
    "premium_tax_credit": (
        32,
        30,
        "Subsidies for insurance purchased through health benefit exchanges [2]",
        "105.4",
        "88.5",
    ),
    "social_security_benefits_exclusion": (
        34,
        32,
        "Exclusion of untaxed Social Security and railroad retirement benefits",
        "46.7",
        None,
    ),
    "additional_standard_deduction_blind_elderly": (
        33,
        31,
        "Additional standard deduction for the blind and the elderly",
        "7.7",
        None,
    ),
    "tuition_credits": (
        30,
        28,
        "Credits for tuition for post-secondary education [2]",
        "13.1",
        "4.6",
    ),
    "savers_credit": (
        33,
        31,
        "Credit for certain individuals for elective deferrals and IRA contributions",
        "1.4",
        None,
    ),
    "dividends_and_capital_gains_reduced_rates": (
        27,
        25,
        "Reduced rates of tax on dividends and long-term capital gains",
        "252.2",
        None,
    ),
}
PREDECESSOR_ROWS = list(TABLE_1_ROWS)[:13]
NEW_ROWS = list(TABLE_1_ROWS)[13:]
OUTLAY_ROWS = [row for row, spec in TABLE_1_ROWS.items() if spec[4] is not None]
CHARITABLE_ROWS = [
    "charitable_deduction_other_than_education_and_health",
    "charitable_deduction_education",
    "charitable_deduction_health",
]
FOOTNOTE_PAGE, FOOTNOTE_PRINTED_PAGE = 36, 34

# Table 3: income class -> (label as printed, lower bound, upper bound).
INCOME_CLASSES = {
    "less_than_15000": ("Less than $15,000", None, 15_000),
    "15000_to_30000": ("$15,000 - $30,000", 15_000, 30_000),
    "30000_to_40000": ("$30,000 - $40,000", 30_000, 40_000),
    "40000_to_50000": ("$40,000 - $50,000", 40_000, 50_000),
    "50000_to_60000": ("$50,000 - $60,000", 50_000, 60_000),
    "60000_to_80000": ("$60,000 - $80,000", 60_000, 80_000),
    "80000_to_100000": ("$80,000 - $100,000", 80_000, 100_000),
    "100000_to_150000": ("$100,000 - $150,000", 100_000, 150_000),
    "150000_to_200000": ("$150,000 - $200,000", 150_000, 200_000),
    "200000_to_500000": ("$200,000 - $500,000", 200_000, 500_000),
    "500000_to_1000000": ("$500,000 - $1,000,000", 500_000, 1_000_000),
    "1000000_or_more": ("$1,000,000 or more", 1_000_000, None),
    "all": ("Total", None, None),
}
# Table 3 page -> (printed page, the two column headings as pypdf orders them,
# the left and right items with their headings without footnote marks). The
# headings were matched to their columns by eye on the rendered pages: pypdf
# interleaves the lines of the two headings.
TABLE_3_PAGES = {
    40: (
        38,
        "Untaxed Social Security and Charitable Contributions Railroad "
        "Retirement Benefits Deduction [3]",
        [
            (
                "untaxed_social_security_and_railroad_retirement_benefits",
                "Untaxed Social Security and Railroad Retirement Benefits",
            ),
            (
                "charitable_contributions_deduction",
                "Charitable Contributions Deduction",
            ),
        ],
    ),
    41: (
        39,
        "State and Local Medical Expenses Government Taxes Deduction [5]",
        [
            ("state_and_local_government_taxes", "State and Local Government Taxes"),
            ("medical_expenses_deduction", "Medical Expenses Deduction"),
        ],
    ),
    42: (
        40,
        "Mortgage Interest Student Loan Deduction Interest Deduction",
        [
            ("mortgage_interest_deduction", "Mortgage Interest Deduction"),
            ("student_loan_interest_deduction", "Student Loan Interest Deduction"),
        ],
    ),
    43: (
        41,
        "Dependent Care Earned Income Credit Credit [7]",
        [
            ("dependent_care_credit", "Dependent Care Credit"),
            ("earned_income_credit", "Earned Income Credit"),
        ],
    ),
    44: (
        42,
        "Child Tax Education Credit [7] Credits [7]",
        [
            ("child_tax_credit", "Child Tax Credit"),
            ("education_credits", "Education Credits"),
        ],
    ),
}
TABLE_3_ITEMS = [item for spec in TABLE_3_PAGES.values() for item, _ in spec[2]]
TABLE_3_MEASURES = {
    "returns": ("returns_thousands", "count", Decimal(1_000)),
    "amount": ("amount_millions_usd", "usd", Decimal(1_000_000)),
}


@pytest.fixture(scope="module")
def pdf_lines():
    reader = PdfReader(PDF)
    pages = {3, 25, FOOTNOTE_PAGE, 45, *TABLE_3_PAGES}
    pages |= {row[0] for row in TABLE_1_ROWS.values()}
    return {
        number: reader.pages[number - 1].extract_text().split("\n") for number in pages
    }


@pytest.fixture(scope="module")
def pdf_text(pdf_lines):
    return {number: "".join(lines) for number, lines in pdf_lines.items()}


@pytest.fixture(scope="module")
def csv_rows():
    with CSV_PATH.open(newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="module")
def table_1_csv(csv_rows):
    return {row["tax_expenditure"]: row for row in csv_rows if row["tax_expenditure"]}


@pytest.fixture(scope="module")
def table_3_csv(csv_rows):
    return {
        (row["distribution_item"], row["income_class"]): row
        for row in csv_rows
        if row["distribution_item"]
    }


@pytest.fixture(scope="module")
def built():
    package = load_source_package(PACKAGE)
    cells = package.build_source_cells(2026)
    facts = package.build_facts(2026, cells=cells)
    assert validate_source_cells(cells).valid
    assert validate_facts(facts).valid
    return cells, facts


def _pattern(text: str) -> str:
    """``text`` as a pattern that allows whitespace between its characters."""
    return r"\s*".join(re.escape(char) for char in text if not char.isspace())


def _contains(page_text: str, text: str) -> bool:
    return re.search(_pattern(text), page_text) is not None


def _entries(page_text: str, label: str, entry: str, count: int) -> list[str]:
    """The ``count`` printed entries after the one dotted leader that follows
    ``label`` on the page."""
    hits = list(re.finditer(_pattern(label) + r"\s*\.{4,}", page_text))
    assert len(hits) == 1, label
    position, entries = hits[0].end(), []
    for _ in range(count):
        match = re.compile(rf"\s*({entry})").match(page_text, position)
        assert match, label
        entries.append(re.sub(r"\s", "", match.group(1)))
        position = match.end()
    return entries


def _table_1_entries(page_text: str, label: str) -> list[str]:
    """Five Corporations years, five Individuals years and the 2026-30 total."""
    return _entries(page_text, label, TABLE_1_ENTRY, 11)


def _number(entry: str) -> Decimal:
    return Decimal(entry.replace("$", "").replace(",", ""))


def _unmarked(label: str) -> str:
    return re.sub(r"\s*\[\d+\]", "", label)


def test_manifests_register_the_extract_and_the_publisher_pdf():
    manifest = yaml.safe_load((CSV_PATH.parent / "manifest.yaml").read_text())
    entry = manifest["files"][2026]

    assert manifest["package_id"] == PACKAGE
    assert manifest["source_page"] == PUBLICATION_PAGE
    assert list(manifest["files"]) == [2026]
    assert hashlib.sha256(CSV_PATH.read_bytes()).hexdigest() == CSV_SHA256
    assert entry["filename"] == CSV_PATH.name
    assert entry["sha256"] == CSV_SHA256
    assert entry["size_bytes"] == CSV_SIZE == CSV_PATH.stat().st_size
    assert entry["storage"]["r2"]["key"] == (
        f"raw/jct/{PACKAGE}/2026/{CSV_SHA256}/{CSV_PATH.name}"
    )

    raw_only = yaml.safe_load((RAW_ONLY / "manifest.yaml").read_text())
    pdf = raw_only["files"]["report_pdf"]
    assert raw_only["package_id"] == PACKAGE
    assert raw_only["registration_kind"] == "raw_only"
    assert list(raw_only["files"]) == ["report_pdf"]
    assert hashlib.sha256(PDF.read_bytes()).hexdigest() == PDF_SHA256
    assert pdf["filename"] == PDF.name
    assert pdf["sha256"] == PDF_SHA256
    assert pdf["size_bytes"] == PDF_SIZE == PDF.stat().st_size
    assert pdf["storage"]["r2"]["key"] == (
        f"raw/jct/{PACKAGE}/report_pdf/{PDF_SHA256}/{PDF.name}"
    )


def test_the_pdf_is_jcx_56_26_and_its_tables_carry_their_units(pdf_lines, pdf_text):
    # The cover page is an image; the introduction gives the citation.
    assert _contains(
        pdf_text[3],
        "Joint Committee on Taxation, Estimates of Federal Tax Expenditures for "
        "Fiscal Years 2026-2030 (JCX-56-26), December 8, 2026.",
    )
    assert _contains(
        pdf_text[25],
        "Table 1.--Tax Expenditure Estimates By Budget Function, Fiscal Years "
        "2026 - 2030 [1] [Billions of Dollars] Corporations Individuals",
    )
    footnotes = pdf_text[FOOTNOTE_PAGE]
    assert _contains(
        footnotes, "[1] Reflects legislation enacted by September 30, 2026."
    )
    assert _contains(
        footnotes,
        "[2] Estimate includes refundability associated with the following "
        "Corporations Individuals Total outlay effects: "
        "2026 2027 2028 2029 2030 2026 2027 2028 2029 2030",
    )
    assert _contains(
        footnotes, "[3] Positive tax expenditure of less than $50 million."
    )
    assert pdf_lines[FOOTNOTE_PAGE][-1].strip() == str(FOOTNOTE_PRINTED_PAGE)
    for page, printed, _, _, _ in TABLE_1_ROWS.values():
        # Each Table 1 page repeats the five fiscal years for both blocks.
        assert _contains(
            pdf_text[page], "Function 2026 2027 2028 2029 2030 2026 2027 2028 2029 2030"
        )
        assert pdf_lines[page][-1].strip() == str(printed)
    for page, (printed, headings, _) in TABLE_3_PAGES.items():
        text = pdf_text[page]
        assert _contains(
            text,
            "Table 3.--Distribution by Income Class of Selected Individual Tax "
            "Expenditure Items, at 2026 Rates and 2026 Income Levels [1]",
        )
        assert _contains(
            text,
            "[Returns in thousands, money amounts in millions of dollars] " + headings,
        )
        assert _contains(text, "Income Class [2] Returns Amount Returns Amount")
        assert pdf_lines[page][-1].strip() == str(printed)
    assert _contains(pdf_text[45], "[6] Less than 500 returns.")


def test_the_first_five_entries_are_corporations_and_the_next_five_individuals(
    pdf_text,
):
    """Table 1 prints the Corporations block first and the Individuals block
    second (checked by eye on the rendered pages). JCT fills only the
    Corporations block for orphan drug research and only the Individuals
    block for the earned income credit."""
    orphan_drug = _table_1_entries(pdf_text[32], "Credit for orphan drug research")
    earned_income = _table_1_entries(pdf_text[33], "Earned income credit [2]")

    assert orphan_drug[:5] == ["1.6", "1.6", "1.7", "1.8", "1.9"]
    assert orphan_drug[5:10] == ["---"] * 5
    assert earned_income[:5] == ["---"] * 5
    assert earned_income[5:10] == ["67.2", "67.4", "67.6", "67.8", "67.9"]


def test_every_revenue_loss_is_its_table_1_entry(pdf_text, csv_rows, table_1_csv):
    assert [row["tax_expenditure"] for row in csv_rows[: len(TABLE_1_ROWS)]] == list(
        TABLE_1_ROWS
    )
    assert list(table_1_csv) == list(TABLE_1_ROWS)
    for value_id, (page, printed, label, expected, _) in TABLE_1_ROWS.items():
        row = table_1_csv[value_id]
        entries = _table_1_entries(pdf_text[page], label)
        individuals_2026 = entries[5]

        assert individuals_2026 == expected, value_id
        assert Decimal(row["individual_revenue_loss_2026"]) == (
            _number(individuals_2026) * BILLION
        )
        assert int(row["jct_table_1_printed_page"]) == printed
        # The row is read whole: its ten yearly entries add up to its printed
        # 2026-30 total, to within JCT's rounding ("Details may not add to
        # totals due to rounding").
        assert "[3]" not in entries
        years = [_number(entry) for entry in entries[:10] if entry != "---"]
        assert abs(sum(years) - _number(entries[10])) <= Decimal("0.3"), value_id
        # The label column is the line as printed, without footnote marks.
        assert row["jct_line_label"] == _unmarked(label)


def test_every_outlay_effect_is_its_footnote_2_entry(pdf_text, table_1_csv):
    footnotes = pdf_text[FOOTNOTE_PAGE]
    for value_id, (_, _, label, revenue_loss, outlay) in TABLE_1_ROWS.items():
        row = table_1_csv[value_id]
        if outlay is None:
            assert row["individual_outlay_effect_2026"] == ""
            assert row["jct_footnote_2_printed_page"] == ""
            continue
        # Footnote 2 lists the line under its Table 1 label, without marks.
        entries = _table_1_entries(footnotes, _unmarked(label))

        assert entries[:5] == ["---"] * 5
        assert entries[5] == outlay, value_id
        assert Decimal(row["individual_outlay_effect_2026"]) == (
            _number(outlay) * BILLION
        )
        assert int(row["jct_footnote_2_printed_page"]) == FOOTNOTE_PRINTED_PAGE
        # The footnote gives the outlay part of the line's estimate.
        assert _number(outlay) < _number(revenue_loss)
    assert OUTLAY_ROWS == [
        "cdcc_and_employer_child_care_exclusion",
        "child_tax_credit",
        "earned_income_credit",
        "premium_tax_credit",
        "tuition_credits",
    ]


def test_every_table_3_cell_is_its_printed_entry(pdf_text, csv_rows, table_3_csv):
    expected_keys = [
        (item, income_class)
        for item in TABLE_3_ITEMS
        for income_class in INCOME_CLASSES
    ]
    assert [
        (row["distribution_item"], row["income_class"])
        for row in csv_rows[len(TABLE_1_ROWS) :]
    ] == expected_keys
    for page, (printed, _, items) in TABLE_3_PAGES.items():
        text = pdf_text[page]
        printed_rows = {
            income_class: _entries(text, label, TABLE_3_ENTRY, 4)
            for income_class, (label, _, _) in INCOME_CLASSES.items()
        }
        for side, (item, heading) in enumerate(items):
            for income_class, (label, lower, upper) in INCOME_CLASSES.items():
                row = table_3_csv[(item, income_class)]
                returns, amount = printed_rows[income_class][2 * side : 2 * side + 2]
                for entry, column in (
                    (returns, "returns_thousands"),
                    (amount, "amount_millions_usd"),
                ):
                    # Numbers lose their dollar sign and separators; JCT's
                    # markers stay as printed.
                    stored = entry if entry in MARKERS else str(_number(entry))
                    assert row[column] == stored, (item, income_class, column)
                assert row["jct_table_3_item_label"] == heading
                assert row["jct_table_3_income_class_label"] == label
                assert row["jct_classification_income_lower_bound"] == (
                    "" if lower is None else str(lower)
                )
                assert row["jct_classification_income_upper_bound"] == (
                    "" if upper is None else str(upper)
                )
                assert int(row["jct_table_3_printed_page"]) == printed
                assert all(row[column] == "" for column in ("tax_expenditure", "label"))
            # Each column is read whole: its classes add up to its printed
            # total, to within rounding.
            for column in ("returns_thousands", "amount_millions_usd"):
                values = [
                    _number(table_3_csv[(item, income_class)][column])
                    for income_class in INCOME_CLASSES
                    if income_class != "all"
                    and table_3_csv[(item, income_class)][column] not in MARKERS
                ]
                total = _number(table_3_csv[(item, "all")][column])
                assert abs(sum(values) - total) <= 2, (item, column)


def _table_3_constraints(item, income_class):
    shared = [
        dict(
            variable="distribution_item",
            operator="==",
            value=item,
            label="JCT Table 3 item",
        )
    ]
    detail = []
    if income_class != "all":
        detail.append(
            dict(
                variable="income_class",
                operator="==",
                value=income_class,
                label="JCT income class",
            )
        )
        _, lower, upper = INCOME_CLASSES[income_class]
        for bound, operator, value in (("lower", ">=", lower), ("upper", "<", upper)):
            if value is not None:
                detail.append(
                    dict(
                        variable="jct_classification_income",
                        operator=operator,
                        value=value,
                        unit="usd",
                        label=f"JCT classification income {bound} bound",
                    )
                )
    return shared, detail


def test_facts_are_the_published_values(built, table_3_csv):
    _, facts = built
    by_id = {fact.source_record_id: fact for fact in facts}
    assert len(by_id) == len(facts)

    revenue_loss = {
        f"jct.tax_expenditures.fy2026.{row}.revenue_loss": Decimal(spec[3]) * BILLION
        for row, spec in TABLE_1_ROWS.items()
    }
    outlay_effect = {
        f"jct.tax_expenditures.fy2026.refundability.{row}.outlay_effect": (
            Decimal(TABLE_1_ROWS[row][4]) * BILLION
        )
        for row in OUTLAY_ROWS
    }
    distribution = {}
    for (item, income_class), row in table_3_csv.items():
        for measure, (column, _, scale) in TABLE_3_MEASURES.items():
            if row[column] not in MARKERS:
                record_id = (
                    f"jct.tax_expenditure_distribution.ty2026.{item}."
                    f"{income_class}.{measure}"
                )
                distribution[record_id] = Decimal(row[column]) * scale
    expected = {**revenue_loss, **outlay_effect, **distribution}

    assert (len(revenue_loss), len(outlay_effect), len(distribution)) == (25, 5, 233)
    assert len(facts) == 263
    assert set(by_id) == set(expected)
    for record_id, value in expected.items():
        assert Decimal(repr(by_id[record_id].value)) == value, record_id

    fiscal = [by_id[record_id] for record_id in {**revenue_loss, **outlay_effect}]
    tax_year = [by_id[record_id] for record_id in distribution]
    assert {
        (f.period.type, f.period.value, f.assertion, f.provenance_class) for f in fiscal
    } == {("fiscal_year", 2026, "observation", "model_output")}
    assert {
        (f.period.type, f.period.value, f.assertion, f.provenance_class)
        for f in tax_year
    } == {("tax_year", 2026, "source_projection", "model_output")}
    for record_id in revenue_loss:
        fact = by_id[record_id]
        row = record_id.split(".")[3]
        assert fact.filters == {"tax_expenditure": row}
        assert fact.measure.concept == "jct.individual_tax_expenditure_revenue_loss"
    for record_id in outlay_effect:
        fact = by_id[record_id]
        row = record_id.split(".")[4]
        assert fact.filters == {"tax_expenditure": row}
        assert fact.measure.concept == "jct.individual_tax_expenditure_outlay_effect"
    for record_id in distribution:
        fact = by_id[record_id]
        _, _, _, item, income_class, measure = record_id.split(".")
        heading = table_3_csv[item, income_class]["jct_table_3_item_label"]
        assert fact.dimension_value_labels["distribution_item"][item] == heading
        assert fact.filters == {
            "distribution_item": item,
            "income_class": income_class,
        }
        assert fact.measure.concept == f"jct.individual_tax_expenditure_{measure}"
        assert fact.measure.unit == TABLE_3_MEASURES[measure][1]
        shared, detail = _table_3_constraints(item, income_class)
        assert fact.constraints == tuple(
            AggregateConstraint(**c) for c in shared + detail
        ), record_id
    assert {(fact.geography.id, fact.geography.level) for fact in facts} == {
        ("0100000US", "country")
    }
    assert {(fact.entity.name, fact.entity.role) for fact in facts} == {
        ("tax_unit", "federal_income_tax_unit")
    }
    assert {fact.measure.unit for fact in fiscal} == {"usd"}
    assert {fact.source.vintage for fact in facts} == {"jcx_56_26"}
    assert {fact.source.source_file for fact in facts} == {CSV_PATH.name}
    assert {fact.source.url for fact in facts} == {PUBLICATION_PAGE}


def test_the_charitable_lines_stay_apart_and_no_sum_is_stored(built, table_1_csv):
    _, facts = built
    rows = {
        fact.filters["tax_expenditure"]: fact.value
        for fact in facts
        if fact.source_record_id.endswith(".revenue_loss")
    }

    assert "charitable_deduction" not in rows
    assert "charitable_deduction" not in table_1_csv
    assert [rows[row] for row in CHARITABLE_ROWS] == [
        46_200_000_000,
        9_800_000_000,
        17_600_000_000,
    ]
    # No fact holds the three lines' total (73.6 billion dollars).
    assert 73_600_000_000 not in {fact.value for fact in facts}


def _declarations(package_id: str) -> dict:
    path = PACKAGES_ROOT / SOURCE_PACKAGE_ALIASES[package_id] / "source_package.yaml"
    return yaml.safe_load(path.read_text())


def _by_id(record_set: dict) -> dict:
    return {row["value_id"]: row for row in record_set["rows"]}


def test_the_revenue_loss_record_set_mirrors_its_predecessor():
    """Differential: apart from the edition's ids, period, vintage and
    artifact references, the measure's column name and the 12 new lines,
    every declaration of the revenue-loss record set equals the
    predecessor's."""
    old = _declarations(PREDECESSOR)
    new = _declarations(PACKAGE)
    old_set, new_set = old["record_sets"][0], new["record_sets"][0]

    assert new["schema_version"] == old["schema_version"]
    assert new["dimension_labels"].items() >= old["dimension_labels"].items()
    assert new["package_id"] == PACKAGE
    assert new["label"] == old["label"].replace("2025", "2026")
    edition = {
        "source_table": (
            "Estimates of Federal Tax Expenditures for Fiscal Years 2026-2030"
        ),
        "resource_directory": "data/jct/tax_expenditures_2026",
        "vintage": "jcx_56_26",
        "extracted_at": "2026-12-10",
        "extraction_method": old["artifact"]["extraction_method"].replace(
            "JCX-45-25", "JCX-56-26"
        )
        + ", the outlay effects of footnote 2 of Table 1, and Table 3",
        "sheet_name": "jct_tax_expenditures_2026",
    }
    assert new["artifact"] == {**old["artifact"], **edition}
    relabelled = {
        "record_set_id": "jct.tax_expenditures.fy2026",
        "source_record_id_prefix": "jct.tax_expenditures.fy2026",
        "sheet_name": "jct_tax_expenditures_2026",
        "period": 2026,
    }
    for key in set(old_set) - {"rows", "measures"}:
        assert new_set[key] == relabelled.get(key, old_set[key]), key
    assert set(new_set) == set(old_set)

    # One measure: only the CSV column's name carries the year.
    (old_measure,), (new_measure,) = old_set["measures"], new_set["measures"]
    year_named = {"source_column_id", "expected_column_header"}
    for key, value in old_measure.items():
        expected = value.replace("2025", "2026") if key in year_named else value
        assert new_measure[key] == expected, key
    assert set(new_measure) == set(old_measure)

    # Rows: the 13 shared lines keep every declaration, their positions
    # included; each new line follows the same template, labelled with the
    # line as Table 1 prints it.
    old_rows, new_rows = _by_id(old_set), _by_id(new_set)
    assert list(old_rows) == PREDECESSOR_ROWS
    assert [row["value_id"] for row in new_set["rows"]] == list(TABLE_1_ROWS)
    for value_id in PREDECESSOR_ROWS:
        assert new_rows[value_id] == old_rows[value_id], value_id
    template = old_rows["salt_deduction"]
    for value_id in NEW_ROWS:
        row = new_rows[value_id]
        assert set(row) == set(template)
        assert row["label"] == _unmarked(TABLE_1_ROWS[value_id][2])
        assert row["expected_row_header"] == value_id
        assert row["expected_row_header_column"] == "A"
        assert row["filters"] == {"tax_expenditure": value_id}
        assert row["constraints"] == [{**template["constraints"][0], "value": value_id}]
        assert row["table_record_kind"] == template["table_record_kind"]
    assert [row["ordinal"] for row in new_set["rows"]] == list(range(25))
    assert [row["row_number"] for row in new_set["rows"]] == list(range(2, 27))


def test_the_outlay_record_set_reads_the_same_rows_in_its_own_column():
    new = _declarations(PACKAGE)
    revenue_set, outlay_set = new["record_sets"][:2]
    revenue_rows = _by_id(revenue_set)

    assert outlay_set["record_set_id"] == "jct.tax_expenditures.fy2026.refundability"
    assert outlay_set["source_record_id_prefix"] == outlay_set["record_set_id"]
    assert outlay_set["record_set_spec_id"] == (
        "jct.individual_tax_expenditure_outlay_effect.v1"
    )
    assert "assertion" not in outlay_set
    shared = set(revenue_set) - {
        "record_set_id",
        "source_record_id_prefix",
        "record_set_spec_id",
        "rows",
        "measures",
    }
    assert set(outlay_set) == set(revenue_set)
    for key in shared:
        assert outlay_set[key] == revenue_set[key], key
    assert [row["value_id"] for row in outlay_set["rows"]] == OUTLAY_ROWS
    for ordinal, row in enumerate(outlay_set["rows"]):
        assert row == {**revenue_rows[row["value_id"]], "ordinal": ordinal}
    (measure,) = outlay_set["measures"]
    assert measure["column"] == "G"
    assert measure["source_column_id"] == "individual_outlay_effect_2026"
    assert measure["label"] == "Outlay effect of refundability"
    assert measure["source_concept"] == "jct.refundability_outlay_effect"
    assert measure["concept"] == "jct.individual_tax_expenditure_outlay_effect"
    assert measure["unit"] == "usd"


def test_table_3_record_sets_declare_a_row_for_each_printed_number(table_3_csv):
    new = _declarations(PACKAGE)
    assert new["dimension_labels"] == {
        "jct.tax_expenditure": "Tax expenditure",
        "jct.income_class": "Income class",
        "income_class": "Income class",
        "distribution_item": "Tax expenditure item",
    }
    distribution_sets = new["record_sets"][2:]
    csv_row_numbers = {key: index for index, key in enumerate(table_3_csv, start=27)}

    assert [record_set["record_set_id"] for record_set in distribution_sets] == [
        f"jct.tax_expenditure_distribution.ty2026.{item}.{measure}"
        for item in TABLE_3_ITEMS
        for measure in TABLE_3_MEASURES
    ]
    for record_set in distribution_sets:
        item, measure = record_set["record_set_id"].split(".")[-2:]
        column, unit, scale = TABLE_3_MEASURES[measure]
        assert record_set["source_record_id_prefix"] == (
            f"jct.tax_expenditure_distribution.ty2026.{item}"
        )
        assert (
            record_set["provenance_class"],
            record_set["assertion"],
            record_set["period_type"],
            record_set["period"],
        ) == ("model_output", "source_projection", "tax_year", 2026)
        assert record_set["groupby_dimension"] == "jct.income_class"
        assert record_set["shared_filters"] == {"distribution_item": item}
        printed = [
            income_class
            for income_class in INCOME_CLASSES
            if table_3_csv[(item, income_class)][column] not in MARKERS
        ]
        assert [row["value_id"] for row in record_set["rows"]] == printed
        for row in record_set["rows"]:
            income_class = row["value_id"]
            label = INCOME_CLASSES[income_class][0]
            assert row["row_number"] == csv_row_numbers[(item, income_class)]
            assert row["label"] == label
            assert row["guard_cells"] == [
                {
                    "column": "I",
                    "row": row["row_number"],
                    "expected_value": item,
                    "label": "Table 3 item",
                }
            ]
            assert row["filters"] == {"income_class": income_class}
            assert row["table_record_kind"] == (
                "total" if income_class == "all" else "detail"
            )
            shared, detail = _table_3_constraints(item, income_class)
            assert record_set["shared_constraints"] == shared
            assert row.get("constraints", []) == detail
        (declared,) = record_set["measures"]
        assert (declared["column"], declared["source_column_id"]) == (
            {"returns_thousands": "O", "amount_millions_usd": "P"}[column],
            column,
        )
        assert declared["label"] == measure.capitalize()
        assert declared["source_concept"] == f"jct.{measure}"
        assert declared["unit"] == unit
        assert Decimal(declared["value_scale"]) == scale


# Table 3's footnotes, as printed (PDF pages 44 and 45), and the items they
# qualify.
TABLE_3_FOOTNOTES = {
    "[1]": (
        44,
        "Excludes individuals who are dependents of other taxpayers and "
        "taxpayers with negative income.",
        TABLE_3_ITEMS,
    ),
    "[3]": (
        44,
        "Includes both the above-the-line deduction and the itemized deduction "
        "for charitable contributions.",
        ["charitable_contributions_deduction"],
    ),
    "[5]": (
        45,
        "Includes itemized deductions for medical expenses only.",
        ["medical_expenses_deduction"],
    ),
    "[7]": (
        45,
        "Includes the refundable portion.",
        ["earned_income_credit", "child_tax_credit", "education_credits"],
    ),
}


def test_table_3_facts_carry_its_universe_and_item_footnotes(pdf_text, built):
    """Footnotes 1 and 2 and the item footnotes 3, 5 and 7 reach every
    Table 3 fact through its measure's evidence notes; no constraint encodes
    them."""
    _, facts = built
    # Table 3, printed page 42. The measure spells out all nine additions.
    assert _contains(
        pdf_text[44],
        "[2] The income concept used to place tax returns into classes is "
        'adjusted gross income ("AGI") plus: (a) tax-exempt interest, (b) employer '
        "contributions for health plans and life insurance, (c) employer share of "
        "FICA tax, (d) workers' compensation, (e) nontaxable Social Security "
        "benefits, (f) insurance value of Medicare benefits, (g) alternative "
        "minimum tax preference items, (h) excluded income of U.S. citizens "
        "living abroad, and (i) individuals' share of business taxes.",
    )
    income_definition = (
        "Footnote 2: returns are placed into classes by adjusted gross income plus "
        "tax-exempt interest, employer contributions for health plans and life "
        "insurance, the employer share of FICA tax, workers' compensation, "
        "nontaxable Social Security benefits, the insurance value of Medicare "
        "benefits, alternative minimum tax preference items, excluded income of "
        "U.S. citizens living abroad, and individuals' share of business taxes "
        "(jct_classification_income)."
    )
    introduction = (
        "One published cell of JCX-56-26 Table 3 (printed pages 38 to 42; returns "
        "in thousands, money amounts in millions of dollars), scaled by "
        "value_scale; no value is derived."
    )
    ranges = (
        'JCT prints the classes between "Less than $15,000" and "$1,000,000 or '
        'more" as ranges; the package reads a range as including its lower bound '
        "and excluding its upper bound."
    )
    expected = {item: [introduction] for item in TABLE_3_ITEMS}
    for mark, (page, text, items) in TABLE_3_FOOTNOTES.items():
        assert _contains(pdf_text[page], f"{mark} {text}"), mark
        wording = text[0].lower() + text[1:]
        for item in items:
            if mark == "[1]":
                expected[item].extend(
                    [f"Footnote 1: {wording}", income_definition, ranges]
                )
            else:
                expected[item].append(f"Footnote {mark[1]} on the item: {wording}")

    notes = {}
    for fact in facts:
        if fact.source_record_id.startswith("jct.tax_expenditure_distribution."):
            item = fact.filters["distribution_item"]
            notes.setdefault(item, set()).add(fact.measure.concept_evidence_notes)
    assert set(notes) == set(TABLE_3_ITEMS)
    for item, parts in expected.items():
        assert notes[item] == {" ".join(parts)}, item

    # Footnote 2 of Table 1: each outlay effect is a part of its line's
    # revenue loss, and the outlay measure says so.
    outlay_notes = {
        fact.measure.concept_evidence_notes
        for fact in facts
        if fact.source_record_id.endswith(".outlay_effect")
    }
    (outlay_note,) = outlay_notes
    assert "part of the same line's revenue loss" in outlay_note
