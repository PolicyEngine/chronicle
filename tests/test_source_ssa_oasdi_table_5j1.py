"""Fidelity tests for SSA Supplement 2025 Table 5.J1, OASDI benefits paid by area.

``ssa-oasdi-table-5j1-2024`` reads sheet 5.J1 of SSA's section 5.J workbook
(``5j.xlsx``): estimated total annual benefits paid in 2024, in millions of
dollars, by type of benefit, for All areas, the 50 states and DC. These tests
read the stored workbook with openpyxl, read the same table from the Wayback
capture of the 5.J web page with the standard-library HTML parser, and check
every fact against both.
"""

from __future__ import annotations

from dataclasses import replace
from functools import cache
import hashlib
from html.parser import HTMLParser
from pathlib import Path

import openpyxl
import pytest
import yaml

from chronicle.bundle import DEFAULT_BUNDLE_SOURCES
from chronicle.source_package import SOURCE_PACKAGE_ALIASES, load_source_package

REPO = Path(__file__).resolve().parents[1]
PACKAGE_ID = "ssa-oasdi-table-5j1-2024"
PACKAGE_PATH = "packages/ssa/oasdi_table_5j1_2024"
DATA = REPO / "db/data/ssa/oasdi_table_5j1_2024"
SHEET = "5.J1"
YEAR = 2024
MILLION = 1_000_000
# Measure id -> workbook column, in the table's column order.
MEASURES = {
    "total_oasdi": "D",
    "retirement": "E",
    "survivors": "F",
    "disability": "G",
}
ALL_AREAS = "All areas"
STATE_FIPS = {
    "01", "02", "04", "05", "06", "08", "09", "10", "11", "12", "13", "15",
    "16", "17", "18", "19", "20", "21", "22", "23", "24", "25", "26", "27",
    "28", "29", "30", "31", "32", "33", "34", "35", "36", "37", "38", "39",
    "40", "41", "42", "44", "45", "46", "47", "48", "49", "50", "51", "53",
    "54", "55", "56",
}  # fmt: skip


class _TableParser(HTMLParser):
    """Collect the cell text of every row of the first table after an element id."""

    def __init__(self, element_id: str) -> None:
        super().__init__(convert_charrefs=True)
        self.element_id = element_id
        self.rows: list[list[str]] = []
        self._armed = False
        self._done = False
        self._depth = 0
        self._cell: list[str] | None = None
        self._row: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if dict(attrs).get("id") == self.element_id:
            self._armed = True
        if tag == "table" and self._armed and not self._done:
            self._depth += 1
        if not self._depth:
            return
        if tag == "tr":
            self._row = []
        elif tag in {"td", "th"}:
            self._cell = []

    def handle_endtag(self, tag):
        if not self._depth:
            return
        if tag in {"td", "th"} and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None
        elif tag == "table":
            self._depth -= 1
            if not self._depth:
                self._done = True

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


@cache
def published() -> dict[str, tuple[int, ...]]:
    """Area label -> the four published amounts, from the HTML capture."""
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text("utf-8"))
    capture = DATA / manifest["files"]["source_capture"]["filename"]
    parser = _TableParser("table5.j1")
    parser.feed(capture.read_text("utf-8"))
    header, *body = parser.rows
    assert header == [
        "State or area",
        "Total, OASDI",
        "Retirement",
        "Survivors",
        "Disability",
    ]
    rows = {}
    for label, *values in body:
        if not any(values):
            continue
        assert label not in rows, label
        rows[label] = tuple(int(value.replace(",", "")) for value in values)
    return rows


@cache
def workbook_rows() -> dict[str, dict[str, object]]:
    """Area label -> its row number and {column: value}, from the workbook."""
    sheet = openpyxl.load_workbook(DATA / "5j.xlsx", data_only=True)[SHEET]
    rows = {}
    for row in range(4, 64):
        # Area labels sit in A, B or C; some rows merge those cells.
        values = {column: sheet[f"{column}{row}"].value for column in "ABCDEFG"}
        label = values["A"] or values["B"] or values["C"]
        if label is None or values["D"] is None:
            continue
        assert label not in rows, label
        rows[label] = {"row": row, **values}
    return rows


@cache
def package_build():
    package = load_source_package(PACKAGE_PATH)
    cells = tuple(package.build_source_cells(YEAR))
    facts = tuple(package.build_facts(YEAR, cells=list(cells)))
    return package, cells, facts


def _area(fact) -> str:
    if fact.geography.level == "statistical_scope":
        return ALL_AREAS
    return fact.geography.name


