"""Fidelity tests for HUD's Picture of Subsidized Households 2024, states.

``hud-picture-subsidized-households-2024-state`` reads the one sheet of HUD's
state-level Picture workbook (``STATE_2024_2020census.xlsx``): one row per
program at summary level 3 for each state, D.C., the four outlying areas in
the file and state code XX ("XX Missing", undefined in the dictionary), with
variables named in row 1 and HUD's missing-value codes (-1 missing, -4
suppressed, -5 non-reporting) in cells without data. These tests read the
stored workbooks directly with openpyxl, not through Chronicle's parsers, and
check every fact against its cell.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from functools import cache
import hashlib
from pathlib import Path
import shutil

import openpyxl
import pytest
import yaml

from chronicle.bundle import DEFAULT_BUNDLE_SOURCES
from chronicle.consumer_contract import (
    consumer_fact_rows,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.dimension_labels import dimension_label_issues
from chronicle.source_package import SOURCE_PACKAGE_ALIASES, load_source_package
from chronicle.sources.us_poverty_gap_packages import (
    HUD_PSH_2024_PROGRAM_LABELS,
    HUD_PSH_2024_STATE_PROGRAM_GAPS,
    HUD_PSH_RESOURCE_DIRECTORY,
    HUD_PSH_STATE_RESOURCE_DIRECTORY,
    US_POSTAL_CODES,
    build_hud_picture_subsidized_households_state_package,
)
from chronicle.targets.us_poverty import coverage_entries

REPO = Path(__file__).resolve().parents[1]
PACKAGE_ID = "hud-picture-subsidized-households-2024-state"
PACKAGE_PATH = "packages/hud/picture_subsidized_households_2024_state"
DATA = REPO / "db" / HUD_PSH_STATE_RESOURCE_DIRECTORY
WORKBOOK = "STATE_2024_2020census.xlsx"
SHEET = "State_Extract31DEC2024"
US_WORKBOOK = REPO / "db" / HUD_PSH_RESOURCE_DIRECTORY / "US_2024_2020census.xlsx"
US_SHEET = "USTotal_Extract31DEC2024"
STATE_TEMPLATE = REPO / "packages/ssa/ssi_table_7b7_2024/source_package.yaml"
YEAR = 2024
PROGRAM_DIMENSION = "us_housing_assistance.hud_program"
MISSING_VALUE_CODES = {-1, -4, -5}
STATE_MISSING = "hud:state_missing"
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
SUM_MEASURES = ("subsidized_units_available", "households_reported", "people_total")


@cache
def workbook_rows() -> dict[tuple[str, str], dict[str, object]]:
    """(HUD state code, program value id) -> its row number and variables."""
    sheet = openpyxl.load_workbook(DATA / WORKBOOK, data_only=True)[SHEET]
    header = [cell.value for cell in sheet[1]]
    rows = {}
    for row in sheet.iter_rows(min_row=2):
        values = dict(zip(header, (cell.value for cell in row), strict=True))
        if values["program"] is None:
            continue
        key = (values["code"], PROGRAMS[values["program"]])
        assert key not in rows, key
        rows[key] = {"row": row[0].row, **values}
    return rows


@cache
def us_rows() -> dict[str, dict[str, object]]:
    """Program value id -> variables, from HUD's U.S. file."""
    sheet = openpyxl.load_workbook(US_WORKBOOK, data_only=True)[US_SHEET]
    header = [cell.value for cell in sheet[1]]
    rows = {}
    for row in sheet.iter_rows(min_row=2):
        values = dict(zip(header, (cell.value for cell in row), strict=True))
        if values["program"] is not None:
            rows[PROGRAMS[values["program"]]] = values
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


def _hud_code(geography_id: str) -> str:
    if geography_id == STATE_MISSING:
        return "XX"
    assert geography_id.startswith("0400000US"), geography_id
    return geography_id.removeprefix("0400000US")


def _facts() -> dict[tuple[str, str, str], object]:
    """(HUD state code, program value id, measure id) -> fact."""
    facts = {}
    for fact in package_build()[2]:
        program = fact.filters[PROGRAM_DIMENSION]
        key = (_hud_code(fact.geography.id), program, fact.layout.measure_id)
        assert key not in facts, key
        facts[key] = fact
    return facts


