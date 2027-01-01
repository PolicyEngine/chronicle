"""Tests for merged Chronicle consumer bundles."""

from __future__ import annotations

import json
import weakref
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

import chronicle.bundle
from chronicle.bundle import (
    BE_BUNDLE_SOURCES,
    BUNDLE_COVERAGE_SCHEMA_VERSION,
    BUNDLE_SCHEMA_VERSION,
    BUNDLE_SOURCES_SCHEMA_VERSION,
    NZ_BUNDLE_SOURCES,
    PRUNED_INTERMEDIATES_REPORT,
    SUITE_INTERMEDIATE_FILES,
    UK_BUNDLE_SOURCES,
    build_bundle,
    build_bundle_coverage,
)
from chronicle.bundle import (
    _load_jsonl as load_bundle_jsonl,
)
from chronicle.consumer_contract import consumer_fact_rows
from chronicle.epoch import CONSUMER_FACT_EMIT_SCHEMA_VERSION, HASH_DOMAINS, Epoch
from chronicle.harness import build_bundle_dir
from chronicle.harness import main as harness_main
from chronicle.source_package import (
    load_source_package,
    r2_only_package_artifacts,
    read_registered_artifact,
)


def _load_jsonl(path):
    return list(_iter_jsonl(path))


def _iter_jsonl(path):
    with path.open(encoding="utf-8") as file:
        for line in file:
            if line.rstrip("\n"):
                yield json.loads(line)


def _bundle_failure_diagnostics(summary):
    """Expose actual bundle and nested source errors without dumping coverage."""
    invalid_sources = []
    for source in summary["source_packages"]:
        if source["valid"]:
            continue
        details = {"source": source["source"], "counts": source["counts"]}
        path = Path(source["outputs"]["reports"]) / "build_summary.json"
        try:
            nested = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError) as error:
            details["report_read_error"] = str(error)
        else:
            details["errors"] = {
                name: {
                    "error_count": len(report["errors"]),
                    "first_errors": report["errors"][:5],
                }
                for name, report in nested["reports"].items()
                if report.get("errors")
            }
        invalid_sources.append(details)
    return json.dumps(
        {
            "counts": summary["counts"],
            "first_errors": summary["errors"][:20],
            "invalid_source_count": len(invalid_sources),
            "first_invalid_sources": invalid_sources[:10],
        },
        indent=2,
    )


def _fixture_consumer_rows():
    path = Path(__file__).parents[1] / "chronicle" / "fixtures" / "consumer_facts.jsonl"
    return _load_jsonl(path)


def _row_for_epoch(row, epoch):
    # Only the key identifiers move between epochs; the row keeps the contract
    # it was published under (chronicle#266).
    transformed = json.loads(json.dumps(row))
    for field_name, domain_name in (
        ("aggregate_fact_key", "aggregate_fact"),
        ("semantic_fact_key", "semantic_fact"),
        ("legacy_fact_key", "fact"),
        ("source_release_key", "source_release"),
        ("source_series_key", "source_series"),
        ("observed_measure_key", "observed_measure"),
        ("dimension_set_key", "dimension_set"),
        ("universe_constraint_set_key", "universe_constraint_set"),
    ):
        transformed[field_name] = HASH_DOMAINS[domain_name].key_for_epoch(
            transformed[field_name], epoch
        )
    alignment = transformed.get("concept_alignment")
    if alignment:
        alignment["concept_alignment_key"] = HASH_DOMAINS[
            "concept_alignment"
        ].key_for_epoch(alignment["concept_alignment_key"], epoch)
    lineage = transformed["lineage"]
    for field_name, domain_name in (
        ("source_cell_keys", "source_cell"),
        ("source_row_keys", "source_row"),
    ):
        lineage[field_name] = [
            HASH_DOMAINS[domain_name].key_for_epoch(key, epoch)
            for key in lineage[field_name]
        ]
    return transformed


def test_build_bundle_dir_uk_suite_uses_curated_sources(tmp_path, monkeypatch):
    captured = {}

    class FakeReport:
        valid = True

        def to_dict(self):
            return {"valid": True}

    def fake_build_bundle(output_dir, **kwargs):
        captured["output_dir"] = output_dir
        captured.update(kwargs)
        return FakeReport()

    monkeypatch.setattr("chronicle.harness.build_bundle", fake_build_bundle)

    report = build_bundle_dir(tmp_path / "bundle", year=2023, suite="uk")

    assert report.valid
    assert "dfc-ni-uc-statistics-may-2026" in UK_BUNDLE_SOURCES
    assert "dfc-ni-uc-statistics-may-2025" not in UK_BUNDLE_SOURCES
    assert "hmrc-cgt-statistics-2026" in UK_BUNDLE_SOURCES
    assert "hmrc-cgt-statistics-2025" not in UK_BUNDLE_SOURCES
    assert "hmrc-cgt-size-of-gain-2026" in UK_BUNDLE_SOURCES
    assert "hmrc-cgt-size-of-gain-2025" not in UK_BUNDLE_SOURCES
    assert "hmrc-cgt-asset-type-2026" in UK_BUNDLE_SOURCES
    assert "hmrc-cgt-residential-property-2026" in UK_BUNDLE_SOURCES
    assert "hmrc-cgt-badr-ir-2026" in UK_BUNDLE_SOURCES
    assert "hmrc-cgt-carried-interest-2026" in UK_BUNDLE_SOURCES
    assert "hmrc-isa-statistics-2026" in UK_BUNDLE_SOURCES
    assert "hmrc-lisa-statistics-2026" in UK_BUNDLE_SOURCES
    assert "hmrc-cash-isa-limit-reduction-2026" in UK_BUNDLE_SOURCES
    # chronicle#393: the October 2026 EFO sits beside the March 2026 vintage.
    for kind in ("receipts", "expenditure", "economy", "aggregates"):
        assert f"obr-efo-{kind}-march-2026" in UK_BUNDLE_SOURCES
        assert f"obr-efo-{kind}-october-2026" in UK_BUNDLE_SOURCES
    assert "obr-efo-policy-october-2026" in UK_BUNDLE_SOURCES
    assert tuple(captured["sources"]) == UK_BUNDLE_SOURCES
    assert captured["output_dir"] == tmp_path / "bundle"


def test_build_bundle_cli_accepts_uk_suite(tmp_path, monkeypatch):
    captured = {}

    class FakeReport:
        valid = True

        def to_dict(self):
            return {"valid": True}

    def fake_build_bundle_dir(output_dir, **kwargs):
        captured["output_dir"] = output_dir
        captured.update(kwargs)
        return FakeReport()

    monkeypatch.setattr("chronicle.harness.build_bundle_dir", fake_build_bundle_dir)

    status = harness_main(["build-bundle", "--suite", "uk", "--out", str(tmp_path)])

    assert status == 0
    assert captured["suite"] == "uk"


class _FakeBundleReport:
    valid = True

    def to_dict(self):
        return {"valid": True}


@pytest.fixture
def fake_build_bundle(monkeypatch):
    """Record what build_bundle_dir asks build_bundle to build, without building."""
    calls = []

    def record(output_dir, **kwargs):
        calls.append({"output_dir": output_dir, **kwargs})
        return _FakeBundleReport()

    monkeypatch.setattr("chronicle.harness.build_bundle", record)
    return calls


def test_build_bundle_dir_nz_suite_uses_curated_sources(tmp_path, fake_build_bundle):
    report = build_bundle_dir(tmp_path / "bundle", year=2023, suite="nz")

    assert report.valid
    [call] = fake_build_bundle
    assert tuple(call["sources"]) == NZ_BUNDLE_SOURCES
    assert call["output_dir"] == tmp_path / "bundle"
    assert call["year"] == 2023
    assert "treasury-an24-01-fiscal-totals" in call["sources"]
    assert "treasury-estimates-of-appropriations-2026-27" in call["sources"]
    assert "treasury-estimates-of-appropriations-2026-27-revenue" in call["sources"]
    assert "msd-benefit-fact-sheets-regional-june-2026" in call["sources"]
    assert "msd-benefit-fact-sheets-ta-june-2026" in call["sources"]
    assert "treasury-prefu26-economic-assumptions" in call["sources"]
    assert "stats-nz-qes-average-weekly-earnings-june-2025" in call["sources"]
    assert "stats-nz-qes-average-weekly-earnings-june-2026" in call["sources"]
    assert "stats-nz-qes-average-weekly-earnings-september-2026" in call["sources"]
    assert "stats-nz-census-2023-households-by-region-rc-99" in call["sources"]
    assert not set(call["sources"]) & set(UK_BUNDLE_SOURCES)


def test_build_bundle_dir_be_suite_uses_curated_sources(tmp_path, fake_build_bundle):
    report = build_bundle_dir(tmp_path / "bundle", year=2023, suite="be")

    assert report.valid
    [call] = fake_build_bundle
    assert tuple(call["sources"]) == BE_BUNDLE_SOURCES
    assert call["output_dir"] == tmp_path / "bundle"
    assert call["year"] == 2023
    for alias in (
        "statbel-fiscal-income-distribution-2023",
        "rsz-employment-by-residence-2025",
        "statbel-population-structure-15-to-59-2025",
        "statbel-population-structure-60-plus-2025",
        "statbel-population-structure-60-plus-marital-status-2025",
        "statbel-population-structure-commune-2025",
        "fpb-economic-outlook-2026-2031-june-2026",
        "rsz-employment-daily-wage-class-2023-2026",
        "sfpd-pension-amount-bands-2025",
        "spf-finances-municipal-tax-rate-ay2026",
        "nbb-income-tax-by-collection-2025",
        "nbb-national-accounts-household-disposable-income-2024",
        "eurostat-ert-bil-eur-a-usd",
        "eurostat-gov-10a-taxag-2025",
        "eurostat-gov-10a-taxag-november-2026",
        "eurostat-lfst-hhindws-2025",
        "eurostat-lfsa-egaps-2025",
        "eurostat-lfsa-pganws-2025",
        "eurostat-lfst-hhacwnc-2025",
        "eurostat-lfst-hhacwnc-children-2025",
        "eurostat-lfst-hhaceday-2025",
        "eurostat-lfst-hhsety-2025",
        "eurostat-lfst-r-lfe2estat-2025",
        "eurostat-lfst-r-lfsd2pop-2025",
        "fps-social-security-actuarial-study-self-employed-2019",
        "inasti-income-revaluation-coefficient-2025",
        "inasti-self-employed-contribution-schedule-2022",
        "inasti-self-employed-income-classes-2022",
    ):
        assert alias in call["sources"]
    # A comparison statistic: the suite leaves it out while decision d1822 is open.
    assert "jrc-euromod-be-baseline-statistics-2025" not in call["sources"]
    assert not set(call["sources"]) & set(NZ_BUNDLE_SOURCES)
    assert not set(call["sources"]) & set(UK_BUNDLE_SOURCES)


@pytest.mark.parametrize(
    "suite,roster",
    [
        pytest.param("be", BE_BUNDLE_SOURCES, id="be"),
        pytest.param("nz", NZ_BUNDLE_SOURCES, id="nz"),
        pytest.param("uk", UK_BUNDLE_SOURCES, id="uk"),
    ],
)
def test_build_bundle_cli_builds_each_curated_suite(
    tmp_path, fake_build_bundle, suite, roster
):
    status = harness_main(
        ["build-bundle", "--suite", suite, "--out", str(tmp_path / "bundle")]
    )

    assert status == 0
    [call] = fake_build_bundle
    assert tuple(call["sources"]) == roster
    assert call["year"] == 2023


@pytest.mark.parametrize("suite", ["be", "nz", "uk"])
def test_build_bundle_dir_refuses_a_suite_with_explicit_sources(
    tmp_path, fake_build_bundle, suite
):
    with pytest.raises(ValueError) as excinfo:
        build_bundle_dir(
            tmp_path / "bundle",
            year=2023,
            suite=suite,
            sources=["ird-working-for-families-statistics-sept-2025"],
        )

    assert str(excinfo.value) == f"--suite {suite} cannot be combined with --source."
    assert fake_build_bundle == []


@pytest.mark.parametrize("suite", ["be", "nz", "uk"])
def test_build_bundle_cli_refuses_a_suite_with_explicit_sources(
    tmp_path, fake_build_bundle, suite
):
    argv = [
        "build-bundle",
        "--suite",
        suite,
        "--source",
        "treasury-an24-01-fiscal-totals",
        "--out",
        str(tmp_path / "bundle"),
    ]

    with pytest.raises(ValueError, match=f"^--suite {suite} cannot be combined"):
        harness_main(argv)

    assert fake_build_bundle == []


def test_build_bundle_dir_nz_suite_refuses_a_drifted_roster(
    tmp_path, fake_build_bundle, monkeypatch
):
    monkeypatch.setattr(
        chronicle.bundle,
        "NZ_BUNDLE_SOURCES",
        tuple(
            alias
            for alias in NZ_BUNDLE_SOURCES
            if alias != "stats-nz-census-2023-family-type-rc-12"
        ),
    )

    with pytest.raises(
        ValueError,
        match=r"^NZ_BUNDLE_SOURCES drifted .*"
        r"missing=\['stats-nz-census-2023-family-type-rc-12'\], extra=\[\]$",
    ):
        build_bundle_dir(tmp_path / "bundle", year=2023, suite="nz")

    assert fake_build_bundle == []


def test_build_bundle_dir_be_suite_refuses_a_drifted_roster(
    tmp_path, fake_build_bundle, monkeypatch
):
    monkeypatch.setattr(
        chronicle.bundle,
        "BE_BUNDLE_SOURCES",
        tuple(
            alias
            for alias in BE_BUNDLE_SOURCES
            if alias != "eurostat-ert-bil-eur-a-usd"
        ),
    )

    with pytest.raises(
        ValueError,
        match=r"^BE_BUNDLE_SOURCES drifted .*"
        r"missing=\['eurostat-ert-bil-eur-a-usd'\], extra=\[\]$",
    ):
        build_bundle_dir(tmp_path / "bundle", year=2023, suite="be")

    assert fake_build_bundle == []


def test_build_bundle_dir_rejects_an_unknown_suite(tmp_path, fake_build_bundle):
    with pytest.raises(ValueError, match="Unknown bundle suite: 'au'"):
        build_bundle_dir(tmp_path / "bundle", year=2023, suite="au")

    assert fake_build_bundle == []


def test_build_bundle_cli_rejects_an_unknown_suite(tmp_path, fake_build_bundle, capsys):
    with pytest.raises(SystemExit) as excinfo:
        harness_main(["build-bundle", "--suite", "au", "--out", str(tmp_path)])

    assert excinfo.value.code == 2
    assert "invalid choice: 'au'" in capsys.readouterr().err
    assert fake_build_bundle == []


def _skip_unless_r2_only_artifacts_available() -> None:
    """The merged bundle reads every package's artifact. Those stored in R2 only come
    from the cache or, with LEDGER_SOURCE_ARTIFACT_FETCH=1 as CI sets, a download;
    without either the test skips, as chronicle#343's raw-byte tests do."""
    data_root = Path(__file__).parents[1] / "db" / "data"
    for manifest_path, file_key in r2_only_package_artifacts(data_root):
        try:
            read_registered_artifact(manifest_path, file_key)
        except FileNotFoundError as error:
            pytest.skip(f"R2-only source artifact unavailable: {error}")


