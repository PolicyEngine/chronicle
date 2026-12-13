"""Fidelity tests for HUD's Picture of Subsidized Households 2024, U.S. totals.

``hud-picture-subsidized-households-2024-us`` reads the one sheet of HUD's
U.S.-level Picture workbook (``US_2024_2020census.xlsx``): one row per program
at summary level 1, with variables named in row 1 and HUD's missing-value
codes (-1 missing, -4 suppressed, -5 non-reporting) in cells without data.
These tests read the stored workbook directly with openpyxl, not through
Chronicle's parsers, and check every fact against its cell.
"""

from __future__ import annotations

from dataclasses import replace
from functools import cache
import hashlib
from pathlib import Path
import shutil
from datetime import datetime

import openpyxl
import pytest
import yaml

from chronicle.bundle import DEFAULT_BUNDLE_SOURCES
from chronicle.source_package import SOURCE_PACKAGE_ALIASES, load_source_package
from chronicle.sources.us_poverty_gap_packages import (
    HUD_PSH_RESOURCE_DIRECTORY,
    build_hud_picture_subsidized_households_package,
)

REPO = Path(__file__).resolve().parents[1]
PACKAGE_ID = "hud-picture-subsidized-households-2024-us"
PACKAGE_PATH = "packages/hud/picture_subsidized_households_2024_us"
DATA = REPO / "db" / HUD_PSH_RESOURCE_DIRECTORY
WORKBOOK = "US_2024_2020census.xlsx"
SHEET = "USTotal_Extract31DEC2024"
YEAR = 2024
PROGRAM_DIMENSION = "us_housing_assistance.hud_program"
MISSING_VALUE_CODES = {-1, -4, -5}
# Program code -> value id, from the "program" variable of the data dictionary.
PROGRAMS = {
    1: "all_hud_programs",
    2: "public_housing",
    3: "housing_choice_vouchers",
    4: "moderate_rehabilitation",
    5: "project_based_section_8",
    6: "rent_supplement_rap",
    7: "section_236_bmir",
    8: "section_202_prac",
    9: "section_811_prac",
}
# Measure id -> (Picture variable, unit, aggregation).
MEASURES = {
    "subsidized_units_available": ("total_units", "count", "sum"),
    "occupied_share_of_units_available": ("pct_occupied", "percent", "share"),
    "average_hud_expenditure_per_occupied_unit_month": (
        "spending_per_month",
        "usd_per_month",
        "mean",
    ),
    "households_reported": ("number_reported", "count", "sum"),
    "average_household_rent_contribution_per_month": (
        "rent_per_month",
        "usd_per_month",
        "mean",
    ),
    "average_household_income_per_year": ("hh_income", "usd", "mean"),
    "people_total": ("people_total", "count", "sum"),
}


@cache
def workbook_rows() -> dict[str, dict[str, object]]:
    """Program value id -> {variable name: value} for every program row."""
    sheet = openpyxl.load_workbook(DATA / WORKBOOK, data_only=True)[SHEET]
    header = [cell.value for cell in sheet[1]]
    rows = {}
    for row in sheet.iter_rows(min_row=2):
        values = dict(zip(header, (cell.value for cell in row), strict=True))
        if values["program"] is None:
            continue
        value_id = PROGRAMS[values["program"]]
        assert value_id not in rows, value_id
        rows[value_id] = {"row": row[0].row, **values}
    return rows


@cache
def header_columns() -> dict[str, str]:
    sheet = openpyxl.load_workbook(DATA / WORKBOOK, data_only=True)[SHEET]
    return {cell.value: cell.column_letter for cell in sheet[1]}


@cache
def package_build():
    package = load_source_package(PACKAGE_PATH)
    cells = tuple(package.build_source_cells(YEAR))
    facts = tuple(package.build_facts(YEAR, cells=list(cells)))
    return package, cells, facts


def _facts() -> dict[tuple[str, str], object]:
    facts = {}
    for fact in package_build()[2]:
        key = (fact.layout.groupby_value_id, fact.layout.measure_id)
        assert key not in facts, key
        facts[key] = fact
    return facts


