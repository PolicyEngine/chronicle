"""Independent checks of Statbel residents from 60 by marital status, 1 January 2025.

The counts and words below come from a reading of Statbel's ZIP by another script than
the one that builds the CSV.
"""

import csv
import importlib.util
from collections import Counter
from hashlib import sha256
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

import pytest
import yaml

from chronicle.consumer_contract import (
    consumer_fact_rows,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package, validate_source_package
from chronicle.sources.cells import build_source_cell_key, validate_source_cells

ALIAS = "statbel-population-structure-60-plus-marital-status-2025"
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "db/data/statbel/population_structure_60_plus_marital_status_2025"
SCRIPT = ROOT / "scripts/build_statbel_population_60_plus_marital_status_package.py"
ZIP = DATA.parent / "population_structure_nuts1_2025/TF_SOC_POP_STRUCT_2025.zip"
STATUS = "statbel.marital_status"
NAMES = {
    "BE1": "Brussels Capital Region",
    "BE2": "Flemish Region",
    "BE3": "Walloon Region",
}
BANDS = {
    "60_64": (60, 64),
    "65_69": (65, 69),
    "70_74": (70, 74),
    "75_79": (75, 79),
    "80_84": (80, 84),
    "85_plus": (85, None),
}
# CD_CIV_STS: TX_CIV_STS_NL and TX_CIV_STS_FR.
WORDS = {
    1: ("Ongehuwd", "Célibataire"),
    2: ("Gehuwd", "Marié"),
    3: ("Weduwstaat", "Veuf"),
    4: ("Gescheiden", "Divorcé"),
}
LABELS = {
    1: "Ongehuwd / Célibataire",
    2: "Gehuwd / Marié",
    3: "Weduwstaat / Veuf",
    4: "Gescheiden / Divorcé",
}
# Region, sex and status code, then the counts in BANDS order.
RESIDENTS = {
    ("BE1", "female", 1): (7709, 5067, 3437, 2485, 1460, 1575),
    ("BE1", "female", 2): (13797, 10880, 8462, 6392, 3529, 2228),
    ("BE1", "female", 3): (2135, 3277, 4459, 5515, 5480, 11126),
    ("BE1", "female", 4): (7182, 6263, 5307, 4237, 2626, 2317),
    ("BE1", "male", 1): (7707, 4472, 2583, 1463, 711, 543),
    ("BE1", "male", 2): (16872, 12818, 10445, 8124, 5324, 4234),
    ("BE1", "male", 3): (481, 616, 853, 1093, 1171, 2440),
    ("BE1", "male", 4): (5305, 4347, 3288, 2362, 1241, 801),
    ("BE2", "female", 1): (21975, 14698, 9520, 6115, 3894, 6652),
    ("BE2", "female", 2): (148321, 132662, 109087, 86502, 46959, 29197),
    ("BE2", "female", 3): (14415, 23389, 32791, 46320, 50510, 103978),
    ("BE2", "female", 4): (49766, 40477, 28985, 18954, 9747, 7397),
    ("BE2", "male", 1): (33435, 20746, 12118, 7764, 3795, 3442),
    ("BE2", "male", 2): (153235, 141662, 121385, 101015, 61330, 47350),
    ("BE2", "male", 3): (4646, 7380, 10590, 14778, 14868, 29399),
    ("BE2", "male", 4): (44438, 35842, 24614, 15071, 6803, 3865),
    ("BE3", "female", 1): (15605, 10023, 6358, 3985, 2044, 2641),
    ("BE3", "female", 2): (64931, 59633, 49724, 37827, 16481, 9583),
    ("BE3", "female", 3): (10534, 16790, 22993, 29716, 26509, 49980),
    ("BE3", "female", 4): (33185, 28571, 21499, 15204, 6824, 5376),
    ("BE3", "male", 1): (20939, 12392, 6856, 3761, 1524, 1267),
    ("BE3", "male", 2): (67023, 63452, 56164, 45910, 23184, 17292),
    ("BE3", "male", 3): (2837, 4519, 6322, 8144, 6543, 11583),
    ("BE3", "male", 4): (28561, 23808, 16869, 10706, 4140, 2416),
}
EXPECTED = {
    (region, sex, band, status): count
    for (region, sex, status), counts in RESIDENTS.items()
    for band, count in zip(BANDS, counts, strict=True)
}


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2025)


def key(fact):
    """Region, sex, age band and Statbel's status code, which Chronicle reads as int."""
    return (
        fact.geography.id,
        fact.filters["person.sex"],
        fact.filters["person.age_band"],
        fact.filters[STATUS],
    )


def test_every_value_is_statbels(facts):
    assert len(facts) == len(EXPECTED) == 144
    assert {key(f): f.value for f in facts} == EXPECTED


