"""June 2026 MSD working-age recipient counts by region and territorial authority."""

import hashlib
import json
import unicodedata
from dataclasses import replace
from functools import cache
from io import BytesIO
from pathlib import Path

import openpyxl
import pytest
import yaml

from chronicle.artifacts import build_r2_key
from chronicle.bundle import _dimension_label_reports, build_bundle_coverage
from chronicle.consumer_contract import (
    consumer_fact_rows,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.source_package import (
    SOURCE_PACKAGE_ALIASES,
    load_source_package,
    validate_source_package,
)
from chronicle.sources import build_source_cell_key, validate_source_cells
from chronicle.sources.specs import resolve_source_record

DATA = Path(__file__).resolve().parents[1] / "db/data"
BASE = (
    "https://www.msd.govt.nz/documents/about-msd-and-our-work/"
    "publications-resources/statistics/benefit/2026/"
)
ARTIFACTS = {
    "regional": (
        "quarterly-benefit-fact-sheets-regional-council-tables-june-2026.xlsx",
        "9d40cf7a9076f99adf575d0b1921226c3e5be1624ce2969f5ab591b834e38ff5",
        297_226,
    ),
    "ta": (
        "quarterly-benefit-fact-sheets-ta-tables-june-2026.xlsx",
        "76ed90c606be846d22316775e8e06f057f542de4320495dc830d86410fbf071a",
        114_891,
    ),
}
BENEFITS = "Summary Table - by benefit"
CHARACTERISTICS = "Summary Table - recipient ch"
BENEFIT_COLUMNS = {
    "C": "jobseeker_support",
    "E": "sole_parent_support",
    "G": "supported_living_payment",
    "I": "other_main_benefits_incl_youth_payment",
    "K": "all_main_benefits",
}
GENDER_COLUMNS = {"E": "male", "F": "female", "G": "gender_diverse"}
AGE_DIMENSION = "msd_main_benefit_age_group_source_label"
AGE_COLUMNS = {
    "H": "18-24 years",
    "I": "25-39 years",
    "J": "40-54 years",
    "K": "55-64 years",
}


@pytest.fixture(scope="module", params=ARTIFACTS)
def scope(request):
    return request.param


def _alias(scope):
    return f"msd-benefit-fact-sheets-{scope}-june-2026"


def _manifest(scope):
    return DATA / "msd" / f"benefit_fact_sheets_{scope}_june_2026/manifest.yaml"


def test_registered_msd_workbook(scope):
    alias = _alias(scope)
    path = _manifest(scope)
    assert SOURCE_PACKAGE_ALIASES[alias] == path.parent.relative_to(DATA)
    manifest = yaml.safe_load(path.read_text())
    assert manifest["source_id"] == "msd"
    assert manifest["package_id"] == alias
    filename, digest, size = ARTIFACTS[scope]
    entry = manifest["files"][2026]
    assert entry["filename"] == filename
    assert entry["source_url"] == BASE + filename
    assert (entry["sha256"], entry["size_bytes"]) == (digest, size)
    key = build_r2_key(
        source_id="msd",
        package_id=alias,
        year=2026,
        sha256=digest,
        filename=filename,
        package_path=path,
    )
    assert key == f"raw/nz/msd/{alias}/2026/{digest}/{filename}"
    assert entry["storage"] == {
        "r2": {
            "provider": "r2",
            "bucket": "ledger-raw",
            "key": key,
            "uri": f"r2://ledger-raw/{key}",
        },
    }


@pytest.fixture(scope="module")
def workbook(scope):
    filename, digest, size = ARTIFACTS[scope]
    content = (_manifest(scope).parent / filename).read_bytes()
    assert (hashlib.sha256(content).hexdigest(), len(content)) == (digest, size)
    book = openpyxl.load_workbook(BytesIO(content), read_only=True, data_only=True)
    try:
        yield book
    finally:
        book.close()


@pytest.fixture(scope="module")
def cells(scope, workbook):
    return load_source_package(_alias(scope)).build_source_cells(2026)


@cache
def _areas(scope):
    """Index the official Stats NZ 2025 classifications by code."""
    if scope == "ta":
        directory, code = "territorial_authority_2025_codes", "TA2025_V1_00"
    else:
        directory, code = "regional_council_2025_codes", "REGC2025_V1_00"
    path = DATA / "stats_nz" / directory / (directory.replace("_", "-") + ".json")
    features = json.loads(path.read_bytes())["features"]
    return {
        item["attributes"][code]: item["attributes"][code + "_NAME"]
        for item in features
        if item["attributes"][code] not in {"067", "999", "99"}
    }


def _ta_name(label):
    # MSD and Stats NZ differ in capitalization and the use of macrons.
    return unicodedata.normalize("NFD", label).replace("\u0304", "").casefold()


def _check_area(scope, area, label):
    if label in {"Other/Regional Council Unknown", "Other/Unknown"}:
        level = "regc" if scope == "regional" else "ta"
        assert (area.id, area.name, area.level, area.vintage) == (
            f"nz-msd-{level}-other-unknown",
            label,
            "statistical_scope",
            f"msd_{level}_other_unknown",
        )
    elif scope == "regional":
        assert (area.level, area.vintage) == ("region", "regc_2025")
        assert area.name == _areas(scope)[area.id]
        assert label == area.name.removesuffix(" Region") + " Regional Council"
    else:
        assert (area.level, area.vintage) == ("local_authority", "ta_2025")
        assert area.name == _areas(scope)[area.id.removeprefix("nz-ta-")]
        if label == "Auckland Super City":
            assert area.id == "nz-ta-076"
        else:
            assert _ta_name(label) == _ta_name(area.name)


def _expected_cells(scope, workbook):
    """Read physical count columns, including each published row total."""
    last = 23 if scope == "regional" else 73
    sheets = {BENEFITS: (7, last, BENEFIT_COLUMNS)}
    if scope == "regional":
        sheets[CHARACTERISTICS] = (9, 25, GENDER_COLUMNS | AGE_COLUMNS)
    expected = {}
    for sheet, (start, end, columns) in sheets.items():
        rows = list(workbook[sheet].values)
        assert rows[end][1] == "Total"
        for row in range(start, end + 1):
            label = rows[row - 1][1]
            for column, category in columns.items():
                value = rows[row - 1][ord(column) - ord("A")]
                assert isinstance(value, int)
                filters = {"msd_main_benefit_age_status": "working_age"}
                if sheet == BENEFITS:
                    filters["msd_main_benefit_type"] = category
                else:
                    filters["msd_main_benefit_type"] = "all_main_benefits"
                    if column in AGE_COLUMNS:
                        filters[AGE_DIMENSION] = category
                    else:
                        filters["msd_main_benefit_gender"] = category
                expected[sheet, f"{column}{row}"] = label, value, filters
    return expected


def test_each_count_matches_its_publisher_cell_and_geography(scope, workbook, cells):
    alias = _alias(scope)
    package = load_source_package(alias)
    report = validate_source_package(alias, year=2026)
    assert report.valid and not report.warnings, report.to_dict()
    assert report.counts["record_set_count"] == (2 if scope == "regional" else 1)
    expected = _expected_cells(scope, workbook)
    assert len(expected) == (204 if scope == "regional" else 335)
    facts = package.build_facts(2026, cells=cells)
    assert len(facts) == len(expected) == report.counts["source_record_count"]
    assert validate_source_cells(cells).valid
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    exported = consumer_fact_rows(facts)
    assert _dimension_label_reports(alias, exported) == ([], [])
    assert build_bundle_coverage(exported)["duplicates"] == {
        "aggregate_fact_keys": [],
        "semantic_fact_keys": [],
    }
    assert {
        fact.geography.id
        for fact in facts
        if fact.geography.level != "statistical_scope"
    } == {("nz-ta-" if scope == "ta" else "") + code for code in _areas(scope)}
    specs = {s.source_record_id: s for s in package.build_source_record_specs(2026)}
    by_address = {(c.sheet_name, c.address): c for c in cells}
    filename, digest, size = ARTIFACTS[scope]
    uri = yaml.safe_load(_manifest(scope).read_text())["files"][2026]["storage"]["r2"][
        "uri"
    ]
    for fact in facts:
        spec = specs[fact.source_record_id]
        selector = spec.selector
        key = selector.sheet_name, selector.address
        label, value, filters = expected.pop(key)
        assert selector.end_address is None and spec.divisor_selector is None
        assert spec.value_scale == 1 and spec.round_to is None
        assert selector.expected_cell_type == "number"
        assert by_address[key].formula is None
        assert fact.value == by_address[key].raw_value == value
        assert build_source_cell_key(by_address[key]) in fact.source_cell_keys
        assert fact.filters == filters
        assert {(c.variable, c.operator, c.value) for c in fact.constraints} == {
            (dimension, "==", value) for dimension, value in filters.items()
        }
        assert fact.layout.groupby_value_label == label
        _check_area(scope, fact.geography, label)
        assert fact.assertion == "observation"
        assert fact.provenance_class == "administrative"
        assert (fact.entity.name, fact.entity.role) == ("person", "benefit_recipient")
        assert (fact.measure.concept, fact.measure.unit) == (
            "msd.main_benefit_recipients",
            "count",
        )
        assert fact.measure.concept_evidence_url == fact.source.url == BASE + filename
        assert fact.source.raw_r2_uri == uri
        assert (fact.source.source_sha256, fact.source.source_size_bytes) == (
            digest,
            size,
        )
        assert (fact.period.type, fact.period.value) == ("month", "2026-06")
        coverage = fact.period_coverage
        assert coverage.source_period_label == "Jun-26"
        assert coverage.start_date == coverage.end_date == "2026-06-30"
    assert not expected


def test_regional_age_groups_match_national_source_labels():
    regional = load_source_package(_alias("regional"))
    national = load_source_package(_alias("national"))
    assert (
        regional.dimension_labels[AGE_DIMENSION]
        == national.dimension_labels[AGE_DIMENSION]
    )
    for package in (regional, national):
        assert {
            spec.filters[AGE_DIMENSION]
            for spec in package.build_source_record_specs(2026)
            if AGE_DIMENSION in spec.filters
        } == set(AGE_COLUMNS.values())


def test_working_age_and_unknown_scope_evidence(scope, cells):
    values = {(cell.sheet_name, cell.address): cell.raw_value for cell in cells}
    notes = "Contents and notes"
    age, other, unknown = (
        ("C29", "B44", "C38") if scope == "regional" else ("C11", "B31", "C22")
    )
    assert "18-64 years" in values[notes, age]
    assert "working-age Youth Payment/Young Parent Payment" in values[notes, other]
    assert "Chatham Islands" in values[notes, unknown]
    if scope == "ta":
        assert values["Summary Tables - by client t", "B2"] == (
            "Characteristics of working-age recipients of main benefits - latest quarter"
        )
        assert values[BENEFITS, "B8"] == "Auckland Super City"
        assert values[BENEFITS, "I31"] == 0


def test_guarded_labels_and_suppression_reject_drift(scope, cells):
    specs = load_source_package(_alias(scope)).build_source_record_specs(2026)
    cases = {}
    for spec in specs:
        selector = spec.selector
        addresses = {
            selector.expected_row_header_address,
            selector.expected_column_header_address,
            *(guard.address for guard in selector.guard_cells),
        }
        for address in addresses:
            cases.setdefault((selector.sheet_name, address), spec)
    assert {(BENEFITS, f"{column}6") for column in BENEFIT_COLUMNS} <= cases.keys()
    assert (BENEFITS, "C4") in cases
    if scope == "regional":
        assert {(CHARACTERISTICS, a) for a in ("C6", "E7", "H7")} <= cases.keys()
    for (sheet, address), spec in cases.items():
        changed = [
            replace(c, raw_value="changed")
            if (c.sheet_name, c.address) == (sheet, address)
            else c
            for c in cells
        ]
        with pytest.raises(ValueError, match="expected|header|guard"):
            resolve_source_record(changed, spec)
    for sheet in {spec.selector.sheet_name for spec in specs}:
        spec = next(s for s in specs if s.selector.sheet_name == sheet)
        changed = [
            replace(c, raw_value="S", cell_type="text")
            if (c.sheet_name, c.address) == (sheet, spec.selector.address)
            else c
            for c in cells
        ]
        with pytest.raises(ValueError, match="expected cell type"):
            resolve_source_record(changed, spec)