def test_manifest_pins_the_workbook_the_dictionary_and_their_r2_copies():
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text("utf-8"))
    assert set(manifest["files"]) == {YEAR, "data_dictionary"}
    for key, entry in manifest["files"].items():
        data = (DATA / entry["filename"]).read_bytes()
        sha256 = hashlib.sha256(data).hexdigest()
        assert entry["sha256"] == sha256, key
        assert entry["size_bytes"] == len(data), key
        assert entry["source_url"].startswith(
            "https://www.huduser.gov/portal/datasets/pictures/"
        )
        assert entry["storage"]["r2"]["key"] == (
            f"raw/hud/{PACKAGE_ID}/{key}/{sha256}/{entry['filename']}"
        )
    assert manifest["files"][YEAR]["filename"] == WORKBOOK


def test_every_program_row_is_a_us_total_at_summary_level_one():
    rows = workbook_rows()
    assert 1 in {row["program"] for row in rows.values()}
    for value_id, row in rows.items():
        assert row["gsl"] == "U.S. Total", value_id
        assert row["sumlevel"] == 1, value_id


def test_every_fact_equals_its_cell_unscaled():
    rows = workbook_rows()
    for (value_id, measure_id), fact in _facts().items():
        variable, unit, aggregation = MEASURES[measure_id]
        cell = rows[value_id][variable]
        assert fact.value == cell, (value_id, measure_id)
        assert type(fact.value) is type(cell)
        assert fact.measure.unit == unit
        assert fact.aggregation.method == aggregation


def test_facts_cover_every_reported_cell_once_and_no_missing_code():
    rows = workbook_rows()
    expected = set()
    missing = set()
    for value_id, row in rows.items():
        for measure_id, (variable, _, _) in MEASURES.items():
            value = row[variable]
            assert isinstance(value, int), (value_id, variable)
            if value in MISSING_VALUE_CODES:
                missing.add((value_id, measure_id))
            else:
                assert value >= 0, (value_id, variable)
                expected.add((value_id, measure_id))
    assert set(_facts()) == expected
    # S236/BMIR reports -1 for its occupied share and spending: no fact, rather
    # than a negative one.
    assert {
        ("section_236_bmir", "occupied_share_of_units_available"),
        ("section_236_bmir", "average_hud_expenditure_per_occupied_unit_month"),
    } <= missing
    assert all(fact.value >= 0 for fact in _facts().values())


def test_program_rows_add_up_to_the_summary_row():
    """Households and people add up; HUD's unit total is one short of its parts."""
    facts = _facts()
    programs = [
        value_id for value_id in workbook_rows() if value_id != "all_hud_programs"
    ]

    def program_sum(measure_id: str) -> int:
        return sum(facts[value_id, measure_id].value for value_id in programs)

    for measure_id in ("households_reported", "people_total"):
        assert facts["all_hud_programs", measure_id].value == program_sum(measure_id)
    # The published file has this one-unit gap; a later release that closes it
    # should be noticed, not silently absorbed.
    assert (
        program_sum("subsidized_units_available")
        - facts["all_hud_programs", "subsidized_units_available"].value
        == 1
    )


def test_summary_spending_averages_programs_over_occupied_units():
    """HUD divides spending by occupied units, so occupied units weight it."""
    facts = _facts()
    occupied = {}
    for value_id in workbook_rows():
        if value_id == "all_hud_programs":
            continue
        share = facts.get((value_id, "occupied_share_of_units_available"))
        spending = facts.get(
            (value_id, "average_hud_expenditure_per_occupied_unit_month")
        )
        if share is None or spending is None:
            continue
        units = facts[value_id, "subsidized_units_available"].value
        occupied[value_id] = (units * share.value / 100, units, spending.value)
    by_occupied = sum(o * s for o, _, s in occupied.values()) / sum(
        o for o, _, _ in occupied.values()
    )
    by_units = sum(u * s for _, u, s in occupied.values()) / sum(
        u for _, u, _ in occupied.values()
    )
    summary = facts[
        "all_hud_programs", "average_hud_expenditure_per_occupied_unit_month"
    ].value
    # Whole-percent occupied shares leave about a dollar of rounding.
    assert abs(by_occupied - summary) <= 1
    assert abs(by_occupied - summary) < abs(by_units - summary)


