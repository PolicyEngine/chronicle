"""Source packages for PolicyEngine/chronicle#483, UK firm sources wave 1: the files
downloaded for the wave on 14 December 2026.

DBT business population estimates 2025 (Tables 1, 2, 3 and 5); HMRC Corporation Tax
statistics 2026 (Tables 6A/6B and 9A/9B); HMRC R&D tax credit statistics, September
2026 (RD1, RD4, RD6 2024-25); HMRC Employment Allowance take-up, 2024 to 2025 tax year;
ONS ASHE Table 4.7a, 2025 revised; and VOA non-domestic rating stock of properties,
March 2026 (Tables SOP2.1 to SOP2.3). The published figures below are written in, so
that a re-pin that moves one of them fails.
"""

from __future__ import annotations

from collections import Counter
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
GENERATOR = ROOT / "scripts/build_uk_firm_wave1b_packages.py"
BPE1, BPE2, BPE3, BPE5 = (f"dbt-bpe-2025-table-{n}" for n in (1, 2, 3, 5))
CT_BANDS = "hmrc-corporation-tax-liability-bands-2026"
CT_SECTIONS = "hmrc-corporation-tax-sic-sections-2026"
RD = "hmrc-rd-tax-credits-2026"
EA = "hmrc-employment-allowance-take-up-2024-25"
ASHE4 = "ons-ashe-table4-annual-pay-gross-2025-revised"
ASHE2 = "ons-ashe-table2-annual-pay-gross-2025-revised"
VOA_EW = "voa-ndr-rv-bands-sector-england-wales-2026"
VOA_E = "voa-ndr-rv-bands-sector-england-2026"
VOA_W = "voa-ndr-rv-bands-sector-wales-2026"
# package id -> (artifact year, record sets, facts, provenance class)
PACKAGES = {
    BPE1: (2025, 1, 75, "model_output"),
    BPE2: (2025, 4, 148, "model_output"),
    BPE3: (2025, 8, 119, "model_output"),
    BPE5: (2025, 17, 661, "model_output"),
    CT_BANDS: (2026, 12, 180, "administrative"),
    CT_SECTIONS: (2026, 12, 252, "administrative"),
    RD: (2026, 33, 342, "administrative"),
    EA: (2024, 9, 99, "administrative"),
    ASHE4: (2025, 173, 9108, "survey_aggregate"),
    VOA_EW: (2026, 1, 190, "administrative"),
    VOA_E: (2026, 1, 190, "administrative"),
    VOA_W: (2026, 1, 190, "administrative"),
}
# Files downloaded for the wave: data directory -> (file, sha256, bytes)
NEW_ARTIFACTS = {
    "dbt/business_population_estimates_2025": (
        "BPE_2025_detailed_tables.xlsx",
        "223790dfd61d41d5866b747f2ea24535cef0db754ee261ae9a2d88bba9f478d7",
        634_622,
    ),
    "hmrc/corporation_tax_statistics_2026": (
        "corporation_tax_data_tables_2026.ods",
        "d1a1ea0e9ae5c8e3045c99d5b1aad242b659d955d9569df4d202feac9b24aa21",
        71_415,
    ),
    "hmrc/rd_tax_credits_2026": (
        "rd_tax_credits_main_tables_2026.ods",
        "efc2238695c40dc4273acc8846f9057bbe582ff04c951c75085c32632c004324",
        24_793,
    ),
    "hmrc/employment_allowance_take_up_2024_25": (
        "Employment_Allowance_2024-2025.ods",
        "3848abed310515a0882c5f59a34b0b5e2f350155965f22ff3b173b55a0ceaaf0",
        32_709,
    ),
    "ons/ashe_table4_2025_revised": (
        "ashetable42025revised.zip",
        "df87c313d1cb40bf499f1ec001076bcb9c9884c6443d76b186f09e84ff614bc3",
        2_961_773,
    ),
    "voa/ndr_stock_of_properties_2026": (
        "ndr_stock_of_properties_2026.zip",
        "722d59ae5894ba77e08f5eea39f7eb8cf69285b2ef93bf5e2c7b6a21ff643961",
        1_076_301,
    ),
}
PRIVATE = {"dbt_bpe_sector": "private_sector"}

