"""Welsh Revenue Authority LTT facts for PolicyEngine/chronicle#501 item 2.

StatsWales's residential Land Transaction Tax statistics by transaction type,
transaction value, measure and effective date (revision 16, 20 November 2026), for
the eight complete financial years 2018-19 to 2025-26. The CSV is re-read with the
csv module, and each fact's row is found from the fact's own measure, financial year,
band and type, not from the package's coordinates.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from dataclasses import replace
from decimal import Decimal
import hashlib
import io
from pathlib import Path
import re
import runpy

import pytest
import yaml

from chronicle.artifacts import R2_COUNTRY_PUBLISHERS, build_r2_key
from chronicle.bundle import UK_BUNDLE_SOURCE_PREFIXES, UK_BUNDLE_SOURCES
from chronicle.consumer_contract import (
    build_semantic_fact_key,
    validate_consumer_fact_contract,
)
from chronicle.core import PeriodDimension, validate_facts
from chronicle.source_package import (
    SOURCE_PACKAGE_ALIASES,
    load_source_package,
    validate_source_package,
)
from chronicle.suite import _period_matches_source_row

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ID = "wra-residential-ltt-by-transaction-value-2018-19-to-2025-26"
DIRECTORY = "wra/residential_ltt_by_transaction_value_2018_19_to_2025_26"
DATA = ROOT / "db/data" / DIRECTORY
YEARS = range(2018, 2026)
# measure_id -> (the CSV's 'Data description', scale to pounds, rounding in pounds)
MEASURES = {
    "transactions": ("Number of transactions", 1, 10),
    "tax_due": ("Tax due (£ million)", 1_000_000, 100_000),
    "property_value_taxed": ("Property value taxed (£ million)", 1_000_000, 1_000_000),
}
TOTAL = "Residential total"
BANDS = {
    "gbp_180k_or_less": "Residential up to and including £180,000",
    "gbp_180k_to_225k": "Residential £180,001 to £225,000",
    "gbp_225k_to_250k": "Residential £225,001 to £250,000",
    "gbp_250k_to_400k": "Residential £250,001 to 400,000",
    "gbp_400k_to_750k": "Residential £400,001 to £750,000",
    "gbp_750k_to_1_5m": "Residential £750,001 to £1.5m",
    "over_gbp_1_5m": "Residential over £1.5m",
}
# StatsWales's markers, as words in the CSV's Notes column.
REVISED = "Revised"
SUPPRESSED = {"Confidential, Revised": "[c]", "Low Figure, Revised": "[k]"}


@pytest.fixture(scope="module")
def facts():
    return load_source_package(PACKAGE_ID).build_facts(2026)


@pytest.fixture(scope="module")
def manifest():
    return yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def csv_rows(manifest):
    """{(description, period, band, type): (value, notes)} for the financial years."""
    ((_, entry),) = manifest["files"].items()
    text = (DATA / entry["filename"]).read_text(encoding="utf-8")
    rows = {}
    for row in csv.DictReader(io.StringIO(text)):
        if not re.fullmatch(r"\d{4}-\d{2}", row["Period"]):
            continue
        key = (
            row["Data description"],
            row["Period"],
            row["Transaction value"],
            row["Transaction type"],
        )
        assert key not in rows, key
        rows[key] = (row["Data values"], row["Notes"])
    return rows


def _label(year: int) -> str:
    return f"{year}-{(year + 1) % 100:02d}"


def _type(fact) -> str:
    """The CSV's 'Transaction type' of a fact, from its filters."""
    filters = fact.filters
    part = filters.get("ltt_higher_rates_tax_part")
    if part is not None:
        assert filters["ltt_transaction_type"] == "higher_rates_residential"
        return {
            "revenue_from_main_rate": "Revenue from main rate",
            "revenue_from_higher_rate": "Revenue from higher rate",
        }[part]
    return {
        None: "Residential",
        "main_rate_residential": "Main rate residential",
        "higher_rates_residential": "Higher rates residential",
    }[filters.get("ltt_transaction_type")]


def _key(fact) -> tuple[str, str, str, str]:
    """The CSV row a fact comes from: description, period, band and type."""
    band = fact.filters.get("ltt_transaction_value_band")
    return (
        MEASURES[fact.layout.measure_id][0],
        _label(fact.period.value),
        TOTAL if band is None else BANDS[band],
        _type(fact),
    )


