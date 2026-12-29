"""Eurostat lfsa_egaps: self-employed persons in Belgium by sex and age, 2025."""

import json
from hashlib import sha256
from itertools import product
from pathlib import Path

import pytest
import yaml

from chronicle.consumer_contract import (
    consumer_fact_rows,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package, validate_source_package
from chronicle.suite import build_source_suite

ALIAS = "eurostat-lfsa-egaps-2025"
DATA = Path(__file__).resolve().parents[1] / "db/data/eurostat/lfsa_egaps_2025"
AGES = {
    "Y_GE15": "15 years or over",
    "Y15-24": "From 15 to 24 years",
    "Y25-29": "From 25 to 29 years",
    "Y30-34": "From 30 to 34 years",
    "Y35-39": "From 35 to 39 years",
    "Y40-44": "From 40 to 44 years",
    "Y45-49": "From 45 to 49 years",
    "Y50-54": "From 50 to 54 years",
    "Y55-59": "From 55 to 59 years",
    "Y60-64": "From 60 to 64 years",
    "Y_GE65": "65 years or over",
}
# Persons, typed from Eurostat's table (thousands with one decimal).
PUBLISHED = {
    "T": {
        "Y_GE15": 740_800,
        "Y15-24": 19_800,
        "Y25-29": 48_400,
        "Y30-34": 81_700,
        "Y35-39": 93_800,
        "Y40-44": 99_000,
        "Y45-49": 98_700,
        "Y50-54": 88_300,
        "Y55-59": 92_300,
        "Y60-64": 73_200,
        "Y_GE65": 45_700,
    },
    "M": {
        "Y_GE15": 485_200,
        "Y15-24": 12_800,
        "Y25-29": 27_700,
        "Y30-34": 50_900,
        "Y35-39": 59_100,
        "Y40-44": 64_900,
        "Y45-49": 66_600,
        "Y50-54": 57_900,
        "Y55-59": 64_000,
        "Y60-64": 48_900,
        "Y_GE65": 32_500,
    },
    "F": {
        "Y_GE15": 255_600,
        "Y15-24": 7_000,
        "Y25-29": 20_700,
        "Y30-34": 30_800,
        "Y35-39": 34_700,
        "Y40-44": 34_100,
        "Y45-49": 32_000,
        "Y50-54": 30_400,
        "Y55-59": 28_300,
        "Y60-64": 24_300,
        "Y_GE65": 13_200,
    },
}
ROUNDING = 100  # one unit of the published last digit


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2025)


@pytest.fixture(scope="module")
def cells(facts):
    return {(f.filters["sex"], f.filters["age"]): f for f in facts}


@pytest.fixture(scope="module")
def cube():
    return json.loads((DATA / "lfsa_egaps_2025.json").read_text(encoding="utf-8"))


def test_the_package_is_valid_and_passes_the_suite(facts, tmp_path):
    report = validate_source_package(ALIAS, year=2025)
    assert report.valid and not report.warnings, report.to_dict()
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    suite = build_source_suite(ALIAS, tmp_path / "suite", year=2025)
    assert suite.valid and suite.agent_acceptance.valid, suite.to_dict()


def test_the_manifest_pins_eurostats_own_bytes(cube):
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))
    entry = manifest["files"][2025]
    content = (DATA / entry["filename"]).read_bytes()
    assert sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"] == 4133
    assert entry["sha256"] in entry["storage"]["r2"]["key"]
    assert cube["extension"]["id"] == "LFSA_EGAPS"
    assert cube["updated"].startswith("2026-12-10")
    assert manifest["license_evidence_url"] == (
        "https://ec.europa.eu/eurostat/help/copyright-notice"
    )


def test_the_33_counts_are_the_published_ones(cells, facts):
    assert len(facts) == len(cells) == 33
    for sex, values in PUBLISHED.items():
        for age, value in values.items():
            assert cells[sex, age].value == value, (sex, age)
            assert type(cells[sex, age].value) is int