def test_mod_rehab_reports_more_households_than_units_as_published():
    facts = _facts()
    assert (
        facts["moderate_rehabilitation", "households_reported"].value
        > facts["moderate_rehabilitation", "subsidized_units_available"].value
    )


def test_facts_carry_december_2024_and_the_program_constraint():
    for (value_id, measure_id), fact in _facts().items():
        assert fact.period.type == "month"
        assert fact.period.value == "2024-12"
        assert fact.period_coverage.start_date == "2024-12-01"
        assert fact.period_coverage.end_date == "2024-12-31"
        assert fact.geography.id == "0100000US"
        assert fact.filters == {PROGRAM_DIMENSION: value_id}
        assert [
            (constraint.variable, constraint.operator, constraint.value)
            for constraint in fact.constraints
        ] == [(PROGRAM_DIMENSION, "==", value_id)], (value_id, measure_id)


def test_rent_and_spending_carry_the_dictionary_definitions():
    """The 2024 dictionary: rent is a gross payment toward rent and utilities,
    averaged without zero or missing values; spending is per occupied unit."""
    for (value_id, measure_id), fact in _facts().items():
        notes = fact.period_coverage.notes
        if measure_id == "average_household_rent_contribution_per_month":
            assert "gross" in fact.layout.measure_label, value_id
            assert "utilities" in fact.layout.measure_label, value_id
            assert "excludes zero and missing values" in notes, value_id
        if measure_id == "average_hud_expenditure_per_occupied_unit_month":
            assert "per occupied unit" in fact.layout.measure_label, value_id
            assert "divided by occupied units" in notes, value_id
            assert "administrative cost" in notes, value_id


def test_package_joins_the_default_bundle():
    assert SOURCE_PACKAGE_ALIASES[PACKAGE_ID] == Path(
        PACKAGE_PATH.removeprefix("packages/")
    )
    assert PACKAGE_ID in DEFAULT_BUNDLE_SOURCES


def _copy_resources(root: Path) -> Path:
    target = root / "db" / HUD_PSH_RESOURCE_DIRECTORY
    target.mkdir(parents=True)
    for name in ("manifest.yaml", WORKBOOK):
        shutil.copy2(DATA / name, target / name)
    return target / WORKBOOK


def _set_cell(path: Path, value_id: str, variable: str, value: object) -> None:
    workbook = openpyxl.load_workbook(path)
    address = f"{header_columns()[variable]}{workbook_rows()[value_id]['row']}"
    workbook[SHEET][address] = value
    workbook.save(path)


@pytest.mark.parametrize("code", sorted(MISSING_VALUE_CODES))
def test_generator_drops_each_missing_value_code(tmp_path, code):
    _set_cell(_copy_resources(tmp_path), "public_housing", "hh_income", code)
    package = build_hud_picture_subsidized_households_package(tmp_path)
    measures = {
        (record_set["rows"][0]["value_id"], measure["source_column_id"])
        for record_set in package["record_sets"]
        for measure in record_set["measures"]
    }
    assert ("public_housing", "hh_income") not in measures
    assert ("public_housing", "number_reported") in measures


def test_generator_rejects_an_unlisted_negative_code(tmp_path):
    _set_cell(_copy_resources(tmp_path), "public_housing", "hh_income", -7)
    with pytest.raises(ValueError, match="unlisted negative code"):
        build_hud_picture_subsidized_households_package(tmp_path)


def test_generator_rejects_an_unknown_program_code(tmp_path):
    _set_cell(_copy_resources(tmp_path), "public_housing", "program", 10)
    with pytest.raises(ValueError, match="program code"):
        build_hud_picture_subsidized_households_package(tmp_path)