def test_package_validates_and_registers(facts):
    report = validate_source_package(ROOT / "packages" / DIRECTORY, year=2026)
    assert report.valid, report.to_dict()
    assert not report.warnings
    assert report.counts["record_set_count"] == 88
    assert SOURCE_PACKAGE_ALIASES[PACKAGE_ID] == Path(DIRECTORY)
    assert PACKAGE_ID in UK_BUNDLE_SOURCES
    # A new UK publisher: in the UK bundle's prefixes and under raw/uk in R2.
    assert "wra" in UK_BUNDLE_SOURCE_PREFIXES
    assert "wra" in R2_COUNTRY_PUBLISHERS["uk"]
    text = (ROOT / "packages" / DIRECTORY / "source_package.yaml").read_text(
        encoding="utf-8"
    )
    assert not any(
        isinstance(token, (yaml.AnchorToken, yaml.AliasToken))
        for token in yaml.scan(text)
    )
    assert len(facts) == 691
    assert validate_facts(facts).valid
    assert max(Counter(build_semantic_fact_key(f) for f in facts).values()) == 1
    assert {f.geography.id for f in facts} == {"W92000004"}
    assert {(f.period.type, f.period.value) for f in facts} == {
        ("fiscal_year", year) for year in YEARS
    }
    assert all(f.filters["ltt_property_type"] == "residential" for f in facts)


def test_generator_reproduces_the_committed_package():
    generator = runpy.run_path(str(ROOT / "scripts/build_uk_501_packages.py"))
    committed = ROOT / "packages" / DIRECTORY / "source_package.yaml"
    assert generator["BUILDERS"][DIRECTORY]() == committed.read_text(encoding="utf-8")


def test_manifest_pins_bytes_licence_and_the_r2_key(manifest):
    assert manifest["source_id"] == "wra"
    assert manifest["package_id"] == PACKAGE_ID
    assert manifest["license"] == "Open Government Licence v3.0"
    assert manifest["license_url"].endswith("/open-government-licence/version/3/")
    ((year, entry),) = manifest["files"].items()
    content = (DATA / entry["filename"]).read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"]
    key = build_r2_key(
        source_id="wra",
        package_id=PACKAGE_ID,
        year=year,
        sha256=entry["sha256"],
        filename=entry["filename"],
        package_path=DATA / "manifest.yaml",
    )
    assert (
        key == f"raw/uk/wra/{PACKAGE_ID}/{year}/{entry['sha256']}/{entry['filename']}"
    )
    if "storage" in entry:  # once `chronicle publish-raw` has run
        assert entry["storage"]["r2"]["key"] == key


def test_every_fact_is_its_csv_row_and_suppressed_cells_emit_none(facts, csv_rows):
    for fact in facts:
        assert fact.period_coverage.source_period_label == _label(fact.period.value)
        value, notes = csv_rows[_key(fact)]
        assert notes == REVISED, fact.source_record_id
        scale = MEASURES[fact.layout.measure_id][1]
        assert Decimal(str(fact.value)) == Decimal(value) * scale, fact.source_record_id
    # Every financial-year row of the ported years, measures and types gives one
    # fact, except the cells StatsWales withholds, which print no value.
    ported = {_key(fact) for fact in facts}
    assert len(ported) == len(facts)
    years = {_label(year) for year in YEARS}
    revenue = {"Revenue from main rate", "Revenue from higher rate"}
    printed = {
        key
        for key in csv_rows
        if key[1] in years
        and (key[3] not in revenue or key[0] == "Tax due (£ million)")
    }
    withheld = printed - ported
    assert ported <= printed
    assert all(
        csv_rows[key][0] == "" and csv_rows[key][1] in SUPPRESSED for key in withheld
    )
    assert Counter(SUPPRESSED[csv_rows[key][1]] for key in withheld) == {
        "[c]": 4,
        "[k]": 9,
    }


def test_markers_are_guarded_and_stated():
    package = yaml.safe_load(
        (ROOT / "packages" / DIRECTORY / "source_package.yaml").read_text(
            encoding="utf-8"
        )
    )
    for record_set in package["record_sets"]:
        for row in record_set["rows"]:
            notes = [g for g in row["guard_cells"] if g["column"] == "F"]
            assert notes == [
                {
                    "column": "F",
                    "row": row["row_number"],
                    "expected_value": REVISED,
                    "label": "StatsWales marker [r]",
                }
            ], (record_set["record_set_id"], row["value_id"])
        for measure in record_set["measures"]:
            evidence = measure["concept_evidence_notes"]
            assert "'Revised' marker ([r])" in evidence
            assert "'Confidential' ([c]) or 'Low Figure' ([k])" in evidence


