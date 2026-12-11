"""Fidelity tests for the three Census SEHSD working-paper poverty tables."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from decimal import Decimal
from functools import cache
import hashlib
from pathlib import Path

from pypdf import PdfReader
import pytest
import yaml

from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.source_package import load_source_package
from chronicle.sources.cells import build_source_cell_key
from chronicle.sources.census_sehsd_hipm_packages import build_census_sehsd_hipm_package

REPO = Path(__file__).resolve().parents[1]
BUILD_YEAR = 2023
WP_2022 = "census-sehsd-wp2024-05-hipm-2022"
WP_2023 = "census-sehsd-wp-2024-24-hipm-2023"
WP_2024 = "census-sehsd-wp2025-14-hipm-2024"
PAPERS = {
    WP_2022: (
        "SEHSD-WP-2024-05",
        2022,
        14,
        "Appendix Table 1: Poverty Rates by Measures, 2014-2022",
        "standard_error",
    ),
    WP_2023: (
        "SEHSD-WP-2024-24",
        2023,
        15,
        "Appendix Table 3: Poverty Rates by Measure, 2014-2023",
        "margin_of_error",
    ),
    WP_2024: (
        "SEHSD-WP-2025-14",
        2024,
        14,
        "Appendix Table 1: Poverty Rates by Measure, 2014-2024",
        "margin_of_error",
    ),
}
RATE_CONCEPT = "census_sehsd.poverty_rate"
POVERTY_MEASURE = "census.sehsd_hipm.poverty_measure"
METHODOLOGY = "census.sehsd_hipm.methodology_note"
MARKED_YEARS = {
    "20171": (2017, "revised_cps_asec_processing"),
    "20192": (2019, "revised_spm_methodology"),
}


@cache
def _package_build(alias):
    package = load_source_package(alias)
    cells = package.build_source_cells(BUILD_YEAR)
    return package, cells, package.build_facts(BUILD_YEAR, cells=cells)


def _manifest_pdf(package):
    directory = REPO / "db" / package.artifact.resource_directory
    manifest_path = directory / package.artifact.manifest
    manifest = yaml.safe_load(manifest_path.read_text("utf-8"))
    (entry,) = manifest["files"].values()
    return manifest, entry, directory / entry["filename"]


def _pdf_table(pdf, page_number, title, end_year, uncertainty):
    """Read Appendix Table rows directly, retaining pypdf's one-based line positions."""
    page = PdfReader(pdf).pages[page_number - 1]
    lines = (page.extract_text() or "").splitlines()
    (title_index,) = [
        index for index, line in enumerate(lines) if line.strip() == title
    ]

    measure_header = " ".join(lines[title_index + 1].split())
    assert measure_header.replace("Official +", "Official+") == "HIPM SPM Official+"
    error_header = "se" if uncertainty == "standard_error" else "MOE"
    assert lines[title_index + 2].split() == ["Percent", error_header] * 3

    rows = {}
    start = title_index + 3
    for line_number, line in enumerate(lines[start:], start=start + 1):
        columns = line.split()
        if not columns or not columns[0].isdigit():
            break
        year, *values = columns
        assert year not in rows
        assert len(values) == 6
        assert all(value[0] == "(" and value[-1] == ")" for value in values[1::2])
        rows[year] = line_number, values

    assert set(rows) == {str(year) for year in range(2014, end_year + 1)} | set(
        MARKED_YEARS
    )
    return rows


def _patch_table_text(monkeypatch, alias, change):
    _, _, page_number, title, _ = PAPERS[alias]

    def read_pdf_with_changed_table(*args, **kwargs):
        reader = PdfReader(*args, **kwargs)
        page = reader.pages[page_number - 1]
        lines = page.extract_text().splitlines()
        (title_index,) = [
            index for index, line in enumerate(lines) if line.strip() == title
        ]
        change(lines, title_index)
        monkeypatch.setattr(page, "extract_text", lambda: "\n".join(lines))
        return reader

    monkeypatch.setattr("pypdf.PdfReader", read_pdf_with_changed_table)


@pytest.mark.parametrize("alias", PAPERS)
def test_manifest_pins_each_stored_working_paper(alias):
    package = load_source_package(alias)
    manifest, entry, pdf = _manifest_pdf(package)
    paper_id, _, _, title, _ = PAPERS[alias]
    assert package.artifact.parser == "pdf_text_numbers"
    assert paper_id in manifest["vintage"]
    assert title in manifest["table"]
    assert "working paper" in manifest["notes"].lower()
    assert entry["source_url"] in entry["source_urls"]
    assert pdf.stat().st_size == entry["size_bytes"]
    with pdf.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == entry["sha256"]


