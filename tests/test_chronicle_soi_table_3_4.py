"""Compare Table 3.4 facts with the IRS workbooks, including display-only marks."""

from dataclasses import replace
from pathlib import Path

import pytest
import xlrd

from chronicle.consumer_contract import (
    consumer_fact_row,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package, validate_source_package
from chronicle.sources.cells import build_source_cell_key, validate_source_cells

DATA = Path(__file__).resolve().parents[1] / "db/data/irs_soi/table_3_4"
JOINT = "37_percent_or_form_8615"
DIMENSION = "highest_marginal_tax_rate_class"
COLUMNS = {
    "B": "return_count",
    "C": "adjusted_gross_income_less_deficit",
    "D": "modified_taxable_income_at_all_rates",
    "E": "modified_taxable_income_at_marginal_rate",
    "F": "tax_generated_at_all_rates",
    "G": "tax_generated_at_marginal_rate",
    "H": "income_tax_after_credits",
    "K": "alternative_minimum_tax_returns",
    "L": "alternative_minimum_tax_amount",
    "M": "net_investment_income_tax_returns",
    "N": "net_investment_income_tax_amount",
}


@pytest.fixture(scope="module", params=[2022, 2023])
def built(request):
    year = request.param
    book = xlrd.open_workbook(DATA / f"{year % 100}in34tr.xls", formatting_info=True)
    package = load_source_package("soi-table-3-4")
    cells = package.build_source_cells(year)
    facts = package.build_facts(year, cells=cells)
    return year, book, cells, facts


def test_validation_and_coverage(built):
    year, _, cells, facts = built
    report = validate_source_package("soi-table-3-4", year=year)
    assert report.valid, report.errors
    assert validate_source_cells(cells).valid
    assert validate_facts(facts).valid
    contract = validate_consumer_fact_contract(facts)
    assert contract.valid, contract.errors
    assert (
        len(facts)
        == report.counts["source_record_count"]
        == {2022: 176, 2023: 174}[year]
    )


def test_each_published_cell_and_mark(built):
    year, book, cells, facts = built
    sheet = book.sheet_by_name("TBL34")
    addresses = {build_source_cell_key(c): c.address for c in cells}
    remaining = {(f.layout.groupby_value_id, f.layout.measure_id): f for f in facts}
    assert len(remaining) == len(facts)
    withheld = set()
    for row in range(10, 26):
        label = sheet.cell_value(row - 1, 0)
        key = (
            "all"
            if row == 10
            else label.lower().replace("(", "").replace(")", "").replace(" ", "_")
        )
        for column, measure in COLUMNS.items():
            address = f"{column}{row}"
            cell = sheet.cell(row - 1, ord(column) - 65)
            xf = book.xf_list[cell.xf_index]
            sections = book.format_map[xf.format_key].format_str.split(";")
            section = (
                sections[2] if not cell.value and len(sections) > 2 else sections[0]
            )
            stars = "*" * section.count("*")
            if section == '"**"':
                withheld.add(address)
                assert (key, measure) not in remaining
                continue
            expected = JOINT if stars == "**" else key
            fact = remaining.pop((expected, measure))
            assert fact.period.value == year
            assert fact.filters == {DIMENSION: expected}
            assert fact.layout.groupby_dimension == DIMENSION
            assert fact.layout.table_record_kind == ("total" if row == 10 else "detail")
            assert address in {addresses[k] for k in fact.source_cell_keys}
            count = column in "BKM"
            assert fact.measure.unit == ("count" if count else "usd")
            assert fact.value == cell.value * (1 if count else 1000)
            if stars == "**":
                notes = fact.measure.concept_evidence_notes
                assert "IRS ** combined" in notes and "Form 8615" in notes
                assert f"{column}25" in {addresses[k] for k in fact.source_cell_keys}
    assert not remaining
    assert withheld == ({"K25", "L25"} if year == 2023 else set())


def test_highest_marginal_rate_labels_and_constraints(built):
    _, book, _, facts = built
    for fact in facts:
        layout = fact.layout
        row = book.sheet_by_index(0).cell_value(9 + layout.groupby_ordinal, 0)
        assert row in layout.groupby_value_label
        assert "highest marginal rate" in layout.groupby_value_label
        assert "highest marginal rate" in layout.measure_label
        assert "highest marginal rate" in layout.groupby_dimension_label
        rates = [
            (c.operator, c.value, c.unit)
            for c in fact.constraints
            if c.variable == "highest_marginal_tax_rate"
        ]
        if row in {"All tax rates", "Form 8615"} or layout.groupby_value_id == JOINT:
            assert not rates
        else:
            assert rates == [("==", int(row.split()[0]), "percent")]


def test_class_sums_and_published_examples(built):
    year, _, _, facts = built
    values = {(f.layout.groupby_ordinal, f.layout.measure_id): f.value for f in facts}
    for col, measure in COLUMNS.items():
        detail = sum(values.get((i, measure), 0) for i in range(1, 16))
        assert abs(detail - values[0, measure]) <= (2 if col in "BKM" else 2000)
    assert values[1, COLUMNS["G"]] == 0
    assert (
        tuple(values[14, COLUMNS[c]] for c in "BEG")
        == {
            2022: (1_164_397, 1_216_136_265_000, 449_970_418_000),
            2023: (1_097_850, 1_159_707_580_000, 429_091_805_000),
        }[year]
    )
    assert (
        values[0, COLUMNS["H"]]
        == {
            2022: 2_098_923_017_000,
            2023: 2_108_587_001_000,
        }[year]
    )


@pytest.mark.parametrize("address", ["A1", "B3", "D4", "E5", "L6", "A9", "A17", "A25"])
def test_rejects_changed_layout(built, address):
    year, _, cells, _ = built
    changed = [
        replace(c, raw_value=f"wrong {address}") if c.address == address else c
        for c in cells
    ]
    with pytest.raises(ValueError, match=address):
        load_source_package("soi-table-3-4").build_facts(year, cells=changed)


def test_exported_minimum_tax_class():
    facts = load_source_package("soi-table-3-4").build_facts(2023)
    joint = {}
    for fact in facts:
        if fact.layout.measure_id not in (COLUMNS["K"], COLUMNS["L"]):
            continue
        row = consumer_fact_row(fact)
        assert row["dimensions"][DIMENSION] != "37_percent"
        if row["dimensions"][DIMENSION] != JOINT:
            continue
        joint[fact.layout.measure_id] = row["value"]
        assert row["dimension_value_labels"][DIMENSION][JOINT] == (
            "Returns by highest marginal rate: 37 percent or Form 8615"
        )
        assert row["universe_constraints"]["constraints"] == [
            {"variable": DIMENSION, "operator": "==", "value": JOINT, "role": "filter"}
        ]
    assert joint == {COLUMNS["K"]: 11_751, COLUMNS["L"]: 546_451_000}


def test_shared_measure_concepts(built):
    _, _, _, facts = built
    expected = {
        COLUMNS["B"]: "irs_soi.individual_income_tax_returns",
        COLUMNS["C"]: "us:statutes/26/62#adjusted_gross_income",
        COLUMNS["D"]: "irs_soi.modified_taxable_income_at_all_rates",
        COLUMNS["E"]: "irs_soi.modified_taxable_income_at_marginal_rate",
        COLUMNS["F"]: "irs_soi.tax_generated_at_all_rates",
        COLUMNS["G"]: "irs_soi.tax_generated_at_marginal_rate",
        COLUMNS["H"]: "irs_soi.income_tax_after_credits",
        COLUMNS["K"]: "irs_soi.returns_with_alternative_minimum_tax",
        COLUMNS["L"]: "irs_soi.alternative_minimum_tax",
        COLUMNS["M"]: "irs_soi.returns_with_net_investment_income_tax",
        COLUMNS["N"]: "irs_soi.net_investment_income_tax",
    }
    for fact in facts:
        measure = fact.layout.measure_id
        if measure in expected:
            assert fact.measure.concept == expected[measure]
