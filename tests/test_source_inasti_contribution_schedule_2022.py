"""INASTI: the 2022 contribution schedule of the self-employed.

The amounts and labels below were typed from the PDF, not read from the package.
"""

import csv
import json
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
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

ALIAS = "inasti-self-employed-contribution-schedule-2022"
DATA = Path(__file__).resolve().parents[1] / (
    "db/data/inasti/self_employed_contribution_schedule_2022"
)
ITEM = "inasti.schedule_item"
# Euros a year, the PDF page and the section.
AMOUNTS = {
    "side_activity_threshold": ("1621.72", "4", "III, B"),
    "main_activity_minimum": ("14658.44", "2", "I, B, 2"),
    "intermediate_ceiling": ("63297.86", "2", "I, B, 2"),
    "maximum_ceiling": ("93281.02", "2", "I, B, 2"),
}
LABELS = {
    "side_activity_threshold": (
        "Side activity: nothing is due below this income, contributions are due from "
        "it on"
    ),
    "main_activity_minimum": (
        "Main activity, general schedule: contributions are paid on at least this "
        "income; first-time starters have a lower minimum in their first four quarters"
    ),
    "intermediate_ceiling": "The first rate applies up to this income",
    "maximum_ceiling": (
        "The second rate applies up to this income; none is paid on income above it"
    ),
}


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2022)


@pytest.fixture(scope="module")
def amounts(facts):
    return {fact.filters[ITEM]: Decimal(str(fact.value)) for fact in facts}


def test_the_package_is_valid_and_passes_the_suite(facts, tmp_path):
    report = validate_source_package(ALIAS, year=2022)
    assert report.valid and not report.warnings, report.to_dict()
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    suite = build_source_suite(ALIAS, tmp_path / "suite", year=2022)
    assert suite.valid and suite.agent_acceptance.valid, suite.to_dict()


def test_the_manifest_pins_the_file_and_the_archived_pdf():
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))
    entry = manifest["files"][2022]
    content = (DATA / entry["filename"]).read_bytes()
    assert sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"]
    assert entry["sha256"] in entry["storage"]["r2"]["key"]
    [document] = manifest["source_documents"]
    assert document["size_bytes"] == 255473
    assert document["sha256"] == (
        "120a62b457144999d8dd30a601dd39a15a0403267cde33d7e67e6f98937e8ac7"
    )
    # The publisher's own address no longer serves the folder.
    archive = "https://web.archive.org/web/20220802084203id_/"
    assert document["source_url"] == archive + document["publisher_url"]
    assert not list(DATA.glob("*.pdf"))


def test_the_four_amounts_are_the_published_ones(facts, amounts):
    assert len(facts) == 4
    assert amounts == {name: Decimal(text) for name, (text, *_) in AMOUNTS.items()}


def test_the_amounts_give_the_printed_quarterly_contributions(amounts):
    """The folder prints 83.11, 751.25 and 4,305.42 euros a quarter."""
    first, second = Decimal("0.2050"), Decimal("0.1416")

    def quarter(year):
        return (year / 4).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    ceiling = amounts["intermediate_ceiling"]
    above = amounts["maximum_ceiling"] - ceiling
    assert quarter(amounts["side_activity_threshold"] * first) == Decimal("83.11")
    assert quarter(amounts["main_activity_minimum"] * first) == Decimal("751.25")
    assert quarter(ceiling * first + above * second) == Decimal("4305.42")


def test_the_file_says_where_each_amount_is_printed():
    path = DATA / "inasti_contribution_schedule_2022.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        rows = {row["schedule_item"]: row for row in csv.DictReader(stream)}
    assert set(rows) == set(AMOUNTS)
    for name, (text, page, section) in AMOUNTS.items():
        row = rows[name]
        assert (row["amount_eur"], row["pdf_page"], row["section"]) == (
            text,
            page,
            section,
        )
        printed = f"{Decimal(text):,}".translate(str.maketrans(",.", ".,"))
        assert f"{printed} EUR" in row["source_text"]


def test_labels_say_what_each_amount_is(facts):
    labels = {}
    for row in consumer_fact_rows(facts):
        assert row["dimension_labels"] == {ITEM: "Line of the contribution schedule"}
        name = row["dimensions"][ITEM]
        assert row["dimension_value_labels"] == {ITEM: {name: LABELS[name]}}
        assert row["layout"]["groupby_value_label"] == LABELS[name]
        assert not row.get("package_dimension_value_labels")
        labels[name] = row["dimension_value_labels"][ITEM][name]
    assert labels == LABELS


def test_facts_are_legal_amounts_in_euros_for_2022(facts):
    for fact in facts:
        assert (fact.entity.name, fact.entity.role) == (
            "person",
            "self_employed_contributor",
        )
        assert (fact.measure.unit, fact.aggregation.method) == ("eur", "mean")
        assert (fact.geography.level, fact.geography.id) == ("country", "BE")
        assert (fact.period.type, fact.period.value) == ("calendar_year", 2022)
        assert fact.provenance_class == "administrative"


def test_the_meaning_of_the_income_travels_with_the_facts(facts):
    rows = consumer_fact_rows(facts)
    for key in ("aggregate_fact_key", "semantic_fact_key"):
        assert len({row[key] for row in rows}) == 4
    for row in rows:
        text = json.dumps(row)
        assert "before income tax" in text
        assert "The folder says only" in text
        assert "not an average of people" in text
        assert "This is the general schedule" in text
        assert "lower minimum income, 7,569.70 euros, in their first four" in text
