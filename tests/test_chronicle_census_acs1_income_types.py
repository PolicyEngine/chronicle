"""Compare household income facts with the Census table shells and API cells."""

import csv
import hashlib
import json
import re
import shutil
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
SOURCE = DATA / "acs1_income_types_2024"
with (SOURCE / "table_labels.txt").open() as file:
    SHELL = list(csv.DictReader(file, delimiter="|"))
TABLES = sorted({row["Table ID"] for row in SHELL})
NATIONAL = {
    "B19052": (99587258, 11310083417200),
    "B19053": (14724487, 697359758000),
    "B19054": (26693150, 789377243100),
    "B19055": (41899372, 1048854782300),
    "B19056": (6658317, 73773485500),
    "B19057": (3269400, 11879599400),
    "B19059": (32435969, 1047390270600),
}


#: What each type of income covers, by the last digit of its two tables.
COVERS = {
    "2": (),
    "3": (
        "Self-employment income is net of business expenses",
        "Losses lower the aggregate dollars",
    ),
    "4": (
        "one group, with net royalties and payments from estates and trusts",
        "Rental losses reduce net rental income",
    ),
    "5": ("includes U.S. Railroad Retirement", "does not measure agency payments"),
    "6": (
        "does not measure agency payments",
        "SSI is not federally administered in Puerto Rico",
    ),
    "7": (
        "cash payments, from TANF and general assistance, and excludes SNAP and SSI",
    ),
    "9": (
        "includes survivor and disability pensions and regular payments from IRAs "
        "and 401(k)s",
        "It excludes Social Security",
    ),
}


def response(table, level):
    area = "us" if level == "national" else "state"
    folder = DATA / f"acs1_{table.lower()}_{level}_2024"
    return folder / f"acs1_2024_{table}_{area}.json"


def rows(path):
    header, *body = json.loads(path.read_bytes())
    return [dict(zip(header, row, strict=True)) for row in body]


@pytest.mark.parametrize("table", TABLES)
def test_generator_semantics(table):
    lines = [row for row in SHELL if row["Table ID"] == table]
    title = lines[0]["Title"]
    dollars = "Inflation-Adjusted Dollars" in title
    income = title.removeprefix("Aggregate ").split(" in the Past")[0]
    name = re.sub("[^a-z]+", "_", income.removesuffix(" (SSI)").lower())
    domain = "household_" + name
    for level in ("national", "state"):
        package = generator.build_package(table, level)
        (record,) = package["record_sets"]
        assert record["domain"] == domain
        assert record["entity"] == "household"
        coverage = record["period_coverage"]
        assert coverage["basis"] == "survey_reference"
        notes = coverage["notes"]
        assert "past 12 months at the interview" in notes
        assert ("2024 inflation-adjusted dollars" in notes) == dollars
        assert "aged 15 and over" in notes
        for words in COVERS[table[-1]]:
            assert words in notes
        assert "Puerto Rico's estimate is separate from the United States" in notes
        if not dollars:
            label = package["dimension_labels"][name + "_status"]
            assert label.lower() == income.removesuffix(" (SSI)").lower() + " status"
            assert ("Security" in label) == ("Security" in income)
        expected = {r["Unique ID"] + s: r for r in lines for s in "EM"}
        for measure in record["measures"]:
            key = measure["source_column_id"]
            line = expected.pop(key)
            label = line["Label"].rstrip(":")
            filters = {
                "acs_universe": line["Universe"].lower(),
                "acs_line_kind": "total" if line["Indent"] == "0" else "detail",
                "statistic": "estimate" if key.endswith("E") else "margin_of_error",
            }
            if not dollars:
                status = {
                    "Total": "all",
                    "With": "with_" + name,
                    "No": "without_" + name,
                }
                filters[name + "_status"] = status[label.split()[0]]
            assert measure["filters"] == filters
            assert measure["label"].startswith(label + ": ")
            assert measure["unit"] == ("USD" if dollars else "count")
            assert measure["aggregation"] == "sum"
            concept = "aggregate_" + domain if dollars else "household_count"
            assert measure["concept"] == "census_acs." + concept + (
                "_margin_of_error" if key.endswith("M") else ""
            )
        assert not expected


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("level", ["national", "state"])
def test_published_cells(table, level, tmp_path):
    path = response(table, level)
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    manifest = yaml.safe_load((path.parent / "manifest.yaml").read_text())
    url = manifest["files"][2024]["source_url"]
    assert "key=" not in url
    assert (
        f"| {path.name} | {url} | {len(raw)} | {digest} |"
        in (SOURCE / "SOURCE.md").read_text()
    )
    spec = ROOT / "packages/census" / path.parent.name / "source_package.yaml"
    assert generator.render_package(table, level) == spec.read_text()
    alias = f"census-acs1-{table.lower()}-{level}-2024"
    report = validate_source_package(alias, year=2024)
    assert report.valid, report.errors
    package = load_source_package(alias)
    cells = package.build_source_cells(2024)
    values = {build_source_cell_key(c): c.raw_value for c in cells}
    facts = package.build_facts(2024, cells=cells)
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    remaining = {
        (r["GEO_ID"], k): int(v)
        for r in rows(path)
        for k, v in r.items()
        if k.startswith(table) and k.endswith(("E", "M"))
    }
    assert (
        len(facts)
        == len(remaining)
        == (6 if table in NATIONAL else 2) * (52 if level == "state" else 1)
    )
    places = {r["GEO_ID"]: r["NAME"] for r in rows(path)}
    for fact in facts:
        assert fact.geography.name == places[fact.geography.id]
        assert fact.geography.level == ("country" if level == "national" else "state")
        key = fact.layout.source_column_id
        assert fact.value == remaining.pop((fact.geography.id, key))
        assert values[fact.source_cell_keys[0]] == fact.value
        assert values[fact.source_cell_keys[1]] == key
        assert fact.source.source_sha256 == digest
        assert fact.period.value == 2024
        assert fact.measure.unit == ("count" if table in NATIONAL else "USD")
    assert not remaining
    suite = build_source_suite(alias, tmp_path / "suite", year=2024)
    assert suite.valid, suite.to_dict()
    assert suite.database.facts_count == len(facts)


