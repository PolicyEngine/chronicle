"""Check FNS school meal facts against the four stored publisher workbooks."""

from __future__ import annotations

from calendar import monthrange
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from functools import cache
from hashlib import sha256
from pathlib import Path

import openpyxl
import pytest
import yaml

from chronicle.source_package import load_source_package
from chronicle.sources.cells import build_source_cell_key

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "db/data/usda_fns"
TABLES = {
    "nslp_national_monthly": (
        "36slmonthly-11.xlsx",
        "NSLP National Monthly Data",
        2026,
    ),
    "sbp_national_monthly": ("35sbmonthly-11.xlsx", "SBP National-Monthly Data", 2026),
    "nslp_state_cash_payments": ("06slcash-11.xlsx", "NSLP Cash Payments", 2025),
    "sbp_state_cash_payments": ("10sbcash-11.xlsx", "SBP Cash Payments", 2025),
}
NATIONAL_MEASURES = {
    "nslp": {
        "B": ("total_participation", "count"),
        "C": ("total_lunches_served", "count"),
        "D": ("percent_free", "percent"),
        "E": ("percent_reduced_price", "percent"),
        "F": ("snacks_served", "count"),
        "G": ("nslp_cash_payments", "usd"),
        "H": ("total_commodity_costs", "usd"),
    },
    "sbp": {
        "B": ("total_participation", "count"),
        "C": ("free_breakfasts", "count"),
        "D": ("reduced_price_breakfasts", "count"),
        "E": ("total_breakfasts", "count"),
        "F": ("percent_free", "percent"),
        "G": ("percent_reduced_price", "percent"),
        "H": ("sbp_cash_payments", "usd"),
    },
}
SCOPE_IDS = {
    "Dept. of Defense": "usda_fns:dod",
    "DOD Marines": "usda_fns:dod_marines",
    "DOD Navy": "usda_fns:dod_navy",
    "DOD Germany": "usda_fns:dod_germany",
    "  TOTAL": "usda_fns:all_areas",
}
TERRITORY_IDS = {
    "American Samoa": "0400000US60",
    "Guam": "0400000US66",
    "Commonwealth of Northern Mariana Islands": "0400000US69",
    "Puerto Rico": "0400000US72",
    "Virgin Islands": "0400000US78",
}
STATE_TEMPLATE = REPO / "packages/ssa/ssi_table_7b7_2024/source_package.yaml"


def _is_number(value):
    return isinstance(value, int | float) and not isinstance(value, bool)


@cache
def _sheet(slug):
    filename, sheet_name, _ = TABLES[slug]
    with (DATA / slug / filename).open("rb") as workbook_file:
        workbook = openpyxl.load_workbook(workbook_file, data_only=True)
    return workbook[sheet_name]


@cache
def _build(slug):
    alias = f"usda-fns-{slug.replace('_', '-')}"
    year = TABLES[slug][2] if slug in TABLES else 2025
    package = load_source_package(alias)
    cells = package.build_source_cells(year)
    return package, cells, package.build_facts(year, cells=cells)


def _assert_cell_value(fact, cell, unit, cells_by_key):
    source_cell = cells_by_key[fact.source_cell_keys[0]]
    assert (source_cell.sheet_name, source_cell.address) == (
        cell.parent.title,
        cell.coordinate,
    )
    assert source_cell.raw_value == cell.value
    assert fact.measure.unit == unit
    assert cell.number_format == ("0.0%" if unit == "percent" else "#,##0")
    if unit == "percent":
        percent = float(Decimal(str(cell.value)) * 100)
        assert fact.value == pytest.approx(percent, rel=1e-15, abs=0)
    else:
        assert fact.value == cell.value


def _assert_period(fact):
    period = fact.period
    coverage = fact.period_coverage
    if period.type == "fiscal_year":
        year = period.value
        assert coverage.basis == "fiscal"
        assert coverage.start_date == f"{year - 1}-10-01"
        assert coverage.end_date == f"{year}-09-30"
    else:
        assert period.type == "month"
        year, month = map(int, period.value.split("-"))
        assert coverage.basis == "calendar"
        assert coverage.start_date == f"{period.value}-01"
        assert coverage.end_date == f"{period.value}-{monthrange(year, month)[1]}"