def test_generator_rejects_text_in_a_selected_numeric_cell(tmp_path):
    _set_cell(_copy_resources(tmp_path), "public_housing", "hh_income", "17,000")
    with pytest.raises(ValueError, match="not a number"):
        build_hud_picture_subsidized_households_package(tmp_path)


def test_generator_rejects_a_populated_row_without_a_program_code(tmp_path):
    _set_cell(_copy_resources(tmp_path), "public_housing", "program", None)
    with pytest.raises(ValueError, match="no program code"):
        build_hud_picture_subsidized_households_package(tmp_path)


def test_generator_rejects_a_missing_program_row(tmp_path):
    path = _copy_resources(tmp_path)
    workbook = openpyxl.load_workbook(path)
    workbook[SHEET].delete_rows(workbook_rows()["public_housing"]["row"])
    workbook.save(path)
    with pytest.raises(ValueError, match="lacks the rows for program codes"):
        build_hud_picture_subsidized_households_package(tmp_path)


def test_generator_names_a_program_the_2024_file_should_not_hold(tmp_path):
    path = _copy_resources(tmp_path)
    workbook = openpyxl.load_workbook(path)
    sheet = workbook[SHEET]
    source = workbook_rows()["public_housing"]["row"]
    target = sheet.max_row + 1
    for column in range(1, sheet.max_column + 1):
        sheet.cell(row=target, column=column, value=sheet.cell(source, column).value)
    sheet[f"{header_columns()['program']}{target}"] = 6
    workbook.save(path)
    with pytest.raises(ValueError, match="Unexpected Picture program code 6"):
        build_hud_picture_subsidized_households_package(tmp_path)


@pytest.mark.parametrize(
    ("value_id", "variable", "value", "message"),
    [
        ("all_hud_programs", "program", True, "Unexpected Picture program code True"),
        ("all_hud_programs", "sumlevel", True, "not summary level 1"),
        (
            "project_based_section_8",
            "sub_program",
            "LMSA",
            "gives sub-program 'LMSA', not a whole program",
        ),
    ],
)
def test_generator_rejects_a_boolean_code_or_a_sub_program_row(
    tmp_path, value_id, variable, value, message
):
    _set_cell(_copy_resources(tmp_path), value_id, variable, value)
    with pytest.raises(ValueError, match=message):
        build_hud_picture_subsidized_households_package(tmp_path)


def test_generator_rejects_a_repeated_column_heading(tmp_path):
    path = _copy_resources(tmp_path)
    workbook = openpyxl.load_workbook(path)
    sheet = workbook[SHEET]
    sheet.cell(row=1, column=sheet.max_column + 1, value="hh_income")
    workbook.save(path)
    with pytest.raises(ValueError, match="repeats the 'hh_income' column"):
        build_hud_picture_subsidized_households_package(tmp_path)


def test_generator_rejects_another_extract_date(tmp_path):
    path = _copy_resources(tmp_path)
    _set_cell(path, "public_housing", "Quarter", datetime(2023, 12, 31))
    with pytest.raises(ValueError, match="December 2024 extract"):
        build_hud_picture_subsidized_households_package(tmp_path)


def test_generator_builds_from_an_unchanged_copy(tmp_path):
    _copy_resources(tmp_path)
    package = build_hud_picture_subsidized_households_package(tmp_path)
    assert len(package["record_sets"]) == 24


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


def test_selectors_guard_each_row_label_level_program_date_and_variable_name():
    columns = header_columns()
    expected = {f"{columns[variable]}1" for variable, _, _ in MEASURES.values()}
    for row in workbook_rows().values():
        for variable in (
            "gsl",
            "sumlevel",
            "program",
            "program_label",
            "sub_program",
            "Quarter",
        ):
            expected.add(f"{columns[variable]}{row['row']}")
    assert _guarded_addresses() == sorted(expected)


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
        package.build_facts(YEAR, cells=mutated)
