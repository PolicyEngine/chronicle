"""FPS Social Security: incomes of the self-employed in 2019, in euros of 2021.

The figures below were typed from pages 4 and 5 of the PDF, not read from the package.
"""

import csv
import json
import re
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

ALIAS = "fps-social-security-actuarial-study-self-employed-2019"
DATA = Path(__file__).resolve().parents[1] / (
    "db/data/fps_social_security/actuarial_study_self_employed_2019"
)
SPACE = "fps_social_security."
EDGES = {"edge_1553": 1_553, "edge_14042": 14_042, "edge_60638": 60_638}
# Activity, sex, class of income.
MEANS = {
    ("main", "men_and_women", "from_14042_to_60638"): 31_106,
    ("side", "men_and_women", "from_1553_to_14042"): 5_805,
    ("side", "men_and_women", "from_14042_to_60638"): 25_155,
    ("main", "men", "all"): 31_051,
    ("main", "women", "all"): 24_220,
}
PEOPLE = {
    ("main", "men", "below_14042"): 141_919,
    ("main", "women", "below_14042"): 98_401,
    ("main", "men", "all"): 469_605,
    ("main", "women", "all"): 228_068,
}
# The lower edge is in the class, the upper edge is not.
BOUNDS = {
    "below_14042": {"<": 14_042},
    "from_1553_to_14042": {">=": 1_553, "<": 14_042},
    "from_14042_to_60638": {">=": 14_042, "<": 60_638},
    "all": {},
}
DIMENSION_LABELS = {
    "activity": "Main or side activity",
    "sex": "Sex",
    "income_class": "Class of income",
    "class_edge": "Edge between two classes of income",
    "income_year": "Year of the income",
    "index_year": "Year of the prices",
}
VALUE_LABELS = {
    "activity": {
        "main": "Main activity (à titre principal)",
        "side": "Side activity (à titre complémentaire)",
    },
    "sex": {
        "men_and_women": "Men and women",
        "men": "Men (Hommes)",
        "women": "Women (Femmes)",
    },
    "income_class": {
        "all": "All incomes",
        "below_14042": "Below 14,042 euros",
        "from_1553_to_14042": "From 1,553 to below 14,042 euros",
        "from_14042_to_60638": "From 14,042 to below 60,638 euros",
    },
    "class_edge": {
        "edge_1553": "Edge at 1,553 euros, side activity only",
        "edge_14042": "Edge at 14,042 euros",
        "edge_60638": "Edge at 60,638 euros",
    },
}


def _cell(fact):
    return tuple(
        fact.filters[SPACE + name] for name in ("activity", "sex", "income_class")
    )


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2019)


@pytest.fixture(scope="module")
def by_measure(facts):
    groups = {"income_class_edge": [], "mean_income": [], "people": []}
    for fact in facts:
        groups[fact.layout.measure_id].append(fact)
    return groups


def test_the_package_is_valid_and_passes_the_suite(facts, tmp_path):
    report = validate_source_package(ALIAS, year=2019)
    assert report.valid and not report.warnings, report.to_dict()
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    suite = build_source_suite(ALIAS, tmp_path / "suite", year=2019)
    assert suite.valid and suite.agent_acceptance.valid, suite.to_dict()


def test_the_manifest_pins_the_file_and_the_pdf():
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))
    entry = manifest["files"][2019]
    content = (DATA / entry["filename"]).read_bytes()
    assert sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"]
    assert entry["sha256"] in entry["storage"]["r2"]["key"]
    [document] = manifest["source_documents"]
    assert document["size_bytes"] == 1303232
    assert document["sha256"] == (
        "85cf9cfed0b54fd5321cc047cbe577817e5c980b6699c47ea58da0ebc27f812f"
    )
    assert not list(DATA.glob("*.pdf"))
    # The study states no licence. Belgium's law supports reuse by default, no more.
    assert manifest["license"] == "None stated"
    evidence = " ".join(manifest["license_evidence"].split())
    assert "free and without conditions as a rule (article 5, paragraph 1)" in evidence
    assert "states no licence, copyright or condition on reuse" in evidence
    assert "that is not a permission given for this study" in evidence
    assert "whether either covers this study is not settled" in evidence
    assert "This is our reading, not legal advice." in evidence
    assert "only for private purposes" in evidence


def test_the_12_figures_are_the_published_ones(facts, by_measure):
    assert len(facts) == 12
    assert {type(fact.value) for fact in facts} == {int}
    assert {
        fact.filters[f"{SPACE}class_edge"]: fact.value
        for fact in by_measure["income_class_edge"]
    } == EDGES
    assert {_cell(fact): fact.value for fact in by_measure["mean_income"]} == MEANS
    assert {_cell(fact): fact.value for fact in by_measure["people"]} == PEOPLE


def test_units_and_kinds_follow_the_measure(by_measure):
    expected = {
        "income_class_edge": ("eur", "mean"),
        "mean_income": ("eur", "mean"),
        "people": ("count", "sum"),
    }
    for measure, facts in by_measure.items():
        assert {(fact.measure.unit, fact.aggregation.method) for fact in facts} == {
            expected[measure]
        }


def test_each_class_carries_its_edges(by_measure):
    for fact in (*by_measure["mean_income"], *by_measure["people"]):
        name = _cell(fact)[2]
        assert {
            constraint.operator: constraint.value
            for constraint in fact.constraints
            if constraint.variable == f"{SPACE}income"
        } == BOUNDS[name]
        kind = "total" if name == "all" else "detail"
        assert fact.layout.table_record_kind == kind


