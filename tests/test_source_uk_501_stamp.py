"""HMRC stamp tax facts for PolicyEngine/chronicle#501 item 1.

HMRC Annual Stamp Tax Statistics 2025 to 2026 (GOV.UK, 11 December 2026): Tables 2e,
3a, 5a, 6b, 7, 8a, 8b, 9a and 9d for both years the edition prints, 2025-26 and
2024-25, in the layout of hmrc-stamp-tax-statistics-2024-25 under the prefix
hmrc.stamp_taxes_2025_26. The 2024-25 package is unchanged. Every fact is checked
against the workbook read independently (pandas' ODF reader), the figures of HMRC's
commentary are the parity examples, and the 2024-25 facts that both editions print
are compared.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
import runpy

import pandas as pd
import pytest
import yaml

from chronicle.bundle import UK_BUNDLE_SOURCES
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
PACKAGE_ID = "hmrc-stamp-tax-statistics-2025-26"
PACKAGE_DIR = ROOT / "packages/hmrc/stamp_tax_statistics_2025_26"
ODS = ROOT / "db/data/hmrc/stamp_tax_statistics_2025_26/Annual_Stamps_2025_26.ods"
PREVIOUS_ID = "hmrc-stamp-tax-statistics-2024-25"
SCOPE = "hmrc:england_and_northern_ireland"
# (table, financial year's opening year, or "quarters") -> facts
FACTS = {
    ("table_2e", "quarters"): 124,
    ("table_3a", 2025): 102,
    ("table_3a", 2024): 102,
    ("table_5a", 2025): 209,
    ("table_5a", 2024): 207,
    ("table_6b", 2025): 44,
    ("table_6b", 2024): 44,
    ("table_7", 2025): 98,
    ("table_7", 2024): 99,
    ("table_8a", 2025): 69,
    ("table_8a", 2024): 69,
    ("table_8b", 2025): 63,
    ("table_8b", 2024): 63,
    ("table_9a", 2025): 60,
    ("table_9a", 2024): 60,
    ("table_9d", 2025): 43,
    ("table_9d", 2024): 40,
}
# The quarters the edition prints '[revised]'.
REVISED_QUARTERS = {
    f"{year}-Q{quarter}"
    for year, quarter in [(2023, 2), (2023, 3), (2023, 4)]
    + [(2024, q) for q in (1, 2, 3, 4)]
    + [(2025, 1)]
}


@pytest.fixture(scope="module")
def facts():
    return load_source_package(PACKAGE_ID).build_facts(2026)


@pytest.fixture(scope="module")
def previous_facts():
    return load_source_package(PREVIOUS_ID).build_facts(2025)


@pytest.fixture(scope="module")
def workbook():
    return pd.read_excel(ODS, engine="odf", sheet_name=None, header=None)


@pytest.fixture(scope="module")
def package():
    return yaml.safe_load(
        (PACKAGE_DIR / "source_package.yaml").read_text(encoding="utf-8")
    )


def _table(fact) -> str:
    return fact.layout.record_set_id.split(".")[2]


def _year(fact) -> int | str:
    return fact.period.value if fact.period.type == "fiscal_year" else "quarters"


def _sheet(fact) -> str:
    table = _table(fact).removeprefix("table_")
    if table == "2e":
        return "Table_2e"
    year = fact.period.value
    return f"Table_{table}_({year}-{(year + 1) % 100:02d})"


def _cell(workbook, sheet: str, row: int, column: str):
    """The workbook's cell, with numbers stored as text read as numbers."""
    index = 0
    for letter in column:
        index = index * 26 + ord(letter) - 64
    value = workbook[sheet].iat[row - 1, index - 1]
    if isinstance(value, str) and re.fullmatch(r"-?\d+", value.strip()):
        return int(value)
    return value


def _fact(facts, table, year, measure_id, geography=SCOPE, **filters):
    """The one fact with exactly these filters (residential unless told otherwise)."""
    filters.setdefault("sdlt_property_type", "residential")
    filters = {key: value for key, value in filters.items() if value is not None}
    matches = [
        f
        for f in facts
        if _table(f) == table
        and _year(f) == year
        and f.layout.measure_id == measure_id
        and f.geography.id == geography
        and {k: v for k, v in f.filters.items() if k != "sdlt_corporate_flat_rate"}
        == filters
    ]
    assert len(matches) == 1, (table, year, measure_id, geography, filters)
    return matches[0]


def test_package_validates_and_registers(facts):
    report = validate_source_package(PACKAGE_DIR, year=2026)
    assert report.valid, report.to_dict()
    assert not report.warnings
    assert report.counts["record_set_count"] == 84
    assert PACKAGE_ID in SOURCE_PACKAGE_ALIASES
    assert PACKAGE_ID in UK_BUNDLE_SOURCES
    text = (PACKAGE_DIR / "source_package.yaml").read_text(encoding="utf-8")
    assert not any(
        isinstance(token, (yaml.AnchorToken, yaml.AliasToken))
        for token in yaml.scan(text)
    )
    assert Counter((_table(f), _year(f)) for f in facts) == FACTS
    assert validate_facts(facts).valid
    assert max(Counter(build_semantic_fact_key(f) for f in facts).values()) == 1
    assert {f.layout.record_set_id.split(".")[1] for f in facts} == {
        "stamp_taxes_2025_26"
    }