def _national_rows(sheet):
    """Read period labels from the workbook's two sections."""
    rows = {}
    section = None
    for (cell,) in sheet.iter_rows(min_col=1, max_col=1):
        label = cell.value
        if label in {"ANNUAL SUMMARY", "MONTHLY DATA"}:
            section = label
        elif section == "ANNUAL SUMMARY" and label and label.startswith("FY "):
            key = ("fiscal_year", int(label.split()[1]))
            assert key not in rows
            rows[key] = cell.row
        elif section == "MONTHLY DATA" and isinstance(label, str) and len(label) == 8:
            month = datetime.strptime(label, "%b %Y").strftime("%Y-%m")
            key = ("month", month)
            assert key not in rows
            rows[key] = cell.row
    return rows


@pytest.mark.parametrize("program", ("nslp", "sbp"))
def test_national_facts_match_every_labelled_numeric_cell(program):
    slug = f"{program}_national_monthly"
    _, cells, facts = _build(slug)
    by_cell_key = {build_source_cell_key(cell): cell for cell in cells}
    sheet = _sheet(slug)
    rows = _national_rows(sheet)
    assert set(rows) == {
        *(("fiscal_year", year) for year in range(2022, 2026)),
        *(
            ("month", f"{year}-{month:02}")
            for year in range(2022, 2027)
            for month in range(1, 13)
            if (2022, 10) <= (year, month) <= (2026, 8)
        ),
    }
    measures = NATIONAL_MEASURES[program]
    expected = {}
    for period, row in rows.items():
        for column, (measure_id, unit) in measures.items():
            cell = sheet[f"{column}{row}"]
            if _is_number(cell.value):
                expected[(*period, measure_id)] = (cell, unit)
            else:
                assert cell.value in {None, "--"}
    for fact in facts:
        assert (fact.geography.level, fact.geography.id, fact.geography.name) == (
            "country",
            "0100000US",
            "United States",
        )
        key = (fact.period.type, fact.period.value, fact.layout.measure_id)
        cell, unit = expected.pop(key)
        _assert_cell_value(fact, cell, unit, by_cell_key)
        _assert_period(fact)
        assert fact.period_coverage.source_period_label == sheet[f"A{cell.row}"].value
        annual_participation = (
            key[0] == "fiscal_year" and key[2] == "total_participation"
        )
        aggregation = "share" if unit == "percent" else "sum"
        assert fact.aggregation.method == (
            "mean" if annual_participation else aggregation
        )
    assert not expected
    if program == "nslp":
        assert sheet["I4"].value is None and sheet["J4"].value is None
        assert any(_is_number(sheet[f"I{row}"].value) for row in rows.values())
        assert any(_is_number(sheet[f"J{row}"].value) for row in rows.values())


@cache
def _fips_by_state_name():
    reference = yaml.safe_load(STATE_TEMPLATE.read_text("utf-8"))
    return {
        row["geography_name"]: row["geography_id"]
        for row in reference["record_sets"][0]["rows"]
        if row.get("geography_level") == "state"
    }


@pytest.mark.parametrize("program", ("nslp", "sbp"))
def test_state_facts_match_every_published_cash_cell(program):
    slug = f"{program}_state_cash_payments"
    _, cells, facts = _build(slug)
    by_cell_key = {build_source_cell_key(cell): cell for cell in cells}
    sheet = _sheet(slug)
    jurisdiction_ids = _fips_by_state_name() | TERRITORY_IDS
    areas = jurisdiction_ids | SCOPE_IDS
    expected = {}
    omissions = set()
    area_labels = set()
    for row in range(5, 66):
        label = sheet[f"A{row}"].value
        area_labels.add(label)
        for column in "BCDEF":
            year = int(sheet[f"{column}3"].value.removeprefix("FY "))
            cell = sheet[f"{column}{row}"]
            if _is_number(cell.value):
                key = (year, areas[label])
                assert key not in expected
                expected[key] = (cell, label)
            else:
                assert cell.value == "--"
                omissions.add(cell.coordinate)
    assert len(_fips_by_state_name()) == 51
    assert area_labels == set(areas)
    missing = {f"{column}{row}" for column in "BCDEF" for row in (7, 60, 64)}
    if program == "sbp":
        missing.update({"D62", "E62", "F62"})
        assert sheet["B62"].value == sheet["C62"].value == 0
    assert omissions == missing
    for fact in facts:
        assert fact.period.type == "fiscal_year"
        assert fact.layout.measure_id == f"{program}_cash_payments"
        cell, label = expected.pop((fact.period.value, fact.geography.id))
        if label in jurisdiction_ids:
            assert fact.geography.level == "state"
            assert fact.geography.name == label
        else:
            assert fact.geography.level == "statistical_scope"
        _assert_cell_value(fact, cell, "usd", by_cell_key)
        _assert_period(fact)
        assert fact.period_coverage.source_period_label == (
            sheet[f"{cell.column_letter}3"].value
        )
    assert not expected