@pytest.mark.parametrize("table", NATIONAL)
def test_national_and_partitions(table):
    count, amount = NATIONAL[table]
    for code in (table, "B1906" + table[-1]):
        (us,) = rows(response(code, "national"))
        states = rows(response(code, "state"))
        domestic = [r for r in states if r["state"] != "72"]
        assert len(domestic) == 51
        for key in us:
            if key.startswith(code) and key.endswith("E"):
                gap = int(us[key]) - sum(int(r[key]) for r in domestic)
                assert abs(gap) <= (0 if code == table else 400)
        if code == table:
            for row in [us, *states]:
                assert int(row[code + "_002E"]) + int(row[code + "_003E"]) == int(
                    row[code + "_001E"]
                )
            assert int(us[code + "_001E"]) == 132737146
            assert int(us[code + "_002E"]) == count
        else:
            assert int(us[code + "_001E"]) == amount


@pytest.mark.parametrize("fault", ["extra", "duplicate", "missing"])
def test_columns(tmp_path, fault):
    path = response("B19062", "national")
    target = tmp_path / path.relative_to(ROOT)
    shutil.copytree(path.parent, target.parent)
    shutil.copytree(SOURCE, tmp_path / SOURCE.relative_to(ROOT))
    data = json.loads(target.read_bytes())
    for row in data:
        if fault == "missing":
            row.pop(2)
        else:
            row.append(row[1] if fault == "duplicate" else "unexpected")
    raw = json.dumps(data).encode()
    target.write_bytes(raw)
    manifest = target.parent / "manifest.yaml"
    spec = yaml.safe_load(manifest.read_text())
    spec["files"][2024].update(
        sha256=hashlib.sha256(raw).hexdigest(), size_bytes=len(raw)
    )
    manifest.write_text(yaml.safe_dump(spec))
    with pytest.raises(ValueError, match="Unexpected source columns"):
        generator.build_package("B19062", "national", tmp_path)
