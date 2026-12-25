"""Check both generated measures and built facts against the Bureau's original files."""

from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re

import pytest
import yaml

from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package
from chronicle.sources import census_acs1_household_type as generator
from chronicle.sources.cells import build_source_cell_key
from chronicle.sources.rows import build_source_row_key

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "db/data/census/acs1_age_marital_living_2024"
TABLES = {"B09021": 28, "B11007": 11, "B12002": 187}
# The generator and these tests read the same labels, so the file is pinned.
# Its lines were compared with the Bureau's variable lists for all three tables.
LABELS_SHA256 = "4aec83ef48b608cd7ab59197e3e15ada04b94c9121dd2e01d973fa11fca8100e"
# Entity, domain, title and universe of each table.
SUBJECTS = {
    "B09021": (
        "person",
        "living_arrangement",
        "Living Arrangements of Adults 18 Years and Over by Age",
        "Population 18 years and over in households",
    ),
    "B11007": (
        "household",
        "household_type",
        "Households by Presence of People 65 Years and Over, Household Size "
        "and Household Type",
        "Households",
    ),
    "B12002": (
        "person",
        "marital_status",
        "Sex by Marital Status by Age for the Population 15 Years and Over",
        "Population 15 years and over",
    ),
}


def publisher(table, level):
    suffix = "us" if level == "national" else "state"
    folder = ROOT / "db/data/census" / f"acs1_{table.lower()}_{level}_2024"
    raw = (folder / f"acs1_2024_{table}_{suffix}.json").read_bytes()
    header, *rows = json.loads(raw)
    return [dict(zip(header, row, strict=True)) for row in rows]


def labels(table):
    with (SOURCE / "table_labels.txt").open() as file:
        return [
            row
            for row in csv.DictReader(file, delimiter="|")
            if row["Table ID"] == table
        ]


def expected(row, ancestors, suffix):
    table = row["Table ID"]
    filters = {
        "statistic": "estimate" if suffix == "E" else "margin_of_error",
        "acs_universe": row["Universe"].lower().replace(" ", "_"),
        "acs_line_kind": "total"
        if not ancestors
        else "subtotal"
        if row["Label"].endswith(":") or (table == "B09021" and len(ancestors) == 1)
        else "detail",
    }
    bounds = set()
    ages = re.findall(r"\d+", row["Universe"])
    for depth, label in enumerate(ancestors, 1):
        if label[0].isdigit() and "years" in label:
            ages = re.findall(r"\d+", label)
            filters["acs_age_band"] = label.replace(" ", "_")
        elif table == "B09021":
            filters["living_arrangement"] = label.lower().replace(" ", "_")
        elif table == "B11007":
            if depth == 1:
                filters["people_65_plus"] = (
                    "absent" if "with no" in label else "present"
                )
            elif depth == 2:
                one = label.startswith("1-")
                filters["household_size_band"] = "one" if one else "two_or_more"
                bounds.add(("household_size", ">=", 1 if one else 2))
                if one:
                    bounds.add(("household_size", "<", 2))
            else:
                filters["household_type"] = label.split()[0].lower()
        else:
            field = ["sex", "marital_status", "spouse_presence", "spouse_absence_type"][
                depth - 1
            ]
            filters[field] = (
                label.split()[-1] if depth == 3 else label.lower().replace(" ", "_")
            )
    if ages:
        bounds.add(("age", ">=", int(ages[0])))
        if len(ages) == 2:
            bounds.add(("age", "<", int(ages[1]) + 1))
    return filters, bounds | {(key, "==", value) for key, value in filters.items()}


def label_paths(table):
    """The label of each line under its parents' labels, without the total's."""
    by_depth = {}
    paths = {}
    for row in labels(table):
        depth = int(row["Indent"])
        by_depth[depth] = row["Label"].rstrip(":")
        path = [by_depth[n] for n in range(1, depth + 1)] or [by_depth[0]]
        paths[row["Unique ID"]] = ": ".join(path)
    return paths


def expectations(table):
    by_depth = {}
    result = {}
    for row in labels(table):
        depth = int(row["Indent"])
        by_depth[depth] = row["Label"].rstrip(":")
        path = [by_depth[n] for n in range(1, depth + 1)]
        for suffix in "EM":
            result[row["Unique ID"] + suffix] = expected(row, path, suffix)
    assert len(result) == TABLES[table] * 2
    return result


def test_labels_are_the_checked_file():
    digest = hashlib.sha256((SOURCE / "table_labels.txt").read_bytes()).hexdigest()
    assert digest == LABELS_SHA256


