"""INASTI: the coefficient that brings incomes of 2022 to 2025.

The figure below was typed from the PDF, not read from the package.
"""

import csv
import json
from decimal import Decimal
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

ALIAS = "inasti-income-revaluation-coefficient-2025"
DATA = Path(__file__).resolve().parents[1] / (
    "db/data/inasti/income_revaluation_coefficient_2025"
)
COEFFICIENT = "1.09233053"


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2025)


def test_the_package_is_valid_and_passes_the_suite(facts, tmp_path):
    report = validate_source_package(ALIAS, year=2025)
    assert report.valid and not report.warnings, report.to_dict()
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    suite = build_source_suite(ALIAS, tmp_path / "suite", year=2025)
    assert suite.valid and suite.agent_acceptance.valid, suite.to_dict()


def test_the_manifest_pins_the_file_and_the_archived_pdf():
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))
    entry = manifest["files"][2025]
    content = (DATA / entry["filename"]).read_bytes()
    assert sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"]
    assert entry["sha256"] in entry["storage"]["r2"]["key"]
    [document] = manifest["source_documents"]
    assert document["size_bytes"] == 244742
    assert document["sha256"] == (
        "3338593b8c44997ff46fc90f9062af1b2b568c0da138c2b3358248abd8f82eec"
    )
    # The publisher's own address now serves a later edition.
    archive = "https://web.archive.org/web/20250116214602id_/"
    assert document["source_url"] == archive + document["publisher_url"]
    assert not list(DATA.glob("*.pdf"))


def test_the_coefficient_keeps_all_eight_decimals(facts):
    [fact] = facts
    assert Decimal(str(fact.value)) == Decimal(COEFFICIENT)
    path = DATA / "inasti_income_revaluation_coefficient_2025.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        [row] = csv.DictReader(stream)
    assert row["coefficient"] == COEFFICIENT
    assert row["source_text"].endswith(COEFFICIENT.replace(".", ","))
    assert (row["income_reference_year"], row["contribution_year"]) == ("2022", "2025")


def test_the_fact_is_a_ratio_for_incomes_of_2022_in_2025(facts):
    [fact] = facts
    assert (fact.measure.unit, fact.aggregation.method) == ("ratio", "ratio")
    assert fact.filters == {"inasti.income_reference_year": 2022}
    assert (fact.period.type, fact.period.value) == ("calendar_year", 2025)
    assert (fact.entity.name, fact.entity.role) == (
        "person",
        "self_employed_contributor",
    )
    assert (fact.geography.level, fact.geography.id) == ("country", "BE")
    assert fact.provenance_class == "administrative"


def test_the_label_names_the_year_of_the_income(facts):
    [row] = consumer_fact_rows(facts)
    name = "inasti.income_reference_year"
    assert row["dimension_labels"] == {name: "Year of the income"}
    assert row["dimension_value_labels"] == {name: {"2022": "Incomes of 2022"}}
    assert row["layout"]["groupby_value_label"] == "Incomes of 2022"
    assert not row.get("package_dimension_value_labels")


def test_the_fact_says_that_it_is_a_price_factor(facts):
    [row] = consumer_fact_rows(facts)
    text = json.dumps(row)
    assert "does not say what the coefficient measures" in text
    assert "not the growth of incomes" in text
    assert "before income tax" in text
