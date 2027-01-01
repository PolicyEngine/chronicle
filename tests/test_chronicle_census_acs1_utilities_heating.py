"""Audit the 2024 ACS utility and heating packages against the Census files."""

import csv
import hashlib
import json
import re
from pathlib import Path

import pytest
import yaml

from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package, validate_source_package
from chronicle.sources import census_acs1_household_type as generator
from chronicle.sources.cells import build_source_cell_key
from chronicle.suite import build_source_suite

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "db/data/census"
SOURCE = DATA / "acs1_utilities_and_heating_2024"
NATIONAL = {
    "B25040": {2: 61887114, 4: 55481476, 10: 1628472},
    "B25117": {3: 44375695, 13: 17511419},
    "B25132": {3: 126462494, 9: 30609940},
    "B25133": {3: 67637791},
    "B25134": {3: 92208276},
    "B25135": {3: 7764068},
}
PACKAGES = [(t, level) for t in NATIONAL for level in ("national", "state")]


def labels(table):
    path = SOURCE / "table_labels.txt"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "b75593f95fc7ca574b902e20f25997beb3f9b741cff33d832faba0c199a2a5a3"
    )
    with path.open() as stream:
        return [
            r for r in csv.DictReader(stream, delimiter="|") if r["Table ID"] == table
        ]


def responses(table, level):
    area = "us" if level == "national" else "state"
    folder = DATA / f"acs1_{table.lower()}_{level}_2024"
    name = f"acs1_2024_{table}_{area}.json"
    raw = (folder / name).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    entry = yaml.safe_load((folder / "manifest.yaml").read_text())["files"][2024]
    assert entry["sha256"] == digest
    assert (
        f"| {name} | {entry['source_url']} | {len(raw)} | {digest} |"
        in (SOURCE / "SOURCE.md").read_text()
    )
    header, *rows = json.loads(raw)
    assert len(rows) == (1 if area == "us" else 52)
    return [dict(zip(header, row, strict=True)) for row in rows]


def expected(table):
    result = {}
    for row in labels(table):
        line = int(float(row["Line"]))
        label = row["Label"].rstrip(":")
        kind = "total" if line == 1 else "detail"
        values = {}
        bounds = set()
        if table == "B25117" and line in (2, 12):
            tenure = label
            kind = "subtotal"
        if table == "B25117" and line > 1:
            values["housing_tenure"] = (tenure.lower().replace(" ", "_"), tenure)
        if table in ("B25040", "B25117"):
            if kind == "detail":
                fuel = "_".join(re.findall("[a-z]+", label.lower()))
                values["house_heating_fuel"] = (fuel, label)
        elif line > 1:
            field = row["Title"].lower().replace(" ", "_").removesuffix("s")
            utility = field.split("_", 1)[1].removesuffix("_cost")
            if line == 2:
                status = label.split(" or payment")[0].rstrip(",").lower()
                status = status.replace(",", "").replace(" ", "_") + "_or_in_other_fees"
                charge = (status, label)
            if line == 3:
                charge = ("charged", label)
                kind = "subtotal"
            values[utility + "_charge_status"] = charge
            if line >= 4:
                band = "_".join(re.findall("[a-z0-9]+", label.lower().replace(",", "")))
                values[field + "_band"] = (band, label)
                amounts = [int(x) for x in re.findall(r"\d+", label.replace(",", ""))]
                if label.startswith("$"):
                    bounds.add((field, ">=", amounts[0], "USD"))
                if label.startswith("Less"):
                    bounds.add((field, "<", amounts[0], "USD"))
                if len(amounts) == 2:
                    bounds.add((field, "<", amounts[1] + 1, "USD"))
        for suffix, stat in (("E", "estimate"), ("M", "margin_of_error")):
            filters = {
                "statistic": stat,
                "acs_universe": "occupied_housing_units",
                "acs_line_kind": kind,
                **{k: v for k, (v, _) in values.items()},
            }
            result[row["Unique ID"] + suffix] = filters, bounds, values
    return result


@pytest.mark.parametrize("table", NATIONAL)
def test_generator_categories(table):
    spec = generator.build_package(table, "national")
    remaining = expected(table)
    for measure in spec["record_sets"][0]["measures"]:
        filters, bounds, values = remaining.pop(measure["source_column_id"])
        assert measure["filters"] == filters
        for key, (value, label) in values.items():
            assert spec["dimension_value_labels"][key][value] == label
        assert {
            (c["variable"], c["operator"], c["value"], c["unit"])
            for c in measure["constraints"]
            if c["operator"] != "=="
        } == bounds
    assert not remaining


@pytest.mark.parametrize("table,level", PACKAGES)
def test_notes(table, level):
    record = generator.build_package(table, level)["record_sets"][0]
    notes = record["period_coverage"]["notes"]
    if table in ("B25040", "B25117"):
        assert "fuel used most to heat the home" in notes
        assert "No fuel used includes homes without heating equipment" in notes
        assert "does not say who pays" in notes
    else:
        assert (
            "Costs paid by or billed to the occupants, a welfare agency, relatives "
            "or friends count. Costs paid by the landlord or included in rent or "
            "the condominium fee don't count." in notes
        )
        assert (
            "The 2024 ACS asks about the cost of electricity and gas last month and "
            "the cost of water and sewer services and of oil, coal, kerosene, wood and "
            "other fuels in the past 12 months." in notes
        )
        assert "no line counts homes that pay for heating or cooling" in notes