def test_facts_meet_the_consumer_contract(facts):
    """Needs the R2 object that `chronicle publish-raw` records in the manifest."""
    report = validate_consumer_fact_contract(facts)
    assert report.valid, report.to_dict()["errors"][:3]


def test_generator_reproduces_the_committed_package(tmp_path):
    generator = runpy.run_path(str(ROOT / "scripts/build_uk_1095_port_packages.py"))
    (edition,) = [
        edition
        for edition in generator["STAMP_EDITIONS"]
        if edition.package_id == PACKAGE_ID
    ]
    generator["build_stamps"](edition, tmp_path)
    assert (tmp_path / "source_package.yaml").read_text(encoding="utf-8") == (
        PACKAGE_DIR / "source_package.yaml"
    ).read_text(encoding="utf-8")


def test_every_fact_is_its_workbook_cell(facts, workbook, package):
    rows, columns = {}, {}
    for record_set in package["record_sets"]:
        for row in record_set["rows"]:
            rows[(record_set["record_set_id"], row["value_id"])] = row["row_number"]
        for measure in record_set["measures"]:
            columns[(record_set["record_set_id"], measure["measure_id"])] = (
                measure["column"],
                measure.get("value_scale", 1),
            )
    for fact in facts:
        record_set_id = fact.layout.record_set_id
        row = rows[(record_set_id, fact.layout.source_row_id)]
        column, scale = columns[(record_set_id, fact.layout.measure_id)]
        printed = _cell(workbook, _sheet(fact), row, column)
        assert isinstance(printed, (int, float)), (fact.source_record_id, printed)
        assert fact.value == pytest.approx(printed * scale, rel=1e-12), (
            fact.source_record_id,
            printed,
        )


def test_restating_and_percentage_columns_are_not_ported(facts, package):
    headers = {
        (record_set["record_set_id"], measure["measure_id"]): str(
            measure["expected_column_header"]
        )
        for record_set in package["record_sets"]
        for measure in record_set["measures"]
    }
    ported = {headers[(f.layout.record_set_id, f.layout.measure_id)] for f in facts}
    assert not [header for header in ported if "%" in header or "percentage" in header]
    # Table 7's and 9d's 'All ages' restate 8a's individuals and 9a's claims; Table
    # 5a's 'All price bands' restates 3a's residential columns.
    assert not [
        header
        for header in ported
        if header.startswith(("All ages", "All price bands"))
    ]


def test_parity_with_hmrc_commentary(facts, workbook):
    """The 2025-26 figures of HMRC's commentary, and the tables that print them twice."""
    residential = {
        m: _fact(facts, "table_8a", 2025, m).value for m in ("transactions", "receipts")
    }
    assert residential == {"transactions": 1_007_300, "receipts": 11_585e6}
    non_residential = {
        m: _fact(facts, "table_8b", 2025, m, sdlt_property_type="non_residential").value
        for m in ("transactions", "receipts")
    }
    assert non_residential == {"transactions": 114_300, "receipts": 3_575e6}
    # Table 3a's All countries prints 8a's and 8b's totals, and their sum.
    sheet = "Table_3a_(2025-26)"
    assert [_cell(workbook, sheet, 7, c) for c in "CEFH"] == [
        1_007_300,
        11_585,
        114_300,
        3_575,
    ]
    total = _fact(facts, "table_3a", 2025, "receipts", sdlt_property_type=None)
    assert total.value == 15_160e6 == 11_585e6 + 3_575e6
    assert (
        _fact(facts, "table_3a", 2025, "transactions", sdlt_property_type=None).value
        == 1_121_600
    )
    # Additional dwellings: 181,200 transactions and GBP 3,250m from the surcharge.
    assert (
        _fact(
            facts,
            "table_6b",
            2025,
            "hrad_transactions",
            sdlt_higher_rates="additional_dwellings",
        ).value
        == 181_200
    )
    assert (
        _fact(
            facts,
            "table_6b",
            2025,
            "hrad_surcharge_element_gross",
            sdlt_higher_rates="additional_dwellings",
        ).value
        == 3_250e6
    )