def test_manifest_pins_the_workbook_and_its_r2_copy():
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text("utf-8"))
    assert set(manifest["files"]) == {YEAR}
    entry = manifest["files"][YEAR]
    data = (DATA / entry["filename"]).read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()
    assert entry["filename"] == WORKBOOK
    assert entry["sha256"] == sha256
    assert entry["size_bytes"] == len(data)
    assert entry["source_url"] == (
        f"https://www.huduser.gov/portal/datasets/pictures/files/{WORKBOOK}"
    )
    assert entry["storage"]["r2"]["key"] == (
        f"raw/hud/{PACKAGE_ID}/{YEAR}/{sha256}/{WORKBOOK}"
    )


def test_every_row_is_a_state_row_of_the_december_2024_extract():
    rows = workbook_rows()
    assert rows
    for key, row in rows.items():
        assert row["gsl"] == "state", key
        assert row["sumlevel"] == 3, key
        assert row["Quarter"] == datetime(YEAR, 12, 31), key
    # Each jurisdiction has an all-program row.
    codes = {code for code, _ in rows}
    assert codes == {code for code, program in rows if program == "all_hud_programs"}


def test_jurisdictions_are_the_states_dc_outlying_areas_and_hud_xx_scope():
    template = yaml.safe_load(STATE_TEMPLATE.read_text("utf-8"))
    states = {
        row["geography_id"]: row["geography_name"]
        for record_set in template["record_sets"]
        for row in record_set["rows"]
        if row.get("geography_level") == "state"
    }
    assert len(states) == 51
    geographies = {
        (fact.geography.level, fact.geography.id, fact.geography.name)
        for fact in package_build()[2]
    }
    assert {(level, id_) for level, id_, _ in geographies} == (
        {("state", geography_id) for geography_id in states}
        | {("state", f"0400000US{code}") for code in ("66", "69", "72", "78")}
        | {("statistical_scope", STATE_MISSING)}
    )
    for level, geography_id, name in geographies:
        if geography_id in states:
            assert name == states[geography_id]
    # Each workbook code maps to one geography, and HUD's name matches it.
    codes = {code for code, _ in workbook_rows()}
    assert codes == {_hud_code(id_) for _, id_, _ in geographies}
    names = {_hud_code(id_): name for _, id_, name in geographies}
    for (code, _), row in workbook_rows().items():
        if code == "XX":
            assert row["name"] == "XX Missing"
        else:
            assert row["name"] == f"{row['State']} {row['name'][3:]}"
            assert row["name"][3:].removeprefix("U.S. ") == names[code]


def test_generator_pins_match_hud_files():
    """The program labels, postal codes and program gaps the generator pins
    are those of HUD's stored files."""
    rows = workbook_rows()
    codes = {code for code, _ in rows}
    for (code, program), row in rows.items():
        assert row["program_label"] == HUD_PSH_2024_PROGRAM_LABELS[row["program"]]
        if code != "XX":
            assert row["State"] == US_POSTAL_CODES[code], code
    for program, row in us_rows().items():
        assert row["program_label"] == HUD_PSH_2024_PROGRAM_LABELS[row["program"]]
    gaps = {
        number: frozenset(
            codes - {code for code, program in rows if program == value_id}
        )
        for number, value_id in PROGRAMS.items()
        if number in HUD_PSH_2024_PROGRAM_LABELS
    }
    assert gaps == HUD_PSH_2024_STATE_PROGRAM_GAPS


@cache
def us_package_facts() -> tuple:
    us_package = load_source_package(
        "packages/hud/picture_subsidized_households_2024_us"
    )
    return tuple(
        us_package.build_facts(YEAR, cells=list(us_package.build_source_cells(YEAR)))
    )


def test_package_labels_every_dimension_and_value_with_the_us_package():
    us_facts = list(us_package_facts())
    facts = list(package_build()[2])
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    for rows in (facts, facts + us_facts):
        issues = dimension_label_issues(consumer_fact_rows(rows))
        assert not issues, [issue.to_dict() for issue in issues]
    # Each row's value label is its geography's name, without HUD's postal
    # prefix ("VI U.S. Virgin Islands"), which stays the package's wording.
    for row in consumer_fact_rows(facts):
        assert row["layout"]["groupby_value_label"] == row["geography"]["name"]


def test_every_fact_equals_its_cell_unscaled():
    rows = workbook_rows()
    for (code, program, measure_id), fact in _facts().items():
        variable, unit, aggregation = MEASURES[measure_id]
        cell = rows[code, program][variable]
        assert fact.value == cell, (code, program, measure_id)
        assert type(fact.value) is type(cell)
        assert fact.measure.unit == unit
        assert fact.aggregation.method == aggregation