@pytest.mark.parametrize("alias", PAPERS)
def test_every_hipm_fact_matches_its_pdf_table_cell(alias):
    package, cells, facts = _package_build(alias)
    _, _, pdf = _manifest_pdf(package)
    paper_id, end_year, table_page, title, uncertainty = PAPERS[alias]
    rows = _pdf_table(pdf, table_page, title, end_year, uncertainty)

    # Build semantic keys from the paper's columns in their published order.
    columns = [
        (measure, statistic)
        for measure in ("hipm", "spm", "official_plus")
        for statistic in ("estimate", uncertainty)
    ]
    expected = {}
    for year_label, (line_number, values) in rows.items():
        if year_label in MARKED_YEARS:
            year, methodology = MARKED_YEARS[year_label]
        else:
            year, methodology = int(year_label), None
        for ordinal, (measure, statistic) in enumerate(columns, start=1):
            expected[year, methodology, measure, statistic] = (
                line_number,
                ordinal,
                values[ordinal - 1].strip("()"),
                year_label,
            )

    by_coordinate = {(cell.row_number, cell.column_number): cell for cell in cells}
    number_cells_by_line = defaultdict(list)
    for cell in cells:
        if cell.column_number != 5 or cell.row_number == 1:
            continue
        page_number = by_coordinate[cell.row_number, 1].raw_value
        line_number = by_coordinate[cell.row_number, 2].raw_value
        number_cells_by_line[page_number, line_number].append(cell)

    paper_token = paper_id.removeprefix("SEHSD-WP-").replace("-", "_")
    record_set_prefix = f"census_sehsd.wp{paper_token}.poverty_rates"
    for fact in facts:
        statistic = fact.filters["statistic"]
        key = (
            fact.period.value,
            fact.filters.get(METHODOLOGY),
            fact.filters[POVERTY_MEASURE],
            statistic,
        )
        assert key in expected
        line_number, ordinal, value_text, year_label = expected.pop(key)
        # The first number is the year label. Check the exact following cell,
        # since identical uncertainty figures often repeat on the same line.
        value_cell = number_cells_by_line[table_page, line_number][ordinal]
        assert fact.source_cell_keys[0] == build_source_cell_key(value_cell), key
        assert Decimal(str(fact.value)) == Decimal(value_text), key
        suffix = "" if statistic == "estimate" else f"_{statistic}"
        assert fact.measure.concept == RATE_CONCEPT + suffix
        assert fact.layout.record_set_id == f"{record_set_prefix}.y{year_label}{suffix}"
        assert fact.layout.record_set_spec_id == f"{record_set_prefix}{suffix}.v1"
        assert fact.layout.measure_id == f"poverty_rate{suffix}"
        assert fact.measure.unit == "percent"
        assert fact.period.type == "calendar_year"
        assert fact.geography.id == "0100000US"
        assert fact.provenance_class == "survey_aggregate"
        assert fact.assertion == "observation"
        assert paper_id in fact.source.vintage
    assert not expected

    # The PR owner's raw publication supplies the URI required for export.
    contract = validate_consumer_fact_contract(facts)
    assert {(issue.code, issue.field) for issue in contract.errors} <= {
        ("missing_contract_provenance", "source.raw_r2_uri")
    }


def test_hipm_rates_match_povcalc_and_preserve_the_published_2022_revision():
    estimates = {}
    for alias in PAPERS:
        for fact in _package_build(alias)[2]:
            if (
                fact.filters[POVERTY_MEASURE] == "hipm"
                and fact.measure.concept == RATE_CONCEPT
                and METHODOLOGY not in fact.filters
            ):
                key = alias, fact.period.value
                assert key not in estimates
                estimates[key] = fact.value
    assert estimates[WP_2022, 2022] == 14.0
    assert estimates[WP_2023, 2023] == 14.8
    assert estimates[WP_2024, 2024] == 14.8
    assert estimates[WP_2023, 2022] == 14.3


@pytest.mark.parametrize("alias", (WP_2022, WP_2023))
@pytest.mark.parametrize(
    ("change", "message"),
    (
        ("uncertainty_heading", "unexpected rate table headings or units"),
        ("number_token", "unexpected rate row for 2014"),
        ("missing_line", "unexpected rate row for 2014"),
        ("uncertainty_note", "unexpected rate table uncertainty note"),
    ),
)
def test_generator_rejects_changed_table_text(monkeypatch, alias, change, message):
    _, end_year, _, _, _ = PAPERS[alias]

    def change_text(lines, title_index):
        first_row = title_index + 3
        if change == "uncertainty_heading":
            wrong_heading = "MOE" if alias == WP_2022 else "se"
            lines[title_index + 2] = " ".join([f"Percent {wrong_heading}"] * 3)
        elif change == "number_token":
            columns = lines[first_row].split()
            columns[1] += "0"
            lines[first_row] = " ".join(columns)
        elif change == "missing_line":
            del lines[first_row]
        else:
            note_index = first_row + end_year - 2014 + 1 + len(MARKED_YEARS)
            lines[note_index] += " Changed."

    _patch_table_text(monkeypatch, alias, change_text)
    with pytest.raises(ValueError, match=message):
        build_census_sehsd_hipm_package(REPO, package_id=alias)


def test_generator_accepts_official_plus_spacing_and_pins_extracted_text(monkeypatch):
    def change_spacing(lines, title_index):
        lines[title_index + 1] = "HIPM SPM Official+"

    _patch_table_text(monkeypatch, WP_2022, change_spacing)
    package = build_census_sehsd_hipm_package(REPO, package_id=WP_2022)
    heading = next(
        guard
        for record_set in package["record_sets"]
        for row in record_set["rows"]
        for guard in row["guard_cells"]
        if guard["label"] == "HIPM, SPM and Official+ headings and units"
    )
    assert heading["column"] == "F"
    assert heading["expected_value"].endswith(
        "HIPM SPM Official+ Percent se Percent se Percent se"
    )


@pytest.mark.parametrize("alias", (WP_2022, WP_2023))
@pytest.mark.parametrize(
    "label",
    (
        "HIPM, SPM and Official+ headings and units",
        "survey replicate-weight uncertainty note",
    ),
)
def test_changed_guard_cell_stops_fact_build(alias, label):
    package, cells, _ = _package_build(alias)
    guard_address = next(
        guard.address
        for spec in package.build_source_record_specs(BUILD_YEAR)
        for guard in spec.selector.guard_cells
        if guard.label == label
    )
    changed = [
        replace(cell, raw_value="changed", display_value="changed")
        if cell.address == guard_address
        else cell
        for cell in cells
    ]
    assert changed != cells
    with pytest.raises(ValueError, match="got 'changed'"):
        package.build_facts(BUILD_YEAR, cells=changed)
