"""Check Census poverty threshold facts against their stored publisher cells."""

import hashlib
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest
import yaml
from openpyxl import load_workbook

from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.source_package import load_source_package
from chronicle.sources.cells import build_source_cell_key
from chronicle.sources.census_poverty_threshold_packages import (
    build_census_poverty_thresholds_package,
)

DATA = Path(__file__).resolve().parents[1] / "db/data/census/poverty_thresholds"
YEARS = range(2018, 2026)
BUILD_YEAR = 2023
SHEET = "Sheet1"
FAMILY_SIZE = "us_poverty_thresholds.family_size"
HOUSEHOLDER_AGE = "us_poverty_thresholds.householder_age"
RELATED_CHILDREN = "us_poverty_thresholds.related_children_under_18"
ROWS = {
    8: ("one_person", None),
    9: ("one_person", "under_65"),
    10: ("one_person", "65_and_over"),
    12: ("two_people", None),
    13: ("two_people", "under_65"),
    14: ("two_people", "65_and_over"),
    16: ("three_people", None),
    17: ("four_people", None),
    18: ("five_people", None),
    19: ("six_people", None),
    20: ("seven_people", None),
    21: ("eight_people", None),
    22: ("nine_people_or_more", None),
}
CHILD_COLUMNS = {
    "C": "none",
    "D": "one",
    "E": "two",
    "F": "three",
    "G": "four",
    "H": "five",
    "I": "six",
    "J": "seven",
    "K": "eight_or_more",
}
GUARDED_ADDRESSES = (
    "A1",
    "A2",
    "A3",
    "A5",
    "B5",
    "C5",
    "A23",
    "A24",
    *(f"{column}6" for column in CHILD_COLUMNS),
    *(f"A{row}" for row in ROWS),
)


def _alias(year):
    return f"census-poverty-thresholds-{year}"


def _workbook_path(year):
    return DATA / f"thresh{year % 100:02d}.xlsx"


@cache
def _workbook_values(year):
    workbook = load_workbook(_workbook_path(year), data_only=True)
    try:
        return {
            cell.coordinate: cell.value for row in workbook[SHEET].rows for cell in row
        }
    finally:
        workbook.close()


@cache
def _build(year):
    package = load_source_package(_alias(year))
    cells = package.build_source_cells(BUILD_YEAR)
    return package, cells, package.build_facts(BUILD_YEAR, cells=cells)


def _expected_dimensions(address):
    column, row = address[0], int(address[1:])
    size, age = ROWS[row]
    dimensions = {FAMILY_SIZE: size}
    if age is not None:
        dimensions[HOUSEHOLDER_AGE] = age
    if column in CHILD_COLUMNS:
        dimensions[RELATED_CHILDREN] = CHILD_COLUMNS[column]
    return dimensions


def test_manifest_pins_each_publisher_workbook():
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))
    assert set(manifest["files"]) == set(YEARS)
    for year, entry in manifest["files"].items():
        path = _workbook_path(year)
        publisher_bytes = path.read_bytes()
        assert entry["filename"] == path.name
        assert entry["source_url"].endswith(f"/{path.name}")
        assert entry["size_bytes"] == len(publisher_bytes)
        assert entry["sha256"] == hashlib.sha256(publisher_bytes).hexdigest()


@pytest.mark.parametrize("year", YEARS)
def test_every_fact_matches_its_published_cell_and_blank_cells_have_no_fact(year):
    workbook_values = _workbook_values(year)
    table_cells = {
        f"{column}{row}": workbook_values[f"{column}{row}"]
        for row in ROWS
        for column in ("B", *CHILD_COLUMNS)
    }
    published = {
        address: value for address, value in table_cells.items() if value is not None
    }
    assert all(type(value) is int for value in published.values())
    assert len(published) == 61
    assert sum(address.startswith("B") for address in published) == 13
    assert {
        address for address, value in workbook_values.items() if type(value) is int
    } == published.keys()

    _, cells, facts = _build(year)
    cells_by_key = {build_source_cell_key(cell): cell for cell in cells}
    seen = set()
    for fact in facts:
        value_cell, *guards = (cells_by_key[key] for key in fact.source_cell_keys)
        address = value_cell.address
        assert value_cell.sheet_name == SHEET
        assert address not in seen
        assert type(fact.value) is int
        assert fact.value == value_cell.raw_value == published[address], (year, address)
        assert all(guard.address in GUARDED_ADDRESSES for guard in guards)
        assert fact.layout.measure_id == (
            "weighted_average_annual_threshold"
            if address.startswith("B")
            else "annual_threshold"
        )
        assert fact.filters == _expected_dimensions(address), (year, address)
        assert (
            fact.filters[fact.layout.groupby_dimension] == fact.layout.groupby_value_id
        )
        seen.add(address)
    assert seen == published.keys()