_CACHE: dict[str, list] = {}


def _facts(package_id: str) -> list:
    if package_id not in _CACHE:
        year = PACKAGES[package_id][0] if package_id in PACKAGES else 2025
        _CACHE[package_id] = load_source_package(package_id).build_facts(year)
    return _CACHE[package_id]


def _value(
    package_id: str,
    concept: str,
    *,
    geography: str = "K02000001",
    period: object = None,
    **filters,
) -> object:
    (value,) = [
        fact.value
        for fact in _facts(package_id)
        if fact.measure.concept == concept
        and fact.filters == filters
        and fact.geography.id == geography
        and (period is None or fact.period.value == period)
    ]
    return value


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


@pytest.mark.parametrize("directory", sorted(NEW_ARTIFACTS))
def test_new_manifests_pin_the_committed_bytes(directory):
    data = ROOT / "db/data" / directory
    manifest = yaml.safe_load((data / "manifest.yaml").read_text(encoding="utf-8"))
    assert manifest["license"] == "Open Government Licence v3.0"
    assert manifest["source_id"] == directory.split("/")[0]
    ((_, entry),) = manifest["files"].items()
    filename, sha256, size = NEW_ARTIFACTS[directory]
    assert entry["filename"] == filename
    assert entry["fetched_at"].startswith("2026-12-14T")
    content = (data / filename).read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"] == sha256
    assert len(content) == entry["size_bytes"] == size
    if "storage" in entry:
        assert entry["storage"]["r2"]["uri"].endswith(f"/{sha256}/{filename}")


def test_new_packages_share_no_semantic_key():
    seen: Counter = Counter()
    for package_id in PACKAGES:
        seen.update({build_semantic_fact_key(fact) for fact in _facts(package_id)})
    assert max(seen.values()) == 1


def test_bpe_published_values():
    assert _value(BPE1, "dbt.bpe_businesses", **PRIVATE) == 5_690_265
    assert _value(BPE1, "dbt.bpe_employment", **PRIVATE) == 28_128_000
    assert _value(BPE1, "dbt.bpe_turnover", **PRIVATE) == 5_524_662_000_000
    assert (
        _value(
            BPE1,
            "dbt.bpe_businesses",
            **PRIVATE,
            **{"dbt_bpe_employer_status": "employer"},
        )
        == 1_417_730
    )
    assert _value(BPE2, "dbt.bpe_businesses") == 5_786_945
    assert (
        _value(BPE2, "dbt.bpe_businesses", **{"dbt_bpe_sector": "non_profit"}) == 84_145
    )
    assert (
        _value(
            BPE2,
            "dbt.bpe_businesses",
            **PRIVATE,
            **{"dbt_bpe_employee_size_band": "0_or_1"},
        )
        == 4_386_705
    )
    assert (
        _value(
            BPE3,
            "dbt.bpe_businesses",
            **PRIVATE,
            **{"dbt_bpe_legal_status": "companies"},
        )
        == 2_103_615
    )
    assert _value(BPE5, "dbt.bpe_businesses", **PRIVATE, sic2007_section="A") == 147_460
    assert (
        _value(
            BPE5,
            "dbt.bpe_businesses",
            **PRIVATE,
            **{"dbt_bpe_employee_size_band": "500_or_more"},
        )
        == 4_040
    )


def test_bpe_suppressed_cells_carry_no_fact():
    # Table 3, companies with 250 to 499 employees: employment and turnover are [c].
    companies = {
        fact.measure.concept
        for fact in _facts(BPE3)
        if fact.filters.get("dbt_bpe_legal_status") == "companies"
        and fact.filters.get("dbt_bpe_employee_size_band") == "250_to_499"
    }
    assert companies == {"dbt.bpe_businesses"}


