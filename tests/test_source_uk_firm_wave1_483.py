"""Source packages for PolicyEngine/chronicle#483, UK firm sources wave 1.

ONS UK Business: activity, size and location 2025, Tables 12, 13 and 15; the Blue
Book 2026 supply and use tables' 2024 industry accounts and distributors' trading
margins; public sector employment Table 2 from the June 2026 edition; and ASHE ad hoc
004960's weekly pay by employer size band, 2003 to 2015. The published figures below
are written in, so that a re-pin that moves one of them fails.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace
import hashlib
from pathlib import Path
import runpy

import pytest
import yaml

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
GENERATOR = ROOT / "scripts/build_uk_firm_wave1_packages.py"
T12 = "ons-uk-business-legal-status-industry-employment-2025"
T13 = "ons-uk-business-legal-status-industry-turnover-2025"
T15 = "ons-uk-business-legal-status-region-turnover-2025"
SUT = "ons-supply-use-industry-accounts-margins-2024"
PSE = "ons-public-sector-employment-by-industry-june-2026"
ASHE = "ons-ashe-pay-by-employer-size-2003-2015"
# package id -> (artifact year, record sets, facts, provenance class)
PACKAGES = {
    T12: (2025, 8, 1152, "administrative"),
    T13: (2025, 8, 1584, "administrative"),
    T15: (2025, 8, 1408, "administrative"),
    SUT: (2024, 7, 728, "model_output"),
    PSE: (2026, 4, 32, "survey_aggregate"),
    ASHE: (2015, 64, 512, "survey_aggregate"),
}
# Artifacts this issue adds: data directory -> (file, sha256, bytes)
NEW_ARTIFACTS = {
    "ons/uk_business_2025": (
        "ukbusinessworkbook2025new.xlsx",
        "5e51666eb97e6170051154aa09181fc785558712fa66816d2590aef998a09b6b",
        1_050_564,
    ),
    "ons/supply_use_tables_bb26": (
        "supublicationtablesbb26.xlsx",
        "716c9e023e95cad60d3ca6affb058540887f436ad21a2f3c0f8f01eec0bbeaa8",
        3_160_155,
    ),
    "ons/ashe_pay_by_employer_size_2003_2015": (
        "earningsbyemployersizeband20032015_tcm77-425890.xls",
        "45f2b05e7623971bbd264f5336123248ee6bbdd13fc3bbd784702d7f54247541",
        78_336,
    ),
}


def _facts(package_id: str) -> list:
    return load_source_package(package_id).build_facts(PACKAGES[package_id][0])


def _package(package_id: str) -> dict:
    path = ROOT / "packages" / SOURCE_PACKAGE_ALIASES[package_id] / "source_package.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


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
    placeholder = "r2://ledger-raw/raw/uk/ons/placeholder"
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
        assert package_id != PSE  # its June 2026 workbook is already published
        assert problems == {("missing_contract_provenance", "source.raw_r2_uri")}


def test_generator_reproduces_the_committed_files():
    generator = runpy.run_path(str(GENERATOR))
    assert generator["main"](["--check"]) == 0


@pytest.mark.parametrize("directory", sorted(NEW_ARTIFACTS))
def test_new_manifests_pin_the_committed_bytes(directory):
    data = ROOT / "db/data" / directory
    manifest = yaml.safe_load((data / "manifest.yaml").read_text(encoding="utf-8"))
    assert manifest["license"] == "Open Government Licence v3.0"
    ((_, entry),) = manifest["files"].items()
    filename, sha256, size = NEW_ARTIFACTS[directory]
    assert entry["filename"] == filename
    content = (data / filename).read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"]
    assert hashlib.sha256(content).hexdigest() == sha256
    assert len(content) == entry["size_bytes"] == size
    # publish-raw writes the storage block, and the generator keeps it.
    if "storage" in entry:
        assert entry["storage"]["r2"]["uri"].endswith(f"/{sha256}/{filename}")


def test_pse_sibling_reads_the_june_2026_workbook():
    sibling = _package(PSE)["artifact"]
    table1 = _package("ons-public-sector-employment-june-2026")["artifact"]
    for key in ("resource_package", "resource_directory", "manifest", "vintage"):
        assert sibling[key] == table1[key], key


def _value(package_id: str, *, geography: str = "K02000001", **filters) -> object:
    (value,) = [
        fact.value
        for fact in _facts(package_id)
        if fact.filters == filters and fact.geography.id == geography
    ]
    return value


def test_uk_business_published_values():
    assert _value(T12) == 2_734_615
    assert _value(T13) == 2_734_615
    assert (
        _value(
            T12, **{"uk.firm.legal_status": "company", "uk.firm.employment_band": "0_4"}
        )
        == 1_619_225
    )
    assert _value(T15, geography="E12000007") == 538_315


def _shared_cells() -> dict[str, list[int]]:
    values = defaultdict(list)
    for package_id in (T12, T13, T15):
        for fact in _facts(package_id):
            values[build_semantic_fact_key(fact)].append(fact.value)
    return {key: found for key, found in values.items() if len(found) > 1}


def test_uk_business_tables_keep_every_print_of_the_shared_cells():
    """Note 7: totals across tables may differ by minor amounts."""
    shared = _shared_cells()
    assert Counter(len(found) for found in shared.values()) == {2: 216, 3: 8}
    gaps = [max(found) - min(found) for found in shared.values()]
    assert all(gap % 5 == 0 and gap <= 10 for gap in gaps)
    assert sum(gap > 0 for gap in gaps) == 43


def test_supply_use_published_values():
    facts = _facts(SUT)
    (coe,) = [
        fact.value
        for fact in facts
        if fact.measure.concept == "ons.sut_compensation_of_employees"
        and fact.filters == {"sut_industry": "a01"}
    ]
    assert coe == 3_677_000_000
    (output,) = [
        fact.value
        for fact in facts
        if fact.measure.concept == "ons.sut_output_basic_prices" and not fact.filters
    ]
    assert output == 5_014_582_000_000
    (margins,) = [
        fact.value
        for fact in facts
        if fact.measure.concept == "ons.sut_distributors_trading_margins"
        and not fact.filters
    ]
    assert margins == 0
    (wholesale,) = [
        fact.value
        for fact in facts
        if fact.measure.concept == "ons.sut_distributors_trading_margins"
        and fact.filters == {"sut_product": "cpa_g46"}
    ]
    assert wholesale == -202_054_000_000


def test_public_sector_employment_by_industry_published_values():
    nhs = {
        fact.period.value: fact.value
        for fact in _facts(PSE)
        if fact.measure.concept == "ons.pse_headcount_national_health_service"
    }
    assert nhs == {
        "2025-03": 2_062_000,
        "2025-06": 2_069_000,
        "2025-09": 2_069_000,
        "2025-12": 2_069_000,
    }
    # Table 2's total column, G7AU, is Table 1's series and stays in that package.
    assert not any(fact.measure.source_concept == "ons.g7au" for fact in _facts(PSE))


def test_ashe_published_values_and_series_columns():
    facts = _facts(ASHE)
    all_sizes = {
        (fact.filters["working_pattern"], fact.aggregation.method): fact.value
        for fact in facts
        if fact.period.value == 2003 and "ashe_employer_size_band" not in fact.filters
    }
    assert all_sizes == {
        ("full_time", "median"): 404.0,
        ("full_time", "mean"): 487.1,
        ("all", "median"): 334.8,
        ("all", "mean"): 404.2,
    }
    # Discontinuity years print two columns each; each keeps its own filter, and
    # every id is a string.
    columns = Counter(
        (fact.period.value, fact.filters["ashe_series_column"]) for fact in facts
    )
    assert {type(column) for _, column in columns} == {str}
    by_year = defaultdict(set)
    for year, column in columns:
        by_year[year].add(column)
    assert by_year[2004] == {"cy2004", "cy2004_exc"}
    assert by_year[2006] == {"cy2006", "cy2006_star"}
    assert by_year[2011] == {"cy2011_soc00", "cy2011_soc10"}
    assert set(columns.values()) == {32}
    provisional = {
        fact.filters["ashe_series_column"]
        for fact in facts
        if fact.filters.get("publication_status") == "provisional"
    }
    assert provisional == {"cy2011_soc00", "cy2015p"}