def test_facts_cover_every_reported_cell_once_and_no_missing_code():
    expected = set()
    missing = 0
    for (code, program), row in workbook_rows().items():
        for measure_id, (variable, _, _) in MEASURES.items():
            value = row[variable]
            assert isinstance(value, int), (code, program, variable)
            if value in MISSING_VALUE_CODES:
                missing += 1
            else:
                assert value >= 0, (code, program, variable)
                expected.add((code, program, measure_id))
    assert set(_facts()) == expected
    assert missing
    assert all(fact.value >= 0 for fact in _facts().values())


def test_all_program_rows_add_up_to_hud_us_file():
    """HUD's U.S. total covers every row of the state file, XX Missing too."""
    facts = _facts()
    codes = {code for code, _ in workbook_rows()}
    for measure_id in SUM_MEASURES:
        variable = MEASURES[measure_id][0]
        total = sum(facts[code, "all_hud_programs", measure_id].value for code in codes)
        assert total == us_rows()["all_hud_programs"][variable], measure_id


def test_program_rows_need_not_add_up_to_hud_us_file():
    """The U.S. note says program rows' units differ from the U.S. file by up
    to 2, and their households and people fall short where the state file
    withholds a cell as suppressed or non-reporting."""
    facts = _facts()
    rows = workbook_rows()
    unit_gaps = {}
    for program, us_row in us_rows().items():
        if program == "all_hud_programs":
            continue
        for measure_id in SUM_MEASURES:
            variable = MEASURES[measure_id][0]
            states = sum(
                fact.value
                for (_, fact_program, fact_measure), fact in facts.items()
                if fact_program == program and fact_measure == measure_id
            )
            withheld = [
                row[variable]
                for (_, row_program), row in rows.items()
                if row_program == program and row[variable] in MISSING_VALUE_CODES
            ]
            if measure_id == "subsidized_units_available":
                assert not withheld
                unit_gaps[program] = states - us_row[variable]
            elif withheld:
                assert set(withheld) <= {-4, -5}, (program, measure_id)
                assert states < us_row[variable], (program, measure_id)
            else:
                assert states == us_row[variable], (program, measure_id)
    assert any(unit_gaps.values())
    assert max(abs(gap) for gap in unit_gaps.values()) == 2
    for fact in package_build()[2]:
        assert "program rows need not" in fact.period_coverage.notes
    for fact in us_package_facts():
        notes = fact.period_coverage.notes
        assert "units differ from this file's by up to 2" in notes
        assert "fall short where the state file withholds a cell" in notes


def test_facts_carry_december_2024_and_the_program_constraint():
    for (code, program, measure_id), fact in _facts().items():
        assert fact.period.type == "month"
        assert fact.period.value == "2024-12"
        assert fact.period_coverage.start_date == "2024-12-01"
        assert fact.period_coverage.end_date == "2024-12-31"
        assert '"XX Missing"' in fact.period_coverage.notes
        assert fact.filters == {PROGRAM_DIMENSION: program}
        assert [
            (constraint.variable, constraint.operator, constraint.value)
            for constraint in fact.constraints
        ] == [(PROGRAM_DIMENSION, "==", program)], (code, measure_id)


def test_package_joins_the_default_bundle_and_the_housing_gap_entry():
    assert SOURCE_PACKAGE_ALIASES[PACKAGE_ID] == Path(
        PACKAGE_PATH.removeprefix("packages/")
    )
    assert PACKAGE_ID in DEFAULT_BUNDLE_SOURCES
    entries = {entry.family_id: entry for entry in coverage_entries()}
    assert PACKAGE_ID in entries["hud_assisted_housing"].package_aliases


def _copy_resources(root: Path) -> Path:
    target = root / "db" / HUD_PSH_STATE_RESOURCE_DIRECTORY
    target.mkdir(parents=True)
    for name in ("manifest.yaml", WORKBOOK):
        shutil.copy2(DATA / name, target / name)
    # The generator names the states and DC from the SSA 7.B7 package.
    template = root / STATE_TEMPLATE.relative_to(REPO)
    template.parent.mkdir(parents=True)
    shutil.copy2(STATE_TEMPLATE, template)
    return target / WORKBOOK


def _set_cell(path: Path, key: tuple[str, str], variable: str, value: object) -> None:
    workbook = openpyxl.load_workbook(path)
    address = f"{header_columns()[variable]}{workbook_rows()[key]['row']}"
    workbook[SHEET][address] = value
    workbook.save(path)