def test_corporation_tax_published_values():
    assert _value(CT_BANDS, "hmrc.ct_liability", period=2024) == 87_945_000_000
    assert _value(CT_BANDS, "hmrc.ct_companies", period=2024) == 3_314_085
    assert (
        _value(
            CT_BANDS,
            "hmrc.ct_companies",
            period=2024,
            **{"hmrc_ct_liability_status": "positive"},
        )
        == 1_637_230
    )
    assert (
        _value(
            CT_BANDS,
            "hmrc.ct_companies",
            period=2024,
            **{"hmrc_ct_liability_band": "zero"},
        )
        == 1_676_855
    )
    assert (
        _value(CT_SECTIONS, "hmrc.ct_liability", period=2024, sic2007_section="K")
        == 21_738_000_000
    )
    # The sections' totals are read once, from Tables 9A and 9B.
    assert all(fact.filters for fact in _facts(CT_SECTIONS))
    assert {fact.period.value for fact in _facts(CT_SECTIONS)} == set(range(2019, 2025))


def test_rd_published_values():
    provisional = {"publication_status": "provisional"}
    assert _value(RD, "hmrc.rd_claims", period=2024, **provisional) == 40_325
    assert (
        _value(RD, "hmrc.rd_claimant_companies", period=2024, **provisional) == 37_545
    )
    assert (
        _value(RD, "hmrc.rd_expenditure_claimed", period=2024, **provisional)
        == 50_970_000_000
    )
    assert _value(RD, "hmrc.rd_claims", period=2016) == 53_015
    assert (
        _value(
            RD,
            "hmrc.rd_claims",
            period=2024,
            **provisional,
            sic2007_section="C",
            **{"hmrc_rd_scheme": "sme_scheme"},
        )
        == 5_665
    )
    # '<10' and 'N/A' cells carry no fact.
    mining = [
        fact
        for fact in _facts(RD)
        if fact.filters.get("sic2007_section") == "B"
        and fact.filters.get("hmrc_rd_scheme") == "merged_rdec_large_companies"
    ]
    assert mining == []


def test_employment_allowance_published_values():
    concept = "hmrc.employment_allowance_employers_benefitting"
    assert _value(EA, concept, period=2024) == 1_223_000
    assert _value(EA, concept, period=2024, geography="E12000007") == 219_000
    assert _value(EA, concept, period=2024, geography="W92000004") == 49_000
    assert (
        _value(EA, concept, period=2024, **{"hmrc_ea_employer_size_band": "1_9"})
        == 1_049_000
    )
    assert not [
        fact
        for fact in _facts(EA)
        if fact.filters.get("hmrc_ea_employer_size_band") == "250_plus"
    ]


def test_ashe_table4_published_values():
    shared = {"sex": "all", "working_pattern": "all", "statistic": "estimate"}
    means = {
        fact.filters.get("sic2007_section"): fact.value
        for fact in _facts(ASHE4)
        if fact.filters.get("sex") == "all"
        and fact.filters.get("working_pattern") == "all"
        and fact.aggregation.method == "mean"
        and "sic2007_section" in fact.filters
    }
    assert means["C"] == 43_879.2
    assert means["A"] == 29_689.3
    assert "U" not in means  # printed 'x'
    assert (
        _value(
            ASHE4,
            "ons.ashe_annual_pay_jobs",
            **shared,
            sic2007_summary_category="all_classified",
        )
        == 24_882_000
    )


def test_ashe_table4_leaves_the_all_employees_row_to_table2():
    table2 = {build_semantic_fact_key(fact) for fact in _facts(ASHE2)}
    table4 = {build_semantic_fact_key(fact) for fact in _facts(ASHE4)}
    assert not table2 & table4
    assert all(
        fact.filters.keys()
        - {"sex", "working_pattern", "statistic", "earnings_percentile"}
        for fact in _facts(ASHE4)
    )


def test_voa_published_values():
    assert (
        _value(VOA_EW, "voa.ndr_rateable_properties", geography="K04000001")
        == 2_138_260
    )
    assert (
        _value(VOA_EW, "voa.ndr_total_rateable_value", geography="K04000001")
        == 70_853_994_000
    )
    assert (
        _value(VOA_W, "voa.ndr_rateable_properties", geography="W92000004") == 124_790
    )
    assert {fact.geography.id for fact in _facts(VOA_E)} == {"E92000001"}
    assert {fact.period.value for fact in _facts(VOA_E)} == {"2026-03"}