def test_build_bundle_writes_merged_consumer_contract(tmp_path):
    _skip_unless_r2_only_artifacts_available()
    output_dir = tmp_path / "bundle"

    # Slim: a full default bundle keeps tens of GB of per-suite intermediates
    # this test never reads (24 GB on 2026-09-20). Slim mode changes no file
    # the bundle keeps (tests/test_chronicle_bundle_slim.py).
    report = build_bundle(output_dir, year=2023, keep_suite_intermediates=False)
    summary = json.loads((output_dir / "reports" / "build_bundle.json").read_text())
    rows_path = output_dir / "consumer_facts.jsonl"
    source_packages = json.loads((output_dir / "source_packages.json").read_text())
    coverage = json.loads((output_dir / "coverage.json").read_text())
    pruned = json.loads(
        (output_dir / "reports" / PRUNED_INTERMEDIATES_REPORT).read_text()
    )

    assert report.valid, _bundle_failure_diagnostics(summary)
    assert summary["valid"]
    assert pruned["suite_count"] == summary["counts"]["source_package_count"]
    assert pruned["file_count"] == pruned["suite_count"] * len(SUITE_INTERMEDIATE_FILES)
    assert not [
        path
        for name in SUITE_INTERMEDIATE_FILES
        for path in (output_dir / "sources").glob(f"*/{name}")
    ]
    # chronicle#209's NZ WFF package adds 330 TY2024 facts: 329 families and 1
    # person, in one new publisher, package, source table and country.
    # MBIE adds 5,663 August 2025–July 2026 dwelling/bond-record facts, one
    # publisher/package/table and 67 new geography keys (NZ already exists).
    # The single-source build adds no warnings or duplicate keys; all twelve
    # months and the dwelling entity already occur in the default bundle.
    # B4 adds 139 MSD facts: 128 persons and 11 government expenses,
    # four packages/tables and 12 W&I statistical scopes. Period/entity keys
    # already exist. Each source was measured separately; the full bundle
    # runs in CI. The additive source counts are 46 + 36 + 46 + 11.
    # chronicle#210 I1 adds 3,522 TY2024 person facts to the existing IRD/NZ
    # coverage, with one new package and source table; no new periods,
    # geographies, entities, publisher names, duplicates or bundle warnings.
    # Treasury AN24-01 adds 27 TY2019 government facts, one publisher/package/
    # table, and no new geography, period, entity, duplicate keys or warnings.
    # Measured with only treasury-an24-01-fiscal-totals at bundle year 2023.
    # chronicle#211's Stats NZ package adds 85 population counts at 30 June
    # 2025: 16 regional council areas and New Zealand, each for all ages and
    # four age bands, from one new publisher, package and source table over 16 new
    # geographies (its country:NZ geography is #209's).
    # Stats NZ household net worth adds 1,413 July 2023–June 2024 HES facts:
    # 940 households and 473 people, one package/table, all at country:NZ and
    # fiscal_year:2023. Publisher, geography, period and entity keys already
    # exist; the measured single-source bundle adds no warnings or duplicates.
    # chronicle#210 I2 adds 510 TY2026 person facts, one package/table,
    # to existing IRD/country:NZ/period/entity keys. Measured by a single-source
    # build at bundle year 2023: no new geographies or warnings/duplicate keys.
    # B7 part 2 adds 112 Treasury Social Development expense facts, measured
    # with only treasury-estimates-of-appropriations-2026-27 at bundle year
    # 2023: one package/table, existing Treasury/NZ/government keys and six
    # existing fiscal-year keys, with no bundle warnings or duplicate keys.
    # B5 adds 288 2023 Census counts in 36 per-place package members sharing
    # 18 CSV artifacts and one source table. Single-source measurements add
    # 216 households and 72 families, with 16 facts at each NZ/REGC key.
    # Only region:99 is new; publisher, period and entity keys already exist.
    # No duplicate keys or bundle warnings are added. The full bundle is CI-only.
    # G8-d1 adds 162 Census weekly-rent facts in 18 per-place members:
    # eight household counts and one published median at each existing place.
    # Separate single-source builds measure +18 packages and one source table,
    # with no new geography, publisher, period or entity keys, warnings or
    # duplicates. Each country:NZ/region key gains nine CY2023 household facts.
    # BEA NIPA Table 7.8 line 17 (B4923C, private group health insurance) adds
    # one CY2023 person fact at US country geography from one new package and
    # source table; the publisher, period, geography and entity keys already
    # exist. Measured with only bea-nipa-private-group-health-insurance at
    # bundle year 2023: no warnings and no duplicate keys.
    # The congressional-district package adds its Schedule A line 8b, 8c and 9
    # columns: 2,880 TY2022 tax-unit facts (six measures at 480 rows), six at
    # each of its geographies. Measured with the 20 IRS SOI packages at bundle
    # year 2023: no new geography, period or entity keys, duplicate keys or
    # warnings. Its SALT and PTC column fixes, its line 8a relabel and the
    # Historic Table 2 QBI column fix change no count.
    # Historic Table 2's state package adds Schedule 1 line 1 and Schedule A
    # lines 7, 8a and 14: 408 TY2022 tax-unit facts (eight measures at 51
    # states), eight at each state geography. The district file's state-total
    # rows publish lines 8a and 14 under the same concepts, so 51 states x four
    # measures add 204 semantic duplicate keys (chronicle#449 takes those totals
    # and their keys out again). Measured with the 20 IRS SOI
    # packages at bundle year 2023, with and without these measures: no new
    # geography, period or entity keys and no new warnings.
    # G8-d2: one-source build at year 2023 measured 67 CY2025 person facts,
    # one package/table and 67 TA geography keys; only nz-ta-067 is new to
    # the default bundle. Publisher, period and entity keys already exist.
    # Standalone warnings/duplicates are zero. Comparing the declared names
    # with MBIE through the bundle warning function adds two geography-name
    # warnings (nz-ta-018 and nz-ta-027); both publisher spellings are kept.
    # G8-d3: three separate single-source builds measure +33 facts: +26
    # Stats NZ QES people and +7 Treasury economic assumptions (government).
    # Three packages/tables; existing country:NZ, publishers, entities and
    # quarter/fiscal-year keys; no bundle warnings or duplicate keys.
    # G8-x: single-source builds of June 2026 (18 -> 2 facts, 2024-Q2 only)
    # and September 2026 (18 facts, 2024-Q3 to 2026-Q3) measure +2 person
    # facts at country:NZ, one package and one table; quarter:2026-Q3,
    # stats_nz, person and country:NZ already exist; no warnings or duplicates.
    # B2a: the Statbel commune package's source-only suite at build year 2025
    # measured 3,955 person facts, one package/table, and seven facts at each
    # of 565 existing commune keys. All retain their 1 January 2025 reference
    # date. Source-only coverage and comparisons with the NUTS1/fiscal facts
    # found no new period/entity/geography keys, duplicates or label warnings.
    # The Belgian transport sources add one source (FPD amount bands), two
    # packages, two tables net, two statistical-scope geographies (Eurostat's
    # USD series and PensionStat's residents abroad) and 18 calendar years.
    # Their commune, NUTS1 and country names follow the existing Statbel
    # packages, so no geography-name warning is added.
    # B2b: SPF Finances' assessment-year 2026 municipal surcharge rates add 565
    # government facts, one at each existing commune key (tax_year:2025). SPF
    # spells nine communes unlike Statbel (Bruxelles, Waimes and seven
    # orthographic forms); the package keeps SPF's wording, so nine commune
    # geography-name warnings are added.
    # B2f: RSZ/ONSS adds 34,881 person facts at country:BE: 34,629 quarterly
    # daily-wage-class cells (2023 Q1 to 2026 Q1) and 252 annual wage key
    # figures (2020 to 2025). Two packages, sources and tables; no new
    # geography, period or entity keys and no warnings.
    # B2e: Ostbelgien's Kindergeld article adds 35 calendar-2025 facts (19
    # person, 2 benefit_unit premium payments, 14 government expenditure) and
    # one statistical_scope geography, the German-speaking Community; no
    # warnings.
    # ONSS adds 72 person facts at country:BE: two declared contribution totals
    # for 2025 and 70 quarterly personal contribution reductions (2023 Q1 to 2026
    # Q2). Two packages and tables and one source name; every period, entity and
    # geography key already exists.
    # ONEM adds 95 person facts for 2025: average monthly unemployment benefit
    # payments, and spending by status. Eight packages and tables under the
    # existing source name, and one new geography, the Walloon Region without
    # the German-speaking Community.
    # The National Bank's split of household income tax adds 30 government facts
    # at country:BE, ten a year for 2023 to 2025: one package and one table.
    # Eurostat's gov_10a_taxag as updated on 5 November 2026 adds 24, six a year
    # for 2022 to 2025, in a table of its own beside the July 2026 one.
    # SSA's Supplement 2025 Tables 7.B3 (December 2024 recipients and average
    # monthly payments, 128 facts) and 7.B7 (calendar 2024 payment amounts, 65
    # facts) add 193 person facts in two packages and source tables. Table
    # 7.B7's Total column repeats Table 7.B1's payment totals, so its package
    # leaves that column out. Measured with the three SSA packages already in
    # the bundle, at bundle year 2023: the publisher, geography, period and
    # entity keys already exist, and Table 7.B3's national federal SSI recipient
    # count adds the one duplicate key (SSI Monthly Statistics Table 1 prints
    # the same December 2024 figure, 7,289,843). The bundle already carries the
    # one duplicate-key warning, so the warning count holds.
    assert summary["counts"] == {
        "aggregate_duplicate_key_count": 0,
        "entity_count": 12,
        "error_count": 0,
        # chronicle#322 adds 4,947 ONS observations and 3,200 DESNZ ones.
        # Inner/Outer London also add two region-level geography keys.
        # chronicle#343 adds 63 OBR surcharge-costing projections and 22,940 ONS
        # constituency sales and median prices, at existing geographies.
        # chronicle#326, #339, #356, #357 and #358 add 549,059: 457,077 for the
        # stamp taxes, HBAI, OBR lines, DESNZ, DfT, UV404 and residence-by-age
        # packages, and 91,982 net for the Stat-Xplore extracts (183,804 UC
        # area facts by Payment Indicator replace the 91,902 all-claims ones;
        # Move to UC adds 80).
        # G8-d4 adds 17 CY2023 ERP cells to the existing Stats NZ package;
        # G8-d3 adds 33 (26 QES levels, 7 PREFU26 earnings assumptions);
        # G8-x adds 2 net (September 2026 QES emits 18, June 2026 drops 16).
        # chronicle#381 adds 2,990: 181 OBR excise lines, HMRC's alcohol (288),
        # tobacco (710) and betting and gaming (376) tables, and 1,435
        # Gambling Commission facts. Its 30 September Consumer Trends package
        # replaces the 30 June one fact for fact (5,164).
        # The Belgian transport sources add 31,244: Eurostat's 55 annual USD
        # rates, FPD's 10,239 January 2025 amount-band cells and PensionStat's
        # 20,954 workbook cells, which replace its four curated headlines.
        # PolicyEngine/microcosm#1381's GSGB 2025 package adds 1,024 survey
        # facts for people in calendar 2025, at existing keys.
        # PolicyEngine/microcosm#1415's HMRC annual savings statistics add 3,272
        # person facts: 3,230 from the ISA tables (9.4, 9.6 and 9.7 to 9.12), 40
        # from Lifetime ISA Table 1a and 2 from the cash ISA limit impact note.
        # PolicyEngine/microcosm#1418 adds SPI 2023-24 Table 3.10 to the SPI
        # bands package: 159 tax year 2023 facts for UK individuals with a
        # self-employment source, at existing keys (15 rows of 10 measures and
        # the GBP 0 to GBP 1 band's 9, its self-employment amount suppressed).
        # chronicle#393's OBR October 2026 EFO packages add 4,317: receipts
        # 1,551, expenditure 165, economy 56, aggregates 25 and policy 2,520.
        # chronicle#395 adds 1,076: LPS domestic rates paid (144) and its Lone
        # Pensioner (420) and Disabled Person's Allowance (360) statistics, ONS's
        # Northern Ireland domestic rates (52), DfT BUS01 for Wales (57), the Childcare
        # Offer for Wales report (3), ONS vehicle duty by payer (16), ONS CPI gas
        # weights (9) and indices (14), and the March EFO's VED outturn for
        # 2024-25 (1). October's VED line moves to the March concept fact for
        # fact. No new geography, period or entity key, and no duplicate key: of
        # two vintages' numbers Chronicle keeps the later (chronicle#397).
        # PolicyEngine/uk-autumn-budget-dashboard-2026#316's HMRC benefits in kind
        # statistics add 544 person facts. chronicle#397 drops the 427 March 2026
        # EFO facts whose line and year the October 2026 packages also publish:
        # receipts 239, expenditure 141, economy 30, aggregates 17.
        # chronicle#407 adds 73,039 person facts from 15 ONS packages: Nomis
        # APS218's employment by SOC 2020 group (24,956) and ASHE Table 2's pay
        # and CVs by two-digit SOC (48,083). Its geography, period and entity
        # keys already exist, and no key is duplicated.
        # chronicle#408 adds 326,495 facts, and no key is duplicated: VOA's
        # council tax stock by band, property type and build period (222,588),
        # EPC live table D3's domestic certificates (75,051), MHCLG's land value
        # estimates (10,101), council tax collection Table 6 (1,208) and QRC4
        # (5,757), Live Table 126's dwelling density (5,406), the Market Value
        # Survey's chapters 1, 3 and 4 (4,458), HMRC's stamp tax Tables 2e, 3a,
        # 5a, 7, 9a and 9d (1,135), ONS's land by sector (387) and the council
        # rows of the Welsh (308) and Scottish (96) council tax tables.
        # chronicle#419 adds 118,272 dwelling facts: NRS's council tax bands A to
        # H for each of Scotland's 7,392 2022 data zones, December 2024 and
        # December 2025. Measured with only nrs-dwellings-data-zone-2025 at
        # bundle year 2023: no new geography, period or entity key, duplicate
        # key or warning.
        # Census Vintage 2025 state age groups add 816 facts, and Vintage 2024
        # gives up its 51 state totals for the same date (chronicle#397).
        # chronicle#420's young people packages add 33,641: DWP's people on UC by
        # age and conditionality regime (16,510), ASHE Table 6 by age group (10,806),
        # LFS table A06 (SA 1,701, NSA 2,831), ONS NEET (945), PAYE RTI by age (826)
        # and HMRC's employer NICs reliefs for young employees (22).
        # chronicle#420's PIP packages add 23,947: DWP's Stat-Xplore PIP cases with
        # entitlement (22,707: by country, award and age 7,997; by disability
        # category 10,769; by region 1,881; by End of Life Rules 1,078; by
        # constituency 632 and local authority 350) and the Pathways to Work
        # evidence pack's PIP points tables (1,240).
        # chronicle#420's Scottish packages add 3,966: HMRC's Scottish income tax
        # outturn 2024-25 (1,652) and Social Security Scotland's caseloads of Adult
        # Disability Payment (1,885), Carer Support Payment (282), Child Disability
        # Payment (81) and Pension Age Disability Payment (66).
        # chronicle#435 adds 396: gov.scot's second homes, empty and long-term empty
        # properties and unoccupied exemptions, six tables for Scotland and its 32
        # council areas at September 2024 and September 2025. With them come
        # chronicle#420's items 12 and 13 (1,823): DESNZ QEP tables 2.4.2, 2.4.3 and
        # 2.5.2's payment-method shares (627, 627 and 561) and the Scottish
        # Government's Band I and J estimates (8), and Registers of Scotland's sales
        # over £1 million (168).
        # SSA's Supplement Tables 7.B3 and 7.B7 add 193 (128 and 65).
        # Historic Table 2's state Schedule 1 line 1 and Schedule A lines 7, 8a
        # and 14 add 408 (see above).
        # IRS SOI Table 1.4's partnership and S corporation net income and loss legs
        # add 160 (eight measures in 20 AGI ranges, TY2023).
        # chronicle#438 adds 66,230. 854 are institutional sector facts:
        # dwellings by sector from the two balance sheet workbooks (360 and 12)
        # and ONS's gross and net capital stock of dwellings (480 and 2). 65,376
        # are Census 2021 TS054 households by tenure, nine categories for each of
        # the 7,264 MSOAs, whose geography keys the MSOA income package already
        # carries. Measured with only its five packages at bundle year 2023: no
        # new geography, period or entity key, duplicate key or warning.
        # IRS SOI Table 1.3 adds 20 TY2023 facts for returns, AGI and the nonrefundable
        # child and other dependent credit (returns and amount), for all returns and
        # each filing status (PolicyEngine/microcosm#880).
        # chronicle#442 adds 117: the young people and work interim report's Table 28
        # (88: PIP and UC health element caseloads and spending at 16 to 24, England
        # and Wales, 2019-20 to 2040-41) and the final report's Tables 2 (7) and 3 (22).
        # chronicle#447 item 2.2 adds 7,200 TY2022 tax-unit facts: 15 columns of
        # the congressional-district file whose state twin Historic Table 2's
        # state package reads, at the file's 480 rows. Measured with the IRS SOI
        # packages at bundle year 2023: no new geography, period or entity key,
        # and no new warning. Item 2.1 adds 8,622 more: the return count and
        # AGI of the file's nine AGI classes at its 479 state and district rows.
        # Item 2.3 adds 14,400: 30 columns without a state twin at 480 rows,
        # with no new duplicate key or warning.
        # chronicle#446 adds 487 from ONS's Family Spending workbook 1, FYE 2025:
        # 425 mean weekly household expenditure figures (Table 3.1E's two
        # equivalised blocks and Table A6, ten deciles each, less the suppressed
        # cells, and the all-household column once), and 31 weighted household
        # counts and 31 sample sizes. Measured with only its package at bundle year
        # 2023: no new geography, period or entity key, duplicate key or warning.
        # chronicle#295 (chronicle#449) adds 5,246 TY2023 tax-unit facts from
        # IRS SOI Historic Table 2: the national (605), state broad (3,111) and
        # state EITC (510) packages, and the state AGI package's taxable
        # interest (1,020). Measured with the IRS SOI packages at bundle year
        # 2023: no new geography or period key and no new warning.
        # chronicle#296 (chronicle#449) adds 8 TY2023 tax-unit facts at the US:
        # the state-data file's four US totals and IRA Tables 5 and 6 (two
        # each). Measured with the IRS SOI packages at bundle year 2023: no new
        # geography, period or source-table key, duplicate key or warning.
        # chronicle#449's later editions of other feed sources add 1,217 facts:
        # Census PEP Vintage 2025 for 2025 (19 national, 918 state), SNAP FY2025
        # (216), TANF caseload FY2025 (58), the 2026 Trustees Report (1),
        # LIHEAP FY2025 (1) and SSI Monthly Statistics for December 2025 (4).
        # Measured with the packages that share their concepts: no new
        # geography or period key. BEA's newer
        # releases, SNAP's revised FY2024 workbook and the Z.1 release of
        # 2026-06-11 replace their earlier editions in place and add no fact.
        # chronicle#444 (merged into chronicle#449) adds 73,805 tax-unit
        # facts: the TY2023 congressional district file (59,626, 118th
        # Congress districts, with the record sets chronicle#448 gave TY2022
        # for chronicle#447 items 2.1 to 2.3, and without the file's EITC
        # total), the TY2023 county file (6,286), the
        # filing-season snapshots of weeks 21 and 30 for TY2024 and TY2025
        # (7,888) and W-2 TY2023 (5).
        # chronicle#449's rule for the congressional district file's totals
        # takes 7,210 off. The two district packages give no fact for a United
        # States or state total that another package gives (4,616 TY2022 and
        # 4,462 TY2023 totals go), and the one row of each single-district
        # jurisdiction becomes a district fact (1,000 and 868 new). TY2022
        # goes from 59,982 facts to 56,366 and TY2023 from 59,626 to 56,032.
        # Historic Table 2's US rows add Schedule A line 14 (N19700/A19700) at
        # the 11 AGI classes of TY2022 and TY2023: 44 tax-unit facts. Measured
        # with the IRS SOI packages at bundle year 2023: no new geography,
        # period or entity key, duplicate key or warning.
        # IRS SOI Table 1.4 adds 160 TY2023 tax-unit facts: taxable interest,
        # ordinary and qualified dividends and taxable income, returns and
        # amount, at its 20 all-returns rows. Measured with the IRS SOI
        # packages at bundle year 2023: no new geography, period or entity key
        # and no new warning; 55 new duplicate keys (see below).
        # chronicle#468 adds 134 June 2026 MSD NZS & VP Territorial Authority
        # facts; chronicle#469 adds 1 national UCB/OB caregiver count and 30
        # Q2 2026 hardship assistance grants & dollars facts (+165 total).
        # The US poverty gap packages add 895: FNS WIC 245 and school food
        # program costs 388 (national, October fiscal years 1977 to 2025), SSA
        # Supplement Table 5.J1 208 (All areas, the states and DC, calendar
        # 2024) and HUD's Picture of Subsidized Households 54 (U.S. by program,
        # December 2024). Measured against their SSA and SNAP siblings at bundle
        # year 2023: one new geography key (below), and no new duplicate key or
        # warning. HUD's Picture state file adds 2,598 (the states, DC, four
        # outlying areas and HUD's XX rows, by program, December 2024).
        # IRS SOI Table 1.4 adds 80 TY2023 tax-unit facts: tax-exempt interest
        # and total pensions and annuities, returns and amount, at its 20
        # all-returns rows; 14 new duplicate keys (see below).
        # Census's poverty thresholds 2018 to 2025 add 488 family facts at
        # 0100000US, 61 a calendar year (48 matrix thresholds and 13 weighted
        # averages), in one new publisher (census) and eight packages and
        # tables; no duplicate keys or warnings.
        # Census SEHSD's HIPM working papers WP2024-05, WP-2024-24 and
        # WP2025-14 add 216 calendar-year person facts at 0100000US: 108
        # rates and their 108 standard errors or margins of error, in one new
        # publisher (census_sehsd) and three packages and tables; 72 new
        # duplicate keys (see below).
        # Census's P60-280, -283, -287 and -290 add 823 person facts at
        # 0100000US, each report's own income year (2022 to 2025): OPM and SPM
        # people in poverty and rates by age and the SPM element effects, with
        # their margins of error, in one new publisher (census_cps_asec) and
        # twelve packages and tables; no duplicate keys or warnings.
        # FNS's NSLP and SBP national monthly and state cash payment tables add
        # 1,291 facts in four packages and tables: 1,189 government (meals,
        # percents and dollars) and 102 person (participation); 8 new
        # duplicate keys (see below).
        # The Census PEP national age packages add an age_0 row each
        # (microcosm#1888): two person facts, Vintage 2024 and Vintage 2025.
        # No new geography, period or entity key, duplicate key or warning.
        # chronicle#493 adds 3,154 Welsh dwelling facts: StatsWales's band D
        # composition (2,970: the average band D and its elements for Wales and
        # its 22 authorities from 1996-97, and Wales from 1993-94) and CT1's tax
        # base for tax-setting purposes (E5) with its band D equivalents before
        # the collection rate (E1), 2023-24 to 2026-27 (184). Measured with
        # welshgov-council-tax-levels-2026-27 at bundle year 2023: no new
        # geography, period or entity key and no new warning; 88 new duplicate
        # keys (see below).
        # IRS SOI Table 1.4 adds 200 TY2023 tax-unit facts (chronicle#492):
        # state income tax refunds, Form 4797 net gain and net loss, total
        # Social Security benefits and the student loan interest deduction,
        # returns and amount, at its 20 all-returns rows. Its refunds and
        # student loan interest totals have the semantic keys of the
        # congressional district files' US totals of those lines, so the
        # district packages give no fact for them (chronicle#449, rule 1):
        # four facts go in each of TY2022 and TY2023, net 192. Measured with
        # the IRS SOI packages at bundle year 2023: no new geography, period or
        # entity key, duplicate key or warning.
        # England's 2025-26 area Band D moves package: the 2026-27 Table 10
        # package drops the 296 fiscal 2025 facts it read from line 16(d), a
        # 2026-27 column, and mhclg-council-tax-levels-england-2025-26 adds 296
        # from the 2025-26 Table 10's line 17. Same concept, period, entity and
        # authorities, so of the counts here only the package and table counts
        # move.
        # The 2026-27 Table 10 package then adds line 4, the tax base before the
        # collection rate: 296 facts in each of fiscal 2025 and 2026, all
        # dwelling, on the same authorities. Measured with the two Table 10
        # packages at bundle year 2023: no new geography or period key, duplicate
        # key or warning.
        # Vote Revenue adds 30 NZ government expenses. The two MSD tables
        # add 204 regional and 335 territorial authority recipient counts.
        # chronicle#501 adds 1,496 returns: HMRC's Annual Stamp Tax Statistics
        # 2025 to 2026, Tables 2e, 3a, 5a, 6b, 7, 8a, 8b, 9a and 9d for both
        # years the edition prints. Measured with the 2024-25 package at bundle
        # year 2023: no new geography or period key, and no new warning; 792
        # new duplicate keys (see below). Item 2 adds 691 Welsh returns: the
        # WRA's residential LTT by transaction value band and type, 2018-19 to
        # 2025-26 (StatsWales). Item 3 adds 498 Scottish returns: Revenue
        # Scotland's Annual LBTT Statistics 2024/25, Tables 1.1 to 3.3 and 6.1 to
        # 6.3, 2015/16 to 2024/25. Measured with small bundles at bundle year
        # 2023: no new geography key, duplicate key or warning. For 2025/26,
        # which no annual edition covers yet, item 3 adds 204 more: Revenue
        # Scotland's monthly LBTT statistics, Tables 2 and 3, by month; and 72
        # from its First Time Buyer Relief data, by month of 2024/25 and
        # 2025/26. Measured the same way: no new geography key, duplicate key
        # or warning.
        # chronicle#502 adds 53,548: MHCLG's council tax support worksheet in the
        # three Council Taxbase editions (17,820 each: Tables 3.01 to 3.03 and
        # 3.05 to 3.07) and the 22 Welsh billing authority rows of both CTRS
        # reports (88). Measured with small bundles at bundle year 2023: no new
        # geography or period key and no new warning; 22 new duplicate keys (see
        # below).
        # chronicle#504 adds 100 Table 1.4 facts and 136 Table 2.1 facts.
        # Both district packages drop three US totals, a net gain of 230.
        # chronicle#346 adds 18 measures at 20 Table 1.4 rows.
        # Historic Table 2 adds 44 US education credit facts for TY2023, and the
        # district package drops the four matching US totals: 40 more. No new
        # geography or period key, no new duplicate key and no new warning.
        # Historic Table 2 adds six US EITC totals per year for 2022 and 2023.
        # The National Bank's income tax split adds 30 and Eurostat's November 2026
        # tax table 24: no new geography or period key and no new warning.
        # RSZ's employment by residence adds 4,512 and Statbel's residents aged 15 to
        # 59 add 54: no new geography or period key and no new warning.
        # Eurostat's people aged 25 to 49 by household composition and work add 24,
        # with no new geography or period key and no new warning.
        # Belgium's self-employed add 133: 101 from six Eurostat tables, 20 from INASTI
        # and 12 from FPS Social Security. No new geography or period key and no new
        # warning.
        # Statbel's residents aged 60 and over by marital status add 144: no new source,
        # source table, geography or period key and no new warning.
        # The IRS filing-season tables of week 47 add 3,910 tax-unit facts at the
        # US: 116 lines of the TY2023 table and the 114 lines of the TY2024 one
        # that its earned income credit package does not read, each at the total
        # and 16 AGI classes. CBO's individual income tax details add 3. No new
        # geography or period key, duplicate key or warning.
        # Census's PINC-08 workbooks add 2,510 person facts at the US: 1,246 for
        # income year 2024 and 1,264 for 2025. No new source, geography, period
        # or entity key, duplicate key or warning.
        # Table 3.4 adds 174 TY2023 facts. Its AMT keys displace two US
        # totals from each district file (TY2022 and TY2023).
        # Monthly SNAP replaces 636 facts with 1,944 for FY2025 and adds
        # 1,782 for FY2026. The 3,090 added facts use existing keys for
        # geography and period.
        # Eurostat adds nine Belgian counts by number of children.
        "fact_count": 2499615,
        # The same change adds 82,064 geography keys: 46,363 Scottish 2022
        # output areas (UV404), 35,673 LSOA-level keys from the DESNZ LSOA
        # workbooks (Scotland's data zones already exist), the 26 Northern
        # Ireland districts of DESNZ's 2009-2014 rows, DESNZ's Northern Ireland
        # unallocated row and HMRC's England and Northern Ireland scope.
        # PolicyEngine/microcosm#1415 adds HMRC's overseas and unknown scope.
        # PolicyEngine/uk-autumn-budget-dashboard-2026#316 adds HMRC's unknown
        # region of company car benefit recipients (Table 4).
        # chronicle#408 adds 275: the land value estimates' 109 built-up areas,
        # 109 postcode districts and 25 London locations; Live Table 126's 25
        # districts and three counties retired at the 2019 to 2021
        # reorganisations, and Tyne and Wear's E11000004 (EPC D3 reports 11 of
        # the districts too); and three scopes: HMRC's England, Wales and
        # Northern Ireland, EPC D3's England area unknown and the Market Value
        # Survey's England excluding London.
        # chronicle#444 adds 429: the TY2023 district file's 118th Congress
        # districts.
        # chronicle#449 adds 15: the at-large districts of the single-district
        # jurisdictions, eight of the 117th Congress and seven of the 118th.
        # chronicle#468 adds 1: statistical_scope:nz-msd-ta-other-unknown.
        # SSA Table 5.J1 adds 1: statistical_scope:ssa:all_areas, since its All
        # areas covers outlying areas, foreign countries and unknown.
        # HUD's Picture state file adds 2: the Northern Mariana Islands
        # (0400000US69) and statistical_scope:hud:state_missing, HUD's XX rows.
        # FNS's school meal tables add 4: statistical_scope:usda_fns:all_areas,
        # the state tables' TOTAL, which the national figures equal, and the
        # dod, dod_marines and dod_navy rows.
        # MSD's Other/Regional Council Unknown adds one statistical scope.
        # ONEM adds one: the Walloon Region without the German-speaking Community.
        "geography_count": 103347,
        # And 12 period keys: HBAI's FYE 1995 and FYE 1996 (fiscal_year 1994,
        # 1995) and gas_year 2015 to 2024, the period type chronicle#356 adds.
        # chronicle#381 adds 12 more: HMRC's betting and gaming receipts from
        # 1986-87 and tobacco from 1990-91 (fiscal_year 1986 to 1993), and
        # tobacco's calendar years 1991 to 1994. chronicle#393 adds fiscal_year
        # 2031: 2031-32 is the October 2026 EFO's new forecast year, and no
        # other package carries it.
        # chronicle#408 adds 46: EPC D3's quarters 2008-Q4 to 2019-Q4 (HMRC's
        # quarterly First Time Buyers' Relief shares the nine from 2017-Q4) and
        # the Market Value Survey's 1 October 2015 valuations (month 2015-10).
        # chronicle#420 adds month 2026-09, PAYE RTI's early estimate, and nine
        # months from April 2016 to March 2017, the start of HMRC's in-year RTI
        # income tax series (Table 4 of the Scottish outturn).
        # chronicle#442 adds nine financial years, 2032-33 to 2040-41: Table 28's
        # projections run further than any other package's.
        # The FNS WIC and school food packages add fiscal years 1977 to 1985,
        # earlier than any other package's fiscal years.
        "period_count": 628,
        # 467 before chronicle#292 moved the congressional-district and
        # state_2022 rows from their ty2023 restamp to TY2022. There the CD
        # file's state-total and US rows share semantic keys with the Historic
        # Table 2 rows for the same TY2022 cells (two IRS publications of one
        # cell): 1,560 new duplicate keys among the changed packages' own
        # builds, for a bundle-wide net of +1,555. The HT2 and CD N01000/A01000
        # rows then took one Form 1040 line 7 concept
        # (docs/concept-migrations.md), adding 104 more: 51 states and the US
        # for returns and amount. (chronicle#449 takes all of these TY2022
        # district-file keys out again: see the end of this comment.)
        # chronicle#302's State Pension, Pension Credit
        # and Winter Fuel Payment packages reach the same totals through more
        # than one cut or release (+198). Sixteen of those differ: the Winter
        # Fuel Payment 2023-24 workbook against the Stat-Xplore cube, both kept
        # as published.
        # chronicle#313 replaces superseded NRS/UC/DfI cells in the current
        # export: 5,244 NRS + 5,406 UC + 12 DfI overlap groups are retired.
        # Independent census cuts and the older-only combined Metro/Glider
        # journey series remain publisher facts with their original provenance.
        # PolicyEngine/microcosm#1415 adds none: totals the ISA tables print in
        # more than one of Tables 9.7 to 9.12 are ported once.
        # chronicle#393 added 363: the October 2026 EFO's projections of the March
        # 2026 packages' lines for the years both vintages forecast. chronicle#397
        # removes them: the March packages keep only the line-years October does
        # not publish.
        # chronicle#420's young people packages add 1,592, each figure kept as each
        # table prints it: ASHE Table 6's 'All employees' rows are Table 2's
        # (chronicle#407), cell for cell (12 packages of 117); ONS NEET's population
        # is LFS table A06's totals (162, of which the nine women aged 18 to 24 not
        # seasonally adjusted differ, as NEET's sheet prints them); and the people
        # on UC cube's Great Britain totals are the employment indicator cube's (26).
        # chronicle#420's Pathways to Work package adds 14: its age and condition
        # tables' all-claimants rows describe one caseload on bases DWP prints
        # differently (3,627,000 and 3,701,000 for daily living), both kept.
        # SSA's Table 7.B3 adds one: its national federal SSI recipient count for
        # December 2024 is SSI Monthly Statistics Table 1's all-ages figure, and
        # Chronicle keeps both as published.
        # Historic Table 2's state lines 8a and 14 added 204 (see above),
        # chronicle#447 item 2.2 added 776 and item 2.1 added 918: the TY2022
        # congressional district file's state and US total rows published
        # values under the keys of other IRS packages, as the 1,555 and 104
        # keys of chronicle#292 did. chronicle#449 takes all of those keys
        # out, and the TY2023 district file's 3,454 with them: the district
        # packages give no fact for a total that another package gives, so no
        # duplicate key has a district fact. The pin falls from 9,373 to
        # 2,355.
        # chronicle#295 adds 90: the TY2023 national package's US rows share
        # semantic keys with Publication 1304's TY2023 Tables 1.4 (70), 1.1
        # (18) and 1.2 (2). Those tables publish totals for the same concepts
        # with different values, and Chronicle keeps both. Its return count,
        # AGI and total income tax join three keys that Publication 1304's
        # tables already share.
        # The bundle has 95 IRS duplicate keys: those 93, and the return count
        # and AGI that Historic Table 2's TY2022 US row shares with the state
        # data's US totals.
        # Table 1.4's taxable interest, ordinary and qualified dividends and
        # taxable income add 55: at the seven AGI classes that both tables
        # publish, 8 lines share a key with the TY2023 national package's US
        # row (56), less the taxable income amount's total, whose key Table 1.2
        # already shared. The IRS keys go from 95 to 150.
        # Table 1.4's tax-exempt interest adds 14: returns and amount at the
        # same seven classes share a key with the TY2023 national package's US
        # row. No package publishes total pensions and annuities. The IRS keys
        # go from 150 to 164.
        # chronicle#492's Table 1.4 lines add none: the district packages' US
        # totals of the state income tax refunds and student loan interest
        # lines go, and no other package publishes the other two lines (Form
        # 4797 and the Social Security total) at the national level.
        # Census SEHSD's HIPM working papers print the years they share
        # again, each under one key: 72 keys, 36 rates (33 in all three
        # papers) and 36 margins of error the two later papers share.
        # WP-2024-24 revised HIPM from 2014 on (2022: 14.0 in WP2024-05, 14.3
        # after); Chronicle keeps each paper's print.
        # FNS's national FY2022-FY2025 NSLP and SBP cash payments share 8
        # keys with the state tables' TOTAL rows, which print the same
        # figures.
        # chronicle#493's band D composition shares 88 keys with
        # welshgov-council-tax-levels-2026-27: the average band D and its
        # county, community council and police elements for the 22 authorities
        # in 2026-27, under the same concepts and with the same values.
        # chronicle#501's 2025-26 stamp tax edition prints 2024-25 again: 792 of
        # its 2024-25 facts share keys with hmrc-stamp-tax-statistics-2024-25.
        # 690 have the same values. Table 7's 98 and Table 2e's 2024 Q2 to 2025
        # Q1 (four) differ, because the new edition rounds them to the nearest
        # 100; Chronicle keeps each edition as printed.
        # chronicle#502: both Welsh CTRS reports print 2024-25, so its 22 billing
        # authority facts share keys across the two reports, as the Wales row's
        # do; the values are the same.
        # Eurostat's November 2026 tax table prints 20 cells for Belgium that the
        # two July 2026 packages hold. Eleven are revised; Chronicle keeps both
        # vintages.
        # Table 3.4 shares income tax after credits with Table 1.2 and two
        # NIIT keys with Historic Table 2. Keep both tabulations as printed:
        # 8,104,840 vs 8,100,650 returns and $39,330,017,000 vs $39,129,479,000.
        "semantic_duplicate_key_count": 3429,
        # chronicle#310's six FSA portfolio packages (FY2026 files) and the
        # ACS 2024 S1501 state package have no 2023 artifact, so the 2023
        # bundle skips them (10 -> 17); no fact or key count moves.
        # Seven ACS 2020–2024 county packages also have no 2023 artifact, so
        # they are skipped (17 -> 24) and the built-package count is unchanged.
        # The four ACS 2024 1-year household and family type packages
        # (B11001, B11003; national and state) have no 2023 artifact either
        # (24 -> 28).
        # chronicle#447's ACS 2024 1-year packages have no 2023 artifact
        # either (28 -> 36): B11001 for congressional districts, B19001 for
        # the nation, the states and the districts, and B19013 and S1701 for
        # the states and the districts.
        # chronicle#449's ACS B01001 2024 and 2025 packages, the 2026 OEP
        # package and CMS's 2025 annual effectuated enrollment package have no
        # 2023 artifact (36 -> 40), and nor has jct-tax-expenditures-2025
        # (40 -> 41). The same list gives source_packages.json's count below.
        # NY DTF's PIT Summary Dataset 2 package registers its CSV for tax year
        # 2024 only, so the 2023 bundle skips it too (41 -> 42); no fact or key
        # count moves. chronicle#480's jct-tax-expenditures-2026 has no 2023
        # artifact either (42 -> 43).
        # SNAP household characteristics cover FY2024 only, and six more ACS
        # 2024 packages have no 2023 artifact (43 -> 50).
        # Twelve owner-cost packages also require 2024 (50 -> 62), and so do 28
        # packages on household income by type (62 -> 90), and 12 on heating
        # fuel and utility costs (90 -> 102).
        "skipped_source_count": 102,
        # chronicle#381 adds the Gambling Commission, and chronicle#420 item 13
        # Registers of Scotland. The US poverty gap packages add FNS (usda_fns)
        # and HUD.
        # Census's poverty thresholds add census.
        # Census SEHSD's HIPM working papers add census_sehsd.
        # Census's P60 reports add census_cps_asec.
        # chronicle#501 adds the Welsh Revenue Authority (wra) and Revenue
        # Scotland (revenue_scotland).
        # RSZ's employment by residence package adds rsz_employment_by_residence.
        "source_count": 74,
        # chronicle#326/#339/#356/#357/#358 add 28 packages and retire the three
        # all-claims UC area packages. chronicle#381 adds four and replaces the
        # 30 June Consumer Trends package with the 30 September one. GSGB 2025
        # (PolicyEngine/microcosm#1381) adds one. PolicyEngine/microcosm#1415
        # adds three, and chronicle#393 the five OBR October 2026 EFO packages.
        # PolicyEngine/uk-autumn-budget-dashboard-2026#316 adds HMRC's benefits in
        # kind statistics. G8-x adds the September 2026 QES vintage. chronicle#407
        # adds the three APS218 and twelve ASHE Table 2 packages. chronicle#408
        # adds twelve: VOA's three council tax stock packages, MHCLG's EPC D3,
        # land value estimates, Live Table 126, collection Table 6, QRC4 and
        # three Market Value Survey chapters, and ONS's land underlying other
        # buildings. chronicle#420's young people batch adds 18: ONS NEET, A06 SA
        # and NSA, PAYE RTI by age, twelve ASHE Table 6 packages, HMRC's employer
        # NICs reliefs and DWP's people on UC by age and conditionality regime; its
        # PIP batch adds seven: six Stat-Xplore PIP cases packages and the Pathways
        # to Work evidence pack's points tables; and its Scottish batch adds five:
        # HMRC's Scottish income tax outturn and four Social Security Scotland
        # caseload packages. chronicle#435 adds gov.scot's second homes and empty
        # properties, and with them chronicle#420's three QEP payment-method packages
        # and the Band I and J estimates, and Registers of Scotland's Property Market
        # Report. SSA's Supplement Tables 7.B3 and 7.B7 add two. chronicle#438 adds
        # five: the two balance sheet dwellings packages, the two capital stocks
        # packages and Census 2021 TS054 by MSOA.
        # IRS SOI Table 1.3 adds one. chronicle#442 adds two: DWP's young people PIP
        # and LCWRA projections and the final report's data tables. chronicle#446
        # adds one: ONS's Family Spending workbook 1, FYE 2025.
        # chronicle#295 adds Historic Table 2's three TY2023 packages: national,
        # state broad and state EITC.
        # chronicle#296 adds three TY2023 IRS SOI packages: the state-data US
        # totals and IRA Tables 5 and 6.
        # chronicle#449 adds seven packages that build at 2023: two Census PEP
        # Vintage 2025, the 2026 Trustees Report, LIHEAP FY2025, SNAP FY2025,
        # TANF caseload FY2025 and SSI Monthly Statistics December 2025.
        # chronicle#444 adds seven: the TY2023 district and county files, four
        # filing-season snapshots and W-2 TY2021 to TY2023.
        # The US poverty gap packages add four: FNS WIC, FNS school food program
        # costs, SSA Supplement Table 5.J1 and HUD's Picture of Subsidized
        # Households 2024. HUD's Picture state file adds one.
        # Census's poverty thresholds add eight, one a year from 2018 to 2025.
        # Census SEHSD's HIPM working papers add three, one per paper.
        # Census's P60 reports add twelve: the OPM, SPM and SPM element tables
        # of P60-280, -283, -287 and -290.
        # FNS's NSLP and SBP national monthly and state cash payment tables
        # add four.
        # chronicle#493 adds two: StatsWales's band D composition and the CT1
        # tax base.
        # MHCLG's 2025-26 Table 10 adds one, for 2025-26's area Band D.
        # NZ adds Vote Revenue and two MSD subnational packages.
        # chronicle#501 adds HMRC's 2025-26 stamp tax edition, the WRA's
        # residential LTT and Revenue Scotland's annual LBTT statistics, monthly
        # LBTT statistics and First Time Buyer Relief data.
        # chronicle#502 adds the council tax support packages of the 2023, 2024
        # and 2025 Council Taxbase editions.
        # Belgium adds the National Bank's income tax split and Eurostat's
        # November 2026 tax table, then RSZ's employment by residence and Statbel's
        # residents aged 15 to 59, then Eurostat's people by household composition
        # and work.
        # The IRS filing-season tables of week 47 add two and CBO's individual
        # income tax details one.
        # Census's PINC-08 adds ten, one per workbook.
        # The FY2026 monthly SNAP workbook adds one package.
        "source_package_count": 628,
        # 1 semantic-duplicate warning, plus the publisher wording Chronicle
        # keeps as published: values two packages word differently, groupby
        # rows that drift inside one package (chronicle#265, #266), and the
        # areas the canonical name register does not yet carry - every UK one
        # it does has stopped warning (chronicle#281). chronicle#302 adds two:
        # ASHE writes '30 to 39' and '40 to 49' where NTS0601 writes 'Age 30 to 39'.
        # chronicle#211 adds one: Stats NZ heads its oldest band '65+' where
        # Statbel's population-structure rows write '65_plus'.
        # chronicle#322 retains six division labels that differ between
        # the ONS overview and detailed worksheets; chronicle#381's September
        # release keeps them.
        # chronicle#313 adds 27 English county wording differences and one
        # Scottish BRMA difference, preserving each publisher's name.
        # It also retains detached/terraced casing differences between DESNZ
        # and PIPR, plus SLC's two literal returning-support footnote spellings.
        # Male/Males wording remains; total sex axes are omitted, matching
        # predecessors, so there is no sex=all wording warning.
        # chronicle#343 adds one: ONS's 'Semi-detached houses' against DESNZ's
        # 'Semi detached' for property_type=semi_detached, each as published.
        # chronicle#356 adds two: DESNZ's LSOA workbooks name data zones
        # S01019676 and S01019677 'Newtown St Boswells', where NRS writes
        # 'Newton St Boswells'.
        # The Belgian transport sources add one: Eurostat's exchange-rate
        # dataset labels freq=A 'Annual', as its JSON-stat category label
        # prints it, where the older Eurostat packages carry the bare code 'A'.
        # GSGB 2025 adds one: B.9 writes "Tickets National Lottery draws bought in
        # person" where B.10 writes "Tickets for ...", both kept as published.
        # chronicle#376 removes 41: every dimension value two packages emit
        # takes its label from chronicle/dimension_values/canonical_labels.json,
        # so the 17 values two packages labelled differently and the 24 values
        # one package's rows labelled two ways now carry one label each (freq=A
        # 'Annual', and B.10's wording for GSGB's row), and a value labelled
        # two ways is an error rather than a warning.
        "warning_count": 92,
    }
    row_count = 0
    provenance_classes = set()
    for row in _iter_jsonl(rows_path):
        row_count += 1
        provenance_classes.add(row["provenance_class"])
        assert (
            (
                isinstance(row.get("survey_instrument"), str)
                and row["survey_instrument"].strip()
            )
            if row["provenance_class"] == "survey_aggregate"
            else ("survey_instrument" not in row)
        )
        if row_count == 1:
            assert row["aggregate_fact_key"].startswith("ledger.aggregate_fact.v2:")
            assert row["semantic_fact_key"].startswith("ledger.semantic_fact.v2:")
    # The same count as the summary's and the coverage's fact_count pins.
    # Historic Table 2 adds six US EITC totals per year for 2022 and 2023.
    assert row_count == 2499615
    assert provenance_classes <= {
        "administrative",
        "census",
        "model_output",
        "survey_aggregate",
    }
    assert source_packages["source_package_count"] == 628
    # chronicle#449 adds jct-tax-expenditures-2025 (JCX-45-25, fiscal year
    # 2025), which has no artifact for 2023, like its predecessor. NY DTF's PIT
    # Summary Dataset 2 package has only a tax year 2024 artifact, and
    # chronicle#480 adds jct-tax-expenditures-2026 (JCX-56-26), which has no
    # artifact for 2023 either.
    assert source_packages["skipped_source_count"] == 102
    assert sorted(item["source"] for item in source_packages["skipped_sources"]) == [
        "census-acs-s0101-congressional-district-age-2024",
        "census-acs-s0101-national-age-2024",
        "census-acs-s0101-state-age-2024",
        "census-acs-s1501-state-attainment-2024",
        "census-acs-s2201-congressional-district-snap-2024",
        "census-acs1-b09021-national-2024",
        "census-acs1-b09021-state-2024",
        "census-acs1-b11001-district-2024",
        "census-acs1-b11001-national-2024",
        "census-acs1-b11001-state-2024",
        "census-acs1-b11003-national-2024",
        "census-acs1-b11003-state-2024",
        "census-acs1-b11007-national-2024",
        "census-acs1-b11007-state-2024",
        "census-acs1-b12002-national-2024",
        "census-acs1-b12002-state-2024",
        "census-acs1-b19001-district-2024",
        "census-acs1-b19001-national-2024",
        "census-acs1-b19001-state-2024",
        "census-acs1-b19013-district-2024",
        "census-acs1-b19013-state-2024",
        "census-acs1-b19052-national-2024",
        "census-acs1-b19052-state-2024",
        "census-acs1-b19053-national-2024",
        "census-acs1-b19053-state-2024",
        "census-acs1-b19054-national-2024",
        "census-acs1-b19054-state-2024",
        "census-acs1-b19055-national-2024",
        "census-acs1-b19055-state-2024",
        "census-acs1-b19056-national-2024",
        "census-acs1-b19056-state-2024",
        "census-acs1-b19057-national-2024",
        "census-acs1-b19057-state-2024",
        "census-acs1-b19059-national-2024",
        "census-acs1-b19059-state-2024",
        "census-acs1-b19062-national-2024",
        "census-acs1-b19062-state-2024",
        "census-acs1-b19063-national-2024",
        "census-acs1-b19063-state-2024",
        "census-acs1-b19064-national-2024",
        "census-acs1-b19064-state-2024",
        "census-acs1-b19065-national-2024",
        "census-acs1-b19065-state-2024",
        "census-acs1-b19066-national-2024",
        "census-acs1-b19066-state-2024",
        "census-acs1-b19067-national-2024",
        "census-acs1-b19067-state-2024",
        "census-acs1-b19069-national-2024",
        "census-acs1-b19069-state-2024",
        "census-acs1-b25003-national-2024",
        "census-acs1-b25003-state-2024",
        "census-acs1-b25040-national-2024",
        "census-acs1-b25040-state-2024",
        "census-acs1-b25081-national-2024",
        "census-acs1-b25081-state-2024",
        "census-acs1-b25090-national-2024",
        "census-acs1-b25090-state-2024",
        "census-acs1-b25102-national-2024",
        "census-acs1-b25102-state-2024",
        "census-acs1-b25117-national-2024",
        "census-acs1-b25117-state-2024",
        "census-acs1-b25132-national-2024",
        "census-acs1-b25132-state-2024",
        "census-acs1-b25133-national-2024",
        "census-acs1-b25133-state-2024",
        "census-acs1-b25134-national-2024",
        "census-acs1-b25134-state-2024",
        "census-acs1-b25135-national-2024",
        "census-acs1-b25135-state-2024",
        "census-acs1-b25141-national-2024",
        "census-acs1-b25141-state-2024",
        "census-acs1-b25142-national-2024",
        "census-acs1-b25142-state-2024",
        "census-acs1-s1701-district-2024",
        "census-acs1-s1701-state-2024",
        "census-acs5-b01003-county-2024",
        "census-acs5-b11001-county-2024",
        "census-acs5-b19001-county-2024",
        "census-acs5-b19013-county-2024",
        "census-acs5-b19025-county-2024",
        "census-acs5-b19051-county-2024",
        "census-acs5-b19061-county-2024",
        "census-b01001-female-age-2024",
        "census-b01001-female-age-2025",
        "cms-aca-annual-effectuated-enrollment-2025",
        "cms-aca-effectuated-enrollment-2022",
        "cms-aca-oep-state-level",
        "cms-aca-oep-state-level-2022",
        "cms-aca-oep-state-level-2025",
        "cms-aca-oep-state-level-2026",
        "ed-fsa-dl-portfolio-by-repayment-plan-fy2026-q3",
        "ed-fsa-portfolio-by-age-fy2026-q2",
        "ed-fsa-portfolio-by-debt-size-fy2026-q2",
        "ed-fsa-portfolio-by-loan-type-fy2026-q3",
        "ed-fsa-portfolio-by-location-fy2026-q2",
        "ed-fsa-portfolio-summary-fy2026-q3",
        "jct-obbba-revenue-estimates-2025",
        "jct-tax-expenditures-2024",
        "jct-tax-expenditures-2025",
        "jct-tax-expenditures-2026",
        "ny-dtf-pit-summary-dataset-2",
        "usda-snap-household-characteristics-2024",
    ]
    # Historic Table 2 adds six US EITC totals per year for 2022 and 2023.
    assert coverage["fact_count"] == 2499615
    assert coverage["counts"]["by_source"] == {
        "bea": 446,
        "bfp_economic_outlook": 5,
        "cbo": 10,
        "census": 488,
        "census_acs": 468,
        "census_cps_asec": 3333,
        "census_pep": 5836,
        "census_population_projections": 86,
        "census_sehsd": 216,
        "census_stc": 46,
        "cms_medicaid": 515,
        "cms_medicare": 2,
        "cms_nhe": 3,
        "desnz": 354399,
        "dfe": 770,
        "dfc_ni": 1700,
        "dfi_ni": 33,
        "dft": 2834,
        "dwp": 274652,
        "eurostat": 420,
        "federal_reserve": 1,
        "fpb_economic_outlook": 1000,
        "fps_social_security_self_employed": 12,
        "gambling_commission": 2459,
        "hhs_acf_liheap": 3,
        "hhs_acf_tanf": 168,
        "hmrc": 41521,
        "hud": 2652,
        "ici": 12,
        "inasti_self_employed": 20,
        "ird": 4362,
        # Historic Table 2 adds six US EITC totals per year for 2022 and 2023.
        "irs_soi": 151834,
        "isc": 4,
        "jrc_euromod_be": 90,
        "kff": 52,
        "lps": 996,
        "mbie": 5663,
        # chronicle#498 adds 592: Table 10's line 4 for 2025-26 and 2026-27.
        # chronicle#502 adds 53,460: the council tax support worksheet of the three
        # Council Taxbase editions.
        "mhclg": 274575,
        "msd": 843,
        "nbb_national_accounts": 31,
        "nisra": 29227,
        "nithc": 8,
        "nrs": 477366,
        "obr": 4539,
        "ofgem": 3640,
        "onem_rva_unemployment": 96,
        "ons": 504527,
        "onss_contribution_reductions": 70,
        "onss_contributions": 3,
        "opgroeien_groeipakket": 11,
        "orr": 99,
        "ostbelgien_kindergeld": 35,
        "revenue_scotland": 774,
        "ros": 168,
        "rsz_annual_wages_key_figures": 252,
        "rsz_employment_by_residence": 4512,
        "rsz_employment_daily_wage_class": 34629,
        "scotgov": 7058,
        "sfpd_pension_amount_bands": 10239,
        "sfpd_pensions": 20954,
        "slc": 343,
        "spf_finances_municipal_tax_rate": 565,
        "spf_finances_pit": 1,
        "ssa": 831,
        "statbel_fiscal_income": 565,
        "statbel_fiscal_income_distribution": 14600,
        "statbel_population_structure": 4225,
        "treasury": 176,
        "stats_nz": 2060,
        "usda_fns": 1924,
        "usda_snap": 4158,
        "voa": 225589,
        # chronicle#502 adds 88: the CTRS reports' 22 billing authority rows.
        "welshgov": 13120,
        "wra": 691,
    }
    table_counts = coverage["counts"]["by_source_table"]
    # chronicle#407 adds 15 source tables, one per package, and chronicle#408
    # adds 12, one per new package. The Census Vintage 2025 state age-group
    # package adds one (SC-EST2025-ALLDATA6) and 816 census_pep facts, and the
    # Vintage 2024 package gives up its 51 state totals (chronicle#397).
    # chronicle#420's young people batch adds 18, its PIP batch seven and its Scottish
    # batch five, one per package. chronicle#435 adds five, one per package: the
    # second homes and empty properties web table, QEP tables 2.4.2, 2.4.3 and 2.5.2,
    # and the Band I and J consultation's figures; and one more for Registers of
    # Scotland's tables 9 and 10. SSA's Supplement Tables 7.B3 and 7.B7 add two,
    # one per package. chronicle#438 adds five, one per package: the dwellings
    # packages name the balance sheets' Tables 2 to 13, the capital stocks
    # packages Tables 1.1.1 and 2.1.1 of each release, and the MSOA package
    # TS054 by MSOA.
    # IRS SOI Table 1.3 adds one. chronicle#442 adds two, one per package: the
    # interim report's Table 28 and the final report's Tables 2 and 3.
    # chronicle#446 adds one: Family Spending workbook 1's Tables 3.1E and A6.
    # chronicle#449 adds four: the 2026 Trustees Report's Table III.C3, the
    # LIHEAP FY2025 national profile, TANF Caseload Data 2025 and SSI Monthly
    # Statistics December 2025's Table 1. Its other editions keep their
    # predecessors' table names; the in-place Z.1 package now names S1M.b
    # instead of B.101.
    # chronicle#444 adds three: the TY2023 district and county files and W-2
    # TY2023. Its filing-season snapshots use the existing Filing Season
    # Statistics Table 1.
    # The US poverty gap packages add four, one per package, and HUD's Picture
    # state file one.
    # Census's poverty thresholds add eight, one per year's workbook.
    # Census SEHSD's HIPM working papers add three, one per paper.
    # Census's P60 reports add twelve, one per package.
    # FNS's NSLP and SBP tables add four, one per package.
    # chronicle#493 adds one, the band D composition export; its tax base
    # package reads the CT1 export and keeps the CT1 package's table name.
    # MHCLG's 2025-26 Table 10 adds one.
    # NZ adds three tables across Treasury and MSD.
    # chronicle#501 adds one: the 2025-26 stamp tax edition's tables. Item 2
    # adds the WRA's CSV and item 3 Revenue Scotland's three files.
    # chronicle#502 adds three: the council tax support worksheet of each Council
    # Taxbase edition.
    # ONSS adds two: Table 6 for 2025 and the personal reductions series.
    # ONEM's 2025 unemployment figures add eight, one per package.
    # The National Bank's income tax split adds one, and Eurostat's November 2026
    # tax table one. RSZ's employment by residence adds one, and Eurostat's people by
    # household composition and work one.
    # Census's PINC-08 adds two, one per income year.
    # The FY2026 monthly SNAP package adds one table.
    assert len(table_counts) == 541
    assert table_counts["irs_soi:Publication 1304 Table 3.4"] == 174
    assert (
        table_counts[
            "hmrc:Benefits in kind statistics: July 2026, Tables 1 to 4: company car "
            "benefit and company car fuel benefit"
        ]
        == 544
    )
    assert (
        table_counts[
            "ostbelgien_kindergeld:Kindergeld in Ostbelgien, Aktualisierung "
            "vom 31.03.2026"
        ]
        == 35
    )
    assert (
        table_counts[
            "rsz_employment_daily_wage_class:RSZ T17 daily wage, age and sex; "
            "T7 NACE 2025, daily wage, sex and status"
        ]
        == 34629
    )
    assert (
        table_counts[
            "rsz_employment_by_residence:RSZ T6 employed workers by district of "
            "residence, sex and age"
        ]
        == 4512
    )
    assert (
        table_counts[
            "rsz_annual_wages_key_figures:Lonen en bezoldigde prestaties, "
            "Kerncijfers-Chiffres Clés, 2020–2025"
        ]
        == 252
    )
    assert (
        table_counts[
            "spf_finances_municipal_tax_rate:Municipal tax rates (%) for tax "
            "assessment year 2026"
        ]
        == 565
    )
    assert (
        table_counts["bea:NIPA Table 7.8. Supplements to Wages and Salaries by Type"]
        == 1
    )
    assert (
        table_counts["stats_nz:2023 Census Place summaries: families and households"]
        == 288
    )
    assert (
        table_counts[
            "stats_nz:2023 Census Place summaries: weekly rent paid by households"
        ]
        == 162
    )
    assert (
        table_counts[
            "stats_nz:Household net worth statistics: Year ended June 2024, "
            "Tables 1.01, 2.01–2.04, 3.01–3.04, 5.01 and 7.01–7.04"
        ]
        == 1413
    )
    assert table_counts["mbie:Detailed monthly TLA tenancy bond data"] == 5663
    assert (
        table_counts[
            "ons:Consumer Trends current price, not seasonally adjusted, "
            "30 September 2026 release, 0CN, 01CN-12CN and TOURCN"
        ]
        == 5164
    )
    assert table_counts["hmrc:Alcohol Bulletin tables (May 2026 to July 2026)"] == 288
    assert table_counts["hmrc:Tobacco Bulletin tables July 2026"] == 710
    assert (
        table_counts[
            "hmrc:UK Betting and Gaming Statistics tables (August 2025 to July 2026)"
        ]
        == 376
    )
    assert (
        table_counts[
            "gambling_commission:Industry Statistics - Annual report - Financial "
            "year April 2025 to March 2026 - Official statistics"
        ]
        == 1435
    )
    assert (
        table_counts[
            "gambling_commission:Gambling Survey for Great Britain, Annual Report "
            "2025: data tables B.1 to B.4, B.9, B.10 and B.13"
        ]
        == 1024
    )
    assert (
        table_counts[
            "desnz:Sub-national road transport fuel consumption statistics, 2005-2024"
        ]
        == 3200
    )
    assert table_counts["ird:Working for Families statistics - September 2025"] == 330
    assert table_counts["treasury:AN24-01 fiscal totals, TY2019"] == 27
    assert (
        table_counts[
            "stats_nz:Quarterly Employment Survey June 2025 quarter, "
            "Table 7: Average weekly earnings for FTEs, by sector"
        ]
        == 8
    )
    assert (
        table_counts[
            "stats_nz:Quarterly Employment Survey June 2026 quarter, "
            "Table 7: Average weekly earnings for FTEs, by sector"
        ]
        == 2
    )
    assert (
        table_counts[
            "stats_nz:Quarterly Employment Survey September 2026 quarter, "
            "Table 7: Average weekly earnings for FTEs, by sector"
        ]
        == 18
    )
    assert (
        table_counts[
            "treasury:PREFU 2026 Table 4.1 - Key economic assumptions for fiscal forecasts"
        ]
        == 7
    )
    assert (
        table_counts[
            "treasury:Expenditure - Budget 2026 Data from the Estimates of "
            "Appropriations 2026/27, Vote Social Development"
        ]
        == 112
    )
    assert (
        table_counts[
            "treasury:Expenditure - Budget 2026 Data from the Estimates of "
            "Appropriations 2026/27, Vote Revenue"
        ]
        == 30
    )
    assert (
        table_counts[
            "stats_nz:Subnational population estimates: At 30 June 2025 "
            "(provisional), Tables 1 and 3"
        ]
        == 102
    )
    assert (
        table_counts[
            "stats_nz:Subnational population estimates: At 30 June 2025 "
            "(provisional), Table 2"
        ]
        == 67
    )
    assert table_counts["ird:Taxable income distribution of individuals 2025"] == 3522
    assert table_counts["ird:Wage and salary distributions for individuals 2026"] == 510
    assert (
        table_counts[
            "msd:Quarterly Benefit Fact Sheets - National Benefit Tables, June 2026"
        ]
        == 77
    )
    assert (
        table_counts[
            "msd:Quarterly Benefit Fact Sheets - Regional Council Tables, June 2026"
        ]
        == 204
    )
    assert (
        table_counts[
            "msd:Quarterly Benefit Fact Sheets - Territorial Authority Tables, June 2026"
        ]
        == 335
    )
    assert (
        table_counts[
            "msd:Quarterly Benefit Fact Sheets: supplementary assistance by Work and Income region, June 2026"
        ]
        == 36
    )
    assert (
        table_counts["msd:New Zealand Superannuation and Veteran's Pension - June 2026"]
        == 180
    )
    assert (
        table_counts[
            "msd:Ministry of Social Development Annual Report 2025, Benefits or Related Expenses"
        ]
        == 11
    )
    assert (
        table_counts[
            "dwp:State Pension caseload and mean weekly amount by age, gender and "
            "type of pension, Great Britain residents, February 2023 to March 2026"
        ]
        == 4879
    )
    assert (
        table_counts[
            "dwp:Pension Credit caseload and mean weekly award by region, type of "
            "Pension Credit, partner indicator and age band, February 2023 to March 2026"
        ]
        == 22966
    )
    assert (
        table_counts[
            "ons:ASHE pension tables P10: employer pension contribution bands (full "
            "pay) by pension type and SIC2007 industry, 2024 provisional"
        ]
        == 1208
    )
    assert (
        table_counts[
            "hmrc:Capital Gains Tax statistics Table 4: BADR and Investors' "
            "Relief by size of qualifying gain"
        ]
        == 126
    )
    assert (
        table_counts[
            "dwp:Households on Universal Credit by family type, "
            "payment indicator and child entitlement, April 2023 to May 2026"
        ]
        == 760
    )
    assert (
        table_counts[
            "dwp:Households on Universal Credit by number of children, "
            "payment indicator and child entitlement, April 2023 to May 2026"
        ]
        == 1824
    )
    assert (
        table_counts["dfe:Funded early education and childcare 2026, Headline figures"]
        == 770
    )
    assert (
        table_counts[
            "hmrc:Tax-Free Childcare Statistics March 2026, Table 2: Numbers "
            "of Children with Open and Used Tax-Free Childcare Accounts and "
            "Government Top-up"
        ]
        == 126
    )
    assert (
        table_counts[
            "dft:BUS05i estimated operating revenue and net support for local bus services"
        ]
        == 102
    )
    assert (
        table_counts[
            "dft:BUS01a passenger journeys and BUS01c concessionary passenger journeys"
        ]
        == 804
    )
    assert (
        table_counts[
            "dft:NTS0303a: Average number of trips by main mode (trips per person "
            "per year): England, 2002 onwards"
        ]
        == 9
    )
    assert (
        table_counts[
            "dft:NTS0601a: Average number of trips by sex, age and main mode "
            "(trips per person per year): England, 2002 onwards"
        ]
        == 81
    )
    assert (
        table_counts[
            "dfi_ni:Public Transport Statistics Northern Ireland 2024-25 Figure 6"
        ]
        == 6
    )
    assert (
        table_counts[
            "dft:NTS0705a average trips by household income quintile and main mode"
        ]
        == 24
    )
    assert (
        table_counts[
            "dft:BUS0415a local bus fares index by metropolitan area status and country"
        ]
        == 104
    )
    assert (
        table_counts[
            "hmrc:Capital Gains Tax statistics Table 3: individual taxpayers and "
            "gains by size of gain and taxable income"
        ]
        == 290
    )
    assert (
        table_counts[
            "hmrc:Capital Gains Tax statistics Table 5: taxpayers, gains and "
            "liabilities by UK country and region"
        ]
        == 84
    )
    assert (
        table_counts[
            "hmrc:Capital Gains Tax statistics Table 6: individual taxpayers, gains "
            "and liabilities by age"
        ]
        == 60
    )
    assert (
        table_counts[
            "hmrc:Capital Gains Tax statistics Table 7: taxpayer disposals, disposal "
            "proceeds and gains by asset type and period of ownership"
        ]
        == 171
    )
    assert (
        table_counts[
            "hmrc:Capital Gains Tax statistics Table 8: residential property disposals"
        ]
        == 268
    )
    assert (
        table_counts[
            "hmrc:Capital Gains Tax statistics Table 9: estimated taxpayers reporting "
            "carried-interest gains, amounts of gains and tax"
        ]
        == 68
    )
    assert (
        table_counts[
            "dfc_ni:Universal Credit Statistics supplementary tables, May 2026"
        ]
        == 1189
    )
    assert (
        table_counts[
            "ons:Price Index of Private Rents, UK: monthly price statistics, "
            "July 2026 edition (data to June 2026)"
        ]
        == 14656
    )
    assert (
        table_counts[
            "dwp:Universal Credit childcare element statistics to May 2026, Tables 1 and 3"
        ]
        == 252
    )
    assert (
        table_counts[
            "dwp:Households on Universal Credit by number of children, "
            "April to December 2025"
        ]
        == 72
    )
    assert (
        table_counts[
            "dwp:Households on Universal Credit by family type, "
            "April to December 2023 through 2025"
        ]
        == 162
    )
    assert (
        table_counts[
            "dwp:Households on Universal Credit by housing entitlement tenure and payment indicator, "
            "January 2023 to May 2026"
        ]
        == 492
    )
    assert (
        table_counts[
            "dwp:Households on Universal Credit by housing entitlement and payment indicator, "
            "January 2023 to May 2026"
        ]
        == 123
    )
    assert (
        table_counts[
            "dwp:Households on Universal Credit by limited capability for work entitlement "
            "and payment indicator, January 2023 to May 2026"
        ]
        == 492
    )
    assert (
        table_counts[
            "dwp:Households on Universal Credit by limited capability for work entitlement "
            "group and payment indicator, January 2023 to May 2026"
        ]
        == 123
    )
    assert (
        table_counts[
            "dwp:Households on Universal Credit by carer entitlement and payment indicator, "
            "January 2023 to May 2026"
        ]
        == 246
    )
    assert (
        table_counts[
            "dwp:People on Universal Credit by employment indicator, "
            "January 2023 to May 2026"
        ]
        == 162
    )
    assert (
        table_counts[
            "dwp:Housing Benefit claimants by client type and tenure, "
            "January 2023 to February 2026"
        ]
        == 456
    )
    assert (
        table_counts[
            "dwp:Housing Benefit claimants by client type, tenure and accommodation type, "
            "September 2025 to February 2026"
        ]
        == 288
    )
    assert table_counts["usda_snap:SNAP FY2025 Monthly State Participation"] == 1944
    assert table_counts["usda_snap:SNAP FY2026 Monthly State Participation"] == 1782
    assert (
        table_counts[
            "welshgov:Council Tax Reduction Scheme: annual report 2024 to 2025, "
            "Table 2 total value of CTRS awards in Wales"
        ]
        == 46
    )
    assert (
        table_counts[
            "welshgov:Council Tax Reduction Scheme: annual report 2025 to 2026, "
            "Table 2 total value of CTRS awards in Wales"
        ]
        == 46
    )
    assert (
        table_counts[
            "mhclg:Collection rates for council tax and non-domestic rates in "
            "England 2025 to 2026, Table 5 amount collected in year"
        ]
        == 10
    )
    assert (
        table_counts[
            "mhclg:Council Tax levels set by local authorities in England 2025 "
            "to 2026, Tables 1 to 9 (revised), Table 1 England summary"
        ]
        == 30
    )
    assert (
        table_counts[
            "scotgov:Council Tax Collection Statistics, 2024-25: publication "
            "tables (CTRR), Figure 1 Council Tax billed and received"
        ]
        == 104
    )
    assert (
        table_counts[
            "scotgov:Council Tax Collection Statistics, 2025-26: publication "
            "tables (CTRR), Figure 1 Council Tax billed and received"
        ]
        == 108
    )
    # chronicle#408 adds Tables 2.8 and 2.11's 32 council rows (96).
    assert (
        table_counts[
            "scotgov:Scottish Local Government Finance Statistics (SLGFS) "
            "2024-25: publication tables, council tax tables 2.6, 2.8, 2.10, 2.11 "
            "and chart 2.7"
        ]
        == 167
    )
    # chronicle#408 adds the 22 billing authorities' rows to both years' Table 2
    # (154 each).
    assert (
        table_counts[
            "welshgov:Council tax collection rates in Wales, April 2024 to March "
            "2025, Table 2 amounts outstanding in respect of 2024-25 bills and "
            "arrears"
        ]
        == 161
    )
    assert (
        table_counts[
            "welshgov:Council tax collection rates in Wales, April 2025 to March "
            "2026, Table 2 amounts outstanding in respect of 2025-26 bills and "
            "arrears"
        ]
        == 161
    )
    # chronicle#447 item 2.2 adds 7,200: 15 state-twin columns at 480 rows;
    # item 2.1 adds 8,622: two measures for nine AGI classes at 479 rows;
    # item 2.3 adds 14,400: 30 columns without a state twin at 480 rows.
    # chronicle#449: 54,500 district facts (436 districts), and the totals no
    # other package gives, now 1,734 state and 19 United States facts after
    # Table 3.4 supplied both AMT totals.
    assert table_counts["irs_soi:Congressional District Data 2022"] == 56253
    assert table_counts["irs_soi:IRS SOI County Data 2022"] == 6286
    # chronicle#444: the TY2023 district file (118th Congress districts, with
    # chronicle#448's record sets and without the file's EITC total), the
    # TY2023 county file, the four filing-season snapshots of weeks 21 and 30
    # (7,888) beside week 47's (34, then 3,910 more), and W-2 TY2023. The district file gives
    # 54,064 district facts (436 districts), and the totals no other package
    # gives, now 1,836 state and 15 United States facts after Table 3.4
    # supplied both AMT totals.
    assert table_counts["irs_soi:Congressional District Data 2023"] == 55915
    assert table_counts["irs_soi:IRS SOI County Data 2023"] == 6286
    assert table_counts["irs_soi:Filing Season Statistics Table 1"] == 11832
    assert (
        table_counts[
            "irs_soi:Table 4.B. Summary of Items for Taxpayers with Form W-2, "
            "by Return and Earner Type, Tax Year 2023"
        ]
        == 5
    )
    assert table_counts["census_pep:Vintage 2024 County Population Totals"] == 3144
    assert (
        table_counts[
            "dwp:Universal Credit deductions statistics March 2025 to February 2026, Table 1"
        ]
        == 35
    )
    assert (
        table_counts[
            "cms_nhe:Employer-Sponsored Private Health Insurance: "
            "Calendar Years 1987-2024"
        ]
        == 2
    )
    assert table_counts["ssa:SSI Monthly Statistics, December 2024, Table 1"] == 4
    assert table_counts["ssa:SSI Monthly Statistics, December 2025, Table 1"] == 4
    assert table_counts["irs_soi:Publication 1304 Table 1.1"] == 80
    assert table_counts["irs_soi:Publication 1304 Table 1.4"] == 1618
    assert table_counts["irs_soi:Publication 1304 Table 2.1"] == 175
    assert (
        table_counts[
            "irs_soi:Publication 1304 Table 2.5 EITC by AGI and qualifying children"
        ]
        == 460
    )
    # chronicle#449 updates this package in place to BEA's 2026-09-30
    # release: 416 facts for 2023, as before.
    assert table_counts["bea:BEA Regional annual state personal income CSV ZIP"] == 416
    assert (
        table_counts["cbo:CBO budget and economic data, individual income tax receipts"]
        == 1
    )
    assert (
        table_counts[
            "cbo:Revenue Projections, by Category, February 2026, "
            "sheet 3.Individual Income Tax Details"
        ]
        == 9
    )
    assert (
        table_counts[
            "census_acs:ACS 2023 1-year detailed table B01001 female age bands by state"
        ]
        == 468
    )
    assert (
        table_counts[
            "cms_medicaid:State Medicaid and CHIP Applications, Eligibility "
            "Determinations, and Enrollment Data"
        ]
        == 515
    )
    assert table_counts["ssa:SSA Annual Statistical Supplement 2025 Table 7.B1"] == 416
    assert table_counts["ssa:SSA Annual Statistical Supplement 2025 Table 7.B3"] == 128
    assert table_counts["ssa:SSA Annual Statistical Supplement 2025 Table 7.B7"] == 65
    assert (
        table_counts[
            "ons:UK Business, Activity, Size and Location 2025 enterprise "
            "counts by SIC division, turnover band, and employment size band"
        ]
        == 1232
    )
    assert (
        table_counts[
            "ons:UK Business, Activity, Size and Location 2025 enterprise "
            "turnover and employment size bands"
        ]
        == 14
    )
    assert (
        table_counts[
            "ons:Households by type of household and family, regions of England "
            "and GB constituent countries: Scotland worksheet"
        ]
        == 1
    )
    assert (
        table_counts[
            "hmrc:Annual UK VAT Statistics 2024 to 2025 VAT trader "
            "population and net VAT liability by trade sector"
        ]
        == 176
    )
    assert (
        table_counts[
            "hmrc:Annual UK VAT Statistics 2024 to 2025 VAT trader "
            "population and net VAT liability by turnover band"
        ]
        == 17
    )
    assert (
        table_counts[
            "hmrc:Capital Gains Tax statistics Table 2: estimated number of taxpayers, "
            "amounts of gains and tax liabilities by size of gain"
        ]
        == 51
    )
    assert (
        table_counts[
            "hmrc:Capital Gains Tax statistics Table 1: taxpayer numbers, gains and "
            "tax liabilities by year of disposal"
        ]
        == 342
    )
    assert (
        table_counts[
            "statbel_fiscal_income:Personal income tax statistics by municipality, "
            "income year 2023, 2025 NIS geography"
        ]
        == 565
    )
    assert (
        table_counts[
            "statbel_fiscal_income_distribution:Statbel fiscal income distribution "
            "tables A.1, B.1, B.3, B.4, and B.5, income year 2023"
        ]
        == 14600
    )
    assert (
        table_counts[
            "eurostat:Eurostat ert_bil_eur_a Euro/ECU exchange rates - "
            "annual data, USD average"
        ]
        == 55
    )
    assert (
        table_counts[
            "sfpd_pension_amount_bands:Jaarlijkse statistiek 2025, "
            "sections 1.2, 6.2 and 9"
        ]
        == 10239
    )
    # PensionStat's workbook table replaces its curated headline table.
    assert table_counts["sfpd_pensions:PensionStat legal pensions and IGO, 2025"] == (
        20954
    )
    assert (
        "sfpd_pensions:Legal pension beneficiaries by scheme, January 2025"
        not in table_counts
    )
    assert (
        table_counts[
            "spf_finances_pit:Personal income tax statistics total taxes, income year "
            "2023"
        ]
        == 1
    )
    assert (
        table_counts[
            "statbel_population_structure:Population by place of residence, nationality, "
            "marital status, age and sex, 2025"
        ]
        == 252
    )
    assert (
        table_counts[
            "statbel_population_structure:Population by place of residence, nationality, "
            "marital status, age and sex, 2025, NIS 2025 communes"
        ]
        == 3955
    )
    assert (
        table_counts[
            "statbel_population_structure:Population by place of residence, nationality, "
            "marital status, age and sex, 2026"
        ]
        == 18
    )
    assert (
        table_counts[
            "onss_contributions:Declared contributions 2024, Table 6 by sector, "
            "status and sex"
        ]
        == 1
    )
    assert (
        table_counts[
            "onss_contributions:Cotisations déclarées 2025, Tableau 6: secteur, "
            "statut et sexe"
        ]
        == 2
    )
    assert (
        table_counts[
            "onss_contribution_reductions:Séries temporelles des réductions de "
            "cotisations: réduction des cotisations personnelles, montants demandés"
        ]
        == 70
    )
    assert (
        table_counts[
            "onem_rva_unemployment:Annual report complete unemployment benefit "
            "recipients, 2024"
        ]
        == 1
    )
    assert (
        table_counts[
            "onem_rva_unemployment:Annual report complete unemployment benefit, "
            "average monthly payments, 2025"
        ]
        == 4
    )
    assert (
        table_counts[
            "onem_rva_unemployment:Aperçu statistique 2025, CCI demandeurs et non "
            "demandeurs d'emploi à partir de 50 ans: série par classe d'âge, unités "
            "physiques"
        ]
        == 6
    )
    assert (
        table_counts[
            "onem_rva_unemployment:Aperçu statistique 2025, CCI demandeurs d'emploi: "
            "série par région (total, moins de 25 ans, durée de 2 ans et plus), unités "
            "physiques"
        ]
        == 10
    )
    assert (
        table_counts[
            "onem_rva_unemployment:Aperçu statistique 2025, CCI demandeurs d'emploi: "
            "série par région et catégorie d'indemnisation, unités physiques"
        ]
        == 15
    )
    assert (
        table_counts[
            "onem_rva_unemployment:Aperçu statistique 2025, CCI demandeurs d'emploi: "
            "série par région et statut, unités physiques"
        ]
        == 28
    )
    assert (
        table_counts[
            "onem_rva_unemployment:Aperçu statistique 2025, CCI demandeurs d'emploi "
            "sur base de prestations de travail: répartition par sexe, catégorie et "
            "période d'indemnisation"
        ]
        == 12
    )
    assert (
        table_counts[
            "onem_rva_unemployment:Aperçu statistique 2025, Chômeurs complets "
            "indemnisés: série par statut, dépenses"
        ]
        == 10
    )
    assert (
        table_counts[
            "onem_rva_unemployment:Aperçu statistique 2025, Chômeurs complets "
            "indemnisés: série par statut, unités physiques"
        ]
        == 10
    )
    assert (
        table_counts[
            "nbb_national_accounts:Household income accounts, gross disposable income, "
            "Belgium"
        ]
        == 1
    )
    assert (
        table_counts[
            "nbb_national_accounts:Income taxes of natural persons or households "
            "(D.51 A) and its nine parts, general government, Belgium"
        ]
        == 30
    )
    assert (
        table_counts[
            "jrc_euromod_be:EUROMOD Country Report Belgium 2025 validation tables"
        ]
        == 90
    )
    assert (
        table_counts[
            "eurostat:Eurostat nasa_10_nf_tr Non-financial transactions - "
            "annual data for Belgian households and NPISH"
        ]
        == 78
    )
    assert (
        table_counts[
            "eurostat:Eurostat gov_10a_taxag Main national accounts tax "
            "aggregates for Belgium, Germany, and France"
        ]
        == 24
    )
    assert (
        table_counts[
            "eurostat:Eurostat gov_10a_taxag Main national accounts tax "
            "aggregates for Belgium"
        ]
        == 12
    )
    assert (
        table_counts[
            "eurostat:Eurostat gov_10a_taxag Main national accounts tax "
            "aggregates for Belgium (table updated 5 November 2026)"
        ]
        == 24
    )
    assert (
        table_counts[
            "eurostat:Eurostat lfst_hhindws Persons by household composition and "
            "labour status for Belgium"
        ]
        == 24
    )
    for table, count in {
        "eurostat:Eurostat lfsa_egaps Employed persons by professional status for "
        "Belgium": 33,
        "eurostat:Eurostat lfsa_pganws Population in private households by "
        "citizenship and labour status for Belgium": 33,
        "eurostat:Eurostat lfst_hhacwnc Adults by number of children, age of youngest "
        "child and labour status for Belgium": 16,
        "eurostat:Eurostat lfst_hhaceday Adults by number of children, age of youngest "
        "child and household composition for Belgium": 3,
        "eurostat:Eurostat lfst_hhsety Percentage of self-employed persons by "
        "household composition for Belgium": 9,
        "eurostat:Eurostat lfst_r_lfe2estat Employed persons by professional status "
        "and NUTS 2 region for Belgium and its regions": 8,
        "eurostat:Eurostat lfst_r_lfsd2pop Population in private households by "
        "educational attainment level and NUTS 2 region for Belgium and its "
        "regions": 8,
        "inasti_self_employed:Self-employed people by class of final income, main "
        "and side activity, Belgium, December 31, 2022": 15,
        "inasti_self_employed:Income thresholds of the contribution schedule of the "
        "self-employed, Belgium, 2022": 4,
        "inasti_self_employed:Revaluation coefficient for incomes of 2022 in the "
        "provisional contributions of 2025, Belgium": 1,
        "fps_social_security_self_employed:Mean incomes, people and class edges of "
        "the self-employed, incomes of 2019 in euros of 2021, Belgium": 12,
    }.items():
        assert table_counts[table] == count, table
    assert (
        table_counts[
            "eurostat:Eurostat spr_exp_func Expenditure on social benefits by "
            "function for Belgium, Germany, and France"
        ]
        == 27
    )
    assert (
        table_counts[
            "eurostat:Eurostat spr_exp_func Expenditure on social benefits by "
            "function for Belgium"
        ]
        == 9
    )
    assert (
        table_counts[
            "fpb_economic_outlook:Economic Outlook 2026-2031, June 2026 statistical "
            "annex (T01, T06, T07, T11, T17, T24)"
        ]
        == 1000
    )
    assert (
        table_counts[
            "eurostat:Eurostat ilc_li02 At-risk-of-poverty rate by poverty "
            "threshold, age and sex - EU-SILC and ECHP surveys for Belgium, "
            "Germany, and France"
        ]
        == 3
    )
    assert (
        table_counts[
            "eurostat:Eurostat ilc_di01 Distribution of income by quantiles "
            "for Belgium, Germany, and France"
        ]
        == 54
    )
    expected_period_counts = {
        "academic_year:2013": 6,
        "academic_year:2014": 6,
        "academic_year:2015": 6,
        "academic_year:2016": 6,
        "academic_year:2017": 6,
        "academic_year:2018": 6,
        "academic_year:2019": 6,
        "academic_year:2020": 6,
        "academic_year:2021": 6,
        "academic_year:2022": 6,
        "academic_year:2023": 9,
        "academic_year:2024": 26,
        "academic_year:2025": 20,
        "academic_year:2026": 20,
        "academic_year:2027": 20,
        "academic_year:2028": 20,
        "academic_year:2029": 16,
        "calendar_year:1951": 3,
        "calendar_year:1961": 3,
        "calendar_year:1971": 3,
        "calendar_year:1981": 3,
        "calendar_year:1995": 3,
        "calendar_year:1996": 36,
        "calendar_year:1997": 36,
        "calendar_year:1998": 36,
        "calendar_year:1999": 36,
        "calendar_year:2000": 36,
        "calendar_year:2001": 36,
        "calendar_year:2002": 39,
        "calendar_year:2003": 39,
        "calendar_year:2004": 39,
        "calendar_year:2005": 39,
        "calendar_year:2006": 39,
        "calendar_year:2007": 39,
        "calendar_year:2008": 39,
        "calendar_year:2009": 39,
        "calendar_year:2010": 63,
        "calendar_year:2011": 63,
        "calendar_year:2012": 63,
        "calendar_year:2013": 96,
        "calendar_year:2014": 96,
        "calendar_year:2015": 98,
        "calendar_year:2016": 96,
        "calendar_year:2017": 96,
        "calendar_year:2018": 202,
        "calendar_year:2019": 201,
        "calendar_year:2020": 201,
        "calendar_year:2021": 4222,
        "calendar_year:2022": 2249,
        "calendar_year:2023": 6473,
        "calendar_year:2024": 34069,
        "calendar_year:2025": 4668,
        "calendar_year:2026": 344,
        "calendar_year:2027": 320,
        "calendar_year:2028": 320,
        "calendar_year:2029": 320,
        "calendar_year:2030": 100,
        "calendar_year:2031": 102,
        "fiscal_year:1996": 33,
        "fiscal_year:1997": 33,
        "fiscal_year:1998": 33,
        "fiscal_year:1999": 43,
        "fiscal_year:2000": 43,
        "fiscal_year:2001": 43,
        "fiscal_year:2002": 43,
        "fiscal_year:2003": 43,
        "fiscal_year:2004": 43,
        "fiscal_year:2005": 44,
        "fiscal_year:2006": 44,
        "fiscal_year:2007": 44,
        "fiscal_year:2008": 46,
        "fiscal_year:2009": 74,
        "fiscal_year:2010": 74,
        "fiscal_year:2011": 74,
        "fiscal_year:2012": 74,
        "fiscal_year:2013": 74,
        "fiscal_year:2014": 74,
        "fiscal_year:2015": 74,
        "fiscal_year:2016": 74,
        "fiscal_year:2017": 74,
        "fiscal_year:2018": 74,
        "fiscal_year:2019": 74,
        "fiscal_year:2020": 101,
        "fiscal_year:2021": 109,
        "fiscal_year:2022": 109,
        "fiscal_year:2023": 2524,
        "fiscal_year:2024": 2800,
        "fiscal_year:2025": 3421,
        "fiscal_year:2026": 3528,
        "fiscal_year:2027": 34,
        "fiscal_year:2028": 35,
        "fiscal_year:2029": 35,
        "fiscal_year:2030": 31,
        "month:2003-08": 7,
        "month:2004-08": 7,
        "month:2005-08": 7,
        "month:2006-08": 7,
        "month:2007-08": 7,
        "month:2008-08": 7,
        "month:2009-08": 7,
        "month:2010-08": 7,
        "month:2011-05": 21,
        "month:2011-08": 18,
        "month:2012-05": 21,
        "month:2012-08": 18,
        "month:2013-05": 21,
        "month:2013-08": 22,
        "month:2014-05": 21,
        "month:2014-08": 22,
        "month:2015-05": 21,
        "month:2015-08": 22,
        "month:2016-05": 21,
        "month:2016-08": 22,
        "month:2017-05": 21,
        "month:2017-08": 22,
        "month:2018-05": 21,
        "month:2018-08": 22,
        "month:2019-05": 21,
        "month:2019-08": 23,
        "month:2020-05": 21,
        "month:2020-08": 23,
        "month:2021-03": 4,
        "month:2021-04": 4,
        "month:2021-05": 25,
        "month:2021-06": 4,
        "month:2021-07": 4,
        "month:2021-08": 27,
        "month:2021-09": 4,
        "month:2021-10": 4,
        "month:2021-11": 4,
        "month:2021-12": 4,
        "month:2022-01": 4,
        "month:2022-02": 4,
        "month:2022-03": 4,
        "month:2022-04": 4,
        "month:2022-05": 25,
        "month:2022-06": 4,
        "month:2022-07": 4,
        "month:2022-08": 27,
        "month:2022-09": 4,
        "month:2022-10": 4,
        "month:2022-11": 4,
        "month:2022-12": 4,
        "month:2023-01": 437,
        "month:2023-02": 434,
        "month:2023-03": 442,
        "month:2023-04": 508,
        "month:2023-05": 529,
        "month:2023-06": 516,
        "month:2023-07": 508,
        "month:2023-08": 531,
        "month:2023-09": 813,
        "month:2023-10": 39118,
        "month:2023-11": 508,
        "month:2023-12": 522,
        "month:2024-01": 505,
        "month:2024-02": 502,
        "month:2024-03": 510,
        "month:2024-04": 508,
        "month:2024-05": 529,
        "month:2024-06": 516,
        "month:2024-07": 508,
        "month:2024-08": 531,
        "month:2024-09": 813,
        "month:2024-10": 39224,
        "month:2024-11": 614,
        "month:2024-12": 892,
        "month:2025-01": 612,
        "month:2025-02": 608,
        "month:2025-03": 738,
        "month:2025-04": 805,
        "month:2025-05": 6772,
        "month:2025-06": 721,
        "month:2025-07": 713,
        "month:2025-08": 1150,
        "month:2025-09": 1066,
        "month:2025-10": 39371,
        "month:2025-11": 776,
        "month:2025-12": 1025,
        "month:2026-01": 555,
        "month:2026-02": 557,
        "month:2026-03": 498,
        "month:2026-04": 490,
        "month:2026-05": 487,
        "month:2026-06": 348,
        "tax_year:1987": 9,
        "tax_year:1988": 9,
        "tax_year:1989": 9,
        "tax_year:1990": 9,
        "tax_year:1991": 9,
        "tax_year:1992": 9,
        "tax_year:1993": 9,
        "tax_year:1994": 9,
        "tax_year:1995": 9,
        "tax_year:1996": 9,
        "tax_year:1997": 9,
        "tax_year:1998": 9,
        "tax_year:1999": 9,
        "tax_year:2000": 9,
        "tax_year:2001": 9,
        "tax_year:2002": 9,
        "tax_year:2003": 9,
        "tax_year:2004": 9,
        "tax_year:2005": 9,
        "tax_year:2006": 9,
        "tax_year:2007": 9,
        "tax_year:2008": 9,
        "tax_year:2009": 9,
        "tax_year:2010": 9,
        "tax_year:2011": 9,
        "tax_year:2012": 11,
        "tax_year:2013": 11,
        "tax_year:2014": 11,
        "tax_year:2015": 11,
        "tax_year:2016": 11,
        "tax_year:2017": 9,
        "tax_year:2018": 11,
        "tax_year:2019": 11,
        "tax_year:2020": 16,
        "tax_year:2021": 42,
        # chronicle#292: 26,888 CD, state and IRA facts move from their
        # ty2023 restamp to TY2022, and the 5 W-2 facts to TY2020.
        "tax_year:2022": 68158,
        "tax_year:2023": 36623,
        "tax_year:2024": 328,
    }
    for fiscal_year in range(2017, 2026):
        key = f"fiscal_year:{fiscal_year}"
        expected_period_counts[key] += 2
    for year, count in {
        2011: 4,
        2012: 18,
        2013: 18,
        2014: 18,
        2015: 32,
        2016: 32,
        2017: 32,
        2018: 64,
        2019: 64,
        2020: 64,
        2021: 64,
        2022: 64,
        2023: 64,
        2024: 64,
        2025: 84,
        2026: 84,
    }.items():
        key = f"month:{year}-01"
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    year, month = 2017, 4
    while (year, month) <= (2026, 3):
        key = f"month:{year}-{month:02d}"
        expected_period_counts[key] = expected_period_counts.get(key, 0) + 1
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    for year, count in {
        2020: 7,
        2021: 7,
        2022: 7,
        2023: 249,
        2024: 22,
        2025: 21,
        2026: 4,
    }.items():
        expected_period_counts[f"calendar_year:{year}"] += count
    for year, count in {
        2015: 7,
        2016: 7,
        2017: 7,
        2018: 7,
        2019: 11,
        2020: 13,
        2021: 13,
        2022: 21,
        2023: 28,
        2024: 22,
        2025: 9,
        2026: 7,
        2027: 7,
        2028: 7,
    }.items():
        expected_period_counts[f"fiscal_year:{year}"] += count
    for year in range(2020, 2023):
        for month in range(1, 13):
            key = f"month:{year}-{month:02d}"
            expected_period_counts[key] = expected_period_counts.get(key, 0) + 2
    issue_254_monthly_increments = {
        2023: (4,) * 12,
        2024: (4,) * 12,
        2025: (4,) * 12,
        2026: (4, 4, 4, 4, 4, 4, 2, 2),
    }
    for year, increments in issue_254_monthly_increments.items():
        for month, count in enumerate(increments, start=1):
            key = f"month:{year}-{month:02d}"
            expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    for year in range(2020, 2026):
        for quarter in range(1, 5):
            count = 7 if (year, quarter) == (2024, 1) else 3
            expected_period_counts[f"quarter:{year}-Q{quarter}"] = count
    expected_period_counts["quarter:2026-Q1"] = 3
    observation_date = date(2023, 1, 2)
    while observation_date <= date(2026, 9, 7):
        iso_year, iso_week, _ = observation_date.isocalendar()
        expected_period_counts[f"week:{iso_year}-W{iso_week:02d}"] = 3
        observation_date += timedelta(days=7)
    issue_257_period_increments = {
        "calendar_year:2003": 63,
        "calendar_year:2005": 63,
        "calendar_year:2006": 36,
        "calendar_year:2007": 63,
        "calendar_year:2008": 36,
        "calendar_year:2009": 72,
        "calendar_year:2010": 72,
        "calendar_year:2011": 72,
        "calendar_year:2012": 72,
        "calendar_year:2013": 72,
        "calendar_year:2014": 72,
        "calendar_year:2015": 72,
        "calendar_year:2016": 72,
        "calendar_year:2017": 72,
        "calendar_year:2018": 72,
        "calendar_year:2019": 72,
        "calendar_year:2020": 72,
        "calendar_year:2021": 81,
        "calendar_year:2022": 81,
        "calendar_year:2023": 81,
        "calendar_year:2024": 81,
        "calendar_year:2025": 82,
        "fiscal_year:2022": 276,
        "fiscal_year:2023": 280,
        "fiscal_year:2024": 289,
        "quarter:2024-Q1": 303,
        "quarter:2024-Q2": 303,
        "quarter:2024-Q3": 303,
        "quarter:2024-Q4": 303,
        "quarter:2025-Q1": 303,
        "quarter:2025-Q2": 303,
        "quarter:2025-Q3": 303,
        "quarter:2025-Q4": 303,
        "quarter:2026-Q1": 303,
        "quarter:2026-Q2": 303,
        "quarter:2026-Q3": 303,
        "quarter:2026-Q4": 303,
    }
    for key, count in issue_257_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    issue_270_period_increments = {
        "calendar_year:2020": 4,
        "calendar_year:2021": 3976,
        "calendar_year:2022": 422,
        "calendar_year:2023": 1733,
        "calendar_year:2024": 1960,
        "calendar_year:2025": 274,
        "fiscal_year:2023": 268,
        "fiscal_year:2024": 268,
        "fiscal_year:2025": 268,
        "quarter:2020-Q1": 4,
        "quarter:2020-Q2": 4,
        "quarter:2020-Q3": 4,
        "quarter:2020-Q4": 4,
        "quarter:2021-Q1": 4,
        "quarter:2021-Q2": 4,
        "quarter:2021-Q3": 4,
        "quarter:2021-Q4": 4,
        "quarter:2022-Q1": 6,
        "quarter:2022-Q2": 6,
        "quarter:2022-Q3": 6,
        "quarter:2022-Q4": 6,
        "quarter:2023-Q1": 6,
        "quarter:2023-Q2": 6,
        "quarter:2023-Q3": 6,
        "quarter:2023-Q4": 6,
        "quarter:2024-Q1": 6,
        "quarter:2024-Q2": 6,
        "quarter:2024-Q3": 6,
        "quarter:2024-Q4": 6,
        "quarter:2025-Q1": 6,
        "quarter:2025-Q2": 6,
        "quarter:2025-Q3": 6,
        "quarter:2025-Q4": 6,
        "quarter:2026-Q1": 6,
        "quarter:2026-Q2": 1,
    }
    for key, count in issue_270_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    issue_272_tax_year_increments = {
        "tax_year:2023": 212,
        "tax_year:2024": 91,
        "tax_year:2025": 24,
    }
    for key, count in issue_272_tax_year_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    for year in range(2005, 2026):
        count = 16 if year <= 2007 else 42
        if 2019 <= year <= 2024:
            count += 1
        if 2023 <= year <= 2025:
            count += 26
        key = f"fiscal_year:{year}"
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    for year in (2023, 2024, 2025):
        key = f"calendar_year:{year}"
        expected_period_counts[key] = expected_period_counts.get(key, 0) + 30
    year, month = 2023, 4
    while (year, month) <= (2026, 3):
        key = f"month:{year}-{month:02d}"
        expected_period_counts[key] = expected_period_counts.get(key, 0) + 5
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    # The income packages of chronicle#280: the SPI 2023-24 band and region
    # tables, the HMRC Income Tax liabilities outturn and projections, the
    # property rental income series, the DWP outturn and forecast tables and
    # the quarterly ESA caseload cube.
    issue_280_period_increments = {
        "fiscal_year:2023": 216,
        "fiscal_year:2024": 222,
        "fiscal_year:2025": 222,
        "fiscal_year:2026": 222,
        "tax_year:2020": 82,
        "tax_year:2021": 82,
        "tax_year:2022": 82,
        "tax_year:2023": 6941,
        "tax_year:2024": 416,
        "tax_year:2025": 310,
        "tax_year:2026": 310,
    }
    for month in (
        "2018-05",
        "2018-08",
        "2018-11",
        "2019-02",
        "2019-05",
        "2019-08",
        "2019-11",
        "2020-02",
        "2020-05",
        "2020-08",
        "2020-11",
        "2021-02",
        "2021-05",
        "2021-08",
        "2021-11",
        "2022-02",
        "2022-05",
        "2022-08",
        "2022-11",
        "2023-02",
        "2023-05",
        "2023-08",
        "2023-11",
        "2024-02",
        "2024-05",
        "2024-08",
        "2024-11",
        "2025-02",
        "2025-05",
        "2025-08",
        "2025-11",
        "2026-03",
    ):
        issue_280_period_increments[f"month:{month}"] = 23
    for key, count in issue_280_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # The UK pension packages of chronicle#302: Stat-Xplore State Pension,
    # Pension Credit and Attendance Allowance months from February 2023, the
    # Northern Ireland rolling series to May 2026, workplace pensions, salary
    # sacrifice, Winter Fuel Payment, and the DWP forecast tables to 2030-31.
    issue_302_period_increments = {
        "calendar_year:2023": 352,
        "calendar_year:2024": 15707,
        "calendar_year:2025": 313,
        "fiscal_year:2023": 593,
        "fiscal_year:2024": 441,
        "fiscal_year:2025": 353,
        "fiscal_year:2026": 113,
        "fiscal_year:2027": 344,
        "fiscal_year:2028": 344,
        "fiscal_year:2029": 344,
        "fiscal_year:2030": 344,
        "month:2023-02": 2947,
        "month:2023-05": 2915,
        "month:2023-08": 2895,
        "month:2023-11": 2896,
        "month:2024-02": 2892,
        "month:2024-05": 2894,
        "month:2024-08": 2893,
        "month:2024-11": 2896,
        "month:2025-02": 2897,
        "month:2025-05": 2898,
        "month:2025-08": 2896,
        "month:2025-11": 2899,
        "month:2026-02": 30,
        "month:2026-03": 2864,
        "month:2026-05": 121,
        "tax_year:2023": 86,
        "tax_year:2024": 79,
        "tax_year:2025": 5,
        "tax_year:2030": 1,
    }
    for key, count in issue_302_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # chronicle#209: IRD's Working for Families statistics for the 2024 tax
    # year (1 April 2023 to 31 March 2024).
    expected_period_counts["tax_year:2024"] += 330
    mbie_month_increments = {
        "month:2025-08": 469,
        "month:2025-09": 476,
        "month:2025-10": 469,
        "month:2025-11": 476,
        "month:2025-12": 469,
        "month:2026-01": 469,
        "month:2026-02": 476,
        "month:2026-03": 462,
        "month:2026-04": 476,
        "month:2026-05": 476,
        "month:2026-06": 469,
        "month:2026-07": 476,
    }
    for key, count in mbie_month_increments.items():
        expected_period_counts[key] += count
    # B4: three June 2026 count packages and actual FY2024/25 expenses.
    expected_period_counts["month:2026-06"] += 128
    expected_period_counts["fiscal_year:2024"] += 11
    # MSD subnational recipient counts and Treasury's Vote Revenue expenses.
    expected_period_counts["month:2026-06"] += 204 + 335
    for fiscal_year in (2024, 2025, 2026):
        expected_period_counts[f"fiscal_year:{fiscal_year}"] += 10
    # chronicle#210 I1: ending TY2024, from the September 2025 release.
    expected_period_counts["tax_year:2024"] += 3522
    # chronicle#210 I2: ending TY2026, from the August 2026 extraction.
    expected_period_counts["tax_year:2026"] += 510
    expected_period_counts["tax_year:2019"] += 27
    # B7 part 2: publisher ending-year labels 2022–2027, opening-year periods.
    for fiscal_year, count in {
        2021: 19,
        2022: 18,
        2023: 18,
        2024: 19,
        2025: 19,
        2026: 19,
    }.items():
        expected_period_counts[f"fiscal_year:{fiscal_year}"] += count
    # chronicle#211: Stats NZ's population estimates at 30 June 2025.
    expected_period_counts["calendar_year:2025"] += 85
    # G8-d2 reads Table 2 at the same point-in-time publisher period.
    expected_period_counts["calendar_year:2025"] += 67
    # B2a: measured source-only commune facts retain the 1 January 2025 period.
    expected_period_counts["calendar_year:2025"] += 3955
    # GSGB 2025 (PolicyEngine/microcosm#1381): fieldwork January 2025 to January
    # 2026, stamped calendar 2025.
    expected_period_counts["calendar_year:2025"] += 1024
    # chronicle#322: 16 areas x 10 vehicle/fuel columns annually, and the
    # ONS extension (166 columns minus seven existing series, plus three
    # annual tourism columns).
    for year in range(2005, 2025):
        expected_period_counts[f"calendar_year:{year}"] += 160
    for year in range(2020, 2026):
        expected_period_counts[f"calendar_year:{year}"] += 162
        for quarter in range(1, 5):
            expected_period_counts[f"quarter:{year}-Q{quarter}"] += 159
    expected_period_counts["quarter:2026-Q1"] += 159
    # chronicle#313 preserves census dates, revised back-years, publisher
    # projection years and individual UC/PIPR months as their own periods.
    issue_313_period_increments = {
        "calendar_year:2011": 15732,
        "calendar_year:2012": 15732,
        "calendar_year:2013": 15732,
        "calendar_year:2014": 15732,
        "calendar_year:2015": 15744,
        "calendar_year:2016": 15744,
        "calendar_year:2017": 15744,
        "calendar_year:2018": 15744,
        "calendar_year:2019": 15744,
        "calendar_year:2020": 15744,
        "calendar_year:2021": 151574,
        "calendar_year:2022": 27330,
        "calendar_year:2023": 16116,
        "calendar_year:2024": 30966,
        "calendar_year:2025": 35215,
        "calendar_year:2026": 361,
        "calendar_year:2027": 349,
        "calendar_year:2028": 349,
        "calendar_year:2029": 349,
        "calendar_year:2030": 349,
        "calendar_year:2031": 349,
        "calendar_year:2032": 349,
        "calendar_year:2033": 349,
        "calendar_year:2034": 349,
        "calendar_year:2035": 349,
        "calendar_year:2036": 349,
        "calendar_year:2037": 349,
        "calendar_year:2038": 349,
        "calendar_year:2039": 349,
        "calendar_year:2040": 349,
        "calendar_year:2041": 349,
        "calendar_year:2042": 349,
        "calendar_year:2043": 349,
        "calendar_year:2044": 349,
        "calendar_year:2045": 349,
        "calendar_year:2046": 349,
        "calendar_year:2047": 349,
        "month:2025-01": 8547,
        "month:2025-02": 8547,
        "month:2025-03": 8547,
        "month:2025-04": 8547,
        "month:2025-05": 8547,
        "month:2025-06": 8547,
        "month:2025-07": 8547,
        "month:2025-08": 8547,
        "month:2025-09": 8547,
        "month:2025-10": 8547,
        "month:2025-11": 8547,
        "month:2025-12": 8547,
        "month:2026-01": 8547,
        "month:2026-02": 8547,
        "month:2026-03": 8547,
        "month:2026-04": 8547,
        "month:2026-05": 8547,
        "month:2026-06": 3141,
        "month:2026-07": 3132,
        "month:2026-08": 3132,
    }
    for key, count in issue_313_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # National additions requested in issue 313's latest comment. Early-year
    # student support keeps AY2025; employment and ISC keep source months.
    issue_313_comment_period_increments = {
        "academic_year:2025": 136,
        "calendar_year:2021": 12,
        "calendar_year:2022": 12,
        "calendar_year:2023": 12,
        "calendar_year:2024": 220,
        "calendar_year:2025": 4569,
        "fiscal_year:2019": 2,
        "fiscal_year:2020": 2,
        "fiscal_year:2021": 2,
        "fiscal_year:2022": 2,
        "fiscal_year:2023": 2,
        "fiscal_year:2024": 2,
        "fiscal_year:2025": 10,
        "month:2025-01": 1,
        "month:2025-03": 6,
        "month:2025-06": 6,
        "month:2025-09": 6,
        "month:2025-12": 6,
        "month:2026-01": 1,
    }
    for key, count in issue_313_comment_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # Current publisher editions replace 5,244 NRS and thirteen ONS 2024
    # cells, plus 6,038 UC May snapshots. DfI removes twelve old receipts,
    # replaces six Ulsterbus journeys and adds its direct FY2025 cell.
    expected_period_counts["calendar_year:2024"] -= 5244 + 13
    expected_period_counts["month:2025-05"] -= 6038
    for fiscal_year in range(2019, 2025):
        expected_period_counts[f"fiscal_year:{fiscal_year}"] -= 2
    expected_period_counts["fiscal_year:2025"] += 1
    expected_period_counts["fiscal_year:2023"] += 1413
    expected_period_counts["calendar_year:2023"] += 288
    expected_period_counts["calendar_year:2023"] += 162
    expected_period_counts["calendar_year:2023"] += 17  # G8-d4 regional ERP.
    # chronicle#291: IRS SOI Historic Table 2 TY2023 state AGI-band facts.
    expected_period_counts["tax_year:2023"] += 1020
    # chronicle#295: Historic Table 2 TY2023 national (605), state broad
    # (3,111) and state EITC (510) facts, and the state AGI package's taxable
    # interest (1,020).
    expected_period_counts["tax_year:2023"] += 5246
    # chronicle#296: IRS SOI TY2023 state-data US totals (4) and IRA Tables 5
    # and 6 (2 + 2).
    expected_period_counts["tax_year:2023"] += 8
    # chronicle#449's later editions: Census PEP Vintage 2025 (937) and the
    # 2026 Trustees Report (1) for calendar 2025; LIHEAP FY2025 (1), SNAP
    # FY2025 (216) and TANF caseload FY2025 (58); and SSI Monthly Statistics
    # for December 2025 (4). BEA's in-place releases add no period count.
    expected_period_counts["calendar_year:2025"] += 938
    expected_period_counts["fiscal_year:2025"] += 275
    expected_period_counts["month:2025-12"] += 4
    # chronicle#444: the TY2023 district file (59,626), the TY2023
    # county file (6,286) and W-2 TY2023 (5); the filing-season snapshots of
    # weeks 21 and 30 for TY2024 and TY2025 (3,944 each).
    expected_period_counts["tax_year:2023"] += 65917
    expected_period_counts["tax_year:2024"] += 3944
    expected_period_counts["tax_year:2025"] += 3944
    # The congressional-district file's Schedule A line 8b, 8c and 9 columns:
    # six measures at its 480 rows.
    expected_period_counts["tax_year:2022"] += 2880
    # Historic Table 2's state Schedule 1 line 1 and Schedule A lines 7, 8a
    # and 14: eight measures at 51 states.
    expected_period_counts["tax_year:2022"] += 408
    # chronicle#447 item 2.2: the congressional-district file's 15 state-twin
    # columns at its 480 rows.
    expected_period_counts["tax_year:2022"] += 7200
    # chronicle#447 item 2.1: the return count and AGI of the file's nine AGI
    # classes at its 479 state and district rows.
    expected_period_counts["tax_year:2022"] += 8622
    # chronicle#447 item 2.3: 30 columns without a state twin at 480 rows.
    expected_period_counts["tax_year:2022"] += 14400
    # chronicle#449: the district packages give no fact for a United States or
    # state total that another package gives, and the one row of each
    # single-district jurisdiction is a district fact. TY2022: 4,616 totals
    # go and 1,000 district facts are new. TY2023: 4,462 go and 868 are new.
    expected_period_counts["tax_year:2022"] += 1000 - 4616
    expected_period_counts["tax_year:2023"] += 868 - 4462
    # Historic Table 2's US rows: Schedule A line 14, two measures at 11 AGI
    # classes, for each of TY2022 and TY2023.
    expected_period_counts["tax_year:2022"] += 22
    expected_period_counts["tax_year:2023"] += 22
    # BEA NIPA Table 7.8 line 17 (B4923C): the bundle year's own column.
    expected_period_counts["calendar_year:2023"] += 1
    # chronicle#343: ONS constituency sales and medians for the years ending
    # March 2023 to 2026 (575 seats x 10 tables, less suppressed medians), and
    # the OBR surcharge costing, 2026-27 to 2030-31.
    issue_343_period_increments = {
        "fiscal_year:2022": 5741,
        "fiscal_year:2023": 5733,
        "fiscal_year:2024": 5737,
        "fiscal_year:2025": 5729,
        "fiscal_year:2026": 6,
        "fiscal_year:2027": 6,
        "fiscal_year:2028": 19,
        "fiscal_year:2029": 16,
        "fiscal_year:2030": 16,
    }
    for key, count in issue_343_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # chronicle#326, #339, #356, #357 and #358 add 549,059 facts.
    # - Months: each UC area-month carries Payment Indicator Yes and No cells in
    #   place of its all-claims one (+5,406 a month, January 2025 to May 2026),
    #   and Move to UC's 80 cumulative facts sit at their latest notice month.
    # - Census residence type by age (2021: ONS 6,666, NISRA 18,180) and NRS
    #   (2022: UV404 by output area 87,816, UV101a Scotland 189).
    # - DESNZ: Northern Ireland electricity (calendar years 2009-2011, then
    #   financial years), the LSOA electricity rows, and the GB gas rows (726 a
    #   year) that leave calendar_year for gas_year beside Northern Ireland's
    #   gas years 2015-2024 and the LSOA gas rows.
    # - Financial years: HBAI FYE 1995-2025 (four a year) and FYE 2025's eight
    #   confidence bounds, HMRC stamp taxes (176 a year), DfT BUS04 (three a
    #   year, DfT's year-ending labels) and the OBR's sheet 3.7 SDLT lines and
    #   table 4.9 Northern Ireland rows (seven a year, 2024-25 to 2030-31).
    uk_feed_period_increments = Counter(
        {f"month:2025-{month:02d}": 5406 for month in range(1, 13)}
        | {f"month:2026-{month:02d}": 5406 for month in range(1, 6)}
        | {"month:2026-06": 80}
    )
    uk_feed_period_increments.update(
        {
            "calendar_year:2021": 6666 + 18180,
            "calendar_year:2022": 87816 + 189,
            "calendar_year:2009": 336,
            "calendar_year:2010": 336,
            "calendar_year:2011": 336,
            "calendar_year:2023": 86120 - 726,
            "calendar_year:2024": 86126 - 726,
            "gas_year:2015": 102,
            "gas_year:2016": 104,
            "gas_year:2017": 104,
            "gas_year:2018": 105,
            "gas_year:2019": 96,
            "gas_year:2020": 96,
            "gas_year:2021": 96,
            "gas_year:2022": 96,
            "gas_year:2023": 82914 + 726 + 96,
            "gas_year:2024": 82920 + 726 + 96,
        }
    )
    for year in range(2012, 2025):
        uk_feed_period_increments[f"fiscal_year:{year}"] += 336 if year < 2015 else 260
    for year in range(1994, 2025):
        uk_feed_period_increments[f"fiscal_year:{year}"] += 4
    uk_feed_period_increments["fiscal_year:2024"] += 8
    for year in (2023, 2024):
        uk_feed_period_increments[f"fiscal_year:{year}"] += 176
    for year in (2024, 2025):
        uk_feed_period_increments[f"fiscal_year:{year}"] += 3
    for year in range(2024, 2031):
        uk_feed_period_increments[f"fiscal_year:{year}"] += 7
    for key, count in uk_feed_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # G8-d3: QES published quarters and PREFU opening-year fiscal periods.
    for year, quarters in (
        (2023, (2, 3, 4)),
        (2024, (1, 2, 3, 4)),
        (2025, (1, 2, 3, 4)),
        (2026, (1, 2)),
    ):
        for quarter in quarters:
            expected_period_counts[f"quarter:{year}-Q{quarter}"] += 2
    for fiscal_year in range(2024, 2031):
        expected_period_counts[f"fiscal_year:{fiscal_year}"] += 1
    # G8-x: September 2026 QES adds 2026-Q3; its other quarters move from
    # June 2026, so their counts do not change.
    expected_period_counts["quarter:2026-Q3"] += 2
    # chronicle#381: OBR's excise lines (2024-25 to 2030-31); HMRC's alcohol
    # tables (2023 to 2025, financial and calendar years), tobacco tables (1990-91
    # to 2025-26 and 1991 to 2025) and betting and gaming tables (receipts by
    # duty in force from 1986-87, Machine Games Duty liabilities from 2013-14);
    # and the Gambling Commission's financial years from 2008-09, with remote
    # detail from 2015-16.
    issue_381_period_increments = Counter(
        {"fiscal_year:2024": 19}
        | {f"fiscal_year:{year}": 27 for year in range(2025, 2031)}
    )
    for year in range(2023, 2026):
        issue_381_period_increments[f"calendar_year:{year}"] += 48
        issue_381_period_increments[f"fiscal_year:{year}"] += 48
    for year in range(1990, 2026):
        issue_381_period_increments[f"fiscal_year:{year}"] += 10
        if year > 1990:
            issue_381_period_increments[f"calendar_year:{year}"] += 10
    for year in range(1986, 2026):
        issue_381_period_increments[f"fiscal_year:{year}"] += (
            7 if year < 1994 else 8 if year < 2013 else 12 if year == 2013 else 13
        )
    issue_381_period_increments.update(
        {"fiscal_year:2008": 52}
        | {f"fiscal_year:{year}": 54 for year in range(2009, 2015)}
        | {f"fiscal_year:{year}": 97 for year in range(2015, 2024)}
        | {"fiscal_year:2024": 93, "fiscal_year:2025": 93}
    )
    for key, count in issue_381_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # Belgian transport sources: Eurostat's annual USD rate for each year
    # 1971-2025 (1972-1980 and 1982-1990 are new keys); January 2025 for FPD's
    # amount bands and PensionStat's caseloads; and PensionStat's printed 2025
    # expenditure year in place of its four calendar-2025 headlines.
    for year in range(1971, 2026):
        key = f"calendar_year:{year}"
        expected_period_counts[key] = expected_period_counts.get(key, 0) + 1
    expected_period_counts["month:2025-01"] += 10239 + 20932
    expected_period_counts["calendar_year:2025"] += 22 - 4
    # B2b: SPF Finances' municipal rates, income year 2025 (assessment year 2026).
    expected_period_counts["tax_year:2025"] += 565
    # B2f: RSZ's quarterly daily-wage classes and annual wage key figures.
    expected_period_counts["quarter:2023-Q1"] += 432
    expected_period_counts["quarter:2023-Q2"] += 432
    expected_period_counts["quarter:2023-Q3"] += 432
    expected_period_counts["quarter:2023-Q4"] += 432
    expected_period_counts["quarter:2024-Q1"] += 3669
    expected_period_counts["quarter:2024-Q2"] += 3672
    expected_period_counts["quarter:2024-Q3"] += 3654
    expected_period_counts["quarter:2024-Q4"] += 3636
    expected_period_counts["quarter:2025-Q1"] += 3648
    expected_period_counts["quarter:2025-Q2"] += 3654
    expected_period_counts["quarter:2025-Q3"] += 3642
    expected_period_counts["quarter:2025-Q4"] += 3669
    expected_period_counts["quarter:2026-Q1"] += 3657
    expected_period_counts["calendar_year:2020"] += 42
    expected_period_counts["calendar_year:2021"] += 42
    expected_period_counts["calendar_year:2022"] += 42
    expected_period_counts["calendar_year:2023"] += 42
    expected_period_counts["calendar_year:2024"] += 42
    expected_period_counts["calendar_year:2025"] += 42
    # B2e: Ostbelgien's Kindergeld figures for 2025.
    expected_period_counts["calendar_year:2025"] += 35
    # Statbel residents aged 60 and over by region, sex and age band.
    expected_period_counts["calendar_year:2025"] += 36
    # The same residents by marital status.
    expected_period_counts["calendar_year:2025"] += 144
    # Statbel residents aged 15 to 59 by region, sex and age band.
    expected_period_counts["calendar_year:2025"] += 54
    # Eurostat's people aged 25 to 49 by household composition, sex and work.
    expected_period_counts["calendar_year:2025"] += 24
    # Women aged 25 to 49 with a youngest child under six, by number of children.
    expected_period_counts["calendar_year:2025"] += 6 + 3
    # Belgium's self-employed: six Eurostat tables and INASTI's coefficient for 2025,
    # INASTI's income classes and contribution thresholds for 2022, and FPS Social
    # Security's study of incomes of 2019.
    expected_period_counts["calendar_year:2025"] += 101 + 1
    expected_period_counts["calendar_year:2022"] += 15 + 4
    expected_period_counts["calendar_year:2019"] += 12
    # RSZ employed workers by district of residence, at each 2025 quarter end.
    for quarter in range(1, 5):
        expected_period_counts[f"quarter:2025-Q{quarter}"] += 1128
    # ONEM: unemployment benefit payments and spending for 2025.
    expected_period_counts["calendar_year:2025"] += 95
    # ONSS: two contribution totals for 2025, and five personal reduction lines
    # for each quarter from 2023 Q1 to 2026 Q2.
    expected_period_counts["calendar_year:2025"] += 2
    for quarter in (f"{year}-Q{q}" for year in range(2023, 2027) for q in range(1, 5)):
        if quarter <= "2026-Q2":
            expected_period_counts[f"quarter:{quarter}"] += 5
    # Household income tax in Belgium: ten National Bank lines a year from 2023,
    # and six items a year from 2022 in Eurostat's November 2026 table.
    for year in range(2023, 2026):
        expected_period_counts[f"calendar_year:{year}"] += 10
    for year in range(2022, 2026):
        expected_period_counts[f"calendar_year:{year}"] += 6
    # PolicyEngine/microcosm#1415: ISA Table 9.4 for 2008-09 to 2024-25, Table 9.6
    # for 2011-12 to 2024-25 and Tables 9.7 to 9.12 for 2023-24; Lifetime ISA Table 1a
    # for 2018-19 to 2025-26; the impact note's two 2022-23 shares.
    for year, count in {
        2008: 8,
        2009: 8,
        2010: 8,
        2011: 23,
        2012: 23,
        2013: 24,
        2014: 24,
        2015: 24,
        2016: 29,
        2017: 31,
        2018: 36,
        2019: 36,
        2020: 36,
        2021: 36,
        2022: 38,
        2023: 2847,
        2024: 36,
        2025: 5,
    }.items():
        key = f"tax_year:{year}"
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # PolicyEngine/microcosm#1418: SPI 2023-24 Table 3.10.
    expected_period_counts["tax_year:2023"] += 159
    # IRS SOI Table 1.4's partnership and S corporation net income and loss legs, TY2023.
    expected_period_counts["tax_year:2023"] += 160
    # IRS SOI Table 1.4's taxable interest, ordinary and qualified dividends and
    # taxable income, returns and amount at 20 AGI rows, TY2023.
    expected_period_counts["tax_year:2023"] += 160
    # IRS SOI Table 1.4's tax-exempt interest and total pensions and annuities,
    # returns and amount at 20 AGI rows, TY2023.
    expected_period_counts["tax_year:2023"] += 80
    # chronicle#492: IRS SOI Table 1.4's four more lines, returns and amount at
    # 20 AGI rows, TY2023 (200). The district packages' US totals of the
    # state income tax refunds and student loan interest lines go (four in
    # each of TY2022 and TY2023).
    expected_period_counts["tax_year:2023"] += 200 - 4
    expected_period_counts["tax_year:2022"] -= 4
    # chronicle#504 adds the two tables for TY2023 and removes three US
    # totals from each district file.
    expected_period_counts["tax_year:2023"] += 100 + 136 - 3
    expected_period_counts["tax_year:2022"] -= 3
    expected_period_counts["tax_year:2023"] += 80  # Table 1.4 business measures.
    expected_period_counts["tax_year:2023"] += 280  # Rent, royalty and farm.
    # Historic Table 2 gives the education credits at all 11 US rows.
    # The district package drops its four US totals.
    expected_period_counts["tax_year:2023"] += 44 - 4
    # Form 8960 line 17 replaces the district totals and adds ten US AGI pairs.
    expected_period_counts["tax_year:2022"] += 124 - 104
    expected_period_counts["tax_year:2023"] += 124 - 104
    # US EITC returns and amounts for zero, one and two qualifying children.
    expected_period_counts["tax_year:2022"] += 6
    expected_period_counts["tax_year:2023"] += 6
    # The filing-season tables of week 47: 116 lines of the TY2023 table and 114
    # more of the TY2024 one, at 17 columns. CBO's individual income tax details:
    # three lines at the bundle year.
    expected_period_counts["tax_year:2023"] += 116 * 17 + 3
    expected_period_counts["tax_year:2024"] += 114 * 17
    # chronicle#393: the OBR October 2026 EFO packages, by fiscal and calendar year.
    for key, count in {
        "calendar_year:2024": 1,
        "calendar_year:2025": 13,
        "calendar_year:2026": 13,
        "calendar_year:2027": 13,
        "calendar_year:2028": 13,
        "calendar_year:2029": 13,
        "calendar_year:2030": 13,
        "calendar_year:2031": 13,
        "fiscal_year:2022": 17,
        "fiscal_year:2023": 22,
        "fiscal_year:2024": 31,
        "fiscal_year:2025": 209,
        "fiscal_year:2026": 657,
        "fiscal_year:2027": 657,
        "fiscal_year:2028": 658,
        "fiscal_year:2029": 658,
        "fiscal_year:2030": 658,
        "fiscal_year:2031": 658,
    }.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # PolicyEngine/uk-autumn-budget-dashboard-2026#316: HMRC benefits in kind
    # statistics, Tables 1, 2A, 2C and 2E for 2011-12 to 2024-25 and Tables 3A, 3B and
    # 4 for 2024-25.
    for year, count in {
        2011: 27,
        2012: 27,
        2013: 28,
        2014: 29,
        2015: 29,
        2016: 30,
        2017: 30,
        2018: 30,
        2019: 31,
        2020: 38,
        2021: 38,
        2022: 38,
        2023: 38,
        2024: 131,
    }.items():
        key = f"tax_year:{year}"
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # chronicle#397: the March 2026 EFO packages keep only the line-years the October
    # 2026 packages do not publish.
    for key, count in {
        "calendar_year:2025": 6,
        "calendar_year:2026": 6,
        "calendar_year:2027": 6,
        "calendar_year:2028": 6,
        "calendar_year:2029": 6,
        "fiscal_year:2025": 58,
        "fiscal_year:2026": 68,
        "fiscal_year:2027": 68,
        "fiscal_year:2028": 69,
        "fiscal_year:2029": 69,
        "fiscal_year:2030": 65,
    }.items():
        expected_period_counts[key] -= count
    # chronicle#407: APS218's April-March and calendar 2025 periods, ASHE weekly pay
    # by survey year and ASHE annual pay by the tax year it covers (estimates and
    # CVs together).
    for key, count in {
        "fiscal_year:2024": 8306,
        "calendar_year:2025": 8320 + 4053 + 4053,
        "fiscal_year:2025": 8330,
        "calendar_year:2024": 4046 + 4098,
        "calendar_year:2026": 4056 + 4056,
        "tax_year:2023": 3937 + 4020,
        "tax_year:2024": 3934 + 3934,
        "tax_year:2025": 3948 + 3948,
    }.items():
        expected_period_counts[key] += count
    # chronicle#408. Months: VOA's council tax stock at 31 March 2026 (222,588),
    # the land value estimates at 1 October 2023 (10,101) and the Market Value
    # Survey's valuations at 1 July 2024 and 1 October 2015 (4,458). Quarters:
    # EPC D3's 2008-Q4 to 2026-Q3 (74,898), QRC4's 2025-Q2 to 2026-Q1 (1,212)
    # and HMRC's Table 2e, 2017-Q4 to 2025-Q1 (108). Calendar years: Live Table
    # 126's 2011 to 2025 (5,406), ONS's land, 1995 to 2025 (387), and EPC D3's
    # years 2009 to 2025 (153). Fiscal years: QRC4 (4,545), Table 6 (1,208),
    # HMRC's stamp tax (1,027), Wales (308) and Scotland (96).
    chronicle_408_period_increments = {
        "calendar_year:1995": 13,
        "calendar_year:1996": 13,
        "calendar_year:1997": 13,
        "calendar_year:1998": 13,
        "calendar_year:1999": 13,
        "calendar_year:2000": 13,
        "calendar_year:2001": 13,
        "calendar_year:2002": 13,
        "calendar_year:2003": 13,
        "calendar_year:2004": 13,
        "calendar_year:2005": 13,
        "calendar_year:2006": 13,
        "calendar_year:2007": 13,
        "calendar_year:2008": 13,
        "calendar_year:2009": 22,
        "calendar_year:2010": 22,
        "calendar_year:2011": 393,
        "calendar_year:2012": 393,
        "calendar_year:2013": 393,
        "calendar_year:2014": 393,
        "calendar_year:2015": 393,
        "calendar_year:2016": 393,
        "calendar_year:2017": 393,
        "calendar_year:2018": 393,
        "calendar_year:2019": 393,
        "calendar_year:2020": 383,
        "calendar_year:2021": 379,
        "calendar_year:2022": 369,
        "calendar_year:2023": 348,
        "calendar_year:2024": 352,
        "calendar_year:2025": 352,
        "fiscal_year:2023": 513,
        "fiscal_year:2024": 1368,
        "fiscal_year:2025": 5303,
        "month:2015-10": 2050,
        "month:2023-10": 10101,
        "month:2024-07": 2408,
        "month:2026-03": 222588,
        "quarter:2008-Q4": 1056,
        "quarter:2009-Q1": 1056,
        "quarter:2009-Q2": 1056,
        "quarter:2009-Q3": 1056,
        "quarter:2009-Q4": 1056,
        "quarter:2010-Q1": 1056,
        "quarter:2010-Q2": 1056,
        "quarter:2010-Q3": 1056,
        "quarter:2010-Q4": 1056,
        "quarter:2011-Q1": 1056,
        "quarter:2011-Q2": 1056,
        "quarter:2011-Q3": 1056,
        "quarter:2011-Q4": 1056,
        "quarter:2012-Q1": 1056,
        "quarter:2012-Q2": 1056,
        "quarter:2012-Q3": 1056,
        "quarter:2012-Q4": 1056,
        "quarter:2013-Q1": 1056,
        "quarter:2013-Q2": 1056,
        "quarter:2013-Q3": 1056,
        "quarter:2013-Q4": 1056,
        "quarter:2014-Q1": 1056,
        "quarter:2014-Q2": 1056,
        "quarter:2014-Q3": 1056,
        "quarter:2014-Q4": 1056,
        "quarter:2015-Q1": 1056,
        "quarter:2015-Q2": 1056,
        "quarter:2015-Q3": 1056,
        "quarter:2015-Q4": 1056,
        "quarter:2016-Q1": 1056,
        "quarter:2016-Q2": 1053,
        "quarter:2016-Q3": 1053,
        "quarter:2016-Q4": 1056,
        "quarter:2017-Q1": 1053,
        "quarter:2017-Q2": 1056,
        "quarter:2017-Q3": 1056,
        "quarter:2017-Q4": 1060,
        "quarter:2018-Q1": 1060,
        "quarter:2018-Q2": 1057,
        "quarter:2018-Q3": 1060,
        "quarter:2018-Q4": 1060,
        "quarter:2019-Q1": 1057,
        "quarter:2019-Q2": 1057,
        "quarter:2019-Q3": 1057,
        "quarter:2019-Q4": 1057,
        "quarter:2020-Q1": 1057,
        "quarter:2020-Q2": 1048,
        "quarter:2020-Q3": 1051,
        "quarter:2020-Q4": 1047,
        "quarter:2021-Q1": 1047,
        "quarter:2021-Q2": 1032,
        "quarter:2021-Q3": 1036,
        "quarter:2021-Q4": 1036,
        "quarter:2022-Q1": 1036,
        "quarter:2022-Q2": 1036,
        "quarter:2022-Q3": 1036,
        "quarter:2022-Q4": 1036,
        "quarter:2023-Q1": 1036,
        "quarter:2023-Q2": 997,
        "quarter:2023-Q3": 997,
        "quarter:2023-Q4": 997,
        "quarter:2024-Q1": 997,
        "quarter:2024-Q2": 997,
        "quarter:2024-Q3": 997,
        "quarter:2024-Q4": 997,
        "quarter:2025-Q1": 997,
        "quarter:2025-Q2": 1296,
        "quarter:2025-Q3": 1296,
        "quarter:2025-Q4": 1302,
        "quarter:2026-Q1": 1296,
        "quarter:2026-Q2": 993,
        "quarter:2026-Q3": 993,
    }
    for key, count in chronicle_408_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # chronicle#438: each year from 1995 to 2024 gains the 2025 balance sheet's 12
    # dwellings facts and the 2025 capital stocks release's 16 (eight rows, gross and
    # net); end-2025 gains the preliminary balance sheet's 12 and the preliminary
    # capital stocks release's two.
    for year in range(1995, 2025):
        expected_period_counts[f"calendar_year:{year}"] += 12 + 16
    expected_period_counts["calendar_year:2025"] += 12 + 2
    # Census Day 2021 gains TS054's nine categories for each of the 7,264 MSOAs.
    expected_period_counts["calendar_year:2021"] += 9 * 7264
    # chronicle#446: FYE 2025 gains Family Spending's 487 facts.
    expected_period_counts["fiscal_year:2024"] += 487
    # chronicle#419: NRS's eight council tax bands for each of the 7,392 data
    # zones, at December 2024 and December 2025.
    for year in (2024, 2025):
        expected_period_counts[f"calendar_year:{year}"] += 8 * 7392
    # Census Vintage 2025 state age groups: 51 states x 16 groups, July 1, 2024.
    # Vintage 2024 gives up its 51 state totals for the same date (chronicle#397).
    expected_period_counts["calendar_year:2024"] += 816 - 51
    # chronicle#420's young people packages, counted from each package's facts:
    # NEET and A06's quarters (2024-Q2 to 2026-Q2), PAYE RTI's months (April 2024
    # to September 2026; month 2026-09 is new) and the UC cube's (April 2024 to May
    # 2026), ASHE Table 6's years and HMRC's relief years (tax_year 2020 to 2025).
    chronicle_420_young_people_period_increments = {
        "calendar_year:2024": 1858,
        "calendar_year:2025": 1856,
        "calendar_year:2026": 1848,
        "month:2024-04": 663,
        "month:2024-05": 663,
        "month:2024-06": 663,
        "month:2024-07": 663,
        "month:2024-08": 663,
        "month:2024-09": 663,
        "month:2024-10": 663,
        "month:2024-11": 663,
        "month:2024-12": 663,
        "month:2025-01": 663,
        "month:2025-02": 663,
        "month:2025-03": 663,
        "month:2025-04": 663,
        "month:2025-05": 663,
        "month:2025-06": 663,
        "month:2025-07": 663,
        "month:2025-08": 663,
        "month:2025-09": 663,
        "month:2025-10": 663,
        "month:2025-11": 663,
        "month:2025-12": 663,
        "month:2026-01": 663,
        "month:2026-02": 663,
        "month:2026-03": 663,
        "month:2026-04": 663,
        "month:2026-05": 663,
        "month:2026-06": 28,
        "month:2026-07": 28,
        "month:2026-08": 28,
        "month:2026-09": 14,
        "quarter:2024-Q2": 607,
        "quarter:2024-Q3": 609,
        "quarter:2024-Q4": 609,
        "quarter:2025-Q1": 609,
        "quarter:2025-Q2": 609,
        "quarter:2025-Q3": 609,
        "quarter:2025-Q4": 607,
        "quarter:2026-Q1": 609,
        "quarter:2026-Q2": 609,
        "tax_year:2020": 4,
        "tax_year:2021": 4,
        "tax_year:2022": 4,
        "tax_year:2023": 1770,
        "tax_year:2024": 1758,
        "tax_year:2025": 1726,
    }
    for key, count in chronicle_420_young_people_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # chronicle#420's PIP packages, counted from each package's facts: the
    # Stat-Xplore cases at DWP's quarter-end months (January 2024 to July 2026; the
    # constituency and local authority totals at July 2026) and the Pathways to Work
    # tables at month 2025-01, the end of January 2025 caseload. No key is new.
    chronicle_420_pip_period_increments = {
        "month:2024-01": 1975,
        "month:2024-04": 1975,
        "month:2024-07": 1975,
        "month:2024-10": 1975,
        "month:2025-01": 3215,
        "month:2025-04": 1975,
        "month:2025-07": 1975,
        "month:2025-10": 1975,
        "month:2026-01": 1975,
        "month:2026-04": 1975,
        "month:2026-07": 2957,
    }
    for key, count in chronicle_420_pip_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # chronicle#420's Scottish packages, counted from each package's facts: HMRC's
    # outturn years (tax_year 2016 to 2024) and its in-year RTI months from April
    # 2016 (nine of them new keys), and Social Security Scotland's month-end
    # caseloads from April 2024 to June or July 2026.
    chronicle_420_scotland_period_increments = {
        "month:2016-04": 3,
        "month:2016-05": 3,
        "month:2016-06": 3,
        "month:2016-07": 3,
        "month:2016-08": 3,
        "month:2016-09": 3,
        "month:2016-10": 3,
        "month:2016-11": 3,
        "month:2016-12": 3,
        "month:2017-01": 3,
        "month:2017-02": 3,
        "month:2017-03": 3,
        "month:2017-04": 3,
        "month:2017-05": 3,
        "month:2017-06": 3,
        "month:2017-07": 3,
        "month:2017-08": 3,
        "month:2017-09": 3,
        "month:2017-10": 3,
        "month:2017-11": 3,
        "month:2017-12": 3,
        "month:2018-01": 3,
        "month:2018-02": 3,
        "month:2018-03": 3,
        "month:2018-04": 3,
        "month:2018-05": 3,
        "month:2018-06": 3,
        "month:2018-07": 3,
        "month:2018-08": 3,
        "month:2018-09": 3,
        "month:2018-10": 3,
        "month:2018-11": 3,
        "month:2018-12": 3,
        "month:2019-01": 3,
        "month:2019-02": 3,
        "month:2019-03": 3,
        "month:2019-04": 4,
        "month:2019-05": 4,
        "month:2019-06": 4,
        "month:2019-07": 4,
        "month:2019-08": 4,
        "month:2019-09": 4,
        "month:2019-10": 4,
        "month:2019-11": 4,
        "month:2019-12": 4,
        "month:2020-01": 4,
        "month:2020-02": 4,
        "month:2020-03": 4,
        "month:2020-04": 4,
        "month:2020-05": 4,
        "month:2020-06": 4,
        "month:2020-07": 4,
        "month:2020-08": 4,
        "month:2020-09": 4,
        "month:2020-10": 4,
        "month:2020-11": 4,
        "month:2020-12": 4,
        "month:2021-01": 4,
        "month:2021-02": 4,
        "month:2021-03": 4,
        "month:2021-04": 4,
        "month:2021-05": 4,
        "month:2021-06": 4,
        "month:2021-07": 4,
        "month:2021-08": 4,
        "month:2021-09": 4,
        "month:2021-10": 4,
        "month:2021-11": 4,
        "month:2021-12": 4,
        "month:2022-01": 4,
        "month:2022-02": 4,
        "month:2022-03": 4,
        "month:2022-04": 4,
        "month:2022-05": 4,
        "month:2022-06": 4,
        "month:2022-07": 4,
        "month:2022-08": 4,
        "month:2022-09": 4,
        "month:2022-10": 4,
        "month:2022-11": 4,
        "month:2022-12": 4,
        "month:2023-01": 4,
        "month:2023-02": 4,
        "month:2023-03": 4,
        "month:2023-04": 4,
        "month:2023-05": 4,
        "month:2023-06": 4,
        "month:2023-07": 4,
        "month:2023-08": 4,
        "month:2023-09": 4,
        "month:2023-10": 4,
        "month:2023-11": 4,
        "month:2023-12": 4,
        "month:2024-01": 4,
        "month:2024-02": 4,
        "month:2024-03": 4,
        "month:2024-04": 80,
        "month:2024-05": 80,
        "month:2024-06": 82,
        "month:2024-07": 82,
        "month:2024-08": 82,
        "month:2024-09": 82,
        "month:2024-10": 85,
        "month:2024-11": 85,
        "month:2024-12": 85,
        "month:2025-01": 85,
        "month:2025-02": 85,
        "month:2025-03": 85,
        "month:2025-04": 85,
        "month:2025-05": 85,
        "month:2025-06": 85,
        "month:2025-07": 85,
        "month:2025-08": 85,
        "month:2025-09": 85,
        "month:2025-10": 85,
        "month:2025-11": 85,
        "month:2025-12": 85,
        "month:2026-01": 85,
        "month:2026-02": 85,
        "month:2026-03": 85,
        "month:2026-04": 81,
        "month:2026-05": 81,
        "month:2026-06": 124,
        "month:2026-07": 106,
        "tax_year:2016": 91,
        "tax_year:2017": 91,
        "tax_year:2018": 121,
        "tax_year:2019": 208,
        "tax_year:2020": 135,
        "tax_year:2021": 135,
        "tax_year:2022": 135,
        "tax_year:2023": 135,
        "tax_year:2024": 153,
        "tax_year:2025": 4,
    }
    for key, count in chronicle_420_scotland_period_increments.items():
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    # IRS SOI Table 1.3 covers returns, AGI and the nonrefundable child and other
    # dependent credit by filing status.
    expected_period_counts["tax_year:2023"] += 20
    # chronicle#435: six tables x 33 areas at each September, months the CTAXBASE
    # chargeable dwellings packages already stamp.
    for year in (2024, 2025):
        expected_period_counts[f"month:{year}-09"] += 6 * 33
    # chronicle#420 item 12 with it: QEP tables 2.4.2 and 2.4.3 (19 areas) and 2.5.2
    # (17), three payment methods each, every quarter from April 2024 to June 2026
    # and in 2024 and 2025; item 13: the Band I and J estimates, 4 properties at
    # April 2026 values and 4 revenue figures for 2026-27.
    qep_periods = [f"quarter:2024-Q{quarter}" for quarter in (2, 3, 4)]
    qep_periods += [f"quarter:2025-Q{quarter}" for quarter in (1, 2, 3, 4)]
    qep_periods += ["quarter:2026-Q1", "quarter:2026-Q2"]
    qep_periods += ["calendar_year:2024", "calendar_year:2025"]
    for key in qep_periods:
        expected_period_counts[key] += (19 + 19 + 17) * 3
    expected_period_counts["month:2026-04"] += 4
    expected_period_counts["fiscal_year:2026"] += 4
    # Item 13's Registers of Scotland sales over £1 million: 28 areas x 2 tables in
    # each financial year 2023-24 to 2025-26.
    for year in (2023, 2024, 2025):
        expected_period_counts[f"fiscal_year:{year}"] += 28 * 2
    # SSA's Supplement Table 7.B3 counts recipients in December 2024; Table
    # 7.B7 sums payments over calendar 2024.
    expected_period_counts["month:2024-12"] += 128
    expected_period_counts["calendar_year:2024"] += 65
    # chronicle#442: Table 28's four rows in every financial year 2019-20 to 2040-41,
    # and the final report's Table 3 (two NEET rate projections, 2026-27 to 2036-37)
    # and Table 2 (seven policy-area rows in 2036-37).
    for year in range(2019, 2041):
        key = f"fiscal_year:{year}"
        expected_period_counts[key] = expected_period_counts.get(key, 0) + 4
    for year in range(2026, 2037):
        expected_period_counts[f"fiscal_year:{year}"] += 2
    expected_period_counts["fiscal_year:2036"] += 7
    # MSD June 2026 NZS/VP TA facts (month:2026-06, +134), national UCB/OB
    # caregivers (month:2026-06, +1), and Q2 2026 hardship assistance grants &
    # dollars by type/reason (quarter:2026-Q2, +30).
    expected_period_counts["month:2026-06"] += 135
    expected_period_counts["quarter:2026-Q2"] += 30
    # FNS WIC gives five measures and school food program costs eight in each
    # October fiscal year from 1977 to 2025, less the bonus commodity cells that
    # print "--" (FY1977) or nothing (FY2016, FY2018 and FY2025). SSA Table
    # 5.J1 adds 208 calendar 2024 facts and HUD's Picture 54 (U.S.) and 2,598
    # (states) for December 2024.
    for year in range(1977, 2026):
        key = f"fiscal_year:{year}"
        count = 12 if year in (1977, 2016, 2018, 2025) else 13
        expected_period_counts[key] = expected_period_counts.get(key, 0) + count
    expected_period_counts["calendar_year:2024"] += 208
    expected_period_counts["month:2024-12"] += 54 + 2598
    # Census's poverty thresholds: 61 facts in each calendar year 2018 to
    # 2025.
    for year in range(2018, 2026):
        expected_period_counts[f"calendar_year:{year}"] += 61
    # Census SEHSD's HIPM working papers: six facts (three rates and their
    # uncertainty) per printed row, from 2014 to each paper's last year
    # (2022, 2023, 2024); each paper prints 2017 and 2019 twice.
    for last_year in (2022, 2023, 2024):
        for year in range(2014, last_year + 1):
            rows = 2 if year in (2017, 2019) else 1
            expected_period_counts[f"calendar_year:{year}"] += 6 * rows
    # Census's P60 reports each read their own income year: P60-280 2022,
    # P60-283 2023, P60-287 2024 and P60-290 2025.
    for year, count in {2022: 216, 2023: 204, 2024: 208, 2025: 195}.items():
        expected_period_counts[f"calendar_year:{year}"] += count
    # Census's PINC-08: five populations in each income year.
    expected_period_counts["calendar_year:2024"] += 1246
    expected_period_counts["calendar_year:2025"] += 1264
    # FNS's NSLP and SBP state cash payments, FY2021-FY2025 (58 rows a
    # year, less SBP's three DOD Marines "--" cells from FY2023), and the
    # national tables' FY2022-FY2025 summaries (seven measures each); and
    # the national monthly figures, seven per program in each month from
    # October 2022 to August 2026.
    fns_fiscal_years = {2021: 116, 2022: 130, 2023: 129, 2024: 129, 2025: 129}
    for year, count in fns_fiscal_years.items():
        expected_period_counts[f"fiscal_year:{year}"] += count
    for index in range(47):
        year, month = divmod(2022 * 12 + 9 + index, 12)
        expected_period_counts[f"month:{year}-{month + 1:02d}"] += 14
    # The Census PEP national age packages add an age_0 row each
    # (microcosm#1888): Vintage 2024 in calendar 2024, Vintage 2025 in 2025.
    expected_period_counts["calendar_year:2024"] += 1
    expected_period_counts["calendar_year:2025"] += 1
    # chronicle#493: Wales's average band D in 1993-94 to 1995-96; from 1996-97,
    # four band D concepts for Wales and its 22 authorities, and five in 1996-97
    # to 2000-01 with the reduction scheme row; and the CT1 lines E5 and E1 for
    # the 23 areas in 2023-24 to 2026-27.
    for year in range(1993, 2027):
        count = 1 if year < 1996 else 23 * (5 if year <= 2000 else 4)
        if year >= 2023:
            count += 2 * 23
        expected_period_counts[f"fiscal_year:{year}"] += count
    # chronicle#498: Table 10's line 4 for England's 296 billing authorities, in
    # 2025-26 and 2026-27.
    expected_period_counts["fiscal_year:2025"] += 296
    expected_period_counts["fiscal_year:2026"] += 296
    # chronicle#501: HMRC's 2025-26 stamp tax edition, 2025-26 (688) and 2024-25
    # (684), and Table 2e's four measures in each quarter from 2017-Q4 to
    # 2026-Q1 but the SDLT holiday's 2020-Q4 to 2021-Q2 (QRC4 already has
    # 2025-Q2 to 2026-Q1).
    expected_period_counts["fiscal_year:2025"] += 688
    expected_period_counts["fiscal_year:2024"] += 684
    for index in range(2017 * 4 + 3, 2026 * 4 + 1):
        year, quarter = divmod(index, 4)
        if f"{year}-Q{quarter + 1}" not in {"2020-Q4", "2021-Q1", "2021-Q2"}:
            expected_period_counts[f"quarter:{year}-Q{quarter + 1}"] += 4
    # chronicle#501 item 2: the WRA's residential LTT, 88 cells a year in
    # 2018-19 to 2025-26 less the 13 StatsWales withholds.
    withheld = {2019: 1, 2020: 4, 2021: 1, 2023: 2, 2024: 3, 2025: 2}
    for year in range(2018, 2026):
        expected_period_counts[f"fiscal_year:{year}"] += 88 - withheld.get(year, 0)
    # Item 3: Revenue Scotland's LBTT, 41 facts in 2015/16, 50 in the next two
    # years (ADS from 2016/17) and 51 from 2018/19 (lease reviews) to 2024/25.
    for year in range(2015, 2025):
        expected_period_counts[f"fiscal_year:{year}"] += (
            41 if year == 2015 else 50 if year < 2018 else 51
        )
    # And by month: First-Time Buyer Relief's three measures in each month of
    # 2024/25 and 2025/26, and in 2025/26 the monthly release's 17 (Table 2's
    # 12 and Table 3's 5).
    for index in range(24):
        year, month = divmod(2024 * 12 + 3 + index, 12)
        key = f"month:{year}-{month + 1:02d}"
        expected_period_counts[key] = expected_period_counts.get(key, 0) + (
            3 if index < 12 else 3 + 17
        )
    # chronicle#502: MHCLG's council tax support worksheet, Tables 3.01 to 3.03
    # for the fiscal year and Tables 3.05 to 3.07 at the CTB count month (8,910
    # facts each in the 2023, 2024 and 2025 editions), and the Welsh CTRS
    # reports' 22 billing authority rows for 2023-24 and 2024-25, and for
    # 2024-25 and 2025-26.
    for year in (2023, 2024, 2025):
        expected_period_counts[f"fiscal_year:{year}"] += 8910
        expected_period_counts[f"month:{year}-10"] += 8910
    for year in (2023, 2024, 2024, 2025):
        expected_period_counts[f"fiscal_year:{year}"] += 22
    # IRS combined classes remove 22 Table 1.4 and four Table 2.5 zeros.
    expected_period_counts["tax_year:2023"] -= 26
    # Both district files drop the US minimum tax pair under rule 1 of #449.
    expected_period_counts["tax_year:2022"] -= 2
    expected_period_counts["tax_year:2023"] -= 2
    # Monthly SNAP covers 53 states and territories plus the US Summary
    # for three measures. The first six months already had 53 x 2 facts.
    for offset in range(23):
        year, month = divmod(2024 * 12 + 9 + offset, 12)
        period = f"month:{year}-{month + 1:02d}"
        expected_period_counts[period] += 162 - (106 if offset < 6 else 0)
    assert coverage["counts"]["by_period"] == expected_period_counts
    # country:NZ: 330 WFF (#209) + 5 national population (#211) + 27 Treasury
    # (#321) + 3,522 IRD I1 (#318) + 510 IRD I2 (#210) + 103 MSD (#319)
    # + 84 MBIE (#320) + 112 Treasury Budget 2026 expenses (B7 part 2)
    # + 1,413 Stats NZ household net worth + 16 B5 national census
    # + nine G8-d1 national weekly-rent facts + one G8-d4 ERP fact
    # + 33 G8-d3 earnings facts + 2 G8-x QES facts (2026-Q3)
    # + 31 MSD June 2026 UCB/OB caregivers & Q2 2026 hardship assistance
    # + 30 Budget 2026 Vote Revenue expenses = 6,228.
    assert coverage["counts"]["by_geography"]["country:NZ"] == 6228
    for regional_council in (*range(1, 10), *range(12, 19)):
        assert (
            coverage["counts"]["by_geography"][f"region:{regional_council:02d}"] == 43
        )
    assert coverage["counts"]["by_geography"]["region:99"] == 25
    assert coverage["counts"]["by_geography"]["local_authority:nz-ta-054"] == 64
    assert coverage["counts"]["by_geography"]["local_authority:nz-ta-057"] == 85
    assert coverage["counts"]["by_geography"]["local_authority:nz-ta-066"] == 78
    assert coverage["counts"]["by_geography"]["local_authority:nz-ta-067"] == 1
    assert (
        coverage["counts"]["by_geography"]["statistical_scope:nz-msd-ta-other-unknown"]
        == 7
    )
    assert (
        coverage["counts"]["by_geography"][
            "statistical_scope:nz-msd-regc-other-unknown"
        ]
        == 12
    )
    assert (
        coverage["counts"]["by_geography"]["statistical_scope:nz-mbie-location-na"]
        == 84
    )
    assert coverage["counts"]["by_geography"]["country:BE"] == 54865
    assert coverage["counts"]["by_geography"]["country:DE"] == 36
    assert coverage["counts"]["by_geography"]["country:FR"] == 36
    assert coverage["counts"]["by_geography"]["nuts1:BE1"] == 8661
    assert coverage["counts"]["by_geography"]["nuts1:BE2"] == 9541
    assert coverage["counts"]["by_geography"]["nuts1:BE3"] == 9403
    assert coverage["counts"]["by_geography"]["commune:11002"] == 10
    assert (
        coverage["counts"]["by_geography"][
            "statistical_scope:eurostat:ert_bil_eur_a:USD"
        ]
        == 55
    )
    assert (
        coverage["counts"]["by_geography"][
            "statistical_scope:pensionstat:residence:BUI"
        ]
        == 4029
    )
    assert (
        coverage["counts"]["by_geography"][
            "statistical_scope:ostbelgien:deutschsprachige_gemeinschaft"
        ]
        == 47
    )
    assert (
        coverage["counts"]["by_geography"][
            "statistical_scope:onem_rva:wallonia_excluding_german_speaking_community"
        ]
        == 12
    )
    # SSA's Supplement Tables 7.B3 and 7.B7 add four (two national cells each).
    # IRS SOI Table 1.4's partnership and S corporation net income and loss legs add 160.
    # IRS SOI Table 1.3 adds 20 national facts.
    # The congressional-district file's 15 state-twin columns (chronicle#447
    # item 2.2) and 30 columns without a twin (item 2.3) added 45 at its US
    # row, and 45 at each state and district below (before chronicle#449; see
    # the last line of this comment).
    # Historic Table 2's TY2023 national package adds 605: 11 AGI classes x 55
    # measures (chronicle#295).
    # chronicle#296 adds 8: the TY2023 state-data US totals (4) and IRA Tables
    # 5 and 6 (2 + 2).
    # chronicle#449's later editions add 36: Census PEP national 19, SNAP 4,
    # TANF 7, the Trustees Report 1, LIHEAP 1 and SSI December 2025 4.
    # chronicle#444 adds 7,999: the filing-season snapshots (7,888), W-2
    # TY2023 (5) and the TY2023 district file's US row (106).
    # chronicle#449 takes 153 off: the district file's United States totals
    # that another package gives (77 of TY2022 and 76 of TY2023). 30 stay for
    # each year.
    # Historic Table 2's US rows add 44: Schedule A line 14, two measures at
    # 11 AGI classes, for TY2022 and TY2023.
    # IRS SOI Table 1.4 adds 160: eight all-returns measures at 20 AGI rows.
    # The US poverty gap packages add 687: FNS WIC 245 and school food 388 and
    # HUD's Picture 54. SSA Table 5.J1's All areas reaches beyond the United
    # States, so its four facts sit at a statistical scope.
    # IRS SOI Table 1.4's tax-exempt interest and total pensions and annuities
    # add 80: four measures at 20 AGI rows.
    # Census's poverty thresholds add 488: 61 a year, 2018 to 2025.
    # Census SEHSD's HIPM working papers add 216.
    # Census's P60 reports add 823.
    # The Census PEP national age packages add 2: an age_0 row each
    # (microcosm#1888).
    # chronicle#492: IRS SOI Table 1.4 adds 200 (10 measures at 20 AGI rows),
    # and the district file's US totals of the state income tax refunds and
    # student loan interest lines go (four each for TY2022 and TY2023).
    # chronicle#504 adds 236 national facts and removes six.
    # chronicle#346 adds 80 national business facts.
    # Historic Table 2's education credits add 44 (four measures at 11 rows),
    # and the TY2023 district file's four US totals of them go: 40 more.
    # Historic Table 2 adds six US EITC totals per year for 2022 and 2023.
    # The filing-season tables of week 47 add 3,910, and CBO's individual
    # income tax details 3.
    # Census's PINC-08 adds 2,510.
    # SNAP's US Summary adds 23 months of three measures each.
    assert coverage["counts"]["by_geography"]["country:0100000US"] == 20850
    assert coverage["counts"]["by_geography"]["statistical_scope:ssa:all_areas"] == 4
    # HUD's Picture state file puts its XX rows ("XX Missing") at a scope.
    assert (
        coverage["counts"]["by_geography"]["statistical_scope:hud:state_missing"] == 17
    )
    # 255, less Vintage 2024's state total (chronicle#397), + 16 Census Vintage
    # 2025 age groups (15 groups and the total), + 6 from SSA's Supplement
    # Tables 7.B3 (four California cells) and 7.B7 (two), + 8 Historic Table 2
    # state measures (Schedule 1 line 1 and Schedule A lines 7, 8a and 14),
    # + 15 district-file state-twin columns (chronicle#447 item 2.2), + 18
    # district-file AGI class facts (item 2.1: nine classes x two measures),
    # + 30 district-file columns without a state twin (item 2.3), + 91 Historic
    # Table 2 TY2023 facts (chronicle#295): 61 state broad, 10 state EITC and
    # 20 taxable interest (ten AGI classes x two measures).
    # chronicle#449's later editions add 23: Census PEP state 18, SNAP 4 and
    # TANF 1. chronicle#444 adds 124 at California's rows in its TY2023
    # files.
    # chronicle#449 takes 175 off: the district file's state totals that
    # another package gives (89 of TY2022 and 86 of TY2023). 36 stay for
    # TY2022 and 38 for TY2023.
    # SSA Table 5.J1 adds 4: California's four types of benefit. HUD's Picture
    # state file adds 51: seven measures for each of its eight programs, less
    # the S236/BMIR cells HUD codes as missing.
    # FNS's NSLP and SBP state cash payments add 10: two programs, FY2021
    # to FY2025.
    # California's 12 monthly SNAP facts become 36 for FY2025 and 33 for FY2026.
    assert coverage["counts"]["by_geography"]["state:0400000US06"] == 532
    assert (
        coverage["counts"]["by_geography"]["congressional_district:5001700US0601"]
        == 125
    )
    # chronicle#444: California's district 1 of the 118th Congress (TY2023).
    assert (
        coverage["counts"]["by_geography"]["congressional_district:5001800US0601"]
        == 124
    )
    # chronicle#449: the one row of a single-district jurisdiction is its
    # at-large district. The District of Columbia's delegate district has the
    # Census code 98; Montana has one district in the 117th Congress (TY2022)
    # and two in the 118th (TY2023).
    by_geography = coverage["counts"]["by_geography"]
    assert by_geography["congressional_district:5001700US1198"] == 125
    assert by_geography["congressional_district:5001800US1198"] == 124
    assert by_geography["congressional_district:5001700US3000"] == 125
    assert "congressional_district:5001800US3000" not in by_geography
    assert by_geography["congressional_district:5001800US3001"] == 124
    # chronicle#357 adds HBAI's FYE 2003-2025 rows (92) and FYE 2025 bounds (8)
    # and the EFO sheet 3.7 SDLT lines (35), and moves table 4.9's DWP lines (84)
    # to the geography DWP counts them over: +51. chronicle#381 adds 1,555:
    # OBR's 181 excise lines and HMRC's 1,374 alcohol, tobacco and betting and
    # gaming facts. PolicyEngine/microcosm#1415's HMRC annual savings statistics
    # add 2,993: all but Table 9.9 and 9.12's area rows. SPI 2023-24 Table 3.10
    # adds 159 (PolicyEngine/microcosm#1418). chronicle#393's OBR October 2026
    # EFO packages add 4,219: all but the DWP and Northern Ireland lines of
    # expenditure table 5.9. chronicle#395 adds 40: ONS's vehicle duty (16) and
    # CPI gas (23) series, and the March EFO's 2024-25 VED outturn (1). HMRC's
    # benefits in kind statistics add 505 (all but Table 4's regions;
    # PolicyEngine/uk-autumn-budget-dashboard-2026#316), and chronicle#397 drops
    # 343 March 2026 EFO facts. chronicle#407 adds 49,991: every ASHE Table 2
    # fact (48,083) and APS218's UK rows (1,908). chronicle#408 adds ONS's 387 land
    # facts. chronicle#420's young people packages add 17,131: NEET, A06, PAYE RTI,
    # ASHE Table 6 and HMRC's NICs reliefs; its Scottish income tax outturn adds
    # its 429 UK rows. chronicle#420's QEP electricity payment-method tables add 66.
    # chronicle#438 adds its 854 facts, all for the United Kingdom.
    # chronicle#442 adds 25: the final report's NEET rate projections (22) and
    # Table 2's welfare savings, fiscal offsets and net total (3).
    # chronicle#446 adds its 487 facts, all for the United Kingdom.
    assert coverage["counts"]["by_geography"]["country:K02000001"] == 110450
    # chronicle#343 adds the 63 OBR surcharge-costing facts for England, and
    # chronicle#358 ONS's 606 single-year residence-type rows for England. GSGB
    # 2025's England participation rows add 40. ISA Tables 9.9 and 9.12's
    # England rows add 20 (PolicyEngine/microcosm#1415). APS218's England rows add
    # 1,902 (chronicle#407). chronicle#408 adds 3,455: the Market Value Survey's
    # 2,259 (chapters 1, 3 and 4: 1,938, 137 and 184), VOA's council tax stock
    # 693, EPC D3 267, council tax collection 157 (QRC4 133, Table 6 24), HMRC's
    # stamp tax 64 and Live Table 126 15. The people on UC cube's England rows add
    # 4,238 and the PIP cases packages England's 7,095 (chronicle#420). The final
    # report's Table 2 adds its England-only health and education costs (2,
    # chronicle#442). HMRC's 2025-26 stamp tax edition adds 64, as the 2024-25
    # edition did (chronicle#501). chronicle#502's council tax support packages
    # add 180, 60 in each edition.
    assert coverage["counts"]["by_geography"]["country:E92000001"] == 23764
    # Great Britain gains HBAI's FYE 1995-2002 rows (32), Move to UC (80), the
    # table 4.9 lines DWP counts over Great Britain (56) and BUS04 (2): +170.
    # chronicle#381's 1,435 Gambling Commission facts, the National Lottery's
    # included, as the publication describes them. GSGB 2025's Great Britain
    # tables (B.1, B.3, B.9 and B.13) add 544. The October 2026 EFO's table 5.9
    # DWP lines add 56 (chronicle#393). chronicle#397 drops the March 2026 table 4.9
    # DWP lines' 48 facts after 2024-25. The people on UC cube's Great Britain rows
    # add 4,238 (chronicle#420), and its QEP payment-method tables 99. The final
    # report's Table 2 adds the Opportunity and Support Guarantees and youth hiring
    # incentives (2, chronicle#442).
    assert coverage["counts"]["by_geography"]["country:K03000001"] == 27897
    # England and Wales gains table 4.9's AA, CA, DLA/PIP and WFP lines (28),
    # and the October 2026 EFO's table 5.9 the same four lines (28, chronicle#393).
    # chronicle#397 drops the March lines' 24 facts after 2024-25. chronicle#408
    # adds 1,033: VOA's council tax stock (766) and EPC D3 (267). chronicle#420's
    # Pathways to Work package adds 1,240 (England, Wales and abroad), and its QEP
    # payment-method tables 99. chronicle#442's Table 28 adds 88.
    assert coverage["counts"]["by_geography"]["country:K04000001"] == 3640
    assert coverage["counts"]["by_geography"]["statistical_scope:ofgem:london"] == 216
    # PolicyEngine/microcosm#1415 adds HMRC's overseas and unknown scope, and
    # PolicyEngine/uk-autumn-budget-dashboard-2026#316 its unknown recipient region.
    # chronicle#408 adds 275 (see geography_count). chronicle#449 adds the 15
    # at-large congressional districts.
    # chronicle#468 adds statistical_scope:nz-msd-ta-other-unknown, and SSA
    # Table 5.J1 adds statistical_scope:ssa:all_areas. HUD's Picture state file
    # adds 0400000US69 and statistical_scope:hud:state_missing.
    # FNS's school meal tables add four usda_fns scopes (see geography_count).
    # ONEM adds one (see geography_count).
    assert len(coverage["counts"]["by_geography"]) == 103347
    # FNS's national NSLP and SBP figures equal the state tables' TOTAL
    # (states, DC, territories and DOD), so both sit at one scope: 714
    # national facts and the two TOTAL rows' 10.
    assert (
        coverage["counts"]["by_geography"]["statistical_scope:usda_fns:all_areas"]
        == 724
    )
    for region in (
        "auckland",
        "bay-of-plenty",
        "canterbury",
        "central",
        "east-coast",
        "nelson",
        "northland",
        "other-regions",
        "southern",
        "taranaki",
        "waikato",
        "wellington",
    ):
        assert (
            coverage["counts"]["by_geography"][f"statistical_scope:nz-wi-{region}"] == 3
        )
    # chronicle#408 adds 675 to each: VOA's council tax stock (660) and Live
    # Table 126 (15).
    assert coverage["counts"]["by_geography"]["region:E13000001"] == 875
    assert coverage["counts"]["by_geography"]["region:E13000002"] == 875
    # chronicle#326/#339/#356/#357/#358: households +521,305 (the DESNZ LSOA
    # and Northern Ireland energy rows, the UC area cells net of the retired
    # all-claims ones, UV404 by output area and Move to UC), people +25,216
    # (residence type by age, UV101a, HBAI and the OBR lines), institutional
    # sectors +2,186 (DESNZ Northern Ireland non-domestic, BUS04) and returns
    # +352 (HMRC stamp-tax transactions). chronicle#381: institutional sectors
    # +2,097 (OBR and HMRC clearances, HMRC production and the Gambling
    # Commission's figures) and people +893 (OBR and HMRC receipts and levies,
    # and Machine Games Duty liabilities). GSGB 2025 adds 1,024 people,
    # PolicyEngine/microcosm#1415's HMRC annual savings statistics 3,272 and SPI
    # 2023-24 Table 3.10 159 (PolicyEngine/microcosm#1418). chronicle#393's
    # OBR October 2026 EFO packages: government +2,601 (policy costings,
    # aggregates and the economy forecasts), people +1,547, institutional
    # sectors +113 and firms +56 (corporation tax credits). chronicle#395:
    # households +227 (LPS, ONS NI domestic rates, CDDZ and the CPI series),
    # people +481 (BUS01 for Wales, the Childcare Offer, the March VED line and
    # Lone Pensioner Allowance), dwellings +360 (Disabled Person's Allowance) and
    # firms +8 (EKED). HMRC's benefits in kind statistics add 544 people
    # (PolicyEngine/uk-autumn-budget-dashboard-2026#316).
    # chronicle#397's March 2026 EFO drop: people -338, government -47 and
    # institutional sectors -42. chronicle#407 adds 73,039 people (APS218's
    # employment estimates and ASHE Table 2's pay by occupation).
    # chronicle#408: dwellings +315,537 (VOA's council tax stock 222,588, EPC D3
    # 75,051, the land value estimates 9,700, Live Table 126 5,406 and the
    # Market Value Survey 2,792), government +7,369 (council tax collection:
    # QRC4 5,757, Table 6 1,208, Wales 308 and Scotland 96), households +1,666
    # (the Market Value Survey), returns +1,135 (HMRC's stamp tax), firms +401
    # (the land value estimates) and institutional sectors +387 (ONS's land).
    # chronicle#419: dwellings +118,272 (NRS's council tax bands by data zone).
    # Census Vintage 2025 state age groups add 816 people, and Vintage 2024 gives
    # up its 51 state totals (chronicle#397).
    # chronicle#420's young people packages: people +33,619 and firms +22 (the
    # employers claiming HMRC's NICs reliefs, and the reliefs' cost).
    # chronicle#420's PIP packages add 23,947 people.
    # chronicle#420's Scottish packages add 3,966 people.
    # chronicle#435: dwellings +396 (gov.scot's second homes and empty properties).
    # With it, chronicle#420 items 12 and 13: households +1,815 (QEP payment
    # methods), and the Band I and J estimates' dwellings +4 and government +4;
    # Registers of Scotland's sales over £1 million add 168 dwellings.
    # SSA's Supplement Tables 7.B3 and 7.B7 add 193 people.
    # chronicle#438 adds 854 institutional sectors (dwellings by sector and the
    # capital stocks of dwellings) and 65,376 households (TS054 by MSOA).
    # IRS SOI Table 1.3 adds 20 tax units (PolicyEngine/microcosm#880).
    # chronicle#442: people +66 (Table 28's caseloads 44, the NEET rate projections
    # 22) and government +51 (Table 28's spending 44, Table 2's costs 7).
    # chronicle#446 adds 487 households (ONS's Family Spending by income decile).
    # The US poverty gap packages: people +314 (WIC participation and food cost
    # per person 98, SSA Table 5.J1 208, HUD's people 8), government +535 (WIC
    # costs 147, school food costs 388), households +24 and dwellings +22 (HUD).
    # HUD's Picture state file: dwellings +1,121, households +1,112 and people
    # +365.
    # Census's poverty thresholds add 488 families.
    # Census SEHSD's HIPM working papers add 216 people.
    # Census's P60 reports add 823 people.
    # Census's PINC-08 adds 2,510 people.
    # FNS's NSLP and SBP tables: government +1,189 (meals, percents and
    # dollars) and people +102 (participation).
    # The Census PEP national age packages add 2 people: an age_0 row each
    # (microcosm#1888).
    # chronicle#493 adds 3,154 dwellings (StatsWales's band D composition and
    # CT1 lines E5 and E1).
    # chronicle#501 adds 1,496 returns (HMRC's 2025-26 stamp tax edition), 691
    # (the WRA's residential LTT) and 774 (Revenue Scotland's LBTT: 498
    # annual, 204 monthly and 72 on First-Time Buyer Relief).
    # chronicle#502 adds 26,730 dwellings (MHCLG's Tables 3.05 to 3.07 in three
    # editions) and 26,818 government facts (Tables 3.01 to 3.03, 26,730, and the
    # Welsh CTRS reports' billing authority rows, 88).
    # Belgium adds 54 government facts: the National Bank's income tax split, 30,
    # and Eurostat's November 2026 tax table, 24.
    assert coverage["counts"]["by_entity"] == {
        "benefit_unit": 33645,
        # chronicle#498 adds 592: Table 10's line 4 for 2025-26 and 2026-27.
        "dwelling": 740723,
        "family": 2243,
        "firm": 1927,
        # SNAP adds 1,242 monthly benefit costs and replaces 318 counts
        # each for households and persons with 1,242 each.
        "government": 44079,
        "household": 748006,
        "institutional_sector": 10118,
        "pension_plan": 2,
        "person": 746646,
        "return": 19048,
        "social_protection_scheme": 36,
        # chronicle#447 adds 30,222 district-file tax units: 7,200 (item 2.2),
        # 8,622 (item 2.1) and 14,400 (item 2.3).
        # chronicle#295 adds 5,246 Historic Table 2 TY2023 tax units.
        # chronicle#296 adds 8 TY2023 tax units.
        # chronicle#449's later editions add person 1,052 (Census PEP 937, SNAP
        # 108, TANF 3, SSI 4), family 55 (TANF), government 55 (SNAP 54,
        # Trustees 1) and household 55 (SNAP 54, LIHEAP 1).
        # chronicle#444 adds 73,805 tax units.
        # chronicle#449's rule for the district file's totals takes 7,210 off.
        # Historic Table 2's US rows add 44 (Schedule A line 14).
        # IRS SOI Table 1.4 adds 160 (eight all-returns measures at 20 rows).
        # Its tax-exempt interest and total pensions add 80 (four measures).
        # chronicle#492: its four more lines add 200 (10 measures), and the
        # district files' US totals of two of the lines take 8 off.
        # chronicle#504 adds 230 US tax-unit facts across the four packages.
        # chronicle#346 adds 360 Table 1.4 facts (18 measures at 20 rows).
        # Historic Table 2's education credits add 44, and the TY2023 district
        # file's four US totals of them go: 40 more.
        # Historic Table 2 adds six US EITC totals per year for 2022 and 2023.
        # The filing-season tables of week 47 add 3,910, and CBO's individual
        # income tax details 3.
        "tax_unit": 153142,
    }
    assert not coverage["duplicates"]["aggregate_fact_keys"]
    # Includes the three Table 3.4 pairs detailed in the summary pin.
    assert len(coverage["duplicates"]["semantic_fact_keys"]) == 3429
    assert Counter(warning["code"] for warning in summary["warnings"]) == {
        "conflicting_geography_name_across_packages": 91,
        "duplicate_semantic_fact_key": 1,
    }
    assert [
        warning
        for warning in summary["warnings"]
        if warning["code"] == "duplicate_semantic_fact_key"
    ] == [
        {
            "code": "duplicate_semantic_fact_key",
            "message": (
                "One or more semantic facts appear in multiple rows; downstream "
                "consumers should reconcile or select sources."
            ),
        }
    ]
    # chronicle#266 kept each publisher's wording, and chronicle#281's register
    # now answers with one name for every identifier it carries. What is left is
    # what it does not: the IRS truncating county names to twenty characters.
    # The 95 UK areas that warned here - local authorities, constituencies,
    # regions and countries - no longer do. The new household projections and
    # Scottish rent tables add county and BRMA identifiers outside the register.
    # chronicle#356's DESNZ LSOA workbooks spell two Scottish data zones
    # (S01019676, S01019677) 'Newtown St Boswells' where NRS writes 'Newton'.
    geography_names = [
        warning
        for warning in summary["warnings"]
        if warning["code"] == "conflicting_geography_name_across_packages"
    ]
    assert Counter(warning["key"].split(":")[0] for warning in geography_names) == {
        "commune": 9,
        "county": 77,
        "local_authority": 2,
        "statistical_scope": 3,
    }
    assert sorted(
        warning["key"]
        for warning in geography_names
        if warning["key"].startswith("local_authority:")
    ) == ["local_authority:nz-ta-018", "local_authority:nz-ta-027"]
    # One label per dimension value (chronicle#376): nothing about value labels
    # is left as a warning, and the bundle reports no value label error.
    assert [
        issue["key"]
        for issue in (*summary["errors"], *summary["warnings"])
        if issue["code"]
        in {
            "conflicting_value_label",
            "conflicting_value_label_across_packages",
            "conflicting_groupby_value_label",
            "conflicting_dimension_value_label",
        }
    ] == []
    # E12000003 is the case chronicle#281 was opened on: six packages wrote
    # "Yorkshire and The Humber" and five "Yorkshire and the Humber". The
    # register carries the identifier, so the export names it once and the
    # warning is gone. Each package still states its own wording, which the
    # row keeps as geography.publisher_name.
    assert [
        warning for warning in geography_names if warning["key"] == "region:E12000003"
    ] == []
    assert {warning["key"].split(":")[1][0] for warning in geography_names} == {
        "0",
        "2",
        "5",
        "6",
        "E",
        "S",
        "n",
    }
    for source in (
        "dfe-funded-early-education-childcare-2026",
        "dfi-ni-bus-concessionary-journeys-2024-25",
        "dft-bus01-passenger-journeys-2025",
        "dft-bus0415-fares-index-2026",
        "dft-bus05i-revenue-support-2025",
        "dft-nts0303-mode-trips-2025",
        "dft-nts0601-age-mode-trips-2025",
        "dft-nts0705-local-bus-trips-2024",
        "dwp-hb-claimants-client-type-tenure-accommodation-type-september-2025-february-2026",
        "dwp-hb-claimants-client-type-tenure-january-2023-february-2026",
        "dwp-uc-childcare-element-march-2021-may-2026",
        "dwp-uc-households-carer-entitlement-payment-indicator-january-2023-may-2026",
        "dwp-uc-households-children-april-december-2025",
        "dwp-uc-households-family-type-april-december-2025",
        "dwp-uc-households-housing-entitlement-payment-indicator-january-2023-may-2026",
        "dwp-uc-households-housing-tenure-payment-indicator-january-2023-may-2026",
        "dwp-uc-households-lcw-entitlement-group-payment-indicator-january-2023-may-2026",
        "dwp-uc-households-lcw-entitlement-payment-indicator-january-2023-may-2026",
        "dwp-uc-people-employment-indicator-january-2023-may-2026",
        "hmrc-tax-free-childcare-march-2026",
        "dfc-ni-uc-statistics-may-2026",
        "hmrc-cgt-age-2026",
        "hmrc-cgt-asset-type-2026",
        "hmrc-cgt-badr-ir-2026",
        "hmrc-cgt-carried-interest-2026",
        "hmrc-cgt-country-region-2026",
        "hmrc-cgt-gain-by-income-2026",
        "hmrc-cgt-residential-property-2026",
        "hmrc-cgt-size-of-gain-2026",
        "hmrc-cgt-statistics-2026",
        "hmrc-isa-statistics-2026",
        "hmrc-lisa-statistics-2026",
        "hmrc-cash-isa-limit-reduction-2026",
        "obr-efo-receipts-october-2026",
        "obr-efo-expenditure-october-2026",
        "obr-efo-economy-october-2026",
        "obr-efo-aggregates-october-2026",
        "obr-efo-policy-october-2026",
    ):
        assert (output_dir / "sources" / source / "consumer_facts.jsonl").exists()
    for source in (
        "eurostat-gov-10a-taxag-2025",
        "eurostat-gov-10a-taxag-november-2026",
        "eurostat-lfst-hhindws-2025",
        "eurostat-lfsa-egaps-2025",
        "eurostat-lfsa-pganws-2025",
        "eurostat-lfst-hhacwnc-2025",
        "eurostat-lfst-hhacwnc-children-2025",
        "eurostat-lfst-hhaceday-2025",
        "eurostat-lfst-hhsety-2025",
        "eurostat-lfst-r-lfe2estat-2025",
        "eurostat-lfst-r-lfsd2pop-2025",
        "fps-social-security-actuarial-study-self-employed-2019",
        "inasti-income-revaluation-coefficient-2025",
        "inasti-self-employed-contribution-schedule-2022",
        "inasti-self-employed-income-classes-2022",
        "nbb-income-tax-by-collection-2025",
        "eurostat-spr-exp-func-2024",
        "fpb-economic-outlook-2026-2031-june-2026",
        "statbel-fiscal-income-distribution-2023",
        "statbel-population-structure-2025",
        "statbel-population-structure-15-to-59-2025",
        "statbel-population-structure-60-plus-2025",
        "statbel-population-structure-60-plus-marital-status-2025",
        "rsz-employment-by-residence-2025",
        "sfpd-pension-amount-bands-2025",
        "sfpd-legal-pension-caseload-2025",
        "spf-finances-municipal-tax-rate-ay2026",
        "rsz-employment-daily-wage-class-2023-2026",
        "rsz-annual-wages-key-figures-2020-2025",
        "ostbelgien-kindergeld-2025",
    ):
        assert (output_dir / "sources" / source / "consumer_facts.jsonl").exists()
    assert (output_dir / "sources" / "soi-table-1-1" / "consumer_facts.jsonl").exists()
    assert (
        output_dir / "sources" / "soi-table-1-4" / "reports" / "build_summary.json"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "hhs-acf-liheap-fy2024-national-profile"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "soi-ira-roth-contributions-2022"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "census-stc-individual-income-tax"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "cms-medicare-trustees-report-2025-part-b-premium-income"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "cms-nhe-historical-service-source"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir / "sources" / "cms-nhe-table-24" / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "bea-nipa-private-group-health-insurance"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "federal-reserve-z1-household-net-worth"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir / "sources" / "usda-snap-fy69-to-current" / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "usda-snap-fy2025-monthly-state-caseloads"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "usda-snap-fy2026-monthly-state-caseloads"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir / "sources" / "soi-historic-table-2" / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir / "sources" / "hhs-acf-tanf-caseload-2024" / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir / "sources" / "hhs-acf-tanf-financial-2024" / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "soi-congressional-district-2022"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "cbo-revenue-projections-income-by-source-2026-02"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "bea-regional-state-personal-income-components-2024"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir / "sources" / "ssa-ssi-table-7b1-2024" / "consumer_facts.jsonl"
    ).exists()
    for source in ("ssa-ssi-table-7b3-2024", "ssa-ssi-table-7b7-2024"):
        assert (output_dir / "sources" / source / "consumer_facts.jsonl").exists()
    assert (
        output_dir
        / "sources"
        / "ssa-ssi-monthly-statistics-2024-12"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "cms-medicaid-chip-monthly-enrollment-december-2024"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "soi-historic-table-2-state-broad-2022"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "kff-marketplace-effectuated-enrollment"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "ons-uk-business-firm-targets-2025"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "ons-uk-business-firm-sector-targets-2025"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "ons-households-by-type-country-2025"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir / "sources" / "hmrc-cgt-size-of-gain-2026" / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "hmrc-vat-firm-targets-2024-25"
        / "consumer_facts.jsonl"
    ).exists()
    assert (
        output_dir
        / "sources"
        / "hmrc-vat-firm-sector-targets-2024-25"
        / "consumer_facts.jsonl"
    ).exists()
    for source in (
        "eurostat-ert-bil-eur-a-usd",
        "eurostat-gov-10a-taxag",
        "eurostat-spr-exp-func",
        "eurostat-nasa-10-nf-tr",
        "eurostat-ilc-li02",
        "eurostat-ilc-di01",
    ):
        assert (output_dir / "sources" / source / "consumer_facts.jsonl").exists()


