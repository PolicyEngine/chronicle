"""US earned income credit by qualifying children in IRS Historic Table 2."""

import csv
from copy import deepcopy
from pathlib import Path

import openpyxl
import pytest

from chronicle.consumer_contract import build_semantic_fact_key
from chronicle.source_package import load_source_package

DATA = Path(__file__).resolve().parents[1] / "db/data/irs_soi"
GROUPS = (
    ("no_children", "no_qualifying_children"),
    ("one_child", "one_qualifying_child"),
    ("two_children", "two_qualifying_children"),
    ("three_or_more_children", "three_or_more_qualifying_children"),
)
# Returns and thousands of dollars in Sheet1, column B.
PUBLISHED = {
    2022: ((6717560, 2449267), (8382000, 20973359), (5511840, 21920474)),
    2023: ((6649870, 2394450), (8471050, 23022338), (5647060, 24290481)),
}
TOTAL_ROW = {2022: 136, 2023: 138}
RATIOS = {
    2022: ((0.9766, 0.9309), (0.9872, 0.9901), (0.9793, 0.9850), (0.9972, 0.9900)),
    2023: ((0.9812, 0.9736), (0.9755, 0.9827), (0.9761, 0.9754), (0.9881, 0.9882)),
}


@pytest.fixture(scope="module", params=(2022, 2023))
def year(request):
    return request.param


@pytest.fixture(scope="module")
def national(year):
    package = load_source_package(f"soi-state-{year}")
    cells = package.build_source_cells(year)
    facts = {
        f.source_record_id.split(".")[4]: f
        for f in package.build_facts(year, cells=cells)
    }
    return package, cells, facts


@pytest.fixture(scope="module")
def workbook(year):
    book = openpyxl.load_workbook(
        DATA / f"state_{year}" / f"{year % 100}in54us.xlsx",
        read_only=True,
        data_only=True,
    )
    try:
        yield book["Sheet1"]
    finally:
        book.close()


@pytest.fixture(scope="module")
def csv_totals(year):
    with (DATA / "historic_table_2" / f"{year % 100}in55cmcsv.csv").open(
        encoding="utf-8-sig", newline=""
    ) as handle:
        return {r["STATE"]: r for r in csv.DictReader(handle) if r["AGI_STUB"] == "0"}


def test_each_fact_is_its_cell(year, national, workbook):
    _, _, facts = national
    for n, (group, _) in enumerate(GROUPS[:3]):
        for j, (kind, concept, unit, scale) in enumerate(
            (
                ("returns", "irs_soi.returns_with_earned_income_credit", "count", 1),
                ("amount", "irs_soi.earned_income_credit", "usd", 1000),
            )
        ):
            fact = facts[f"eitc_{group}_{kind}"]
            row = TOTAL_ROW[year] + 2 + 2 * n + j
            assert (
                fact.value
                == PUBLISHED[year][n][j] * scale
                == workbook[f"B{row}"].value * scale
            )
            assert (fact.measure.concept, fact.measure.unit) == (concept, unit)
            assert (fact.period.type, fact.period.value) == ("tax_year", year)
            assert fact.geography.id == "0100000US"
            assert "eitc_child_count" not in fact.filters
            (constraint,) = fact.constraints
            assert (
                constraint.variable == "us.tax.earned_income_credit_qualifying_children"
            )
            assert (constraint.operator, constraint.value, constraint.unit) == (
                "==",
                n,
                "count",
            )


def test_each_amount_belongs_to_its_line(national):
    package, _, _ = national
    rows = {
        s.payload["record_set_id"].split(".")[-1]: s.payload["rows"][0]
        for s in package.record_sets
    }
    for group, _ in GROUPS:
        returns = rows[f"eitc_{group}_returns"]
        amount = rows[f"eitc_{group}_amount"]
        assert amount["row_number"] == returns["row_number"] + 1
        assert len(amount["guard_cells"]) == 2
        assert amount["guard_cells"][1] == {
            "column": "A",
            "row": returns["row_number"],
            "expected_value": returns["expected_row_header"],
            "label": "earned income credit qualifying children row",
        }


def test_shifted_amount_fails_the_children_guard(year, national):
    package, cells, _ = national
    changed = deepcopy(package)
    row = next(
        s.payload["rows"][0]
        for s in changed.record_sets
        if s.payload["record_set_id"].endswith(".eitc_no_children_amount")
    )
    row["row_number"] += 2
    row["guard_cells"][1]["row"] += 2
    with pytest.raises(
        ValueError, match="earned income credit qualifying children row"
    ):
        changed.build_facts(year, cells=cells)


def test_groups_add_up_to_workbook_total(year, national, workbook):
    _, _, facts = national
    row = TOTAL_ROW[year]
    for kind, address, scale, tolerance in (
        ("returns", f"B{row}", 1, 25),
        ("amount", f"B{row + 1}", 1000, 5000),
    ):
        parts = sum(facts[f"eitc_{group}_{kind}"].value for group, _ in GROUPS)
        assert abs(parts - workbook[address].value * scale) <= tolerance


def _csv_value(row, column):
    return int(row[column].replace(",", "")) * (1000 if column.startswith("A") else 1)


def test_workbook_agrees_with_csv(national, csv_totals):
    _, _, facts = national
    for i, (group, _) in enumerate(GROUPS, 1):
        for kind, prefix in (("returns", "N"), ("amount", "A")):
            assert facts[f"eitc_{group}_{kind}"].value == _csv_value(
                csv_totals["US"], f"{prefix}5966{i}"
            )


def test_states_and_other_areas_add_up_to_us(year, national, csv_totals):
    _, _, facts = national
    states = load_source_package(f"soi-historic-table-2-state-eitc-{year}").build_facts(
        year
    )
    for i, (group, _) in enumerate(GROUPS, 1):
        for kind, measure, prefix, tolerance in (
            ("returns", "claims", "N", 270),
            ("amount", "amount", "A", 0),
        ):
            parts = [
                f.value
                for f in states
                if f.source_record_id.endswith(f".eitc_{group}_{measure}")
            ]
            assert len(parts) == 51
            other = sum(
                _csv_value(csv_totals[area], f"{prefix}5966{i}")
                for area in ("OA", "PR")
            )
            assert (
                abs(facts[f"eitc_{group}_{kind}"].value - sum(parts) - other)
                <= tolerance
            )


def test_table_2_5_is_a_separate_series(year, national):
    """Historic Table 2 warns that its US totals may not be comparable."""
    _, _, facts = national
    table = load_source_package(f"soi-table-2-5-eitc-agi-children-{year}").build_facts(
        year
    )
    keys = {build_semantic_fact_key(f) for f in table}
    values = {f.source_record_id: f.value for f in table}
    for n, (group, category) in enumerate(GROUPS):
        for j, (kind, measure) in enumerate(
            (("returns", "eitc_returns"), ("amount", "eitc_total"))
        ):
            fact = facts[f"eitc_{group}_{kind}"]
            assert build_semantic_fact_key(fact) not in keys
            record = f"irs_soi.ty{year}.table_2_5.eitc_by_agi_children.{category}.total.{measure}"
            ratio = fact.value / values[record]
            assert 0.92 <= ratio < 1
            assert round(ratio, 4) == RATIOS[year][n][j]
