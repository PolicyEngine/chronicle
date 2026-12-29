"""Eurostat lfst_r_lfe2estat: self-employed persons in Belgium's regions, 2025."""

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

ALIAS = "eurostat-lfst-r-lfe2estat-2025"
DATA = Path(__file__).resolve().parents[1] / "db/data/eurostat/lfst_r_lfe2estat_2025"
REGIONS = {
    "BE": "Belgium",
    "BE1": "Région de Bruxelles-Capitale/Brussels Hoofdstedelijk Gewest",
    "BE2": "Vlaams Gewest",
    "BE3": "Région wallonne",
}
# Persons, typed from Eurostat's table (thousands with one decimal).
PUBLISHED = {
    "M": {
        "BE": 452_800,
        "BE1": 49_400,
        "BE2": 294_400,
        "BE3": 108_900,
    },
    "F": {
        "BE": 242_300,
        "BE1": 20_400,
        "BE2": 159_400,
        "BE3": 62_500,
    },
}
ROUNDING = 100  # one unit of the published last digit


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2025)


@pytest.fixture(scope="module")
def cells(facts):
    return {(f.filters["sex"], f.filters["geo"]): f for f in facts}


@pytest.fixture(scope="module")
def cube():
    return json.loads((DATA / "lfst_r_lfe2estat_2025.json").read_text(encoding="utf-8"))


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
    assert len(content) == entry["size_bytes"] == 3643
    assert entry["sha256"] in entry["storage"]["r2"]["key"]
    assert cube["extension"]["id"] == "LFST_R_LFE2ESTAT"
    assert cube["updated"].startswith("2026-12-10")
    assert manifest["license_evidence_url"] == (
        "https://ec.europa.eu/eurostat/help/copyright-notice"
    )


def test_the_8_counts_are_the_published_ones(cells, facts):
    assert len(facts) == len(cells) == 8
    for sex, values in PUBLISHED.items():
        for region, value in values.items():
            assert cells[sex, region].value == value, (sex, region)
            assert type(cells[sex, region].value) is int


def test_there_is_one_fact_for_every_cell_of_the_file(cells, cube):
    assert cube["id"] == [
        "freq",
        "wstatus",
        "sex",
        "age",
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
    assert len(positions) == len(cube["value"]) == 8
    for position, codes in positions.items():
        code = dict(zip(cube["id"], codes, strict=True))
        fact = cells[code["sex"], code["geo"]]
        published = cube["value"][str(position)]
        assert fact.value == round(published * 1000)
        assert {name: str(fact.filters[name]) for name in cube["id"]} == code


@pytest.mark.parametrize("sex", PUBLISHED)
def test_the_regions_add_up_and_the_total_is_marked(cells, sex):
    facts = {region: cells[sex, region] for region in REGIONS}
    total = facts.pop("BE")
    assert total.layout.table_record_kind == "total"
    assert {fact.layout.table_record_kind for fact in facts.values()} == {"detail"}
    assert len(facts) == 3
    parts = sum(fact.value for fact in facts.values())
    assert abs(parts - total.value) <= ROUNDING


def test_each_fact_reports_for_its_own_region(cells):
    for (_, region), fact in cells.items():
        level = "country" if region == "BE" else "nuts1"
        assert (fact.geography.level, fact.geography.id) == (level, region)


def test_labels_are_eurostats_own_words(facts, cube):
    assert cube["dimension"]["geo"]["category"]["label"] == REGIONS
    for row in consumer_fact_rows(facts):
        labels = row["dimension_value_labels"]
        for name in cube["id"]:
            (code, label), *others = labels[name].items()
            assert not others
            assert label == cube["dimension"][name]["category"]["label"][code]
        assert not row.get("package_dimension_value_labels")
        assert row["layout"]["groupby_value_label"] == REGIONS[row["dimensions"]["geo"]]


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
    assert concepts == {"eurostat.lfst_r_lfe2estat.self_employed_persons"}
    rows = consumer_fact_rows(facts)
    for key in ("aggregate_fact_key", "semantic_fact_key"):
        assert len({row[key] for row in rows}) == 8


def test_the_definitions_travel_with_every_fact(facts):
    for row in consumer_fact_rows(facts):
        text = json.dumps(row)
        assert "employers and own-account workers, by their main job" in text
        assert "family workers are left out" in text
        assert "by the region where they live" in text
        assert "Average of 2025" in text
