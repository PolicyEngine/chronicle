"""Fidelity tests for the FNS federal cost of school food programs package.

``usda-fns-school-food-program-costs`` reads the annual sheet of FNS's child
nutrition cost workbook (``cncost-11.xlsx``, data as of November 13, 2026).
These tests read the stored workbook directly with openpyxl, not through
Chronicle's parsers, and check every fact against its cell.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from functools import cache
import hashlib
from pathlib import Path

import openpyxl
import pytest
import yaml

from chronicle.bundle import DEFAULT_BUNDLE_SOURCES
from chronicle.source_package import SOURCE_PACKAGE_ALIASES, load_source_package

REPO = Path(__file__).resolve().parents[1]
PACKAGE_ID = "usda-fns-school-food-program-costs"
PACKAGE_PATH = "packages/usda_fns/school_food_program_costs"
DATA = REPO / "db/data/usda_fns/school_food_program_costs"
SHEET = "NSLP SBP SMP Annual Sum FY69-25"
ARTIFACT_YEAR = 2025
# Fiscal years before 1977 ran July to June.
FIRST_OCTOBER_FISCAL_YEAR = 1977
MILLION = 1_000_000
# Measure id -> workbook column; every column is in millions of dollars.
MEASURES = {
    "nslp_cash_payments": "B",
    "sbp_cash_payments": "C",
    "special_milk_cash_payments": "D",
    "cash_payments_total": "E",
    "entitlement_commodity_costs": "F",
    "bonus_commodity_costs": "G",
    "commodity_costs_total": "H",
    "total_federal_cost": "I",
}


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


@cache
def workbook_rows() -> dict[int, dict[str, object]]:
    """Fiscal year -> its row number and {column: value} for every year row."""
    sheet = openpyxl.load_workbook(DATA / "cncost-11.xlsx", data_only=True)[SHEET]
    rows = {}
    for row in sheet.iter_rows(min_row=5):
        label = row[0].value
        if str(label).isdigit():
            rows[int(str(label))] = {
                "row": row[0].row,
                **{cell.column_letter: cell.value for cell in row},
            }
    return rows


@cache
def package_build():
    package = load_source_package(PACKAGE_PATH)
    cells = tuple(package.build_source_cells(ARTIFACT_YEAR))
    facts = tuple(package.build_facts(ARTIFACT_YEAR, cells=list(cells)))
    return package, cells, facts


def _facts() -> dict[tuple[int, str], object]:
    facts = {}
    for fact in package_build()[2]:
        key = (fact.period.value, fact.layout.measure_id)
        assert key not in facts, key
        facts[key] = fact
    return facts


def _scaled(value: int | float) -> int | float:
    product = Decimal(str(value)) * MILLION
    if product == product.to_integral_value():
        return int(product)
    return float(product)


def test_manifest_pins_the_stored_workbook_and_its_r2_copy():
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text("utf-8"))
    entry = manifest["files"][ARTIFACT_YEAR]
    data = (DATA / entry["filename"]).read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()
    assert entry["sha256"] == sha256
    assert entry["size_bytes"] == len(data)
    assert entry["source_url"].endswith("/cncost-11.xlsx")
    assert entry["storage"]["r2"]["key"] == (
        f"raw/usda_fns/{PACKAGE_ID}/{ARTIFACT_YEAR}/{sha256}/cncost-11.xlsx"
    )


def test_every_fact_equals_its_cell_in_dollars():
    rows = workbook_rows()
    for (year, measure_id), fact in _facts().items():
        expected = _scaled(rows[year][MEASURES[measure_id]])
        assert type(fact.value) is type(expected), (year, measure_id)
        assert fact.value == pytest.approx(expected, rel=1e-12, abs=0), (
            year,
            measure_id,
        )


def test_facts_cover_every_october_fiscal_year_cell_once_and_nothing_else():
    """Cells holding ``--`` or nothing, such as early bonus commodities, give none."""
    rows = workbook_rows()
    expected = {
        (year, measure_id)
        for year, row in rows.items()
        if year >= FIRST_OCTOBER_FISCAL_YEAR
        for measure_id, column in MEASURES.items()
        if _is_number(row[column])
    }
    assert set(_facts()) == expected
    skipped = {
        row[column]
        for year, row in rows.items()
        if year >= FIRST_OCTOBER_FISCAL_YEAR
        for column in MEASURES.values()
        if not _is_number(row[column])
    }
    assert skipped and skipped <= {"--", None}
    assert min(rows) < FIRST_OCTOBER_FISCAL_YEAR
    assert max(year for year, _ in expected) == max(rows)


def test_facts_carry_october_to_september_fiscal_years():
    for (year, measure_id), fact in _facts().items():
        assert fact.period.type == "fiscal_year"
        coverage = fact.period_coverage
        assert coverage.basis == "fiscal"
        assert coverage.start_date == date(year - 1, 10, 1).isoformat()
        assert coverage.end_date == date(year, 9, 30).isoformat()
        assert fact.geography.id == "0100000US", (year, measure_id)


def test_cash_commodity_and_federal_totals_add_up():
    facts = _facts()

    def value(year: int, measure_id: str) -> float:
        fact = facts.get((year, measure_id))
        return 0 if fact is None else fact.value

    for year in {year for year, _ in facts}:
        cash = sum(
            value(year, measure_id)
            for measure_id in (
                "nslp_cash_payments",
                "sbp_cash_payments",
                "special_milk_cash_payments",
            )
        )
        assert cash == pytest.approx(value(year, "cash_payments_total"), abs=1), year
        commodities = value(year, "entitlement_commodity_costs") + value(
            year, "bonus_commodity_costs"
        )
        # The published commodity total can differ by one rounded tenth.
        assert abs(commodities - value(year, "commodity_costs_total")) <= (
            MILLION / 10 + 1
        ), year
        assert value(year, "cash_payments_total") + value(
            year, "commodity_costs_total"
        ) == pytest.approx(value(year, "total_federal_cost"), abs=1), year


def test_fiscal_2024_costs_match_the_figures_povcalc_reads():
    """povcalc quotes these to the nearest $0.1 million."""
    facts = _facts()
    assert round(facts[2024, "nslp_cash_payments"].value, -5) == 16_280_100_000
    assert round(facts[2024, "sbp_cash_payments"].value, -5) == 5_755_200_000
    assert round(facts[2024, "commodity_costs_total"].value, -5) == 1_563_300_000


def test_package_joins_the_default_bundle():
    assert SOURCE_PACKAGE_ALIASES[PACKAGE_ID] == Path(
        PACKAGE_PATH.removeprefix("packages/")
    )
    assert PACKAGE_ID in DEFAULT_BUNDLE_SOURCES


def _guarded_addresses() -> list[str]:
    spec = yaml.safe_load(
        (REPO / PACKAGE_PATH / "source_package.yaml").read_text("utf-8")
    )
    addresses = set()
    for record_set in spec["record_sets"]:
        for row in record_set["rows"]:
            addresses.add(f"{row['expected_row_header_column']}{row['row_number']}")
            for guard in row.get("guard_cells", []):
                addresses.add(f"{guard['column']}{guard['row']}")
        for measure in record_set["measures"]:
            addresses.add(f"{measure['column']}{measure['expected_column_header_row']}")
    return sorted(addresses)


def test_selectors_guard_the_title_date_headings_unit_note_and_every_year_label():
    year_rows = [
        row["row"]
        for year, row in workbook_rows().items()
        if year >= FIRST_OCTOBER_FISCAL_YEAR
    ]
    assert _guarded_addresses() == sorted(
        ["A1", "A2", "B7", "A66"]
        + [f"{column}4" for column in MEASURES.values()]
        + [f"A{row}" for row in year_rows]
    )


@pytest.mark.parametrize("address", _guarded_addresses())
def test_every_guarded_cell_rejects_layout_drift(address):
    package, cells, _ = package_build()
    mutated = [
        replace(cell, raw_value="shifted", display_value="shifted")
        if cell.sheet_name == SHEET and cell.address == address
        else cell
        for cell in cells
    ]
    assert mutated != list(cells)
    with pytest.raises(ValueError):
        package.build_facts(ARTIFACT_YEAR, cells=mutated)
