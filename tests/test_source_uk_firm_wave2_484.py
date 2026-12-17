"""Source packages for PolicyEngine/chronicle#484, UK firm sources wave 2.

ONS ASHE Table 4.7b (the coefficients of variation for Table 4.7a), 2025 revised; and
VOA non-domestic rating stock of properties, March 2026, Table SOP1.2 (property types)
and Tables SOP3.1 and SOP3.2 (stock by administrative area, 31 March 2024 to 2026).
All four read files wave 1 (PolicyEngine/chronicle#483) pinned. The published figures
below are written in, so that a re-pin that moves one of them fails.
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
GENERATOR = ROOT / "scripts/build_uk_firm_wave2_packages.py"
ASHE4_CV = "ons-ashe-table4-annual-pay-gross-cv-2025-revised"
TYPES = "voa-ndr-property-types-2026"
COUNTS = "voa-ndr-stock-count-by-area-2026"
VALUES = "voa-ndr-stock-rv-by-area-2026"
# package id -> (artifact year, record sets, facts, provenance class)
PACKAGES = {
    ASHE4_CV: (2025, 173, 9108, "survey_aggregate"),
    TYPES: (2026, 6, 542, "administrative"),
    COUNTS: (2026, 3, 1074, "administrative"),
    VALUES: (2026, 3, 1074, "administrative"),
}
# Registered packages the new ones could collide with: the same file's other tables
# and the same concepts.
PARTNERS = {
    "ons-ashe-table4-annual-pay-gross-2025-revised": 2025,
    "ons-ashe-table2-annual-pay-gross-cv-2025-revised": 2025,
    "voa-ndr-rv-bands-sector-england-wales-2026": 2026,
    "voa-ndr-rv-bands-sector-england-2026": 2026,
    "voa-ndr-rv-bands-sector-wales-2026": 2026,
}
ALL = {"sex": "all", "working_pattern": "all"}

_CACHE: dict[str, list] = {}


def _facts(package_id: str) -> list:
    if package_id not in _CACHE:
        year = (
            PACKAGES[package_id][0] if package_id in PACKAGES else PARTNERS[package_id]
        )
        _CACHE[package_id] = load_source_package(package_id).build_facts(year)
    return _CACHE[package_id]


def _values(package_id: str, concept: str, **filters) -> dict:
    """(geography, period, aggregation) -> value, for facts with exactly ``filters``."""
    return {
        (fact.geography.id, fact.period.value, fact.aggregation.method): fact.value
        for fact in _facts(package_id)
        if fact.measure.concept == concept and fact.filters == filters
    }


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_packages_validate_and_register(package_id):
    year, record_sets, count, provenance = PACKAGES[package_id]
    package_dir = ROOT / "packages" / SOURCE_PACKAGE_ALIASES[package_id]
    report = validate_source_package(package_dir, year=year)
    assert report.valid, report.to_dict()
    assert not report.warnings
    assert report.counts["record_set_count"] == record_sets
    assert package_id in UK_BUNDLE_SOURCES
    built = _facts(package_id)
    assert len(built) == count
    assert validate_facts(built).valid
    assert {fact.provenance_class for fact in built} == {provenance}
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


def test_no_semantic_key_is_shared_with_the_registered_tables():
    seen: Counter = Counter()
    for package_id in [*PACKAGES, *PARTNERS]:
        seen.update({build_semantic_fact_key(fact) for fact in _facts(package_id)})
    assert max(seen.values()) == 1


def test_ashe_table4_cv_published_values():
    cv = "ons.ashe_gross_annual_pay_coefficient_of_variation"
    jobs = "ons.ashe_annual_pay_jobs_coefficient_of_variation"
    shared = {**ALL, "statistic": "coefficient_of_variation"}
    section_c = _values(ASHE4_CV, cv, **shared, sic2007_section="C")
    assert section_c[("K02000001", 2024, "median")] == 0.9
    assert section_c[("K02000001", 2024, "mean")] == 0.8
    # A CV printed 0 is a value; its unit is per cent, not thousands of jobs.
    all_classified = _values(
        ASHE4_CV, jobs, **shared, sic2007_summary_category="all_classified"
    )
    assert all_classified == {("K02000001", 2024, "sum"): 0}
    assert {fact.measure.unit for fact in _facts(ASHE4_CV)} == {"percent"}


def test_ashe_table4_cv_facts_match_the_estimates_cell_for_cell():
    """A CV is a fact exactly where Table 4.7a's estimate is one."""

    def records(package_id: str, kind: str) -> set:
        return {
            fact.source_record_id.replace(f".annual_pay_gross{kind}.", ".")
            for fact in _facts(package_id)
        }

    assert records(ASHE4_CV, "_cv") == records(
        "ons-ashe-table4-annual-pay-gross-2025-revised", ""
    )
    # ALL EMPLOYEES is Table 2.7b's: the semantic keys above are disjoint from it.


def test_voa_property_types_published_values():
    value = "voa.ndr_rateable_value"
    everything = _values(TYPES, value)
    assert everything[("K04000001", "2026-03", "mean")] == 33_100
    assert everything[("K04000001", "2026-03", "median")] == 8_100
    assert everything[("W92000004", "2026-03", "mean")] == 19_400
    # The All Properties count and total are SOP2's Total rows, read there.
    assert not _values(TYPES, "voa.ndr_rateable_properties")
    hypermarkets = _values(TYPES, value, voa_ndr_shop_type="cs8")
    assert hypermarkets[("K04000001", "2026-03", "median")] == 1_510_000
    assert hypermarkets[("K04000001", "2026-03", "mean")] == 1_320_200
    # Wales's hypermarkets are printed '[c]' and are not derived.
    assert not [
        fact
        for fact in _facts(TYPES)
        if fact.filters.get("voa_ndr_shop_type") == "cs8"
        and fact.geography.id == "W92000004"
    ]
    commercial = _values(
        TYPES, "voa.ndr_rateable_properties", voa_ndr_property_type_group="c"
    )
    assert commercial[("K04000001", "2026-03", "sum")] == 1_609_570
    docks = _values(TYPES, "voa.ndr_rateable_properties", voa_ndr_property_type="fd")
    assert docks[("E92000001", "2026-03", "sum")] == 120
    # Each row carries its own level's filter only.
    assert all(len(fact.filters) <= 1 for fact in _facts(TYPES))


def test_voa_stock_by_area_published_values():
    counts = _values(COUNTS, "voa.ndr_rateable_properties")
    values = _values(VALUES, "voa.ndr_total_rateable_value")
    assert counts[("K04000001", "2024-03", "sum")] == 2_132_000
    assert counts[("K04000001", "2025-03", "sum")] == 2_129_730
    assert values[("K04000001", "2025-03", "sum")] == 70_943_844_000
    assert counts[("E06000061", "2026-03", "sum")] == 11_950
    assert counts[("W06000023", "2026-03", "sum")] == 7_460
    # The countries' 2026 cells are SOP2's Total rows, read there.
    for package_id in (COUNTS, VALUES):
        periods = {
            fact.period.value
            for fact in _facts(package_id)
            if fact.geography.level == "country"
        }
        assert periods == {"2024-03", "2025-03"}
    # Authorities abolished in a reorganisation are not read: Corby is part of
    # North Northamptonshire.
    assert not [key for key in counts if key[0] == "E07000150"]
    levels = Counter(
        fact.geography.level
        for fact in _facts(COUNTS)
        if fact.period.value == "2025-03"
    )
    assert levels == {"local_authority": 318, "county": 27, "region": 11, "country": 3}