@pytest.mark.parametrize("table", TABLES)
def test_generator_matches_labels(table):
    measures = generator.build_package(table, "national")["record_sets"][0]["measures"]
    remaining = expectations(table)
    for measure in measures:
        filters, constraints = remaining.pop(measure["source_column_id"])
        assert measure["filters"] == filters
        assert {
            (c["variable"], c["operator"], c["value"]) for c in measure["constraints"]
        } == constraints
    assert not remaining


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("level", ["national", "state"])
def test_published_cells(table, level):
    directory = f"acs1_{table.lower()}_{level}_2024"
    data = ROOT / "db/data/census" / directory
    manifest = yaml.safe_load((data / "manifest.yaml").read_text())
    artifact = manifest["files"][2024]
    raw = (data / artifact["filename"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == artifact["sha256"]
    assert artifact["sha256"] in (SOURCE / "SOURCE.md").read_text()
    assert artifact["source_url"] in (SOURCE / "SOURCE.md").read_text()
    assert "key=" not in artifact["source_url"]
    spec = ROOT / "packages/census" / directory / "source_package.yaml"
    assert generator.render_package(table, level) == spec.read_text()
    package = load_source_package(f"census-acs1-{table.lower()}-{level}-2024")
    rows = package.build_source_rows(2024)
    cells = package.build_source_cells(2024, source_rows=rows)
    facts = package.build_facts(2024, source_rows=rows, cells=cells)
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    by_cell = {build_source_cell_key(cell): cell for cell in cells}
    by_row = {build_source_row_key(row): row for row in rows}
    source = publisher(table, level)
    assert len(source) == len(rows) == (1 if level == "national" else 52)
    expected_measures = expectations(table)
    entity, domain, title, universe = SUBJECTS[table]
    (record_set,) = yaml.safe_load(spec.read_text())["record_sets"]
    assert record_set["period_coverage"]["notes"] == (
        "Single-year estimate from interviews throughout 2024. "
        f"Universe: {universe}; "
        "Puerto Rico's estimate is separate from the United States total."
    )
    paths = label_paths(table)
    place_names = {row["GEO_ID"]: row["NAME"] for row in source}
    remaining = {
        (row["GEO_ID"], key): int(row[key])
        for row in source
        for key in expected_measures
    }
    assert len(facts) == len(remaining)
    for fact in facts:
        key = fact.layout.source_column_id
        geo = fact.geography.id
        assert fact.value == remaining.pop((geo, key))
        cell = by_cell[fact.source_cell_keys[0]]
        assert by_row[cell.source_row_key].values["GEO_ID"] == geo
        assert cell.raw_value == fact.value
        assert by_cell[fact.source_cell_keys[1]].raw_value == key
        assert fact.source.source_sha256 == artifact["sha256"]
        assert fact.period.value == 2024
        assert fact.layout.table_record_kind == "total"
        assert all(c.unit == "years" for c in fact.constraints if c.variable == "age")
        assert all(
            c.unit == "count"
            for c in fact.constraints
            if c.variable == "household_size"
        )
        for name, shown in fact.dimension_labels.items():
            assert shown.lower() in name.replace("_", " ") or "people 65" in shown
        assert fact.geography.name == place_names[geo]
        assert fact.entity.name == entity
        assert fact.domain == domain
        assert fact.survey_instrument == "ACS 1-year"
        is_margin = key.endswith("M")
        assert fact.measure.concept == f"census_acs.{entity}_count" + (
            "_margin_of_error" if is_margin else ""
        )
        path = paths[key[:-1]]
        assert fact.measure.source_concept == (
            f"{title}: {path} ({'margin_of_error' if is_margin else 'estimate'})"
        )
        assert fact.layout.measure_label == (
            f"{path}: {'Margin of error' if is_margin else 'Estimate'}"
        )
        if is_margin:
            assert (
                "MOEs must not be added across categories or geographies."
                in fact.measure.concept_evidence_notes
            )
        filters, constraints = expected_measures[key]
        assert fact.filters == filters
        assert {
            (c.variable, c.operator, c.value) for c in fact.constraints
        } == constraints
    assert not remaining


@pytest.mark.parametrize("table", TABLES)
def test_partitions_and_us(table):
    children = defaultdict(list)
    last = {}
    for row in labels(table):
        depth = int(row["Indent"])
        key = row["Unique ID"] + "E"
        last[depth] = key
        if depth:
            children[last[depth - 1]].append(key)
    (us,) = publisher(table, "national")
    states = publisher(table, "state")
    mainland = [row for row in states if row["state"] != "72"]
    assert len(mainland) == 51
    for key in us:
        if key.startswith(table) and key.endswith("E"):
            assert sum(int(row[key]) for row in mainland) == int(us[key])
    for row in [us, *states]:
        for parent, parts in children.items():
            if parent == "B09021_001E":
                # Two parallel breakdowns at depth one. Each arrangement
                # also partitions across the three age groups.
                arrangements, ages = parts[:6], parts[6:]
                assert sum(int(row[k]) for k in arrangements) == int(row[parent])
                for i, key in enumerate(arrangements):
                    assert sum(int(row[children[a][i]]) for a in ages) == int(row[key])
                parts = ages
            assert sum(int(row[k]) for k in parts) == int(row[parent])


def test_national_older_adults():
    (people,) = publisher("B12002", "national")
    for offset, counts in [
        (0, [17915854, 2834778, 3671510, 2009873]),
        (93, [14820691, 9531373, 5794197, 2256389]),
    ]:
        assert [
            sum(int(people[f"B12002_{offset + i + j:03d}E"]) for j in range(3))
            for i in (31, 77, 92, 15)
        ] == counts
    (adults,) = publisher("B09021", "national")
    (homes,) = publisher("B11007", "national")
    assert int(adults["B09021_022E"]) == 59418120
    assert int(adults["B09021_023E"]) == int(homes["B11007_003E"]) == 15784869


@pytest.mark.parametrize("change", ["extra", "duplicate", "missing"])
def test_refuse_column_drift(monkeypatch, change):
    folder = ROOT / "db/data/census/acs1_b11007_national_2024"
    raw = json.loads((folder / "acs1_2024_B11007_us.json").read_bytes())
    for row in raw:
        if change == "missing":
            row.pop(2)
        else:
            row.append("unexpected" if change == "extra" else row[1])
    monkeypatch.setattr(generator.json, "loads", lambda content: raw)
    with pytest.raises(ValueError, match="source columns"):
        generator.build_package("B11007", "national")
