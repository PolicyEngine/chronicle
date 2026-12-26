"""INASTI: self-employed people in Belgium by class of income of 2022.

The counts and edges below were typed from the two PDFs, not read from the package.
"""

import csv
import json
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

ALIAS = "inasti-self-employed-income-classes-2022"
DATA = Path(__file__).resolve().parents[1] / (
    "db/data/inasti/self_employed_income_classes_2022"
)
# Class: people, lower edge, is it in the class, upper edge, is it in the class.
MAIN = {
    "zero_or_less": (37_104, None, None, "zero", "yes"),
    "positive_below_main_minimum": (168_623, "one_cent", "yes", "main_minimum", "no"),
    "main_minimum_to_intermediate": (
        439_342,
        "main_minimum",
        "yes",
        "intermediate_threshold",
        "yes",
    ),
    "intermediate_to_maximum": (
        33_225,
        "intermediate_threshold",
        "no",
        "main_maximum",
        "yes",
    ),
    "above_maximum": (22_884, "main_maximum", "no", None, None),
}
SIDE = {
    "zero_or_less": (73_229, None, None, "zero", "yes"),
    "positive_below_side_threshold": (63_215, "zero", "no", "side_threshold", "no"),
    "side_threshold_to_main_minimum": (
        70_463,
        "side_threshold",
        "yes",
        "main_minimum",
        "no",
    ),
    "main_minimum_to_intermediate": (
        17_181,
        "main_minimum",
        "yes",
        "intermediate_threshold",
        "yes",
    ),
    "intermediate_to_maximum": (
        545,
        "intermediate_threshold",
        "no",
        "main_maximum",
        "yes",
    ),
    "above_maximum": (329, "main_maximum", "no", None, None),
}
CLASSES = {"main": MAIN, "side": SIDE}
KNOWN = {"main": 701_178, "side": 224_962}
UNKNOWN = {"main": 94_103, "side": 98_532}
# Printed in Tabel A 9 and Tableau 7; not facts.
EVERYBODY = {"main": 795_281, "side": 323_494}
EDGES = ("lower_edge", "lower_edge_included", "upper_edge", "upper_edge_included")
DIMENSION_LABELS = {
    "activity": "Main or side activity",
    "income_status": "Whether INASTI knows the income",
    "income_class": "Class of final income of 2022",
    "lower_edge": "Lower edge of the class",
    "lower_edge_included": "Lower edge in the class",
    "upper_edge": "Upper edge of the class",
    "upper_edge_included": "Upper edge in the class",
}
VALUE_LABELS = {
    "activity": {
        "main": "Main activity (hoofdberoep)",
        "side": "Side activity (bijberoep)",
    },
    "income_status": {
        "known": "Income known (Inkomensgegevens beschikbaar)",
        "unknown": "Income not known (Inkomensgegevens niet beschikbaar)",
    },
    "income_class": {
        "all": "All people whose income is known",
        "zero_or_less": "Income of zero or less",
        "positive_below_main_minimum": (
            "From 0.01 euro to below the minimum threshold of the main activity"
        ),
        "positive_below_side_threshold": (
            "Above zero, below the threshold of the side activity"
        ),
        "side_threshold_to_main_minimum": (
            "From the threshold of the side activity to below the minimum threshold of "
            "the main activity"
        ),
        "main_minimum_to_intermediate": (
            "From the minimum threshold of the main activity to the intermediate "
            "threshold, both included"
        ),
        "intermediate_to_maximum": (
            "Above the intermediate threshold, up to and including the maximum "
            "threshold"
        ),
        "above_maximum": "Above the maximum threshold of the main activity",
    },
    "lower_edge": {
        "zero": "0 euro",
        "one_cent": "0.01 euro",
        "side_threshold": "Threshold of the side activity (Drempel bijberoep)",
        "main_minimum": (
            "Minimum threshold of the main activity (Minimumdrempel hoofdberoep)"
        ),
        "intermediate_threshold": "Intermediate threshold (Tussendrempel)",
        "main_maximum": (
            "Maximum threshold of the main activity (Maximale drempel hoofdberoep)"
        ),
    },
    "lower_edge_included": {
        "yes": "The lower edge is in the class",
        "no": "The lower edge is not in the class",
    },
    "upper_edge": {
        "zero": "0 euro",
        "side_threshold": "Threshold of the side activity (Drempel bijberoep)",
        "main_minimum": (
            "Minimum threshold of the main activity (Minimumdrempel hoofdberoep)"
        ),
        "intermediate_threshold": "Intermediate threshold (Tussendrempel)",
        "main_maximum": (
            "Maximum threshold of the main activity (Maximale drempel hoofdberoep)"
        ),
    },
    "upper_edge_included": {
        "yes": "The upper edge is in the class",
        "no": "The upper edge is not in the class",
    },
}


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2022)


@pytest.fixture(scope="module")
def cells(facts):
    return {
        (
            fact.filters["inasti.activity"],
            fact.filters["inasti.income_status"],
            fact.filters.get("inasti.income_class"),
        ): fact
        for fact in facts
    }


def test_the_package_is_valid_and_passes_the_suite(facts, tmp_path):
    report = validate_source_package(ALIAS, year=2022)
    assert report.valid and not report.warnings, report.to_dict()
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    suite = build_source_suite(ALIAS, tmp_path / "suite", year=2022)
    assert suite.valid and suite.agent_acceptance.valid, suite.to_dict()


