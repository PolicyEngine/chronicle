"""Fidelity tests for the FNS WIC program participation and costs package.

``usda-fns-wic-program-participation-costs`` reads the annual sheet of FNS's
WIC summary workbook (``wisummary-11.xlsx``, data as of November 13, 2026).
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
import shutil

import openpyxl
import pytest
import yaml

from chronicle.bundle import DEFAULT_BUNDLE_SOURCES
from chronicle.source_package import SOURCE_PACKAGE_ALIASES, load_source_package
from chronicle.sources.us_poverty_gap_packages import (
    WIC_RESOURCE_DIRECTORY,
    build_usda_fns_wic_package,
)

REPO = Path(__file__).resolve().parents[1]
PACKAGE_ID = "usda-fns-wic-program-participation-costs"
PACKAGE_PATH = "packages/usda_fns/wic_program_participation_costs"
DATA = REPO / "db/data/usda_fns/wic_program_participation_costs"
SHEET = "Annual Participation and costs"
ARTIFACT_YEAR = 2025
# Fiscal years before 1977 ran July to June, and FY1974 averages six months.
FIRST_OCTOBER_FISCAL_YEAR = 1977
# Measure id -> (workbook column, unit scale).
MEASURES = {
    "average_monthly_participation": ("B", 1_000),
    "food_costs": ("C", 1_000_000),
    "nsa_costs": ("D", 1_000_000),
    "total_costs": ("E", 1_000_000),
    "average_monthly_food_cost_per_person": ("F", 1),
}


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


@cache
def workbook_rows() -> dict[int, dict[str, object]]:
    """Fiscal year -> its row number and {column: value} for every year row."""
    sheet = openpyxl.load_workbook(DATA / "wisummary-11.xlsx", data_only=True)[SHEET]
    rows = {}
    for row in sheet.iter_rows(min_row=4):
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


def _scaled(value: int | float, scale: int) -> int | float:
    product = Decimal(str(value)) * scale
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
    assert entry["source_url"].endswith("/wisummary-11.xlsx")
    assert entry["storage"]["r2"]["key"] == (
        f"raw/usda_fns/{PACKAGE_ID}/{ARTIFACT_YEAR}/{sha256}/wisummary-11.xlsx"
    )


def test_every_fact_equals_its_cell_times_the_unit_scale():
    rows = workbook_rows()
    for (year, measure_id), fact in _facts().items():
        column, scale = MEASURES[measure_id]
        expected = _scaled(rows[year][column], scale)
        assert type(fact.value) is type(expected), (year, measure_id)
        assert fact.value == pytest.approx(expected, rel=1e-12, abs=0), (
            year,
            measure_id,
        )


def test_facts_cover_every_october_fiscal_year_cell_once_and_nothing_else():
    rows = workbook_rows()
    expected = {
        (year, measure_id)
        for year, row in rows.items()
        if year >= FIRST_OCTOBER_FISCAL_YEAR
        for measure_id, (column, _) in MEASURES.items()
        if _is_number(row[column])
    }
    assert set(_facts()) == expected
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


def test_costs_and_participation_agree_within_the_published_rounding():
    """Total costs add food, NSA and other funds; food cost per person ties out."""
    facts = _facts()
    years = {year for year, _ in facts}
    for year in years:
        food = facts[year, "food_costs"].value
        nsa = facts[year, "nsa_costs"].value
        total = facts[year, "total_costs"].value
        assert total >= food + nsa - 50_000, year
        per_person = facts[year, "average_monthly_food_cost_per_person"].value
        participants = facts[year, "average_monthly_participation"].value
        assert per_person * participants * 12 == pytest.approx(food, rel=1e-3), year


def test_fiscal_2024_costs_match_the_figures_povcalc_reads():
    facts = _facts()
    assert facts[2024, "food_costs"].value == 4_912_700_000
    assert facts[2024, "nsa_costs"].value == 2_264_800_000
    assert facts[2024, "total_costs"].value == 7_340_300_000


def test_coverage_notes_follow_each_record_set_and_the_fns_footnotes():
    sheet = openpyxl.load_workbook(DATA / "wisummary-11.xlsx", data_only=True)[SHEET]
    footnotes = [
        cell.value
        for (cell,) in sheet.iter_rows(min_col=1, max_col=1)
        if isinstance(cell.value, str) and cell.value.startswith("1]")
    ]
    assert len(footnotes) == 1
    assert "program evaluation" in footnotes[0]
    assert "Farmers' Market Nutrition Program" in footnotes[0]
    costs = {"food_costs", "nsa_costs", "total_costs"}
    for (year, measure_id), fact in _facts().items():
        note = fact.period_coverage.notes
        is_cost = measure_id in costs
        assert ("twelve monthly counts" in note) != is_cost, (year, measure_id)
        assert ("Farmers' Market Nutrition Program" in note) == is_cost
        assert ("promotion of breastfeeding" in note) == is_cost
        assert ("preliminary" in note) == (year == 2025), (year, measure_id)


def _workbook_copy(root: Path) -> Path:
    target = root / "db" / WIC_RESOURCE_DIRECTORY
    target.mkdir(parents=True)
    for name in ("manifest.yaml", "wisummary-11.xlsx"):
        shutil.copy2(DATA / name, target / name)
    return target / "wisummary-11.xlsx"


def _set_cell(path: Path, address: str, value: object) -> None:
    workbook = openpyxl.load_workbook(path)
    workbook[SHEET][address] = value
    workbook.save(path)


def test_generator_builds_from_an_unchanged_copy(tmp_path):
    _workbook_copy(tmp_path)
    package = build_usda_fns_wic_package(tmp_path)
    assert len(package["record_sets"]) == 2 * len(range(1977, 2026))


@pytest.mark.parametrize(
    ("address", "heading", "measure_id"),
    [
        ("B3", "Total Participation* (Millions)", "average_monthly_participation"),
        ("B3", "Child Participation (Thousands)", "average_monthly_participation"),
        ("D3", "NSA Costs (Millions of Cents)", "nsa_costs"),
        ("E3", "Total Costs 1] (Thousands of Dollars)", "total_costs"),
    ],
)
def test_generator_rejects_a_relabelled_or_rescaled_heading(
    tmp_path, address, heading, measure_id
):
    _set_cell(_workbook_copy(tmp_path), address, heading)
    with pytest.raises(ValueError, match=measure_id):
        build_usda_fns_wic_package(tmp_path)


@pytest.mark.parametrize("row", [56, 57, 58, 59])
def test_generator_rejects_a_changed_footnote(tmp_path, row):
    path = _workbook_copy(tmp_path)
    sheet = openpyxl.load_workbook(path)[SHEET]
    _set_cell(path, f"A{row}", f"{sheet[f'A{row}'].value} Revised.")
    with pytest.raises(ValueError, match="not found exactly once"):
        build_usda_fns_wic_package(tmp_path)


def test_generator_rejects_text_in_a_value_cell(tmp_path):
    address = f"B{workbook_rows()[1980]['row']}"
    _set_cell(_workbook_copy(tmp_path), address, "848")
    with pytest.raises(ValueError, match="not a number"):
        build_usda_fns_wic_package(tmp_path)


def test_generator_rejects_a_lost_final_year(tmp_path):
    address = f"A{workbook_rows()[2025]['row']}"
    _set_cell(_workbook_copy(tmp_path), address, "FY 2025")
    with pytest.raises(ValueError, match="do not run 1977 to 2025"):
        build_usda_fns_wic_package(tmp_path)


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


def test_selectors_guard_the_title_date_headings_note_and_every_year_label():
    rows = workbook_rows()
    year_rows = [
        row["row"] for year, row in rows.items() if year >= FIRST_OCTOBER_FISCAL_YEAR
    ]
    assert _guarded_addresses() == sorted(
        ["A1", "A2", "B3", "C3", "D3", "E3", "F3", "A56", "A57", "A58", "A59"]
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
