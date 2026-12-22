"""Revenue Scotland LBTT facts for PolicyEngine/chronicle#501 item 3.

Revenue Scotland's Annual LBTT Statistics 2024/25 (released 25 July 2025): Tables
1.1, 1.2, 2.1, 2.2, 3.1, 3.2, 3.3, 6.1, 6.2 and 6.3, for every year they print
(2015/16 to 2024/25). The workbook is re-read with openpyxl. Each fact's cell must sit
in the row of the fact's own year (or type of relief) and under its own header, and
the issue's 2024-25 figures are the parity examples.
"""

from __future__ import annotations

from collections import Counter
import hashlib
import io
from pathlib import Path
import runpy

import openpyxl
import pytest
import yaml

from chronicle.artifacts import R2_COUNTRY_PUBLISHERS, build_r2_key
from chronicle.bundle import UK_BUNDLE_SOURCE_PREFIXES, UK_BUNDLE_SOURCES
from chronicle.consumer_contract import (
    build_semantic_fact_key,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.source_package import (
    SOURCE_PACKAGE_ALIASES,
    load_source_package,
    validate_source_package,
)

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ID = "revenue-scotland-annual-lbtt-statistics-2024-25"
DIRECTORY = "revenue_scotland/annual_lbtt_statistics_2024_25"
DATA = ROOT / "db/data" / DIRECTORY
PACKAGE = ROOT / "packages" / DIRECTORY / "source_package.yaml"
YEARS = range(2015, 2025)
MONEY, RETURNS = 100_000, 10  # rounding: GBP 0.1 million and 10 returns
BANDS = (
    "gbp_145k_or_less",
    "gbp_145k_to_250k",
    "gbp_250k_to_325k",
    "gbp_325k_to_750k",
    "over_gbp_750k",
)
RELIEFS = (
    "group_relief",
    "charities_relief",
    "multiple_dwellings_relief",
    "ads_relief_six_or_more_dwellings",
    "certain_acquisitions_of_residential_property",
    "certain_acquisitions_by_local_authorities",
    "first_time_buyer_relief",
    "other",
)


@pytest.fixture(scope="module")
def facts():
    return load_source_package(PACKAGE_ID).build_facts(2025)


@pytest.fixture(scope="module")
def manifest():
    return yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def workbook(manifest):
    ((_, entry),) = manifest["files"].items()
    content = (DATA / entry["filename"]).read_bytes()
    return openpyxl.load_workbook(io.BytesIO(content), data_only=True)


@pytest.fixture(scope="module")
def value(facts):
    """{(table, opening year, measure or type of relief): value}"""
    values = {}
    for fact in facts:
        table = fact.layout.record_set_id.split(".")[2]
        item = (
            fact.filters["lbtt_relief_type"]
            if table == "table_6_3"
            else fact.layout.measure_id
        )
        key = (table, fact.period.value, item)
        assert key not in values, key
        values[key] = fact.value
    return values


def _label(year: int) -> str:
    return f"{year}/{(year + 1) % 100:02d}"


def test_package_validates_and_registers(facts):
    report = validate_source_package(PACKAGE.parent, year=2025)
    assert report.valid, report.to_dict()
    assert not report.warnings
    assert report.counts["record_set_count"] == 97
    assert SOURCE_PACKAGE_ALIASES[PACKAGE_ID] == Path(DIRECTORY)
    assert PACKAGE_ID in UK_BUNDLE_SOURCES
    # A new UK publisher: in the UK bundle's prefixes and under raw/uk in R2.
    assert "revenue_scotland" in UK_BUNDLE_SOURCE_PREFIXES
    assert "revenue_scotland" in R2_COUNTRY_PUBLISHERS["uk"]
    assert not any(
        isinstance(token, (yaml.AnchorToken, yaml.AliasToken))
        for token in yaml.scan(PACKAGE.read_text(encoding="utf-8"))
    )
    assert len(facts) == 498
    assert validate_facts(facts).valid
    assert max(Counter(build_semantic_fact_key(f) for f in facts).values()) == 1
    assert {f.geography.id for f in facts} == {"S92000003"}
    assert {f.period.type for f in facts} == {"fiscal_year"}
    assert {f.period.value for f in facts} == set(YEARS)
    assert {f.entity.name for f in facts} == {"return"}


def test_generator_reproduces_the_committed_package():
    generator = runpy.run_path(str(ROOT / "scripts/build_uk_501_packages.py"))
    assert generator["BUILDERS"][DIRECTORY]() == PACKAGE.read_text(encoding="utf-8")


def test_manifest_pins_bytes_licence_and_the_r2_key(manifest):
    assert manifest["source_id"] == "revenue_scotland"
    assert manifest["package_id"] == PACKAGE_ID
    assert manifest["license"] == "Open Government Licence v3.0"
    assert manifest["license_url"].endswith("/open-government-licence/version/3/")
    ((year, entry),) = manifest["files"].items()
    content = (DATA / entry["filename"]).read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"]
    key = build_r2_key(
        source_id="revenue_scotland",
        package_id=PACKAGE_ID,
        year=year,
        sha256=entry["sha256"],
        filename=entry["filename"],
        package_path=DATA / "manifest.yaml",
    )
    assert key == (
        f"raw/uk/revenue_scotland/{PACKAGE_ID}/{year}/{entry['sha256']}/"
        f"{entry['filename']}"
    )
    if "storage" in entry:  # once `chronicle publish-raw` has run
        assert entry["storage"]["r2"]["key"] == key


def test_every_fact_is_its_workbook_cell(facts, workbook):
    package = yaml.safe_load(PACKAGE.read_text(encoding="utf-8"))
    cells = {}
    for record_set in package["record_sets"]:
        for row in record_set["rows"]:
            for measure in record_set["measures"]:
                cells[
                    f"{record_set['record_set_id']}.{row['value_id']}.{measure['measure_id']}"
                ] = (
                    record_set["sheet_name"],
                    row["row_number"],
                    measure["column"],
                    measure["expected_column_header_row"],
                )
    for fact in facts:
        sheet, row, column, header_row = cells[fact.source_record_id]
        worksheet = workbook[sheet]
        label = fact.period_coverage.source_period_label
        assert label == _label(fact.period.value)
        if sheet == "Table 6.3":  # years across, reliefs down
            assert worksheet[f"{column}{header_row}"].value == label
            assert worksheet[f"A{row}"].value == fact.layout.groupby_value_label
        else:
            assert worksheet[f"A{row}"].value == label, fact.source_record_id
        printed = worksheet[f"{column}{row}"].value
        assert isinstance(printed, (int, float)), (fact.source_record_id, printed)
        if fact.measure.unit == "gbp":
            # Printed in GBP million; two cells carry Excel's binary noise.
            assert fact.value == round(printed * 1_000_000), fact.source_record_id
            assert isinstance(fact.value, int)
        else:
            assert fact.value == printed, fact.source_record_id


def test_only_the_share_the_issue_asks_for_is_a_percentage(facts):
    package = yaml.safe_load(PACKAGE.read_text(encoding="utf-8"))
    percentages = {
        (record_set["sheet_name"], measure["column"])
        for record_set in package["record_sets"]
        for measure in record_set["measures"]
        if "%" in str(measure["expected_column_header"])
        or "percentage" in str(measure["expected_column_header"]).lower()
    }
    assert percentages == {("Table 3.3", "E")}
    shares = [f for f in facts if f.measure.unit == "share"]
    assert len(shares) == 9
    assert all(0 < f.value < 1 for f in shares)


def test_parts_add_to_totals_within_rounding(value):
    """In every year: the bands add to the residential totals; parts add to the
    totals of Tables 1.1, 1.2 and 6.1; ADS and no ADS add to all residential returns,
    and the two intentions to the ADS returns; LBTT and ADS forgone, and the eight
    reliefs, add to all revenue forgone; and gross ADS less the ADS reclaimed is net
    residential ADS. Values are rounded, so n parts may miss their total by (n + 1)
    half units."""
    checks = 0

    def close(total, parts, unit):
        nonlocal checks
        printed = [part for part in parts if part is not None]
        assert abs(sum(printed) - total) <= (len(printed) + 1) * unit / 2, (
            total,
            parts,
        )
        checks += 1

    for year in YEARS:

        def get(table, item):
            return value.get((table, year, item))

        close(
            get("table_1_1", "residential_excluding_ads"),
            [get("table_2_1", f"tax_declared_due_{band}") for band in BANDS],
            MONEY,
        )
        close(
            get("table_1_2", "residential"),
            [get("table_2_2", f"returns_{band}") for band in BANDS],
            RETURNS,
        )
        t11 = {
            m: get("table_1_1", m)
            for m in (
                "residential_excluding_ads",
                "residential_net_ads",
                "residential",
                "non_residential_excluding_ads",
                "non_residential_net_ads",
                "non_residential",
                "lease",
                "lease_review",
                "net_ads",
                "all",
            )
        }
        close(
            t11["residential"],
            [t11["residential_excluding_ads"], t11["residential_net_ads"]],
            MONEY,
        )
        close(
            t11["non_residential"],
            [t11["non_residential_excluding_ads"], t11["non_residential_net_ads"]],
            MONEY,
        )
        if t11["net_ads"] is not None:  # blank in 2015/16
            close(
                t11["net_ads"],
                [t11["residential_net_ads"], t11["non_residential_net_ads"]],
                MONEY,
            )
        close(
            t11["all"],
            [
                t11[m]
                for m in ("residential", "non_residential", "lease", "lease_review")
            ],
            MONEY,
        )
        close(
            get("table_1_2", "all"),
            [
                get("table_1_2", m)
                for m in ("residential", "non_residential", "lease", "lease_review")
            ],
            RETURNS,
        )
        forgone = get("table_6_1", "all")
        close(
            forgone,
            [get("table_6_1", "residential"), get("table_6_1", "non_residential")],
            MONEY,
        )
        close(
            get("table_6_1", "all_returns"),
            [
                get("table_6_1", "residential_returns"),
                get("table_6_1", "non_residential_returns"),
            ],
            RETURNS,
        )
        close(
            forgone, [get("table_6_2", "excluding_ads"), get("table_6_2", "ads")], MONEY
        )
        close(forgone, [get("table_6_3", relief) for relief in RELIEFS], MONEY)
        # A return can forgo both LBTT excluding ADS and ADS.
        assert (
            get("table_6_2", "excluding_ads_returns") + get("table_6_2", "ads_returns")
            >= get("table_6_1", "all_returns") - RETURNS
        )
        if year < 2016:  # ADS began on 1 April 2016
            assert get("table_3_2", "ads_declared_due") is None
            continue
        close(
            get("table_1_2", "residential"),
            [
                get("table_3_2", "ads_declared_due"),
                get("table_3_2", "no_ads_declared_due"),
            ],
            RETURNS,
        )
        close(
            get("table_3_2", "ads_declared_due"),
            [
                get("table_3_3", "intend_to_reclaim"),
                get("table_3_3", "no_intention_to_reclaim"),
            ],
            RETURNS,
        )
        close(
            get("table_3_1", "ads_gross_declared_due"),
            [t11["residential_net_ads"], get("table_3_1", "ads_reclaimed")],
            MONEY,
        )
        # The share is from unrounded counts.
        no_intention = get("table_3_3", "no_intention_to_reclaim")
        share = no_intention / (no_intention + get("table_3_3", "intend_to_reclaim"))
        assert abs(get("table_3_3", "no_intention_to_reclaim_share") - share) < 0.001
    assert checks == 20 + 116


def test_parity_with_the_issue_2024_25_figures(value):
    def get(table, item):
        return value[(table, 2024, item)]

    assert get("table_1_2", "residential") == 102_100
    assert get("table_2_2", "returns_gbp_145k_or_less") == 34_470
    assert get("table_1_1", "residential_excluding_ads") == 484_600_000
    assert get("table_3_1", "ads_gross_declared_due") == 251_500_000
    assert get("table_3_2", "ads_declared_due") == 21_170
    # The issue's net ADS is Table 1.1's total net ADS, residential and
    # non-residential; residential net ADS is GBP 198.9 million.
    assert get("table_1_1", "net_ads") == 204_300_000
    assert get("table_1_1", "residential_net_ads") == 198_900_000
    assert get("table_1_1", "all") == 924_100_000
    assert get("table_6_3", "first_time_buyer_relief") == 9_900_000


def test_facts_meet_the_consumer_contract(facts):
    """Needs the R2 object that `chronicle publish-raw` records in the manifest."""
    report = validate_consumer_fact_contract(facts)
    assert report.valid, report.to_dict()["errors"][:3]