def test_generator_builds_from_an_unchanged_copy(tmp_path):
    _copy_resources(tmp_path)
    package = build_hud_picture_subsidized_households_state_package(tmp_path)
    assert (
        package["record_sets"]
        == yaml.safe_load(
            (REPO / PACKAGE_PATH / "source_package.yaml").read_text("utf-8")
        )["record_sets"]
    )


@pytest.mark.parametrize("code", sorted(MISSING_VALUE_CODES))
def test_a_missing_value_code_moves_the_row_to_a_record_set_without_it(tmp_path, code):
    _set_cell(_copy_resources(tmp_path), ("06", "public_housing"), "hh_income", code)
    package = build_hud_picture_subsidized_households_state_package(tmp_path)
    record_sets = {
        record_set["record_set_id"]: record_set for record_set in package["record_sets"]
    }
    prefix = "hud.psh2024.state.public_housing.households"
    full = {row["value_id"] for row in record_sets[prefix]["rows"]}
    partial = record_sets[f"{prefix}.without_hh_income"]
    assert "california" not in full
    assert [row["value_id"] for row in partial["rows"]] == ["california"]
    assert [measure["source_column_id"] for measure in partial["measures"]] == [
        "number_reported",
        "rent_per_month",
    ]


def test_generator_rejects_an_unlisted_negative_code(tmp_path):
    _set_cell(_copy_resources(tmp_path), ("06", "public_housing"), "hh_income", -7)
    with pytest.raises(ValueError, match="unlisted negative code"):
        build_hud_picture_subsidized_households_state_package(tmp_path)


def test_generator_rejects_text_in_a_selected_numeric_cell(tmp_path):
    path = _copy_resources(tmp_path)
    _set_cell(path, ("06", "public_housing"), "hh_income", "17,000")
    with pytest.raises(ValueError, match="not a number"):
        build_hud_picture_subsidized_households_state_package(tmp_path)


def test_generator_rejects_an_unknown_state_code(tmp_path):
    _set_cell(_copy_resources(tmp_path), ("06", "public_housing"), "code", "99")
    with pytest.raises(ValueError, match="Unexpected Picture state code '99'"):
        build_hud_picture_subsidized_households_state_package(tmp_path)


def test_generator_rejects_a_name_for_another_state(tmp_path):
    path = _copy_resources(tmp_path)
    _set_cell(path, ("06", "public_housing"), "name", "CA Colorado")
    with pytest.raises(ValueError, match="names 'CA Colorado' for 06"):
        build_hud_picture_subsidized_households_state_package(tmp_path)


def test_generator_rejects_a_national_row(tmp_path):
    _set_cell(_copy_resources(tmp_path), ("06", "public_housing"), "gsl", "U.S. Total")
    with pytest.raises(ValueError, match="not a state row"):
        build_hud_picture_subsidized_households_state_package(tmp_path)


def test_generator_rejects_another_extract_date(tmp_path):
    path = _copy_resources(tmp_path)
    _set_cell(path, ("06", "public_housing"), "Quarter", datetime(2023, 12, 31))
    with pytest.raises(ValueError, match="December 2024 extract"):
        build_hud_picture_subsidized_households_state_package(tmp_path)


def test_generator_rejects_a_repeated_state_program_row(tmp_path):
    path = _copy_resources(tmp_path)
    workbook = openpyxl.load_workbook(path)
    sheet = workbook[SHEET]
    source = workbook_rows()["06", "public_housing"]["row"]
    target = sheet.max_row + 1
    for column in range(1, sheet.max_column + 1):
        sheet.cell(row=target, column=column, value=sheet.cell(source, column).value)
    workbook.save(path)
    with pytest.raises(ValueError, match="repeats program 2 for state 06"):
        build_hud_picture_subsidized_households_state_package(tmp_path)


def _delete_row(path: Path, key: tuple[str, str]) -> None:
    workbook = openpyxl.load_workbook(path)
    workbook[SHEET].delete_rows(workbook_rows()[key]["row"])
    workbook.save(path)


def test_generator_rejects_a_lost_state_program_row(tmp_path):
    _delete_row(_copy_resources(tmp_path), ("06", "public_housing"))
    with pytest.raises(ValueError, match=r"program 2 lacks rows for \['06'\]"):
        build_hud_picture_subsidized_households_state_package(tmp_path)


