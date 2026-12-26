"""Eurostat lfst_hhindws: people aged 25 to 49 in Belgium by household and work, 2025."""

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

ALIAS = "eurostat-lfst-hhindws-2025"
DATA = Path(__file__).resolve().parents[1] / "db/data/eurostat/lfst_hhindws_2025"
KINDS = {
    "TOTAL": "Total",
    "A1_CH": "One adult with resident children",
    "A_CPL_CH": "Adult living in a couple with resident children",
    "A_OTH_CH": "Adult living in another type of household with resident children",
    "A_CH": "Adult with resident children",
    "A_NCH": "Adult without resident children",
}
# Persons, typed from Eurostat's table (thousands with one decimal), in KINDS' order.
PUBLISHED = {
    ("F", "POP"): (1_901_500, 152_800, 781_400, 225_800, 1_160_000, 741_500),
    ("F", "EMP"): (1_485_600, 102_300, 636_800, 152_300, 891_400, 594_200),
    ("M", "POP"): (1_888_100, 25_200, 727_500, 145_200, 897_900, 990_200),
    ("M", "EMP"): (1_607_200, 21_600, 673_300, 120_500, 815_300, 791_900),
}
ROUNDING = 100  # one unit of the published last digit


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2025)


@pytest.fixture(scope="module")
def cells(facts):
    return {
        (f.filters["sex"], f.filters["wstatus"], f.filters["phhcomp"]): f for f in facts
    }


@pytest.fixture(scope="module")
def cube():
    return json.loads((DATA / "lfst_hhindws_2025.json").read_text(encoding="utf-8"))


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
    assert len(content) == entry["size_bytes"] == 4136
    assert entry["sha256"] in entry["storage"]["r2"]["key"]
    assert cube["extension"]["id"] == "LFST_HHINDWS"
    assert cube["updated"].startswith("2026-12-10")
    assert manifest["license_evidence_url"] == (
        "https://ec.europa.eu/eurostat/help/copyright-notice"
    )


def test_the_24_counts_are_the_published_ones(cells, facts):
    assert len(facts) == len(cells) == 24
    for (sex, status), values in PUBLISHED.items():
        for kind, value in zip(KINDS, values, strict=True):
            assert cells[sex, status, kind].value == value, (sex, status, kind)


def test_there_is_one_fact_for_every_cell_of_the_file(cells, cube):
    assert cube["id"] == [
        "freq",
        "sex",
        "age",
        "phhcomp",
        "unit",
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
    assert len(positions) == len(cube["value"]) == 24
    for position, codes in positions.items():
        code = dict(zip(cube["id"], codes, strict=True))
        assert (code["freq"], code["age"], code["unit"], code["geo"], code["time"]) == (
            "A",
            "Y25-49",
            "THS_PER",
            "BE",
            "2025",
        )
        fact = cells[code["sex"], code["wstatus"], code["phhcomp"]]
        published = cube["value"][str(position)]
        assert fact.value == round(published * 1000)
        assert {name: str(fact.filters[name]) for name in cube["id"]} == code


@pytest.mark.parametrize(("sex", "status"), PUBLISHED)
def test_the_parts_add_up_within_rounding(cells, sex, status):
    value = {kind: cells[sex, status, kind].value for kind in KINDS}
    assert abs(value["A_CH"] + value["A_NCH"] - value["TOTAL"]) <= ROUNDING
    with_children = value["A1_CH"] + value["A_CPL_CH"] + value["A_OTH_CH"]
    assert abs(with_children - value["A_CH"]) <= ROUNDING


@pytest.mark.parametrize(("sex", "status"), PUBLISHED)
def test_totals_are_marked_and_the_details_count_everybody_once(cells, sex, status):
    facts = {kind: cells[sex, status, kind] for kind in KINDS}
    record_kinds = {kind: fact.layout.table_record_kind for kind, fact in facts.items()}
    assert record_kinds == {
        "TOTAL": "total",
        "A1_CH": "detail",
        "A_CPL_CH": "detail",
        "A_OTH_CH": "detail",
        "A_CH": "total",
        "A_NCH": "detail",
    }
    details = sum(
        fact.value for kind, fact in facts.items() if record_kinds[kind] == "detail"
    )
    assert abs(details - facts["TOTAL"].value) <= 2 * ROUNDING


@pytest.mark.parametrize("sex", ["F", "M"])
@pytest.mark.parametrize("kind", KINDS)
def test_people_in_work_are_fewer_than_people(cells, sex, kind):
    assert 0 < cells[sex, "EMP", kind].value < cells[sex, "POP", kind].value


def test_labels_are_eurostats_own_words(facts, cube):
    assert cube["dimension"]["phhcomp"]["category"]["label"] == KINDS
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
            row["layout"]["groupby_value_label"] == KINDS[row["dimensions"]["phhcomp"]]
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
        ("POP", "eurostat.lfst_hhindws.population"): 12,
        ("EMP", "eurostat.lfst_hhindws.employed_persons"): 12,
    }
    rows = consumer_fact_rows(facts)
    for key in ("aggregate_fact_key", "semantic_fact_key"):
        assert len({row[key] for row in rows}) == 24


def test_the_definitions_travel_with_every_fact(facts):
    for row in consumer_fact_rows(facts):
        text = json.dumps(row)
        assert "member under 18, an adult one of 18 or over" in text
        assert "Average of 2025" in text
        if row["dimensions"]["wstatus"] == "EMP":
            assert "employees and the self-employed" in text