def test_there_is_one_fact_for_every_cell_of_the_file(cells, cube):
    assert cube["id"] == [
        "freq",
        "unit",
        "sex",
        "age",
        "wstatus",
        "geo",
        "time",
    ]
    # Eurostat flags no cell as unreliable, provisional or broken in series.
    assert "status" not in cube
    axes = [
        sorted(index, key=index.get)
        for name in cube["id"]
        for index in (cube["dimension"][name]["category"]["index"],)
    ]
    positions = dict(enumerate(product(*axes)))
    assert len(positions) == len(cube["value"]) == 33
    for position, codes in positions.items():
        code = dict(zip(cube["id"], codes, strict=True))
        fact = cells[code["sex"], code["age"]]
        published = cube["value"][str(position)]
        assert fact.value == round(published * 1000)
        assert {name: str(fact.filters[name]) for name in cube["id"]} == code


@pytest.mark.parametrize("sex", PUBLISHED)
def test_the_ages_add_up_within_rounding(cells, sex):
    parts = [cells[sex, age].value for age in AGES if age != "Y_GE15"]
    assert len(parts) == 10
    assert abs(sum(parts) - cells[sex, "Y_GE15"].value) <= ROUNDING


@pytest.mark.parametrize("age", AGES)
def test_women_and_men_add_up_within_rounding(cells, age):
    both = cells["F", age].value + cells["M", age].value
    assert abs(both - cells["T", age].value) <= ROUNDING


def test_totals_are_marked_and_the_details_count_everybody_once(cells):
    details = []
    for (sex, age), fact in cells.items():
        if sex == "T" or age == "Y_GE15":
            assert fact.layout.table_record_kind == "total", (sex, age)
        else:
            assert fact.layout.table_record_kind == "detail", (sex, age)
            details.append(fact.value)
    assert len(details) == 20
    assert abs(sum(details) - cells["T", "Y_GE15"].value) <= ROUNDING


def test_labels_are_eurostats_own_words(facts, cube):
    assert cube["dimension"]["age"]["category"]["label"] == AGES
    for row in consumer_fact_rows(facts):
        labels = row["dimension_value_labels"]
        for name in cube["id"]:
            (code, label), *others = labels[name].items()
            assert not others
            if name == "geo":  # like every Eurostat package, the code
                assert (code, label) == ("BE", "BE")
                continue
            assert label == cube["dimension"][name]["category"]["label"][code]
        assert not row.get("package_dimension_value_labels")
        assert row["layout"]["groupby_value_label"] == AGES[row["dimensions"]["age"]]


def test_facts_are_survey_sums_of_persons_for_2025(facts):
    assert {
        (
            fact.provenance_class,
            fact.survey_instrument,
            fact.assertion,
            fact.aggregation.method,
            fact.measure.unit,
            fact.entity.name,
            fact.period.type,
            fact.period.value,
            fact.geography.level,
            fact.geography.id,
        )
        for fact in facts
    } == {
        (
            "survey_aggregate",
            "EU Labour Force Survey",
            "observation",
            "sum",
            "count",
            "person",
            "calendar_year",
            2025,
            "country",
            "BE",
        )
    }
    assert {
        (
            fact.period_coverage.basis,
            fact.period_coverage.start_date,
            fact.period_coverage.end_date,
        )
        for fact in facts
    } == {("survey_reference", "2025-01-01", "2025-12-31")}


def test_there_is_one_concept_and_every_key_is_distinct(facts):
    concepts = {fact.measure.concept for fact in facts}
    assert concepts == {"eurostat.lfsa_egaps.self_employed_persons"}
    rows = consumer_fact_rows(facts)
    for key in ("aggregate_fact_key", "semantic_fact_key"):
        assert len({row[key] for row in rows}) == 33


def test_the_definitions_travel_with_every_fact(facts):
    for row in consumer_fact_rows(facts):
        text = json.dumps(row)
        assert "employers and own-account workers, by their main job" in text
        assert "family workers are left out" in text
        assert "Average of 2025" in text