def test_generator_rejects_a_row_for_a_program_the_state_lacks(tmp_path):
    path = _copy_resources(tmp_path)
    workbook = openpyxl.load_workbook(path)
    sheet = workbook[SHEET]
    source = workbook_rows()["01", "public_housing"]["row"]
    target = sheet.max_row + 1
    for column in range(1, sheet.max_column + 1):
        sheet.cell(row=target, column=column, value=sheet.cell(source, column).value)
    # Alabama has no Moderate Rehabilitation row in the 2024 file.
    sheet[f"{header_columns()['program']}{target}"] = 4
    sheet[f"{header_columns()['program_label']}{target}"] = "Mod Rehab"
    workbook.save(path)
    with pytest.raises(ValueError, match=r"program 4 has rows for \['01'\]"):
        build_hud_picture_subsidized_households_state_package(tmp_path)


@pytest.mark.parametrize(
    ("key", "cells", "message"),
    [
        (("06", "public_housing"), {"name": None}, "names None for 06"),
        (
            ("06", "public_housing"),
            {"name": "NY California", "State": "NY"},
            "names 'NY California' for 06",
        ),
        (("06", "public_housing"), {"State": "NY"}, "postal code 'NY' for 06"),
        (("XX", "all_hud_programs"), {"State": "CA"}, "postal code 'CA' for XX"),
        (
            ("01", "project_based_section_8"),
            {"program": 4},
            "labels program code 4 'Project Based Section 8'",
        ),
        (
            ("01", "public_housing"),
            {"program_label": "Housing Choice Vouchers"},
            "labels program code 2 'Housing Choice Vouchers'",
        ),
        (
            ("06", "all_hud_programs"),
            {"program": True},
            "Unexpected Picture program code True",
        ),
        (
            ("06", "project_based_section_8"),
            {"sub_program": "LMSA"},
            "gives sub-program 'LMSA', not a whole program",
        ),
        (
            ("06", "public_housing"),
            {"sub_program": None},
            "gives sub-program None, not a whole program",
        ),
    ],
)
def test_generator_rejects_a_contradictory_name_postal_code_or_program_label(
    tmp_path, key, cells, message
):
    path = _copy_resources(tmp_path)
    for variable, value in cells.items():
        _set_cell(path, key, variable, value)
    with pytest.raises(ValueError, match=message):
        build_hud_picture_subsidized_households_state_package(tmp_path)


def test_generator_rejects_a_lost_jurisdiction(tmp_path):
    path = _copy_resources(tmp_path)
    workbook = openpyxl.load_workbook(path)
    sheet = workbook[SHEET]
    for row in sorted(
        (row["row"] for (code, _), row in workbook_rows().items() if code == "69"),
        reverse=True,
    ):
        sheet.delete_rows(row)
    workbook.save(path)
    with pytest.raises(ValueError, match=r"lacks the rows for \['69'\]"):
        build_hud_picture_subsidized_households_state_package(tmp_path)


def _sampled_guarded_addresses() -> list[str]:
    """Every guarded cell of California's and XX Missing's rows, and headers."""
    spec = yaml.safe_load(
        (REPO / PACKAGE_PATH / "source_package.yaml").read_text("utf-8")
    )
    sampled_rows = {
        row["row"] for (code, _), row in workbook_rows().items() if code in {"06", "XX"}
    }
    addresses = set()
    for record_set in spec["record_sets"]:
        for row in record_set["rows"]:
            if row["row_number"] not in sampled_rows:
                continue
            addresses.add(f"{row['expected_row_header_column']}{row['row_number']}")
            for guard in row.get("guard_cells", []):
                addresses.add(f"{guard['column']}{guard['row']}")
        for measure in record_set["measures"]:
            addresses.add(f"{measure['column']}{measure['expected_column_header_row']}")
    return sorted(addresses)


def test_selectors_guard_each_row_name_level_program_date_and_state_codes():
    columns = header_columns()
    guarded = set(_sampled_guarded_addresses())
    for (code, _), row in workbook_rows().items():
        if code not in {"06", "XX"}:
            continue
        for variable in (
            "name",
            "gsl",
            "sumlevel",
            "program",
            "program_label",
            "sub_program",
            "Quarter",
            "code",
            "State",
        ):
            assert f"{columns[variable]}{row['row']}" in guarded, (code, variable)
    for variable, _, _ in MEASURES.values():
        assert f"{columns[variable]}1" in guarded


@pytest.mark.parametrize("address", _sampled_guarded_addresses())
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