@pytest.mark.parametrize("year", YEARS)
def test_facts_keep_the_publisher_reference_year_and_national_annual_dollars(year):
    package, _, facts = _build(year)
    assert package.artifact.artifact_year == year
    asec_year = year + 1
    assert f"the {asec_year} Current Population Survey" in _workbook_values(year)["A24"]
    for fact in facts:
        assert (fact.period.type, fact.period.value) == ("calendar_year", year)
        coverage = fact.period_coverage
        if fact.layout.measure_id == "weighted_average_annual_threshold":
            assert coverage is not None
            assert coverage.start_date == f"{year}-01-01"
            assert coverage.end_date == f"{year}-12-31"
            assert coverage.basis == "calendar"
            assert coverage.source_period_label == (
                f"{year} poverty thresholds; weighted averages from the {asec_year} CPS ASEC"
            )
        else:
            assert coverage is None
        assert (fact.geography.level, fact.geography.id, fact.geography.name) == (
            "country",
            "0100000US",
            "United States",
        )
        assert fact.measure.unit == "usd"
        assert "annual" in fact.layout.measure_label.lower()
        assert fact.source.source_file == _workbook_path(year).name
        assert fact.source.url.endswith(f"/{_workbook_path(year).name}")


@pytest.mark.parametrize("year", YEARS)
def test_consumer_contract_requires_only_raw_publication(year):
    _, _, facts = _build(year)
    report = validate_consumer_fact_contract(facts)
    issues = {(issue.code, issue.field) for issue in report.errors}
    if facts[0].source.raw_r2_uri:
        assert not issues
    else:
        assert issues == {("missing_contract_provenance", "source.raw_r2_uri")}


@pytest.mark.parametrize("year", YEARS)
def test_selectors_guard_the_literal_table_and_footnote_text(year):
    package, _, _ = _build(year)
    workbook_values = _workbook_values(year)
    guarded_addresses = set()
    for spec in package.build_source_record_specs(BUILD_YEAR):
        selector = spec.selector
        guards = (
            (selector.expected_row_header_address, selector.expected_row_header),
            (selector.expected_column_header_address, selector.expected_column_header),
            *((guard.address, guard.expected_value) for guard in selector.guard_cells),
        )
        for address, expected in guards:
            if address is not None:
                assert expected == workbook_values[address], (year, address)
                guarded_addresses.add(address)
    assert set(GUARDED_ADDRESSES) <= guarded_addresses


@pytest.mark.parametrize("address", GUARDED_ADDRESSES)
def test_changed_guard_cell_stops_fact_build(address):
    package, cells, _ = _build(2025)
    changed = [
        replace(cell, raw_value="changed", display_value="changed")
        if cell.sheet_name == SHEET and cell.address == address
        else cell
        for cell in cells
    ]
    with pytest.raises(ValueError, match="changed"):
        package.build_facts(BUILD_YEAR, cells=changed)


@pytest.mark.parametrize(
    ("address", "value"),
    (
        ("A2", "changed"),
        ("A3", "changed"),
        ("C6", "changed"),
        ("A9", "changed"),
        ("A23", "changed"),
        ("A24", "changed"),
        ("D9", 1),
        ("C9", "Z"),
    ),
)
def test_generator_rejects_a_workbook_with_invalid_cells(tmp_path, address, value):
    year = 2025
    data = tmp_path / "db/data/census/poverty_thresholds"
    data.mkdir(parents=True)
    source_path = _workbook_path(year)
    target_path = data / source_path.name
    workbook = load_workbook(source_path)
    try:
        workbook[SHEET][address] = value
        workbook.save(target_path)
    finally:
        workbook.close()

    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))
    content = target_path.read_bytes()
    manifest["files"][year].update(
        sha256=hashlib.sha256(content).hexdigest(), size_bytes=len(content)
    )
    (data / "manifest.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match=address):
        build_census_poverty_thresholds_package(tmp_path, year=year)