def test_eurostat_exchange_rate_source_coverage():
    package = load_source_package("eurostat-ert-bil-eur-a-usd")
    rows = consumer_fact_rows(package.build_facts(2023))

    coverage = build_bundle_coverage(rows)

    assert coverage["fact_count"] == 55
    assert coverage["counts"]["by_source"] == {"eurostat": 55}
    assert coverage["counts"]["by_source_table"] == {
        "eurostat:Eurostat ert_bil_eur_a Euro/ECU exchange rates - "
        "annual data, USD average": 55
    }
    assert coverage["counts"]["by_period"] == {
        f"calendar_year:{year}": 1 for year in range(1971, 2026)
    }
    assert coverage["counts"]["by_geography"] == {
        "statistical_scope:eurostat:ert_bil_eur_a:USD": 55
    }
    assert coverage["counts"]["by_entity"] == {"institutional_sector": 55}
    assert coverage["unique_counts"]["aggregate_fact_key"] == 55
    assert coverage["unique_counts"]["semantic_fact_key"] == 55
    assert coverage["duplicates"] == {
        "aggregate_fact_keys": [],
        "semantic_fact_keys": [],
    }


def test_belgian_pension_source_coverage():
    """The source-only measurements behind the merged bundle's pension pins."""
    bands = build_bundle_coverage(
        consumer_fact_rows(
            load_source_package("sfpd-pension-amount-bands-2025").build_facts(2023)
        )
    )
    assert bands["fact_count"] == 10239
    assert bands["counts"]["by_source"] == {"sfpd_pension_amount_bands": 10239}
    assert bands["counts"]["by_period"] == {"month:2025-01": 10239}
    assert bands["counts"]["by_geography"] == {"country:BE": 10239}
    assert bands["counts"]["by_entity"] == {"person": 10239}

    pensionstat = build_bundle_coverage(
        consumer_fact_rows(
            load_source_package("sfpd-legal-pension-caseload-2025").build_facts(2023)
        )
    )
    geography = pensionstat["counts"]["by_geography"]
    assert pensionstat["fact_count"] == 20954
    assert pensionstat["counts"]["by_source"] == {"sfpd_pensions": 20954}
    assert pensionstat["counts"]["by_source_table"] == {
        "sfpd_pensions:PensionStat legal pensions and IGO, 2025": 20954
    }
    assert pensionstat["counts"]["by_period"] == {
        "calendar_year:2025": 22,
        "month:2025-01": 20932,
    }
    assert pensionstat["counts"]["by_entity"] == {"person": 20954}
    communes = {
        key: count for key, count in geography.items() if key.startswith("commune:")
    }
    assert len(communes) == 565 and set(communes.values()) == {1}
    assert {key: count for key, count in geography.items() if key not in communes} == {
        "country:BE": 22,
        "nuts1:BE1": 4905,
        "nuts1:BE2": 5774,
        "nuts1:BE3": 5659,
        "statistical_scope:pensionstat:residence:BUI": 4029,
    }
    for coverage in (bands, pensionstat):
        assert coverage["duplicates"] == {
            "aggregate_fact_keys": [],
            "semantic_fact_keys": [],
        }