def _facts() -> dict[tuple[str, str], object]:
    facts = {}
    for fact in package_build()[2]:
        key = (_area(fact), fact.layout.measure_id)
        assert key not in facts, key
        facts[key] = fact
    return facts


def test_manifest_pins_the_workbook_the_capture_and_their_r2_copies():
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text("utf-8"))
    for key, entry in manifest["files"].items():
        data = (DATA / entry["filename"]).read_bytes()
        sha256 = hashlib.sha256(data).hexdigest()
        assert entry["sha256"] == sha256, key
        assert entry["size_bytes"] == len(data), key
        assert entry["storage"]["r2"]["key"] == (
            f"raw/ssa/{PACKAGE_ID}/{key}/{sha256}/{entry['filename']}"
        )
    assert manifest["files"][YEAR]["filename"] == "5j.xlsx"


def test_workbook_and_html_capture_agree_on_every_published_row():
    rows = workbook_rows()
    assert list(rows) == list(published())
    for label, amounts in published().items():
        assert tuple(rows[label][column] for column in MEASURES.values()) == amounts


def test_every_fact_equals_its_published_cell_in_dollars():
    rows = workbook_rows()
    for (area, measure_id), fact in _facts().items():
        cell = rows[area][MEASURES[measure_id]]
        assert fact.value == cell * MILLION, (area, measure_id)
        assert type(fact.value) is int
        position = list(MEASURES).index(measure_id)
        assert fact.value == published()[area][position] * MILLION


def test_facts_cover_all_areas_the_states_and_dc_and_nothing_else():
    facts = _facts()
    areas = {area for area, _ in facts}
    assert set(facts) == {(area, measure) for area in areas for measure in MEASURES}
    labels = list(published())
    # The 51 rows after All areas are the states and DC; outlying areas,
    # Foreign countries and Unknown follow and emit no fact.
    assert areas == set(labels[:52])
    assert labels[0] == ALL_AREAS
    assert {"Puerto Rico", "Foreign countries", "Unknown"} <= set(labels[52:])
    geographies = {fact.geography.id for fact in facts.values()}
    # All areas reaches beyond the United States, so it is not 0100000US.
    assert geographies == {"ssa:all_areas"} | {
        f"0400000US{fips}" for fips in STATE_FIPS
    }


def test_types_of_benefit_add_to_the_total_in_every_row():
    facts = _facts()
    for area in {area for area, _ in facts}:
        assert facts[area, "total_oasdi"].value == sum(
            facts[area, measure].value
            for measure in ("retirement", "survivors", "disability")
        ), area


def test_all_areas_equals_every_published_area_within_rounding():
    """The note says totals need not equal the sum of rounded components."""
    labels = list(published())
    for position in range(len(MEASURES)):
        components = [published()[label][position] for label in labels[1:]]
        residual = published()[ALL_AREAS][position] - sum(components)
        assert abs(residual) <= len(components) / 2, position


def test_all_areas_and_state_sum_match_the_figures_povcalc_reads():
    facts = _facts()
    assert facts[ALL_AREAS, "total_oasdi"].value == 1_471_195 * MILLION
    states = [area for area, measure in facts if measure == "total_oasdi"]
    states.remove(ALL_AREAS)
    assert len(states) == 51
    assert sum(facts[area, "total_oasdi"].value for area in states) == (
        1_449_962 * MILLION
    )


def test_facts_carry_calendar_2024():
    for key, fact in _facts().items():
        assert fact.period.type == "calendar_year", key
        assert fact.period.value == YEAR
        assert fact.period_coverage.start_date == "2024-01-01"
        assert fact.period_coverage.end_date == "2024-12-31"
        assert fact.measure.unit == "usd"
        assert fact.aggregation.method == "sum"


def test_notes_say_all_areas_includes_the_rows_the_package_omits():
    omitted = set(workbook_rows()) - {_area(fact) for fact in package_build()[2]}
    assert {"Foreign countries", "Unknown"} <= omitted
    for fact in package_build()[2]:
        notes = fact.period_coverage.notes
        assert "outlying areas, foreign countries and unknown" in notes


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


def test_selectors_guard_the_title_note_headings_and_every_area_label():
    rows = workbook_rows()
    labels = list(published())
    assert _guarded_addresses() == sorted(
        ["A2", "A68", "C4"]
        + [f"{column}3" for column in MEASURES.values()]
        + [f"A{rows[label]['row']}" for label in labels[1:52]]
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
        package.build_facts(YEAR, cells=mutated)
