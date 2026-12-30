"""Eurostat lfst_hhsety: self-employed share of people in work in Belgium, 2025."""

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

ALIAS = "eurostat-lfst-hhsety-2025"
DATA = Path(__file__).resolve().parents[1] / "db/data/eurostat/lfst_hhsety_2025"
KINDS = {
    "TOTAL": "Total",
    "A1_CH": "One adult with resident children",
    "A_CPL_CH": "Adult living in a couple with resident children",
    "A_CH": "Adult with resident children",
    "A_NCH": "Adult without resident children",
}
# Percentages, typed from Eurostat's table. Eurostat flags men, A1_CH (18.8), as low
# reliability; no fact carries it.
PUBLISHED = {
    "M": {
        "TOTAL": 16.8,
        "A_CPL_CH": 18.9,
        "A_CH": 19.1,
        "A_NCH": 14.5,
    },
    "F": {
        "TOTAL": 10.0,
        "A1_CH": 8.2,
        "A_CPL_CH": 12.0,
        "A_CH": 11.2,
        "A_NCH": 8.2,
    },
}


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2025)


@pytest.fixture(scope="module")
def cells(facts):
    return {(f.filters["sex"], f.filters["phhcomp"]): f for f in facts}


@pytest.fixture(scope="module")
def cube():
    return json.loads((DATA / "lfst_hhsety_2025.json").read_text(encoding="utf-8"))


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
    assert len(content) == entry["size_bytes"] == 3752
    assert entry["sha256"] in entry["storage"]["r2"]["key"]
    assert cube["extension"]["id"] == "LFST_HHSETY"
    assert cube["updated"].startswith("2026-12-10")
    assert manifest["license_evidence_url"] == (
        "https://ec.europa.eu/eurostat/help/copyright-notice"
    )


def test_the_9_percentages_are_the_published_ones(cells, facts):
    assert len(facts) == len(cells) == 9
    for sex, values in PUBLISHED.items():
        for kind, value in values.items():
            assert cells[sex, kind].value == value, (sex, kind)


def test_there_is_one_fact_for_every_cell_without_a_flag(cells, cube):
    assert cube["id"] == [
        "freq",
        "sex",
        "age",
        "phhcomp",
        "unit",
        "geo",
        "time",
    ]
    axes = [
        sorted(index, key=index.get)
        for name in cube["id"]
        for index in (cube["dimension"][name]["category"]["index"],)
    ]
    positions = dict(enumerate(product(*axes)))
    assert len(positions) == len(cube["value"]) == 10
    flagged = {
        (code["sex"], code["phhcomp"]): cube["status"][position]
        for position in cube["status"]
        for code in (dict(zip(cube["id"], positions[int(position)], strict=True)),)
    }
    assert flagged == {("M", "A1_CH"): "u"}
    assert cube["extension"]["status"]["label"] == {"u": "low reliability"}
    assert not set(flagged) & set(cells)
    for position, codes in positions.items():
        code = dict(zip(cube["id"], codes, strict=True))
        if str(position) in cube["status"]:
            continue
        fact = cells[code["sex"], code["phhcomp"]]
        published = cube["value"][str(position)]
        assert fact.value == published
        assert {name: str(fact.filters[name]) for name in cube["id"]} == code


def test_the_flagged_cell_reaches_no_fact(facts, cube):
    """Men, one adult with resident children: 18.8, flagged "u"."""
    assert cube["value"]["1"] == 18.8 and cube["status"] == {"1": "u"}
    for fact in facts:
        assert (fact.filters["sex"], fact.filters["phhcomp"]) != ("M", "A1_CH")
        assert fact.value != 18.8


def test_the_wider_groups_are_marked(cells):
    for (sex, kind), fact in cells.items():
        expected = "total" if kind in {"TOTAL", "A_CH"} else "detail"
        assert fact.layout.table_record_kind == expected, (sex, kind)


@pytest.mark.parametrize("sex", ["F", "M"])
def test_a_wider_group_lies_between_its_parts(cells, sex):
    value = {kind: fact.value for (s, kind), fact in cells.items() if s == sex}
    low, high = sorted((value["A_CH"], value["A_NCH"]))
    assert 0 < low <= value["TOTAL"] <= high < 100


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


def test_facts_are_survey_rates_in_percent_for_2025(facts):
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
            "rate",
            "percent",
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
    assert concepts == {"eurostat.lfst_hhsety.self_employed_share_of_employed_persons"}
    rows = consumer_fact_rows(facts)
    for key in ("aggregate_fact_key", "semantic_fact_key"):
        assert len({row[key] for row in rows}) == 9


def test_the_definitions_travel_with_every_fact(facts):
    for row in consumer_fact_rows(facts):
        text = json.dumps(row)
        assert "as a percentage of all employed persons" in text
        assert "does not print this base; it is inferred" in text
        assert "member under 18, an adult one of 18 or over" in text
        assert "Yearly figure for 2025" in text
