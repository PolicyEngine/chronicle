"""Independent checks of Statbel residents aged 15 to 59 on 1 January 2025."""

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

ALIAS = "statbel-population-structure-15-to-59-2025"
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "db/data/statbel/population_structure_15_to_59_2025"
SCRIPT = ROOT / "scripts/build_statbel_population_15_to_59_package.py"
ZIP = DATA.parent / "population_structure_nuts1_2025/TF_SOC_POP_STRUCT_2025.zip"
BANDS = {f"{low}_{low + 4}": low for low in range(15, 60, 5)}
NAMES = {
    "BE1": "Brussels Capital Region",
    "BE2": "Flemish Region",
    "BE3": "Walloon Region",
}
# Eurostat demo_r_pjangrp3, 1 January 2025, table of 10 December 2026, in BANDS order.
EUROSTAT = {
    ("BE1", "female"): (37885, 44284, 57818, 55626, 49311, 46009, 42728, 39175, 34931),
    ("BE1", "male"): (39812, 43920, 54373, 55029, 49457, 45952, 44785, 41667, 37125),
    ("BE2", "female"): (191644, 185669, 199687, 219106, 218748, 222987, 215050, 218181, 228852),
    ("BE2", "male"): (204657, 197151, 206072, 220928, 217573, 222552, 216398, 222040, 234524),
    ("BE3", "female"): (111613, 110721, 108298, 117439, 122897, 119921, 116928, 124906, 123606),
    ("BE3", "male"): (118529, 117693, 113940, 119501, 122311, 118806, 116738, 125274, 122406),
}  # fmt: skip
GROUPS = {(region, sex) for region in NAMES for sex in ("female", "male")}


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2025)


@pytest.fixture(scope="module")
def ages():
    """Residents by region, sex and single year of age, from the ZIP."""
    # Use region names independently of the builder's REFNIS mapping.
    regions = {
        "Brussels Hoofdstedelijk Gewest": "BE1",
        "Vlaams Gewest": "BE2",
        "Waals Gewest": "BE3",
    }
    counts = Counter()
    with ZipFile(ZIP) as archive, archive.open("TF_SOC_POP_STRUCT_2025.txt") as stream:
        for row in csv.DictReader(
            TextIOWrapper(stream, encoding="utf-8-sig"), delimiter="|"
        ):
            sex = {"M": "male", "F": "female"}[row["CD_SEX"]]
            counts[regions[row["TX_RGN_DESCR_NL"]], sex, int(row["CD_AGE"])] += int(
                row["MS_POPULATION"]
            )
    return counts


def key(fact):
    return (
        fact.geography.id,
        fact.filters["person.sex"],
        fact.filters["person.age_band"],
    )


def test_build_script_returns_the_committed_csv_bytes(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("statbel_15_to_59_builder", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "OUTPUT", tmp_path)
    module.main()
    (built,) = tmp_path.iterdir()
    assert built.read_bytes() == (DATA / built.name).read_bytes()


def test_manifest_hashes_licence_and_lf():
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
    assert manifest["license"] == "CC BY 4.0"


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


def test_each_fact_declares_the_same_measure(facts):
    for f in facts:
        assert f.entity.name == "person"
        assert f.measure.concept == "people"
        assert f.measure.source_concept == "statbel.population_structure.population"
        assert f.measure.unit == "count"
        assert f.aggregation.method == "sum"


def test_single_age_sums_from_zip(facts, ages):
    # Ages 14 and 60 have residents in every group; no band may hold them.
    for group in GROUPS:
        assert ages[*group, 14] > 0 and ages[*group, 60] > 0
    expected = {
        (*group, band): sum(ages[*group, age] for age in range(low, low + 5))
        for group in GROUPS
        for band, low in BANDS.items()
    }
    assert len(facts) == len(expected) == 54
    assert {key(f): f.value for f in facts} == expected


def test_eurostat_counts_somewhat_more_people(facts):
    """Statbel's file holds fewer young adults than Eurostat's table.

    The gap is widest for Brussels men aged 25 to 29 (4.1%). Neither publisher's
    page was found to explain it. These limits describe the gap on the day it was
    read; they don't say which count is right.
    """
    values = {key(f): f.value for f in facts}
    assert len(EUROSTAT) == 6
    for group, reference in EUROSTAT.items():
        for band, count in zip(BANDS, reference, strict=True):
            assert -0.05 < values[*group, band] / count - 1 < 0.003, (group, band)
    assert sum(map(sum, EUROSTAT.values())) - sum(values.values()) == 47_416


def test_sums_agree_with_the_existing_packages(facts, ages):
    """0-17 and 18-64 split at 18; the five-year bands split at 15 and 60."""
    broad = {
        key(f): f.value
        for f in load_source_package("statbel-population-structure-2025").build_facts(
            2025
        )
    }
    older = {
        key(f): f.value
        for f in load_source_package(
            "statbel-population-structure-60-plus-2025"
        ).build_facts(2025)
    }
    bands = {key(f): f.value for f in facts}
    for group in GROUPS:
        from_20 = sum(bands[*group, b] for b, low in BANDS.items() if low >= 20)
        aged_60_to_64 = older[*group, "60_64"]
        assert (
            ages[*group, 18] + ages[*group, 19] + from_20 + aged_60_to_64
            == broad[*group, "18_64"]
        )
        under_15 = sum(ages[*group, age] for age in range(15))
        assert (
            under_15 + bands[*group, "15_19"] - ages[*group, 18] - ages[*group, 19]
            == broad[*group, "0_17"]
        )


def test_codes_labels_and_age_limits(facts):
    for f in facts:
        region, sex, band = key(f)
        low = BANDS[band]
        age = f"{low} to {low + 4}"
        assert f.geography.name == NAMES[region]
        assert (f.geography.level, f.geography.vintage) == ("nuts1", "NUTS_2024")
        assert (
            f.period_coverage.start_date == f.period_coverage.end_date == "2025-01-01"
        )
        assert f.layout.groupby_value_id == f"{region.lower()}_{sex}_{band}"
        assert f.layout.groupby_value_label == f"{NAMES[region]} {sex} aged {age}"
        assert f.dimension_value_labels["person.age_band"][band] == age
        assert [
            (c.operator, c.value, c.unit)
            for c in f.constraints
            if c.variable == "person.age"
        ] == [(">=", low, "years"), ("<", low + 5, "years")]
