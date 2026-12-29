"""Independent checks of Statbel resident counts on 1 January 2025."""

import csv
import importlib.util
from collections import Counter
from hashlib import sha256
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

import pytest
import yaml

from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package, validate_source_package
from chronicle.sources.cells import build_source_cell_key, validate_source_cells

ALIAS = "statbel-population-structure-60-plus-2025"
DATA = (
    Path(__file__).resolve().parents[1]
    / "db/data/statbel/population_structure_60_plus_2025"
)
ZIP = DATA.parent / "population_structure_nuts1_2025/TF_SOC_POP_STRUCT_2025.zip"
BANDS = {
    "60_64": (60, 64),
    "65_69": (65, 69),
    "70_74": (70, 74),
    "75_79": (75, 79),
    "80_84": (80, 84),
    "85_plus": (85, None),
}
# Eurostat demo_r_pjangrp3, 1 January 2025, in BANDS order.
EUROSTAT = {
    ("BE1", "female"): (30904, 25537, 21692, 18641, 13094, 17248),
    ("BE2", "female"): (234556, 211277, 180419, 157892, 111105, 147217),
    ("BE3", "female"): (124352, 115063, 100613, 86741, 51859, 67576),
    ("BE1", "male"): (30453, 22302, 17182, 13054, 8449, 8018),
    ("BE2", "male"): (235858, 205658, 168718, 138632, 86797, 84054),
    ("BE3", "male"): (119487, 104231, 86230, 68528, 35388, 32557),
}


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2025)


def key(fact):
    return (
        fact.geography.id,
        fact.filters["person.sex"],
        fact.filters["person.age_band"],
    )


def test_manifest_hashes_and_lf():
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))
    capture = manifest["source_capture_reference"]
    assert (DATA / capture["filename"]).resolve() == ZIP
    assert (
        sha256(ZIP.read_bytes()).hexdigest()
        == capture["sha256"]
        == "33910ea36437e39cfffd82ad82c759a2a8d1f2ab7662d45ce71c8ec9f336716c"
    )
    entry = manifest["files"][2025]
    data = (DATA / entry["filename"]).read_bytes()
    assert sha256(data).hexdigest() == entry["sha256"]
    assert len(data) == entry["size_bytes"]
    assert "\r" not in data.decode("utf-8")


def test_build_script_returns_the_committed_csv_bytes(tmp_path, monkeypatch):
    script = (
        Path(__file__).resolve().parents[1]
        / "scripts/build_statbel_population_60_plus_package.py"
    )
    spec = importlib.util.spec_from_file_location("statbel_60_plus_builder", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "OUTPUT", tmp_path)
    module.main()
    (built,) = tmp_path.iterdir()
    assert built.read_bytes() == (DATA / built.name).read_bytes()


def test_each_fact_declares_the_same_measure(facts):
    for f in facts:
        assert f.entity.name == "person"
        assert f.measure.concept == "people"
        assert f.measure.source_concept == "statbel.population_structure.population"
        assert f.measure.unit == "count"
        assert f.aggregation.method == "sum"


def test_package_cells_and_contract(facts):
    report = validate_source_package(ALIAS, year=2025)
    assert report.valid and not report.warnings, report.to_dict()
    cells = load_source_package(ALIAS).build_source_cells(2025)
    assert validate_source_cells(cells).valid
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    by_address = {c.address: c for c in cells}
    header = build_source_cell_key(by_address["J1"])
    for fact in facts:
        row = fact.layout.groupby_ordinal + 2
        value = by_address[f"J{row}"]
        assert by_address[f"A{row}"].raw_value == fact.layout.groupby_value_id
        assert value.raw_value == fact.value
        assert set(fact.source_cell_keys) == {header, build_source_cell_key(value)}


def test_single_age_sums_from_zip(facts):
    # Use region names independently of the builder's REFNIS mapping.
    regions = {
        "Brussels Hoofdstedelijk Gewest": "BE1",
        "Vlaams Gewest": "BE2",
        "Waals Gewest": "BE3",
    }
    ages = Counter()
    with ZipFile(ZIP) as archive, archive.open("TF_SOC_POP_STRUCT_2025.txt") as stream:
        for row in csv.DictReader(
            TextIOWrapper(stream, encoding="utf-8-sig"), delimiter="|"
        ):
            sex = {"M": "male", "F": "female"}[row["CD_SEX"]]
            ages[regions[row["TX_RGN_DESCR_NL"]], sex, int(row["CD_AGE"])] += int(
                row["MS_POPULATION"]
            )
    oldest = max(age for _, _, age in ages)
    expected = {}
    for region, sex in EUROSTAT:
        assert ages[region, sex, 59] > 0
        for band, (low, high) in BANDS.items():
            expected[region, sex, band] = sum(
                ages[region, sex, age] for age in range(low, (high or oldest) + 1)
            )
    assert len(facts) == len(expected) == 36
    assert {key(f): f.value for f in facts} == expected


def test_existing_65_plus_totals(facts):
    existing = load_source_package("statbel-population-structure-2025").build_facts(
        2025
    )
    expected = {key(f)[:2]: f.value for f in existing if key(f)[2] == "65_plus"}
    assert expected.keys() == EUROSTAT.keys()
    totals = Counter()
    for f in facts:
        if key(f)[2] != "60_64":
            totals[key(f)[:2]] += f.value
    assert totals == expected


@pytest.mark.parametrize("group", EUROSTAT)
def test_eurostat(facts, group):
    values = {key(f)[2]: f.value for f in facts if key(f)[:2] == group}
    for band, reference in zip(BANDS, EUROSTAT[group], strict=True):
        limit = 0.003 if reference >= 10000 else 0.005
        assert values[band] == pytest.approx(reference, rel=limit), band


def test_codes_labels_and_age_limits(facts):
    names = {
        "BE1": "Brussels Capital Region",
        "BE2": "Flemish Region",
        "BE3": "Walloon Region",
    }
    for f in facts:
        region, sex, band = key(f)
        low, high = BANDS[band]
        age = f"{low} to {high}" if high else "85 and over"
        assert f.geography.name == names[region]
        assert (f.geography.level, f.geography.vintage) == ("nuts1", "NUTS_2024")
        assert (
            f.period_coverage.start_date == f.period_coverage.end_date == "2025-01-01"
        )
        assert f.layout.groupby_value_id == f"{region.lower()}_{sex}_{band}"
        assert f.layout.groupby_value_label == f"{names[region]} {sex} aged {age}"
        assert f.dimension_value_labels["person.age_band"][band] == age
        bounds = [(">=", low, "years")]
        if high is not None:
            bounds.append(("<", high + 1, "years"))
        assert [
            (c.operator, c.value, c.unit)
            for c in f.constraints
            if c.variable == "person.age"
        ] == bounds