@pytest.mark.parametrize("slug", TABLES)
def test_fact_coverage_preserves_publisher_qualifications(slug):
    for fact in _build(slug)[2]:
        period = fact.period
        notes = fact.period_coverage.notes.lower()
        assert "per-meal" in notes
        assert "all data are subject to revision" in notes
        if slug.endswith("_national_monthly"):
            annual = period.type == "fiscal_year"
            assert ("nine-month average" in notes) is annual
            assert ("seamless summer option" in notes) == (period.value == 2022)
            preliminary = period.type == "month" and period.value >= "2025-10"
            assert ("fy 2026 data are preliminary" in notes) is preliminary
        else:
            assert "administrative costs" in notes
            assert "schools overseas" in notes
            scope = "total covers states, dc, territories and department of defense"
            assert scope in notes
            assert ("seamless summer option" in notes) == (period.value in (2021, 2022))
            assert ("fy 2025 data are preliminary" in notes) == (period.value == 2025)
            assert ("costs of snacks" in notes) == slug.startswith("nslp_")


@pytest.mark.parametrize(
    ("program", "published_cents"),
    (("nslp", "16280066093.67"), ("sbp", "5755159583.02")),
)
def test_fiscal_2024_cash_payments_agree_across_all_three_packages(
    program, published_cents
):
    sources = {
        f"{program}_national_monthly": "0100000US",
        f"{program}_state_cash_payments": "usda_fns:all_areas",
        "school_food_program_costs": "0100000US",
    }
    for slug, geography in sources.items():
        (fact,) = [
            fact
            for fact in _build(slug)[2]
            if fact.period.type == "fiscal_year"
            and fact.period.value == 2024
            and fact.geography.id == geography
            and fact.layout.measure_id == f"{program}_cash_payments"
        ]
        # The source files differ at the binary float tail after dollars scaling.
        assert Decimal(str(fact.value)).quantize(Decimal("0.01")) == Decimal(
            published_cents
        ), slug


@pytest.mark.parametrize("slug", TABLES)
def test_manifest_keeps_the_stored_bytes_and_both_publisher_hosts(slug):
    filename, _, year = TABLES[slug]
    manifest = yaml.safe_load((DATA / slug / "manifest.yaml").read_text("utf-8"))
    entry = manifest["files"][year]
    raw = (DATA / slug / filename).read_bytes()
    assert entry["filename"] == filename
    assert entry["sha256"] == sha256(raw).hexdigest()
    assert entry["size_bytes"] == len(raw)
    path = f"/sites/default/files/resource-files/{filename}"
    assert entry["source_url"] == f"https://www.fna.usda.gov{path}"
    assert set(entry["source_urls"]) == {
        f"https://www.fns.usda.gov{path}",
        entry["source_url"],
    }


@pytest.mark.parametrize(
    ("slug", "addresses"),
    (
        (
            "nslp_national_monthly",
            "A1 A2 A4 B4 C4 D4 E4 F4 G4 H4 A6 A7 A11 A12 A13 A64 A65 A66",
        ),
        (
            "sbp_national_monthly",
            "A1 A2 A3 B3 C3 D3 E3 F3 G3 H3 A4 A5 A9 A10 A11 A62 A63 A64",
        ),
        (
            "nslp_state_cash_payments",
            "A1 A2 A3 B3 C3 D3 E3 F3 F4 A5 B7 A14 A61 A65 A66 A67 A68",
        ),
        (
            "sbp_state_cash_payments",
            "A1 A2 A3 B3 C3 D3 E3 F3 F4 A5 A17 D62 A63 A65 A66 A67 A68",
        ),
    ),
)
def test_publisher_guards_reject_changed_cells(slug, addresses):
    _, sheet, year = TABLES[slug]
    package, cells, _ = _build(slug)
    for address in addresses.split():
        mutated = [
            replace(cell, raw_value="shifted", display_value="shifted")
            if cell.sheet_name == sheet and cell.address == address
            else cell
            for cell in cells
        ]
        assert mutated != cells, address
        with pytest.raises(ValueError, match="got 'shifted'"):
            package.build_facts(year, cells=mutated)