def test_parity_ftbr_claims_9a_9d_and_2e(facts, workbook):
    claims = _fact(facts, "table_9a", 2025, "ftbr_claims").value
    before = _fact(facts, "table_9a", 2024, "ftbr_claims").value
    assert (claims, before) == (277_600, 155_400)
    # 79% more claims than in 2024-25, on 28% of residential transactions.
    assert round(100 * (claims / before - 1)) == 79
    residential = _fact(facts, "table_8a", 2025, "transactions").value
    assert round(100 * claims / residential) == 28
    assert _cell(workbook, "Table_9a_(2025-26)", 11, "H") == "28%"
    relieved = _fact(facts, "table_9a", 2025, "ftbr_amount_relieved").value
    assert relieved == 804e6
    assert _fact(facts, "table_9a", 2025, "ftbr_average_amount_relieved").value == 2_900

    # The four quarters of 2025-26: claims to the rounding, amounts exactly.
    def quarterly(measure_id):
        values = [
            f.value
            for f in facts
            if _table(f) == "table_2e"
            and f.period.value in {"2025-Q2", "2025-Q3", "2025-Q4", "2026-Q1"}
            and f.layout.measure_id == measure_id
        ]
        assert len(values) == 4, measure_id
        return sum(values)

    assert quarterly("ftbr_claims") == 277_700
    assert abs(quarterly("ftbr_claims") - claims) <= 4 * 50 + 50
    assert quarterly("ftbr_amount_relieved") == relieved
    # 9d's age bands for all claims, to the rounding.
    by_age = [
        f
        for f in facts
        if _table(f) == "table_9d"
        and f.period.value == 2025
        and "sdlt_ftbr_liability" not in f.filters
    ]
    assert abs(sum(f.value for f in by_age) - claims) <= len(by_age) * 50 + 50


def test_parity_table_7_is_8a_individuals(facts):
    for year, printed_sum in ((2025, 879_600), (2024, 925_200)):
        individuals = _fact(
            facts, "table_8a", year, "transactions", sdlt_buyer_type="individuals"
        )
        ages = [
            f
            for f in facts
            if _table(f) == "table_7"
            and f.period.value == year
            and "sdlt_price_band" not in f.filters
        ]
        assert len(ages) == 15
        assert sum(f.value for f in ages) == printed_sum
        assert abs(printed_sum - individuals.value) <= 15 * 50


def test_the_2024_25_facts_restate_the_previous_edition(facts, previous_facts):
    """Both editions print 2024-25. The values are the same except where the new
    edition rounds: Table 7, which the 2024 to 2025 edition printed unrounded, and
    Table 2e's 2024 Q2 to 2025 Q1, printed as fractional claims before. Table 7 cells
    that round below 50 are now [X] and give no fact."""
    previous = {
        build_semantic_fact_key(f): f
        for f in previous_facts
        if f.period.value == 2024 or _table(f) == "table_2e"
    }
    current = {
        build_semantic_fact_key(f): f
        for f in facts
        if f.period.value == 2024 or _table(f) == "table_2e"
    }
    changed = Counter()
    for key in previous.keys() & current.keys():
        before, after = previous[key], current[key]
        if before.value != after.value:
            changed[_table(before)] += 1
            assert abs(before.value - after.value) <= 50, before.source_record_id
            assert after.value % 100 == 0
    assert changed == {"table_7": 98, "table_2e": 4}
    gone = [previous[key] for key in previous.keys() - current.keys()]
    assert Counter(_table(f) for f in gone) == {"table_7": 6}
    assert all(f.value < 50 for f in gone)
    added = [current[key] for key in current.keys() - previous.keys()]
    assert sorted({f.period.value for f in added}) == [
        "2025-Q2",
        "2025-Q3",
        "2025-Q4",
        "2026-Q1",
    ]


def test_table_2e_quarters_revisions_and_thresholds(facts):
    table_2e = [f for f in facts if _table(f) == "table_2e"]
    quarters = sorted({f.period.value for f in table_2e})
    assert (quarters[0], quarters[-1], len(quarters)) == ("2017-Q4", "2026-Q1", 31)
    assert not {"2020-Q4", "2021-Q1", "2021-Q2"} & set(quarters)
    claims = {
        f.period.value: f for f in table_2e if f.layout.measure_id == "ftbr_claims"
    }
    revised = {
        quarter
        for quarter, fact in claims.items()
        if "[revised]" in fact.period_coverage.source_period_label
    }
    assert revised == REVISED_QUARTERS
    assert all(
        "HMRC marks this quarter revised" in claims[q].measure.concept_evidence_notes
        for q in revised
    )
    notes = {
        quarter: fact.measure.concept_evidence_notes for quarter, fact in claims.items()
    }
    assert "£425,000 and maximum price £625,000" in notes["2025-Q1"]
    for quarter in ("2025-Q2", "2025-Q3", "2025-Q4", "2026-Q1"):
        assert (
            "£300,000 and maximum price £500,000, in force from 1 April 2025"
            in (notes[quarter])
        )


def test_every_fact_keeps_the_gbp_40000_universe(facts):
    for fact in facts:
        threshold = [
            c for c in fact.constraints if c.variable == "sdlt_chargeable_consideration"
        ]
        assert len(threshold) == 1 and threshold[0].value == 40000