def test_build_bundle_cli_supports_explicit_sources(tmp_path, capsys):
    output_dir = tmp_path / "bundle"

    exit_code = harness_main(
        [
            "build-bundle",
            "--year",
            "2023",
            "--source",
            "soi-table-1-1",
            "--out",
            str(output_dir),
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["valid"]
    assert payload["counts"]["source_package_count"] == 1
    assert payload["counts"]["fact_count"] == 80
    assert payload["outputs"]["consumer_facts"] == str(
        output_dir / "consumer_facts.jsonl"
    )
    assert payload["coverage"]["counts"]["by_source_table"] == {
        "irs_soi:Publication 1304 Table 1.1": 80
    }


def test_build_bundle_cli_supports_historic_table_2_source(tmp_path, capsys):
    output_dir = tmp_path / "bundle"

    exit_code = harness_main(
        [
            "build-bundle",
            "--year",
            "2023",
            "--source",
            "soi-historic-table-2",
            "--out",
            str(output_dir),
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["valid"]
    assert payload["counts"]["source_package_count"] == 1
    assert payload["counts"]["fact_count"] == 649
    assert payload["coverage"]["counts"]["by_source_table"] == {
        "irs_soi:Historic Table 2": 649
    }
    assert (
        output_dir / "sources" / "soi-historic-table-2" / "source_rows.jsonl"
    ).exists()


def test_build_bundle_cli_supports_ssa_supplement_source(tmp_path, capsys):
    output_dir = tmp_path / "bundle"

    exit_code = harness_main(
        [
            "build-bundle",
            "--year",
            "2024",
            "--source",
            "ssa-annual-statistical-supplement-2025",
            "--out",
            str(output_dir),
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    rows = _load_jsonl(output_dir / "consumer_facts.jsonl")

    assert exit_code == 0
    assert payload["valid"]
    assert payload["counts"]["source_package_count"] == 1
    assert payload["counts"]["fact_count"] == 6
    assert payload["coverage"]["counts"]["by_source"] == {"ssa": 6}
    assert payload["coverage"]["counts"]["by_entity"] == {"person": 6}
    assert {row["universe_constraints"]["constraints"][0]["value"] for row in rows} == {
        "social_security_benefits",
        "social_security_retirement_benefits",
        "social_security_survivors_benefits",
        "social_security_disability_benefits",
        "social_security_dependents_benefits",
        "ssi_payments",
    }


def test_build_bundle_cli_supports_jct_tax_expenditure_source(tmp_path, capsys):
    output_dir = tmp_path / "bundle"

    exit_code = harness_main(
        [
            "build-bundle",
            "--year",
            "2024",
            "--source",
            "jct-tax-expenditures-2024",
            "--out",
            str(output_dir),
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    rows = _load_jsonl(output_dir / "consumer_facts.jsonl")

    assert exit_code == 0
    assert payload["valid"]
    assert payload["counts"]["source_package_count"] == 1
    assert payload["counts"]["fact_count"] == 11
    assert payload["coverage"]["counts"]["by_source"] == {"jct": 11}
    assert payload["coverage"]["counts"]["by_entity"] == {"tax_unit": 11}
    assert {row["lineage"]["source_record_id"] for row in rows} == {
        "jct.tax_expenditures.fy2024.salt_deduction.revenue_loss",
        "jct.tax_expenditures.fy2024.medical_expense_deduction.revenue_loss",
        "jct.tax_expenditures.fy2024.charitable_deduction.revenue_loss",
        "jct.tax_expenditures.fy2024.deductible_mortgage_interest.revenue_loss",
        "jct.tax_expenditures.fy2024.qualified_business_income_deduction.revenue_loss",
        # JCX-48-24 extension (microcosm#514 anchors):
        "jct.tax_expenditures.fy2024.self_employed_health_insurance_deduction.revenue_loss",
        "jct.tax_expenditures.fy2024.health_savings_account_deduction.revenue_loss",
        "jct.tax_expenditures.fy2024.student_loan_interest_deduction.revenue_loss",
        "jct.tax_expenditures.fy2024.self_employed_pension_contribution_deduction.revenue_loss",
        "jct.tax_expenditures.fy2024.traditional_ira_deduction.revenue_loss",
        "jct.tax_expenditures.fy2024.cdcc_and_employer_child_care_exclusion.revenue_loss",
    }


def test_build_bundle_cli_supports_jct_obbba_source(tmp_path, capsys):
    output_dir = tmp_path / "bundle"

    exit_code = harness_main(
        [
            "build-bundle",
            "--year",
            "2026",
            "--source",
            "jct-obbba-revenue-estimates-2025",
            "--out",
            str(output_dir),
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    rows = _load_jsonl(output_dir / "consumer_facts.jsonl")

    assert exit_code == 0
    assert payload["valid"]
    assert payload["counts"]["source_package_count"] == 1
    assert payload["counts"]["fact_count"] == 2
    assert payload["coverage"]["counts"]["by_source"] == {"jct": 2}
    assert payload["coverage"]["counts"]["by_entity"] == {"tax_unit": 2}
    assert {row["lineage"]["source_record_id"] for row in rows} == {
        "jct.obbba_title_vii.fy2026.no_tax_on_tips.revenue_effect",
        "jct.obbba_title_vii.fy2026.no_tax_on_overtime.revenue_effect",
    }
    values = {row["lineage"]["source_record_id"]: row["value"] for row in rows}
    # JCX-35-25 FY2026: tips -$10,121M, overtime -$32,806M.
    assert (
        values["jct.obbba_title_vii.fy2026.no_tax_on_tips.revenue_effect"]
        == -10_121_000_000
    )
    assert (
        values["jct.obbba_title_vii.fy2026.no_tax_on_overtime.revenue_effect"]
        == -32_806_000_000
    )


def test_build_bundle_coverage_reports_duplicate_keys():
    rows = [
        {
            "aggregate_fact_key": "ledger.aggregate_fact.v2:a",
            "semantic_fact_key": "ledger.semantic_fact.v2:s",
            "legacy_fact_key": "ledger.fact.v1:one",
            "source": {
                "source_name": "irs_soi",
                "source_table": "Publication 1304 Table 1.1",
            },
            "period": {"type": "tax_year", "value": 2023},
            "geography": {"level": "country", "id": "0100000US"},
            "entity": {"name": "tax_unit"},
            "observed_measure": {
                "source_name": "irs_soi",
                "source_measure_id": "return_count",
                "source_concept": "irs_soi.individual_income_tax_returns",
            },
        },
        {
            "aggregate_fact_key": "ledger.aggregate_fact.v2:a",
            "semantic_fact_key": "ledger.semantic_fact.v2:s",
            "legacy_fact_key": "ledger.fact.v1:two",
            "source": {
                "source_name": "irs_soi",
                "source_table": "Publication 1304 Table 1.1",
            },
            "period": {"type": "tax_year", "value": 2023},
            "geography": {"level": "country", "id": "0100000US"},
            "entity": {"name": "tax_unit"},
            "observed_measure": {
                "source_name": "irs_soi",
                "source_measure_id": "return_count",
                "source_concept": "irs_soi.individual_income_tax_returns",
            },
        },
    ]

    coverage = build_bundle_coverage(
        rows,
        aggregate_duplicates=[
            {
                "key": "ledger.aggregate_fact.v2:a",
                "count": 2,
                "sources": ["irs_soi:Publication 1304 Table 1.1"],
                "legacy_fact_keys": ["ledger.fact.v1:one", "ledger.fact.v1:two"],
            }
        ],
        semantic_duplicates=[
            {
                "key": "ledger.semantic_fact.v2:s",
                "count": 2,
                "sources": ["irs_soi:Publication 1304 Table 1.1"],
                "legacy_fact_keys": ["ledger.fact.v1:one", "ledger.fact.v1:two"],
            }
        ],
    )

    assert coverage["counts"]["by_source"] == {"irs_soi": 2}
    assert coverage["duplicates"]["aggregate_fact_keys"][0]["count"] == 2
    assert coverage["duplicates"]["semantic_fact_keys"][0]["count"] == 2


def test_bundle_jsonl_ingestion_accepts_chronicle_only_rows(tmp_path):
    row = _row_for_epoch(_fixture_consumer_rows()[0], Epoch.CHRONICLE)
    path = tmp_path / "consumer_facts.jsonl"
    path.write_text(json.dumps(row, sort_keys=True) + "\n")

    loaded = load_bundle_jsonl(path)

    assert loaded == [row]
    assert loaded[0]["schema_version"] == CONSUMER_FACT_EMIT_SCHEMA_VERSION
    assert loaded[0]["aggregate_fact_key"].startswith("chronicle.aggregate_fact.v3:")


def test_bundle_jsonl_ingestion_accepts_mixed_epoch_rows(tmp_path):
    ledger_row, chronicle_source = _fixture_consumer_rows()[:2]
    chronicle_row = _row_for_epoch(chronicle_source, Epoch.CHRONICLE)
    path = tmp_path / "consumer_facts.jsonl"
    path.write_text(
        "".join(
            json.dumps(row, sort_keys=True) + "\n"
            for row in (ledger_row, chronicle_row)
        )
    )

    loaded = load_bundle_jsonl(path)

    assert loaded == [ledger_row, chronicle_row]
    # Both rows use the same row contract; their keys are in different epochs.
    assert {row["schema_version"] for row in loaded} == {
        CONSUMER_FACT_EMIT_SCHEMA_VERSION
    }
    assert loaded[0]["aggregate_fact_key"].startswith("ledger.aggregate_fact.v2:")
    assert loaded[1]["aggregate_fact_key"].startswith("chronicle.aggregate_fact.v3:")


def test_bundle_jsonl_ingestion_rejects_unknown_key_domain(tmp_path):
    row = _row_for_epoch(_fixture_consumer_rows()[0], Epoch.CHRONICLE)
    digest = row["aggregate_fact_key"].partition(":")[2]
    row["aggregate_fact_key"] = f"future.aggregate_fact.v4:{digest}"
    path = tmp_path / "consumer_facts.jsonl"
    path.write_text(json.dumps(row, sort_keys=True) + "\n")

    with pytest.raises(ValueError) as error:
        load_bundle_jsonl(path)

    message = str(error.value)
    assert "ledger.aggregate_fact.v2" in message
    assert "chronicle.aggregate_fact.v3" in message


def test_bundle_coverage_canonicalizes_cross_epoch_identities():
    ledger_row = _fixture_consumer_rows()[0]
    chronicle_row = _row_for_epoch(ledger_row, Epoch.CHRONICLE)

    coverage = build_bundle_coverage([ledger_row, chronicle_row])

    assert BUNDLE_SCHEMA_VERSION == "ledger.bundle.v1"
    assert BUNDLE_COVERAGE_SCHEMA_VERSION == "ledger.bundle_coverage.v1"
    assert BUNDLE_SOURCES_SCHEMA_VERSION == "ledger.bundle_sources.v1"
    assert coverage["unique_counts"] == {
        "aggregate_fact_key": 1,
        "semantic_fact_key": 1,
        "source_release_key": 1,
        "source_series_key": 1,
        "observed_measure_key": 1,
        "dimension_set_key": 1,
        "universe_constraint_set_key": 1,
    }
    assert coverage["duplicates"]["aggregate_fact_keys"] == [
        {
            "key": ledger_row["aggregate_fact_key"],
            "count": 2,
            "sources": ["irs_soi:Publication 1304 Table 1.1"],
            "legacy_fact_keys": [ledger_row["legacy_fact_key"]],
        }
    ]


def test_bundle_coverage_duplicates_keep_each_keys_first_row():
    # Coverage keeps only a key's first row's source table and legacy key until
    # the key repeats, so the first row's must still reach the report. Main's
    # build, which grouped every row by key, reports the same.
    fixture_rows = _fixture_consumer_rows()
    first, second, third = (json.loads(json.dumps(fixture_rows[0])) for _ in range(3))
    first["source"]["source_table"] = "Publication 1304 Table 1.2"
    first["legacy_fact_key"] = fixture_rows[1]["legacy_fact_key"]
    first["semantic_fact_key"] = fixture_rows[1]["semantic_fact_key"]
    del second["legacy_fact_key"]

    coverage = build_bundle_coverage([first, second, third])

    assert coverage["unique_counts"]["aggregate_fact_key"] == 1
    assert coverage["unique_counts"]["semantic_fact_key"] == 2
    assert coverage["duplicates"] == {
        "aggregate_fact_keys": [
            {
                "key": fixture_rows[0]["aggregate_fact_key"],
                "count": 3,
                "sources": [
                    "irs_soi:Publication 1304 Table 1.1",
                    "irs_soi:Publication 1304 Table 1.2",
                ],
                "legacy_fact_keys": [
                    fixture_rows[0]["legacy_fact_key"],
                    fixture_rows[1]["legacy_fact_key"],
                ],
            }
        ],
        # The semantic key's first row is the second, which has no legacy key.
        "semantic_fact_keys": [
            {
                "key": fixture_rows[0]["semantic_fact_key"],
                "count": 2,
                "sources": ["irs_soi:Publication 1304 Table 1.1"],
                "legacy_fact_keys": [fixture_rows[0]["legacy_fact_key"]],
            }
        ],
    }


def test_bundle_coverage_preserves_non_string_identity_scalars(tmp_path):
    identity_fields = (
        "aggregate_fact_key",
        "semantic_fact_key",
        "legacy_fact_key",
        "source_release_key",
        "source_series_key",
        "observed_measure_key",
        "dimension_set_key",
        "universe_constraint_set_key",
    )
    rows = [_fixture_consumer_rows()[0]]
    for value in (None, 7):
        row = json.loads(json.dumps(rows[0]))
        for field_name in identity_fields:
            row[field_name] = value
        rows.append(row)
    path = tmp_path / "consumer_facts.jsonl"
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))

    loaded = load_bundle_jsonl(path)
    coverage = build_bundle_coverage(loaded)

    for field_name in identity_fields:
        assert [row[field_name] for row in loaded] == [
            rows[0][field_name],
            None,
            7,
        ]
    assert coverage["unique_counts"] == {
        "aggregate_fact_key": 3,
        "semantic_fact_key": 3,
        "source_release_key": 3,
        "source_series_key": 3,
        "observed_measure_key": 3,
        "dimension_set_key": 3,
        "universe_constraint_set_key": 3,
    }
    assert coverage["duplicates"] == {
        "aggregate_fact_keys": [],
        "semantic_fact_keys": [],
    }


def test_bundle_metadata_pool_preserves_serialized_rows_and_distinct_facts(tmp_path):
    rows = _fixture_consumer_rows()[:2]
    # Exact JSON representations matter even when Python compares 1 and 1.0
    # as equal. Pooling must retain the publisher representation of each row.
    rows[0]["source"]["scale"] = 1
    rows[1]["source"]["scale"] = 1.0
    path = tmp_path / "consumer_facts.jsonl"
    encoded = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    path.write_text(encoded, encoding="utf-8")

    loaded = load_bundle_jsonl(path, shared_metadata={})

    assert "".join(json.dumps(row, sort_keys=True) + "\n" for row in loaded) == encoded
    assert build_bundle_coverage(loaded) == build_bundle_coverage(rows)
    assert len({row["aggregate_fact_key"] for row in loaded}) == 2
    assert loaded[0] is not loaded[1]
    assert loaded[0]["source"] is not loaded[1]["source"]
    assert loaded[0]["geography"] is loaded[1]["geography"]
    assert loaded[0]["entity"] is loaded[1]["entity"]
    assert loaded[0]["period"] is loaded[1]["period"]


def _stub_source_suites(monkeypatch, packages, on_build=lambda: None):
    """Have build_bundle build each named package as a suite of the given rows."""

    def build_source_suite(source, suite_dir, **kwargs):
        on_build()
        suite_dir.mkdir(parents=True)
        facts = suite_dir / "consumer_facts.jsonl"
        facts.write_text(
            "".join(json.dumps(row, sort_keys=True) + "\n" for row in packages[source]),
            encoding="utf-8",
        )
        return SimpleNamespace(
            source=source,
            output_dir=str(suite_dir),
            valid=True,
            outputs={"consumer_facts": str(facts)},
            to_dict=lambda: {"counts": {}},
        )

    monkeypatch.setattr(chronicle.bundle, "build_source_suite", build_source_suite)
    monkeypatch.setattr(
        chronicle.bundle,
        "validate_source_package",
        lambda source, year: SimpleNamespace(valid=True, errors=()),
    )


def test_build_bundle_frees_each_packages_rows_before_the_next_builds(
    tmp_path, monkeypatch
):
    """Holding every package's rows until the end peaked at 15.0 GiB on CI for
    the default bundle's 1.74M rows. build_bundle now writes and counts a
    package's rows, and frees them before the next package builds."""
    fixture_rows = _fixture_consumer_rows()
    # The second package repeats the first package's first fact.
    packages = {
        "first": fixture_rows[:2],
        "second": [fixture_rows[0], fixture_rows[2]],
    }
    loaded = []
    held_when_built = []

    class Row(dict):
        """A row that can be weakly referenced, to see when it is freed."""

    load_jsonl = chronicle.bundle._load_jsonl

    def load_weakly_referenced_rows(path, **kwargs):
        rows = [Row(row) for row in load_jsonl(path, **kwargs)]
        loaded.extend(weakref.ref(row) for row in rows)
        return rows

    def note_rows_held():
        # build_bundle records a failed package build as a bundle error, so
        # this notes what is held rather than asserting here.
        held_when_built.append(sum(row() is not None for row in loaded))

    monkeypatch.setattr(chronicle.bundle, "_load_jsonl", load_weakly_referenced_rows)
    _stub_source_suites(monkeypatch, packages, on_build=note_rows_held)

    report = build_bundle(tmp_path / "bundle", sources=["first", "second"])

    rows = [*packages["first"], *packages["second"]]
    assert held_when_built == [0, 0]
    assert _load_jsonl(Path(report.outputs["consumer_facts"])) == rows
    assert not (tmp_path / "bundle" / "consumer_facts.jsonl.partial").exists()
    assert report.coverage == build_bundle_coverage(rows)
    assert report.coverage["fact_count"] == 4
    assert report.coverage["duplicates"]["aggregate_fact_keys"] == [
        {
            "key": fixture_rows[0]["aggregate_fact_key"],
            "count": 2,
            "sources": ["irs_soi:Publication 1304 Table 1.1"],
            "legacy_fact_keys": [fixture_rows[0]["legacy_fact_key"]],
        }
    ]
    assert "duplicate_aggregate_fact_key" in [issue.code for issue in report.errors]


def test_build_bundle_removes_its_partial_facts_file_when_it_fails(
    tmp_path, monkeypatch
):
    """The first package's rows are written before the second fails to load.
    The old build wrote no facts file before the end, and nor does a failed
    build now: the UK suite's partial file reaches about 8 GB."""
    fixture_rows = _fixture_consumer_rows()
    unloadable = json.loads(json.dumps(fixture_rows[1]))
    digest = unloadable["aggregate_fact_key"].partition(":")[2]
    unloadable["aggregate_fact_key"] = f"future.aggregate_fact.v4:{digest}"
    _stub_source_suites(
        monkeypatch, {"first": fixture_rows[:1], "second": [unloadable]}
    )

    with pytest.raises(ValueError, match="chronicle.aggregate_fact.v3"):
        build_bundle(tmp_path / "bundle", sources=["first", "second"])

    assert not (tmp_path / "bundle" / "consumer_facts.jsonl.partial").exists()
    assert not (tmp_path / "bundle" / "consumer_facts.jsonl").exists()