def test_parts_add_to_totals_within_rounding(facts):
    """For each year, measure and type, the seven bands add to the 'Residential
    total' (the issue's check). Main rate and higher rates add to residential, and
    the revenue from the main rate and from the higher rate to the higher rates tax.
    Values are rounded, so n parts may miss their total by (n + 1) half units. Where
    StatsWales withholds a part, the printed parts may only fall short of it."""
    value = {_key(fact): fact.value for fact in facts}
    groups = defaultdict(list)
    for key in value:
        description, period, band, kind = key
        if band != TOTAL:
            groups["bands", (description, period, TOTAL, kind)].append(key)
        if kind in {"Main rate residential", "Higher rates residential"}:
            groups["types", (description, period, band, "Residential")].append(key)
        if kind.startswith("Revenue from"):
            total = (description, period, band, "Higher rates residential")
            groups["revenue", total].append(key)
    expected = {"bands": 7, "types": 2, "revenue": 2}
    rounding = {description: unit for description, _, unit in MEASURES.values()}
    checks = Counter()
    for (check, total), parts in groups.items():
        assert total in value, total  # StatsWales withholds no total
        gap = sum(value[part] for part in parts) - value[total]
        bound = (len(parts) + 1) * rounding[total[0]] / 2
        if len(parts) == expected[check]:
            assert abs(gap) <= bound, (check, total, gap)
            checks[check] += 1
        else:
            assert gap <= bound, (check, total, gap)
            checks["with a part withheld"] += 1
    assert checks == {
        "bands": 77,
        "types": 182,
        "revenue": 61,
        "with a part withheld": 24,
    }


def test_statswales_2024_25_and_2025_26_figures(facts):
    value = {_key(fact): fact.value for fact in facts}

    def get(measure_id, year, kind="Residential", band=TOTAL):
        return value[(MEASURES[measure_id][0], year, band, kind)]

    assert (get("transactions", "2024-25"), get("tax_due", "2024-25")) == (
        50_260,
        249_300_000,
    )
    assert (get("transactions", "2025-26"), get("tax_due", "2025-26")) == (
        53_580,
        291_900_000,
    )
    assert get("tax_due", "2024-25", "Main rate residential") == 153_000_000
    assert get("tax_due", "2024-25", "Higher rates residential") == 96_400_000
    assert get("tax_due", "2024-25", "Revenue from main rate") == 24_000_000
    assert get("tax_due", "2024-25", "Revenue from higher rate") == 72_400_000


@pytest.mark.parametrize(
    "label,period,coverage_label,matches",
    [
        ("2024-25", PeriodDimension("fiscal_year", 2024), "2024-25", True),
        ("2023-24", PeriodDimension("fiscal_year", 2024), "2023-24", False),
        ("2024-26", PeriodDimension("fiscal_year", 2024), "2024-26", False),
        ("2024/25", PeriodDimension("fiscal_year", 2024), "2024/25", False),
        ("2024-2025", PeriodDimension("fiscal_year", 2024), "2024-2025", False),
        ("2024-25", PeriodDimension("fiscal_year", 2024), "2024-25 to date", False),
        ("2024-25", PeriodDimension("fiscal_year", 2024), None, False),
        ("2024-25", PeriodDimension("calendar_year", 2024), "2024-25", False),
    ],
)
def test_a_financial_year_label_evidences_only_the_year_it_opens(
    facts, label, period, coverage_label, matches
):
    """The agent acceptance rule for a 'Period' column of financial years."""
    fact = facts[0]
    coverage = (
        None
        if coverage_label is None
        else replace(fact.period_coverage, source_period_label=coverage_label)
    )
    fact = replace(fact, period=period, period_coverage=coverage)
    assert _period_matches_source_row(fact, label) is matches


def test_facts_meet_the_consumer_contract(facts):
    """Needs the R2 object that `chronicle publish-raw` records in the manifest."""
    report = validate_consumer_fact_contract(facts)
    assert report.valid, report.to_dict()["errors"][:3]
