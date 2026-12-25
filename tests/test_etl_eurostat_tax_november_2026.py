"""Eurostat gov_10a_taxag as updated on 5 November 2026, beside the July 2026 table.

The two packages of the July table keep their facts. This one adds the later table as
its own vintage, so both values of a revised cell stay, each with its date.
"""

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

NOVEMBER = "eurostat-gov-10a-taxag-november-2026"
JULY = ("eurostat-gov-10a-taxag", "eurostat-gov-10a-taxag-2025")
DATA = Path(__file__).resolve().parents[1] / "db/data/eurostat"
UPDATED = {
    "gov_10a_taxag.json": "2026-07-21T11:00:00+0200",
    "gov_10a_taxag_2022_2025.json": "2026-07-21T11:00:00+0200",
    "gov_10a_taxag_2022_2025_updated_20261105.json": "2026-11-05T23:00:00+0100",
}
# EUR million, July then November, typed from the two tables.
REVISED = {
    ("D2", 2025): (75_518.7, 75_597.2),
    ("D5", 2024): (104_740.8, 104_740.6),
    ("D5", 2025): (106_046.8, 105_968.8),
    ("D51", 2024): (101_965.9, 101_965.7),
    ("D51", 2025): (103_324.3, 103_205.8),
    ("D51A_C1", 2024): (73_712.5, 73_712.3),
    ("D51A_C1", 2025): (75_791.1, 75_672.7),
    ("D51B_C2", 2025): (26_308.0, 26_298.4),
    ("D61", 2023): (90_443.5, 90_440.3),
    ("D61", 2024): (94_416.8, 94_415.9),
    ("D61", 2025): (97_512.6, 97_512.4),
}
ONLY_IN_NOVEMBER = {(item, 2022) for item in ("D2", "D5", "D51", "D61")}
MILLION = 1_000_000


def by_cell(facts):
    cells = {
        (fact.filters["na_item"], fact.period.value): fact
        for fact in facts
        if fact.geography.id == "BE"
    }
    assert len(cells) == sum(fact.geography.id == "BE" for fact in facts)
    return cells


@pytest.fixture(scope="module")
def november():
    return by_cell(load_source_package(NOVEMBER).build_facts(2025))


@pytest.fixture(scope="module")
def july():
    first, second = (load_source_package(alias).build_facts(2025) for alias in JULY)
    return by_cell([*first, *second])


def test_the_package_is_valid_and_passes_the_suite(november, tmp_path):
    report = validate_source_package(NOVEMBER, year=2025)
    assert report.valid and not report.warnings, report.to_dict()
    facts = list(november.values())
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    suite = build_source_suite(NOVEMBER, tmp_path / "suite", year=2025)
    assert suite.valid and suite.agent_acceptance.valid, suite.to_dict()


def test_the_manifest_pins_the_same_request_with_other_bytes():
    manifest = yaml.safe_load(
        (DATA / "gov_10a_taxag_november_2026/manifest.yaml").read_text(encoding="utf-8")
    )
    entry = manifest["files"][2025]
    content = (DATA / "gov_10a_taxag_november_2026" / entry["filename"]).read_bytes()
    assert sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"] == 3502
    earlier = yaml.safe_load(
        (DATA / "gov_10a_taxag/manifest.yaml").read_text(encoding="utf-8")
    )["files"][2025]
    assert entry["source_url"] == earlier["source_url"]
    assert entry["sha256"] != earlier["sha256"]


def test_there_is_one_fact_for_every_cell_of_the_table(november):
    cube = json.loads(
        (
            DATA
            / "gov_10a_taxag_november_2026"
            / "gov_10a_taxag_2022_2025_updated_20261105.json"
        ).read_text(encoding="utf-8")
    )
    assert cube["id"] == ["freq", "unit", "sector", "na_item", "geo", "time"]
    axes = [
        sorted(index, key=index.get)
        for name in cube["id"]
        for index in (cube["dimension"][name]["category"]["index"],)
    ]
    cells = dict(enumerate(product(*axes)))
    assert len(november) == len(cells) == len(cube["value"]) == 24
    for position, (freq, unit, sector, item, geo, year) in cells.items():
        assert (freq, unit, sector, geo) == ("A", "MIO_EUR", "S13", "BE")
        fact = november[item, int(year)]
        amount = cube["value"][str(position)]
        assert fact.value == pytest.approx(amount * MILLION, abs=1)
        # Eurostat flags 2025, and only 2025, as provisional.
        assert cube["status"].get(str(position)) == ("p" if year == "2025" else None)
        assert fact.period_coverage.source_period_label == (
            "2025, p: provisional" if year == "2025" else year
        )


def test_both_values_of_a_revised_cell_are_kept(november, july):
    assert set(november) - set(july) == ONLY_IN_NOVEMBER
    assert set(july) <= set(november)
    differing = {cell for cell in july if july[cell].value != november[cell].value}
    assert differing == set(REVISED)
    for cell, (before, after) in REVISED.items():
        assert july[cell].value == pytest.approx(before * MILLION, abs=1)
        assert november[cell].value == pytest.approx(after * MILLION, abs=1)


def test_each_value_leads_to_the_date_of_its_table(november, july):
    for vintage, day in ((july, "2026-07-21"), (november, "2026-11-05")):
        for fact in vintage.values():
            name = fact.source.source_file
            (path,) = DATA.glob(f"gov_10a_taxag*/{name}")
            assert sha256(path.read_bytes()).hexdigest() == fact.source.source_sha256
            updated = json.loads(path.read_text(encoding="utf-8"))["updated"]
            assert updated == UPDATED[name]
            assert updated.startswith(day)
    assert {fact.source.vintage for fact in november.values()} == {
        "eurostat_gov_10a_taxag_2026_11_05"
    }
    assert not {fact.source.vintage for fact in july.values()} & {
        fact.source.vintage for fact in november.values()
    }


def test_the_november_table_has_a_dated_name_of_its_own(november, july):
    assert {fact.source.source_table for fact in november.values()} == {
        "Eurostat gov_10a_taxag Main national accounts tax aggregates for Belgium "
        "(table updated 5 November 2026)"
    }
    assert not {fact.source.source_table for fact in july.values()} & {
        fact.source.source_table for fact in november.values()
    }


def test_the_two_vintages_share_semantic_keys_and_nothing_else(november, july):
    """A consumer sees the same statistic twice and picks the vintage."""
    shared = sorted(july)
    assert len(shared) == 20
    earlier = consumer_fact_rows([july[cell] for cell in shared])
    later = consumer_fact_rows([november[cell] for cell in shared])
    for before, after in zip(earlier, later, strict=True):
        assert before["semantic_fact_key"] == after["semantic_fact_key"]
        for key in (
            "aggregate_fact_key",
            "legacy_fact_key",
            "source_release_key",
            "source_series_key",
        ):
            assert before[key] != after[key]
        assert (
            before["lineage"]["source_record_id"]
            != after["lineage"]["source_record_id"]
        )
