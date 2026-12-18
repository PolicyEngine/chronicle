"""HMRC Corporation Tax statistics 2026 packages for PolicyEngine/chronicle#484.

Tables 1A, 1B, 3A/3B, 5A/5B, 10A/10B, 11A/11B, 12A/12B and 14A/14B, from the workbook
wave 1 (PolicyEngine/chronicle#483) pinned for Tables 6A/6B and 9A/9B. The published
figures below are written in, so that a re-pin that moves one of them fails.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from pathlib import Path
import runpy

import pytest

from chronicle.bundle import UK_BUNDLE_SOURCES, _dimension_label_reports
from chronicle.consumer_contract import (
    build_semantic_fact_key,
    consumer_fact_rows,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.source_package import (
    SOURCE_PACKAGE_ALIASES,
    load_source_package,
    validate_source_package,
)

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "scripts/build_uk_firm_wave2_ct_packages.py"
RECEIPTS = "hmrc-corporation-tax-receipts-by-type-2026"
RECEIPTS_SIC = "hmrc-corporation-tax-receipts-by-sic-section-2026"
PROFITS = "hmrc-corporation-tax-profits-losses-2026"
PROFITS_SIC = "hmrc-corporation-tax-profits-losses-by-sic-section-2026"
TURNOVER = "hmrc-corporation-tax-turnover-bands-2026"
SIZE = "hmrc-corporation-tax-company-size-2026"
ALLOWANCES = "hmrc-corporation-tax-capital-allowances-2026"
EXPENDITURE = "hmrc-corporation-tax-capital-allowances-qualifying-expenditure-2026"
# package id -> (record sets, facts)
PACKAGES = {
    RECEIPTS: (6, 47),
    RECEIPTS_SIC: (6, 120),
    PROFITS: (103, 186),
    PROFITS_SIC: (15, 377),
    TURNOVER: (12, 150),
    SIZE: (12, 72),
    ALLOWANCES: (12, 92),
    EXPENDITURE: (12, 60),
}
# Wave 1's packages from the same workbook.
PARTNERS = (
    "hmrc-corporation-tax-liability-bands-2026",
    "hmrc-corporation-tax-sic-sections-2026",
)
MILLION = 1_000_000

_CACHE: dict[str, list] = {}


def _facts(package_id: str) -> list:
    if package_id not in _CACHE:
        _CACHE[package_id] = load_source_package(package_id).build_facts(2026)
    return _CACHE[package_id]


def _values(package_id: str, concept: str, **filters) -> dict:
    """period -> value, for facts of ``concept`` with exactly ``filters``."""
    return {
        fact.period.value: fact.value
        for fact in _facts(package_id)
        if fact.measure.concept == concept and fact.filters == filters
    }


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_packages_validate_and_register(package_id):
    record_sets, count = PACKAGES[package_id]
    package_dir = ROOT / "packages" / SOURCE_PACKAGE_ALIASES[package_id]
    report = validate_source_package(package_dir, year=2026)
    assert report.valid, report.to_dict()
    assert not report.warnings
    assert report.counts["record_set_count"] == record_sets
    assert package_id in UK_BUNDLE_SOURCES
    built = _facts(package_id)
    assert len(built) == count
    assert validate_facts(built).valid
    assert {fact.provenance_class for fact in built} == {"administrative"}
    assert {fact.geography.id for fact in built} == {"K02000001"}
    assert {fact.period.type for fact in built} == {"fiscal_year"}
    assert max(Counter(build_semantic_fact_key(fact) for fact in built).values()) == 1
    # consumer_fact_rows refuses facts without the raw R2 link, which publish-raw
    # adds; give in-memory copies a placeholder to check the labels a bundle checks.
    placeholder = "r2://ledger-raw/raw/uk/placeholder"
    rows = consumer_fact_rows(
        [
            replace(fact, source=replace(fact.source, raw_r2_uri=placeholder))
            if not fact.source.raw_r2_uri
            else fact
            for fact in built
        ]
    )
    errors, _ = _dimension_label_reports(package_id, rows)
    assert not errors


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_contract_waits_only_on_the_raw_r2_link(package_id):
    """Until a maintainer runs publish-raw, the raw R2 link is the only gap."""
    facts = _facts(package_id)
    contract = validate_consumer_fact_contract(facts).to_dict()
    problems = {(error["code"], error.get("field")) for error in contract["errors"]}
    if facts[0].source.raw_r2_uri:
        assert contract["valid"], contract
    else:
        assert problems == {("missing_contract_provenance", "source.raw_r2_uri")}


def test_generator_reproduces_the_committed_files():
    generator = runpy.run_path(str(GENERATOR))
    assert generator["main"](["--check"]) == 0


def test_no_semantic_key_is_shared_with_wave1_or_between_packages():
    seen: Counter = Counter()
    for package_id in [*PACKAGES, *PARTNERS]:
        seen.update({build_semantic_fact_key(fact) for fact in _facts(package_id)})
    assert max(seen.values()) == 1


def test_receipts_by_type_published_values():
    concept = "hmrc.corporate_tax_receipts"
    onshore = _values(
        RECEIPTS, concept, hmrc_corporate_tax_type="onshore_corporation_tax"
    )
    assert onshore[2025] == pytest.approx(92_895.13028676002 * MILLION)
    assert onshore[2020] == pytest.approx(49_988.38147562057 * MILLION)
    total = _values(RECEIPTS, concept)
    assert total[2020] == pytest.approx(54_238.08321082057 * MILLION)
    assert total[2025] == pytest.approx(100_410.64892254 * MILLION)
    # Empty cells (the tax was not in operation) carry no fact.
    egl = _values(
        RECEIPTS, concept, hmrc_corporate_tax_type="electricity_generator_levy"
    )
    assert sorted(egl) == [2023, 2024, 2025]
    assert {fact.period.value for fact in _facts(RECEIPTS)} == set(range(2020, 2026))


def test_receipts_by_sic_section_published_values():
    concept = "hmrc.corporate_tax_receipts"
    both = {"hmrc_corporate_tax_type": "onshore_and_offshore_corporation_tax"}
    finance = _values(RECEIPTS_SIC, concept, **both, sic2007_section="K")
    assert finance[2025] == pytest.approx(25_333.817037503948 * MILLION)
    n_and_o = _values(RECEIPTS_SIC, concept, **both, hmrc_ct_sector="sections_n_and_o")
    assert n_and_o[2020] == pytest.approx(4_343.050839973589 * MILLION)
    overseas = _values(
        RECEIPTS_SIC, concept, **both, hmrc_ct_sector="overseas_unclassified"
    )
    assert overseas[2024] == pytest.approx(2_902.7970513675295 * MILLION)
    # The Total row is Table 1A's, read there; N and O are only printed combined.
    assert all(len(fact.filters) == 2 for fact in _facts(RECEIPTS_SIC))
    sections = {fact.filters.get("sic2007_section") for fact in _facts(RECEIPTS_SIC)}
    assert "N" not in sections and "O" not in sections


def test_profits_losses_published_values():
    assert _values(PROFITS, "hmrc.ct_trading_profits")[2024] == 454_857 * MILLION
    assert _values(PROFITS, "hmrc.ct_group_relief")[2019] == 128_845 * MILLION
    assert _values(PROFITS, "hmrc.ct_chargeable_at_25_percent")[2024] == (
        77_452 * MILLION
    )
    # [z]: no taper-rate fact before 2023-24; [i]: no carried-back losses in 2024-25.
    assert sorted(_values(PROFITS, "hmrc.ct_chargeable_at_taper_rate")) == [2023, 2024]
    assert 2024 not in _values(PROFITS, "hmrc.ct_carried_back_losses_claimed")
    companies = _values(
        PROFITS, "hmrc.ct_companies", hmrc_ct_return_line="trading_profits"
    )
    assert companies[2024] == 1_739_205
    other = _values(
        PROFITS,
        "hmrc.ct_companies",
        hmrc_ct_return_line="other_reliefs_tax_outstanding_or_overpaid",
    )
    assert other[2019] == 47_765
    # 'Corporation Tax payable' repeats Tables 9A and 9B and is not read here.
    assert "hmrc.ct_liability" not in {f.measure.concept for f in _facts(PROFITS)}
    assert all(
        fact.filters
        for fact in _facts(PROFITS)
        if fact.measure.concept == "hmrc.ct_companies"
    )


def test_profits_losses_by_sic_section_published_values():
    profits = _values(PROFITS_SIC, "hmrc.ct_trading_profits", sic2007_section="K")
    assert profits == {2024: 111_312 * MILLION}
    allowances = _values(PROFITS_SIC, "hmrc.ct_capital_allowances", sic2007_section="C")
    assert allowances == {2024: 23_949 * MILLION}
    # [X]: sections O and P print no gross chargeable gains.
    assert (
        _values(PROFITS_SIC, "hmrc.ct_gross_chargeable_gains", sic2007_section="O")
        == {}
    )
    small = _values(
        PROFITS_SIC,
        "hmrc.ct_companies",
        sic2007_section="F",
        hmrc_ct_rate_category="small_profits_rate",
    )
    assert small == {2024: 139_640}
    other_rates = _values(
        PROFITS_SIC, "hmrc.ct_companies", hmrc_ct_rate_category="other_rates"
    )
    assert other_rates == {2024: 1_515}
    assert _values(PROFITS_SIC, "hmrc.ct_companies", sic2007_section="A") == {
        2024: 32_575
    }
    # The Total column and 'Corporation Tax payable' repeat Tables 3A, 6A, 9A, 9B and
    # 12A, which hold them; every fact names a section or a rate category.
    facts = _facts(PROFITS_SIC)
    assert "hmrc.ct_liability" not in {fact.measure.concept for fact in facts}
    assert all(fact.filters for fact in facts)
    assert not [
        fact
        for fact in facts
        if fact.measure.concept != "hmrc.ct_companies"
        and "sic2007_section" not in fact.filters
        and "hmrc_ct_sector" not in fact.filters
    ]


def test_turnover_bands_published_values():
    turnover = "hmrc.ct_trading_turnover"
    assert _values(TURNOVER, turnover, hmrc_ct_turnover_band="over_1b")[2024] == (
        2_031_429 * MILLION
    )
    assert _values(TURNOVER, turnover)[2019] == 4_460_884 * MILLION
    # The band 0 row of Table 10A prints '-': no fact.
    assert _values(TURNOVER, turnover, hmrc_ct_turnover_band="zero") == {}
    companies = "hmrc.ct_companies"
    assert _values(TURNOVER, companies, hmrc_ct_turnover_band="zero")[2019] == 158_870
    assert _values(TURNOVER, companies, hmrc_ct_turnover_band="unknown")[2024] == (
        666_405
    )
    # Table 10B's Total is Table 9B's all-companies row, read there.
    assert _values(TURNOVER, companies) == {}


def test_company_size_published_values():
    assert _values(SIZE, "hmrc.ct_liability", hmrc_ct_company_size="micro")[2024] == (
        12_319 * MILLION
    )
    sme = _values(
        SIZE,
        "hmrc.ct_companies",
        hmrc_ct_company_size="sme",
        hmrc_ct_liability_status="positive",
    )
    assert sme[2024] == 1_565_700
    # The 'All' rows repeat Tables 9A and 9B and are not read here.
    assert all("hmrc_ct_company_size" in fact.filters for fact in _facts(SIZE))


def test_capital_allowances_published_values():
    amount = "hmrc.ct_capital_allowances"
    kind = "hmrc_ct_capital_allowance_type"
    assert _values(ALLOWANCES, amount)[2024] == 154_997 * MILLION
    assert _values(ALLOWANCES, amount, **{kind: "machinery_and_plant"})[2022] == (
        144_045 * MILLION
    )
    # [X] in 2021-22 to 2023-24, [z] before 2021-22.
    assert sorted(_values(ALLOWANCES, amount, **{kind: "enterprise_zones"})) == [
        2019,
        2020,
        2024,
    ]
    assert sorted(_values(ALLOWANCES, amount, **{kind: "zero_emissions_cars"})) == [
        2021,
        2022,
        2023,
        2024,
    ]
    companies = "hmrc.ct_companies"
    assert _values(ALLOWANCES, companies, **{kind: "any"})[2024] == 1_068_905
    assert (
        _values(ALLOWANCES, companies, **{kind: "annual_investment_allowance"})[2019]
        == 739_610
    )
    assert _values(ALLOWANCES, companies) == {}


def test_qualifying_expenditure_published_values():
    amount = "hmrc.ct_capital_allowances_qualifying_expenditure"
    kind = "hmrc_ct_qualifying_expenditure_type"
    first_year = _values(
        EXPENDITURE, amount, **{kind: "first_year_allowance_machinery_and_plant"}
    )
    assert first_year[2021] == 38_066 * MILLION
    assert _values(EXPENDITURE, amount)[2024] == 192_317 * MILLION
    assert _values(EXPENDITURE, "hmrc.ct_companies", **{kind: "any"})[2024] == 823_565
    assert _values(EXPENDITURE, "hmrc.ct_companies") == {}


def test_overlapping_rows_are_subtotals_and_totals_match_across_tables():
    """Rows that other rows of the same dimension sum to are subtotal-kind (review of
    #496), and the B tables' Total rows are total-kind as the A tables' are."""

    def kinds(package_id: str, dimension: str) -> dict:
        found: dict = {}
        for fact in _facts(package_id):
            value = fact.filters.get(dimension, "<total>")
            found.setdefault(value, set()).add(fact.layout.table_record_kind)
        return found

    receipts = kinds(RECEIPTS, "hmrc_corporate_tax_type")
    assert receipts["onshore_and_offshore_corporation_tax"] == {"subtotal"}
    assert receipts["<total>"] == {"total"}
    assert {"detail"} == receipts["bank_levy"] == receipts["onshore_corporation_tax"]
    size = kinds(SIZE, "hmrc_ct_company_size")
    assert size["sme"] == {"subtotal"}
    assert size["micro"] == size["large"] == {"detail"}
    for package_id, dimension in (
        (ALLOWANCES, "hmrc_ct_capital_allowance_type"),
        (EXPENDITURE, "hmrc_ct_qualifying_expenditure_type"),
    ):
        found = kinds(package_id, dimension)
        # Table A's Total (no filter) and Table B's Total ('any') are both total-kind.
        assert found["<total>"] == found["any"] == {"total"}
    assert kinds(ALLOWANCES, "hmrc_ct_capital_allowance_type")[
        "annual_investment_allowance"
    ] == {"subtotal"}