@pytest.mark.parametrize("table,level", PACKAGES)
def test_source_cells(table, level):
    directory = f"acs1_{table.lower()}_{level}_2024"
    spec = ROOT / "packages/census" / directory / "source_package.yaml"
    assert generator.render_package(table, level) == spec.read_text()
    package_id = "census-" + directory.replace("_", "-")
    report = validate_source_package(package_id, year=2024)
    assert report.valid, report.errors
    package = load_source_package(package_id)
    cells = package.build_source_cells(2024)
    indexed = {build_source_cell_key(c): c for c in cells}
    facts = package.build_facts(2024, cells=cells)
    assert validate_facts(facts).valid
    digest = yaml.safe_load((DATA / directory / "manifest.yaml").read_text())["files"][
        2024
    ]["sha256"]
    categories = expected(table)
    remaining = {
        (row["GEO_ID"], key): int(value)
        for row in responses(table, level)
        for key, value in row.items()
        if key.startswith(table) and key.endswith(("E", "M"))
    }
    assert len(remaining) == len(categories) * (1 if level == "national" else 52)
    for fact in facts:
        key = fact.layout.source_column_id
        assert fact.value == remaining.pop((fact.geography.id, key))
        assert indexed[fact.source_cell_keys[0]].raw_value == fact.value
        assert indexed[fact.source_cell_keys[1]].raw_value == key
        assert fact.source.source_sha256 == digest
        assert fact.assertion == "observation"
        assert fact.period.value == 2024
        assert fact.entity.name == "dwelling"
        assert fact.domain == "housing"
        assert fact.measure.unit == "count"
        assert fact.measure.concept == "census_acs.housing_unit_count" + (
            "_margin_of_error" if key.endswith("M") else ""
        )
        filters, bounds, values = categories[key]
        assert fact.filters == filters
        assert {
            (c.variable, c.operator, c.value, c.unit)
            for c in fact.constraints
            if c.operator != "=="
        } == bounds
        assert {
            (c.variable, c.value) for c in fact.constraints if c.operator == "=="
        } == set(filters.items())
        for dim, (value, label) in values.items():
            assert fact.dimension_value_labels[dim][value] == label
    assert not remaining


@pytest.mark.parametrize("table,level", PACKAGES)
def test_consumer_contract(table, level):
    package = load_source_package(f"census-acs1-{table.lower()}-{level}-2024")
    facts = package.build_facts(2024, cells=package.build_source_cells(2024))
    report = validate_consumer_fact_contract(facts)
    errors = {(issue.code, issue.field) for issue in report.errors}
    assert not errors, (errors, len(report.errors))
    assert report.valid


@pytest.mark.parametrize("table,level", PACKAGES)
def test_suite(table, level, tmp_path):
    report = build_source_suite(
        f"census-acs1-{table.lower()}-{level}-2024", tmp_path / "suite", year=2024
    )
    assert report.agent_acceptance.errors == ()
    assert report.valid


def estimates(table):
    lines = labels(table)
    return {
        row["GEO_ID"]: [int(row[line["Unique ID"] + "E"]) for line in lines]
        for level in ("national", "state")
        for row in responses(table, level)
    }


@pytest.mark.parametrize("table", NATIONAL)
def test_partitions(table):
    rows = estimates(table)
    us = rows.pop("0100000US")
    assert us[0] == 132737146
    for line, count in NATIONAL[table].items():
        assert us[line - 1] == count
    for values in [us, *rows.values()]:
        if table == "B25040":
            assert sum(values[1:]) == values[0]
        elif table == "B25117":
            assert values[1] + values[11] == values[0]
            assert sum(values[2:11]) == values[1]
            assert sum(values[12:]) == values[11]
        else:
            assert values[1] + values[2] == values[0]
            assert sum(values[3:]) == values[2]
    rows.pop("0400000US72")
    assert len(rows) == 51
    assert [sum(column) for column in zip(*rows.values(), strict=True)] == us


def test_tenure_by_fuel():
    totals = estimates("B25040")
    tenure = estimates("B25117")
    assert totals.keys() == tenure.keys()
    for geo, values in tenure.items():
        assert [
            a + b for a, b in zip(values[1:11], values[11:], strict=True)
        ] == totals[geo]


@pytest.mark.parametrize("fault", ["extra", "duplicate", "missing"])
def test_column_drift(monkeypatch, fault):
    load = json.loads

    def drift(raw):
        rows = load(raw)
        for row in rows:
            if fault == "missing":
                row.pop(2)
            else:
                row.append("extra" if fault == "extra" else row[1])
        return rows

    monkeypatch.setattr(generator.json, "loads", drift)
    with pytest.raises(ValueError, match="Unexpected source columns"):
        generator.build_package("B25132", "national")
