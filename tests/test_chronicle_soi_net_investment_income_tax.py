"""Form 8960 line 17 in Historic Table 2 and the district files (#488)."""

from dataclasses import replace

import pytest
from openpyxl.utils import column_index_from_string, get_column_letter

from chronicle.consumer_contract import build_semantic_fact_key
from chronicle.source_package import load_source_package
from tests import test_chronicle_soi_district_agi_classes as districts
from tests.test_chronicle_soi_ht2_2023 import _state
from tests.test_chronicle_soi_ht2_us_charitable import (
    EDITIONS,
    INCOME_RANGE_BY_STUB,
    _cell,
    _csv_rows,
    _facts,
)

RETURNS = "net_investment_income_tax_returns"
AMOUNT = "net_investment_income_tax_amount"
COLUMNS = {RETURNS: "N85300", AMOUNT: "A85300"}


@pytest.fixture(scope="module", params=[2022, 2023])
def table(request):
    year = request.param
    national, broad, filename = EDITIONS[year]
    rows = _csv_rows(filename)
    facts = {}
    for package in (national, broad):
        for fact in _facts(package, year).values():
            measure = fact.layout.measure_id
            if measure not in COLUMNS:
                continue
            area = _state(fact)
            key = (area, fact.layout.groupby_value_id, measure)
            assert key not in facts
            facts[key] = fact
    return year, rows, facts


def test_every_fact_matches_its_csv_cell(table):
    year, rows, facts = table
    assert len(facts) == 124
    for (area, stub), row in rows.items():
        if area in {"PR", "OA"} or (area != "US" and stub):
            continue
        for measure, column in COLUMNS.items():
            fact = facts[area, INCOME_RANGE_BY_STUB[stub], measure]
            assert fact.period.value == year
            assert fact.layout.source_column_id == column
            assert fact.measure.concept == (
                "irs_soi.net_investment_income_tax"
                if measure == AMOUNT
                else "irs_soi.returns_with_net_investment_income_tax"
            )
            assert fact.measure.unit == ("usd" if measure == AMOUNT else "count")
            assert fact.value == _cell(row, column), fact.source_record_id


def test_us_all_returns(table):
    year, _, facts = table
    returns, thousands = {2022: (7_099_040, 40_661_545), 2023: (8_100_650, 39_129_479)}[
        year
    ]
    assert facts["US", "all", RETURNS].value == returns
    assert facts["US", "all", AMOUNT].value == thousands * 1000


@pytest.mark.parametrize("measure", COLUMNS)
def test_states_and_other_areas(table, measure):
    year, rows, facts = table
    states = [
        f.value
        for (area, band, mid), f in facts.items()
        if area != "US" and band == "all" and mid == measure
    ]
    assert len(states) == 51
    other = sum(_cell(rows[area, 0], COLUMNS[measure]) for area in ("OA", "PR"))
    # Counts are rounded to tens. Pin the observed excess, amounts agree exactly.
    gap = sum(states) + other - facts["US", "all", measure].value
    assert gap == ({2022: 30, 2023: 20}[year] if measure == RETURNS else 0)


@pytest.mark.parametrize("measure", COLUMNS)
def test_income_classes(table, measure):
    year, _, facts = table
    total = sum(
        facts["US", INCOME_RANGE_BY_STUB[i], measure].value for i in range(1, 11)
    )
    # Only the 2023 return counts differ, by one rounding increment.
    gap = total - facts["US", "all", measure].value
    assert gap == (10 if year == 2023 and measure == RETURNS else 0)


@districts.FILES
def test_only_districts_retain_both_measures(district):
    facts = districts._facts(district)
    for measure in COLUMNS:
        selected = [f for f in facts.values() if f.layout.measure_id == measure]
        assert len(selected) == len({f.geography.id for f in selected}) == 436
        assert all(f.geography.level == "congressional_district" for f in selected)


def test_restored_us_total_breaks_rule_449():
    package = load_source_package("soi-congressional-district-2022")
    sets = {
        rs.payload["record_set_id"].split(".")[-1]: rs for rs in package.record_sets
    }
    us = sets["all_returns_us_total"]
    measure = next(
        m for m in sets["all_returns"].payload["measures"] if m["measure_id"] == RETURNS
    )
    us.payload["measures"].append(measure)
    # Build just the mutated total row without the other rows' label declarations.
    mutant = replace(
        package,
        artifact=replace(
            package.artifact, selected_rows=package.artifact.selected_rows[:1]
        ),
        record_sets=(us,),
        dimension_labels=None,
        dimension_value_labels=None,
    )
    totals = mutant.build_facts(2022)
    national = _facts(EDITIONS[2022][0], 2022)
    keys = {f.source_record_id: build_semantic_fact_key(f) for f in totals}
    others = {
        EDITIONS[2022][0]: frozenset(
            build_semantic_fact_key(f) for f in national.values()
        )
    }
    with pytest.raises(AssertionError, match=RETURNS):
        districts._assert_no_shared_keys(keys, others)


@pytest.mark.parametrize("year", EDITIONS)
@pytest.mark.parametrize("index", [0, 1], ids=["national", "state"])
@pytest.mark.parametrize("column", COLUMNS.values())
def test_adjacent_column_fails_header_guard(year, index, column):
    package = load_source_package(EDITIONS[year][index])
    measures = package.record_sets[0].payload["measures"]
    measure = next(m for m in measures if m.get("source_column_id") == column)
    measure["column"] = get_column_letter(
        column_index_from_string(measure["column"]) + 1
    )
    with pytest.raises(ValueError, match=f"expected column header '{column}'"):
        package.build_facts(year)