def test_the_figures_agree_with_the_rest_of_the_two_pages(by_measure):
    """The other columns and rows typed here are printed beside the package's figures.

    A gap is the study's own: what those columns give, less the mean it prints.

    Some counts differ by one person in the study itself, on page 4 and again on page 36.
    The four classes of men add up to 469,606, and the printed total is 469,605. Men and
    women in the middle class add up to 400,911, and the table for both prints 400,910.
    They are typed here as printed.
    """
    means = {_cell(fact): fact.value for fact in by_measure["mean_income"]}
    people = {_cell(fact): fact.value for fact in by_measure["people"]}
    # People, total contributions (20.5% of the income), mean contribution, gap.
    by_class = {
        ("main", "men_and_women", "from_14042_to_60638"): (
            400_910,
            2_556_484_919,
            6_377,
            0,
        ),
        ("side", "men_and_women", "from_1553_to_14042"): (75_857, 90_271_567, 1_190, 0),
        ("side", "men_and_women", "from_14042_to_60638"): (
            20_176,
            104_048_205,
            5_157,
            1,
        ),
    }
    for cell, (number, total, contribution, gap) in by_class.items():
        assert round(means[cell] * 0.205) == contribution, cell
        assert round(total / number / 0.205) == means[cell] + gap, cell
    # Mean of the lowest class; mean and people of the three others; share of the
    # lowest class in percent; gap.
    by_sex = {
        "men": (
            5_998,
            ((31_352, 286_038), (71_921, 23_239), (167_929, 18_410)),
            30.2,
            1,
        ),
        "women": (
            4_931,
            ((30_497, 114_873), (72_037, 8_664), (148_210, 6_130)),
            43.1,
            -12,
        ),
    }
    for sex, (lowest, others, share, gap) in by_sex.items():
        below = people["main", sex, "below_14042"]
        everybody = people["main", sex, "all"]
        income = lowest * below + sum(mean * number for mean, number in others)
        assert round(income / everybody) == means["main", sex, "all"] + gap, sex
        assert round(100 * below / everybody, 1) == share, sex
    for name, total in (("below_14042", 240_320), ("all", 697_673)):
        assert people["main", "men", name] + people["main", "women", name] == total


def test_the_first_edge_is_the_one_of_section_1(by_measure):
    """Later pages print 1.533; page 5 prints 1.553."""
    path = DATA / "fps_social_security_actuarial_study_incomes_2019.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        rows = {row["row_id"]: row for row in csv.DictReader(stream)}
    assert len(rows) == 12
    assert rows["edge_1553"]["pdf_page"] == "5"
    assert rows["edge_1553"]["source_row"] == "1.553 € <=R < 14.042 €"
    assert {row["pdf_page"] for row in rows.values()} == {"4", "5"}
    # Which end of the interval in its row each edge is.
    ends = {"edge_1553": "lower", "edge_14042": "lower", "edge_60638": "upper"}
    assert len(by_measure["income_class_edge"]) == len(ends)
    for fact in by_measure["income_class_edge"]:
        edge = fact.filters[f"{SPACE}class_edge"]
        interval = re.fullmatch(
            r"(?P<lower>[\d.]+) € <= ?R < (?P<upper>[\d.]+) €", rows[edge]["source_row"]
        )
        assert int(interval[ends[edge]].replace(".", "")) == fact.value, edge


def test_labels_say_what_each_value_is(facts):
    used = {name: set() for name in VALUE_LABELS}
    for row in consumer_fact_rows(facts):
        labels = row["dimension_value_labels"]
        for name, value in row["dimensions"].items():
            short = name.removeprefix(SPACE)
            assert row["dimension_labels"][name] == DIMENSION_LABELS[short]
            if short in {"income_year", "index_year"}:  # a year is its own label
                continue
            assert labels[name] == {value: VALUE_LABELS[short][value]}, name
            used[short].add(value)
        layout = row["layout"]
        groupby = layout["groupby_dimension"].removeprefix(SPACE)
        expected = VALUE_LABELS[groupby][layout["groupby_value_id"]]
        assert layout["groupby_value_label"] == expected
        assert not row.get("package_dimension_value_labels")
    assert used == {name: set(labels) for name, labels in VALUE_LABELS.items()}


def test_facts_are_incomes_of_2019_in_euros_of_2021(facts):
    for fact in facts:
        assert (fact.period.type, fact.period.value) == ("calendar_year", 2019)
        assert fact.filters[f"{SPACE}income_year"] == 2019
        assert fact.filters[f"{SPACE}index_year"] == 2021
        assert (fact.entity.name, fact.entity.role) == (
            "person",
            "self_employed_insured",
        )
        assert (fact.geography.level, fact.geography.id) == ("country", "BE")
        assert fact.provenance_class == "administrative"


def test_figures_by_sex_say_that_they_are_for_comparison(facts):
    rows = consumer_fact_rows(facts)
    for key in ("aggregate_fact_key", "semantic_fact_key"):
        assert len({row[key] for row in rows}) == 12
    by_sex = 0
    for row in rows:
        text = json.dumps(row)
        assert "before income tax" in text
        assert "does not define it" in text and "is inferred" in text
        assert "in euros of 2021" in text
        one_sex = row["dimensions"].get(f"{SPACE}sex") in {"men", "women"}
        assert ("A comparison figure." in text) is one_sex
        by_sex += one_sex
    assert by_sex == 6