def test_the_manifest_pins_the_file_and_the_two_pdfs():
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))
    entry = manifest["files"][2022]
    content = (DATA / entry["filename"]).read_bytes()
    assert sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"]
    assert entry["sha256"] in entry["storage"]["r2"]["key"]
    assert {
        item["document"]: (item["size_bytes"], item["sha256"])
        for item in manifest["source_documents"]
    } == {
        "annex": (
            848797,
            "a7580ee2a86e4303fed977b43e8417b52dd05e02f7ca53b54c4de0a419f29b8c",
        ),
        "report": (
            987560,
            "65d5cefd5635eac10a288ef3efcbe8a6b4c32d6ef1dc53ef7610c555e69d24a8",
        ),
    }
    assert not list(DATA.glob("*.pdf"))


def test_the_15_counts_are_the_published_ones(facts, cells):
    expected = {}
    for activity, classes in CLASSES.items():
        for name, (people, *_) in classes.items():
            expected[activity, "known", name] = people
        expected[activity, "known", "all"] = KNOWN[activity]
        expected[activity, "unknown", None] = UNKNOWN[activity]
    assert len(facts) == len(cells) == 15
    assert {key: fact.value for key, fact in cells.items()} == expected
    assert {type(fact.value) for fact in facts} == {int}


@pytest.mark.parametrize("activity", CLASSES)
def test_each_class_carries_its_edges_as_published(cells, activity):
    for name, (_, *edges) in CLASSES[activity].items():
        fact = cells[activity, "known", name]
        found = [fact.filters.get(f"inasti.{edge}") for edge in EDGES]
        assert found == edges, name
        constraints = {(c.variable, c.operator): c.value for c in fact.constraints}
        for edge, value in zip(EDGES, edges, strict=True):
            assert constraints.get((f"inasti.{edge}", "==")) == value, (name, edge)


@pytest.mark.parametrize("activity", CLASSES)
def test_neighbouring_classes_leave_no_gap_and_share_no_edge(cells, activity):
    """The classes stand in rising order; their edges are read from the facts."""
    classes = [
        [cells[activity, "known", name].filters.get(f"inasti.{edge}") for edge in EDGES]
        for name in CLASSES[activity]
    ]
    assert classes[0][:2] == classes[-1][2:] == [None, None]
    for below, above in zip(classes, classes[1:], strict=False):
        upper, upper_included = below[2:]
        lower, lower_included = above[:2]
        if (upper, lower) == ("zero", "one_cent"):  # as Tabel A 10 prints it
            assert activity == "main"
            assert (upper_included, lower_included) == ("yes", "yes")
            continue
        assert upper == lower is not None
        assert {upper_included, lower_included} == {"yes", "no"}


@pytest.mark.parametrize("activity", CLASSES)
def test_the_classes_add_up_to_the_people_with_a_known_income(cells, activity):
    details = [cells[activity, "known", name] for name in CLASSES[activity]]
    total = cells[activity, "known", "all"]
    assert sum(fact.value for fact in details) == total.value
    assert {fact.layout.table_record_kind for fact in details} == {"detail"}
    assert total.layout.table_record_kind == "total"


@pytest.mark.parametrize("activity", CLASSES)
def test_people_with_an_unknown_income_stand_apart(cells, activity):
    unknown = cells[activity, "unknown", None]
    assert not [key for key in unknown.filters if "class" in key or "edge" in key]
    known = cells[activity, "known", "all"].value
    assert known + unknown.value == EVERYBODY[activity]
    assert "not a class of income" in unknown.measure.concept_evidence_notes


def test_every_row_of_the_file_is_one_fact(facts):
    path = DATA / "inasti_self_employed_income_classes_2022.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        rows = {row["row_id"]: row for row in csv.DictReader(stream)}
    assert len(rows) == len(facts)
    assert sorted(int(row["people"]) for row in rows.values()) == sorted(
        fact.value for fact in facts
    )
    assert {
        (row["document"], row["pdf_page"], row["table"]) for row in rows.values()
    } == {
        ("annex", "6", "Tabel A 5"),
        ("annex", "10", "Tabel A 9"),
        ("annex", "10", "Tabel A 10"),
        ("report", "14", "Tableau 7"),
    }


def test_labels_say_what_each_class_and_edge_is(facts):
    used = {name: set() for name in VALUE_LABELS}
    for row in consumer_fact_rows(facts):
        labels = row["dimension_value_labels"]
        for name, value in row["dimensions"].items():
            short = name.removeprefix("inasti.")
            assert row["dimension_labels"][name] == DIMENSION_LABELS[short]
            assert labels[name] == {value: VALUE_LABELS[short][value]}, name
            used[short].add(value)
        layout = row["layout"]
        groupby = layout["groupby_dimension"].removeprefix("inasti.")
        expected = VALUE_LABELS[groupby][layout["groupby_value_id"]]
        assert layout["groupby_value_label"] == expected
        assert not row.get("package_dimension_value_labels")
    assert used == {name: set(labels) for name, labels in VALUE_LABELS.items()}


def test_facts_are_counts_of_people_on_december_31_2022(facts):
    for fact in facts:
        assert (fact.entity.name, fact.entity.role) == (
            "person",
            "self_employed_insured",
        )
        assert (fact.measure.unit, fact.aggregation.method) == ("count", "sum")
        assert (fact.geography.level, fact.geography.id) == ("country", "BE")
        assert (fact.period.type, fact.period.value) == ("calendar_year", 2022)
        assert fact.period_coverage.start_date == "2022-12-31"
        assert fact.period_coverage.end_date == "2022-12-31"
        assert fact.provenance_class == "administrative"


def test_the_meaning_of_the_income_travels_with_the_facts(facts):
    rows = consumer_fact_rows(facts)
    for key in ("aggregate_fact_key", "semantic_fact_key"):
        assert len({row[key] for row in rows}) == 15
    for row in rows:
        text = json.dumps(row)
        if row["dimensions"]["inasti.income_status"] == "known":
            assert "The tables say only" in text and "before income tax" in text
            assert "A loss counts as zero" in text