def test_statuses_add_up_to_the_existing_60_plus_counts(facts):
    existing = load_source_package(
        "statbel-population-structure-60-plus-2025"
    ).build_facts(2025)
    totals = Counter()
    for f in facts:
        totals[key(f)[:3]] += f.value
    assert len(existing) == len(totals) == 36
    assert totals == {
        (f.geography.id, f.filters["person.sex"], f.filters["person.age_band"]): f.value
        for f in existing
    }


def test_single_age_sums_from_zip(facts):
    # Use the names of regions and statuses, not the codes the builder reads.
    regions = {
        "Brussels Hoofdstedelijk Gewest": "BE1",
        "Vlaams Gewest": "BE2",
        "Waals Gewest": "BE3",
    }
    codes = {words: code for code, words in WORDS.items()}
    ages = Counter()
    with ZipFile(ZIP) as archive, archive.open("TF_SOC_POP_STRUCT_2025.txt") as stream:
        for row in csv.DictReader(
            TextIOWrapper(stream, encoding="utf-8-sig"), delimiter="|"
        ):
            code = codes[row["TX_CIV_STS_NL"], row["TX_CIV_STS_FR"]]
            assert row["CD_CIV_STS"] == str(code)
            sex = {"M": "male", "F": "female"}[row["CD_SEX"]]
            region = regions[row["TX_RGN_DESCR_NL"]]
            ages[region, sex, code, int(row["CD_AGE"])] += int(row["MS_POPULATION"])
    oldest = max(age for *_, age in ages)
    expected = {}
    for region, sex, code in RESIDENTS:
        # Age 59 has residents in every group; no band may hold them.
        assert ages[region, sex, code, 59] > 0
        for band, (low, high) in BANDS.items():
            expected[region, sex, band, code] = sum(
                ages[region, sex, code, age] for age in range(low, (high or oldest) + 1)
            )
    assert {key(f): f.value for f in facts} == expected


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


def test_build_script_returns_the_committed_csv_bytes(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("statbel_marital_builder", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "OUTPUT", tmp_path)
    module.main()
    (built,) = tmp_path.iterdir()
    assert built.read_bytes() == (DATA / built.name).read_bytes()


def test_package_cells_and_contract(facts):
    report = validate_source_package(ALIAS, year=2025)
    assert report.valid and not report.warnings, report.to_dict()
    cells = load_source_package(ALIAS).build_source_cells(2025)
    assert validate_source_cells(cells).valid
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    by_address = {c.address: c for c in cells}
    header = build_source_cell_key(by_address["M1"])
    for fact in facts:
        row = fact.layout.groupby_ordinal + 2
        value = by_address[f"M{row}"]
        assert by_address[f"A{row}"].raw_value == fact.layout.groupby_value_id
        assert value.raw_value == fact.value
        # Statbel's code and its two words, each in a column of its own.
        status = [by_address[f"{column}{row}"] for column in "IJK"]
        code = key(fact)[3]
        assert [cell.raw_value for cell in status] == [code, *WORDS[code]]
        assert set(fact.source_cell_keys) == {
            header,
            *map(build_source_cell_key, (*status, value)),
        }


def test_each_fact_declares_the_same_measure(facts):
    for f in facts:
        assert f.entity.name == "person"
        assert f.measure.concept == "people"
        assert f.measure.source_concept == "statbel.population_structure.population"
        assert f.measure.unit == "count"
        assert f.aggregation.method == "sum"


def test_labels_are_statbels_words(facts):
    rows = consumer_fact_rows(facts)
    seen = {}
    for f, row in zip(facts, rows, strict=True):
        code = key(f)[3]
        assert row["dimension_labels"][STATUS] == "Marital status"
        assert row["dimension_value_labels"][STATUS] == {str(code): LABELS[code]}
        assert STATUS not in (row.get("package_dimension_value_labels") or {})
        seen[code] = row["dimension_value_labels"][STATUS][str(code)]
    assert seen == LABELS == {code: " / ".join(w) for code, w in WORDS.items()}


def test_codes_labels_and_age_limits(facts):
    for f in facts:
        region, sex, band, code = key(f)
        low, high = BANDS[band]
        age = f"{low} to {high}" if high else "85 and over"
        assert f.geography.name == NAMES[region]
        assert (f.geography.level, f.geography.vintage) == ("nuts1", "NUTS_2024")
        assert (
            f.period_coverage.start_date == f.period_coverage.end_date == "2025-01-01"
        )
        assert f.layout.groupby_value_id == (
            f"{region.lower()}_{sex}_{band}_civ_sts_{code}"
        )
        assert f.layout.groupby_value_label == (
            f"{NAMES[region]} {sex} aged {age}, {LABELS[code]}"
        )
        assert f.dimension_value_labels["person.age_band"][band] == age
        limits = [("person.age", ">=", low, "years")]
        if high is not None:
            limits.append(("person.age", "<", high + 1, "years"))
        assert [(c.variable, c.operator, c.value, c.unit) for c in f.constraints] == [
            ("person.sex", "==", sex, None),
            ("person.age_band", "==", band, None),
            (STATUS, "==", code, None),
            *limits,
        ]
