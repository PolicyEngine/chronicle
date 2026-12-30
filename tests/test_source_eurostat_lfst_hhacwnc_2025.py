"""Eurostat lfst_hhacwnc: women aged 25 to 49 in Belgium by youngest child, 2025."""

import json
from collections import Counter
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

ALIAS = "eurostat-lfst-hhacwnc-2025"
DATA = Path(__file__).resolve().parents[1] / "db/data/eurostat/lfst_hhacwnc_2025"
AGES_OF_YOUNGEST = {
    "TOTAL": "Total",
    "Y_LT6": "Less than 6 years",
    "Y6-11": "From 6 to 11 years",
    "Y_GE12": "12 years or over",
    "NAP": "Not applicable",
}
# Persons, typed from Eurostat's table (thousands with one decimal).
PUBLISHED = {
    "POP": {
        "TOTAL": 1_901_500,
        "Y_LT6": 520_100,
        "Y6-11": 367_900,
        "Y_GE12": 272_000,
        "NAP": 741_500,
    },
    "EMP": {
        "TOTAL": 1_485_600,
        "Y_LT6": 378_500,
        "Y6-11": 290_400,
        "Y_GE12": 222_400,
        "NAP": 594_200,
    },
}
ROUNDING = 100  # one unit of the published last digit


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2025)


@pytest.fixture(scope="module")
def cells(facts):
    return {(f.filters["wstatus"], f.filters["agechild"]): f for f in facts}


@pytest.fixture(scope="module")
def cube():
    return json.loads((DATA / "lfst_hhacwnc_2025.json").read_text(encoding="utf-8"))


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
    assert len(content) == entry["size_bytes"] == 3924
    assert entry["sha256"] in entry["storage"]["r2"]["key"]
    assert cube["extension"]["id"] == "LFST_HHACWNC"
    assert cube["updated"].startswith("2026-12-10")
    assert manifest["license_evidence_url"] == (
        "https://ec.europa.eu/eurostat/help/copyright-notice"
    )


def test_the_10_counts_are_the_published_ones(cells, facts):
    assert len(facts) == len(cells) == 10
    for status, values in PUBLISHED.items():
        for age, value in values.items():
            assert cells[status, age].value == value, (status, age)
            assert type(cells[status, age].value) is int


def test_there_is_one_fact_for_every_cell_of_the_file(cells, cube):
    assert cube["id"] == [
        "freq",
        "sex",
        "age",
        "n_child",
        "agechild",
        "wstatus",
        "unit",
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
    assert len(positions) == len(cube["value"]) == 10
    for position, codes in positions.items():
        code = dict(zip(cube["id"], codes, strict=True))
        fact = cells[code["wstatus"], code["agechild"]]
        published = cube["value"][str(position)]
        assert fact.value == round(published * 1000)
        assert {name: str(fact.filters[name]) for name in cube["id"]} == code


@pytest.mark.parametrize("status", PUBLISHED)
def test_the_ages_add_up_and_the_total_is_marked(cells, status):
    facts = {age: cells[status, age] for age in AGES_OF_YOUNGEST}
    total = facts.pop("TOTAL")
    assert total.layout.table_record_kind == "total"
    assert {fact.layout.table_record_kind for fact in facts.values()} == {"detail"}
    assert len(facts) == 4
    parts = sum(fact.value for fact in facts.values())
    assert abs(parts - total.value) <= ROUNDING


@pytest.mark.parametrize("age", AGES_OF_YOUNGEST)
def test_women_in_work_are_fewer_than_women(cells, age):
    assert 0 < cells["EMP", age].value < cells["POP", age].value


def test_labels_are_eurostats_own_words(facts, cube):
    assert cube["dimension"]["agechild"]["category"]["label"] == AGES_OF_YOUNGEST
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
        assert (
            row["layout"]["groupby_value_label"]
            == AGES_OF_YOUNGEST[row["dimensions"]["agechild"]]
        )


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


def test_population_and_people_in_work_are_two_concepts(facts):
    assert Counter(
        (fact.filters["wstatus"], fact.measure.concept) for fact in facts
    ) == {
        ("POP", "eurostat.lfst_hhacwnc.population"): 5,
        ("EMP", "eurostat.lfst_hhacwnc.employed_persons"): 5,
    }
    rows = consumer_fact_rows(facts)
    for key in ("aggregate_fact_key", "semantic_fact_key"):
        assert len({row[key] for row in rows}) == 10


def test_the_definitions_travel_with_every_fact(facts):
    for row in consumer_fact_rows(facts):
        text = json.dumps(row)
        assert "The age is that of the youngest child" in text
        assert "not applicable means no child" in text
        assert "Yearly figure for 2025" in text
        if row["dimensions"]["wstatus"] == "EMP":
            assert "employees and the self-employed" in text
