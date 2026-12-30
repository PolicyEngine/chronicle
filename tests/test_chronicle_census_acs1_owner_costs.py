"""Check the 2024 ACS housing packages against the API and Census table shells."""

import csv
import hashlib
import json
import re
import shutil
from collections import defaultdict
from pathlib import Path

import pytest
import yaml

from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package
from chronicle.sources import census_acs1_household_type as generator
from chronicle.sources.cells import build_source_cell_key
from chronicle.suite import build_source_suite

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "db/data/census"
SOURCE = DATA / "acs1_owner_costs_2024"
TABLES = {
    "B25003": 3,
    "B25081": 9,
    "B25090": 3,
    "B25102": 15,
    "B25141": 27,
    "B25142": 16,
}
FIELDS = {
    "B25102": "annual_real_estate_taxes",
    "B25141": "annual_homeowners_insurance",
    "B25142": "monthly_association_or_condominium_fee",
}


def labels(table):
    path = SOURCE / "table_labels.txt"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "810af2b8029a58769f0c9e77026b4760c13dc24fbc888b67853223d350746e48"
    )
    with path.open() as stream:
        rows = [
            r for r in csv.DictReader(stream, delimiter="|") if r["Table ID"] == table
        ]
    assert len(rows) == TABLES[table]
    return rows


def responses(table, area):
    level = "national" if area == "us" else "state"
    folder = DATA / f"acs1_{table.lower()}_{level}_2024"
    header, *rows = json.loads((folder / f"acs1_2024_{table}_{area}.json").read_bytes())
    return [dict(zip(header, row, strict=True)) for row in rows]


def expected(table):
    parents = {}
    result = {}
    for row in labels(table):
        depth = int(row["Indent"])
        label = row["Label"].rstrip(":")
        parents[depth] = label
        path = [parents[i] for i in range(1, depth + 1)]
        kind = "subtotal" if row["Label"].endswith(":") else "detail"
        filters = {
            "acs_universe": re.sub("[ -]", "_", row["Universe"].lower()),
            "acs_line_kind": kind if depth else "total",
        }
        bounds = set()
        if depth:
            first = path[0]
            if table == "B25003":
                filters["housing_tenure"] = first.lower().replace(" ", "_")
            elif table == "B25142":
                filters["fee_requirement"] = "required" if "paid" in first else "none"
            else:
                filters["mortgage_status"] = (
                    "with_debt"
                    if "with a mortgage" in first.lower()
                    else "without_mortgage"
                )
        if depth >= 2 and table == "B25081":
            for key, text in zip(("mortgage_type", "multiple_mortgage_type"), path[1:]):
                filters[key] = "_".join(text.lower().replace(",", "").split())
        elif depth == 2:
            field = FIELDS[table]
            filters[field + "_band"] = "_".join(
                re.sub("[$,]", "", label.lower()).split()
            )
            amounts = [int(n) for n in re.findall(r"\d+", label.replace(",", ""))]
            if label.startswith("$"):
                bounds.add((field, ">=", amounts[0], "USD"))
            if label.startswith("Less"):
                bounds.add((field, "<", amounts[0], "USD"))
            # Homes that pay no property tax have a line of their own.
            if label.startswith("Less") and table == "B25102":
                bounds.add((field, ">", 0, "USD"))
            if label == "No real estate taxes paid":
                bounds.add((field, "==", 0, "USD"))
            if len(amounts) == 2:
                bounds.add((field, "<", amounts[1] + 1, "USD"))
        for suffix, statistic in (("E", "estimate"), ("M", "margin_of_error")):
            result[row["Unique ID"] + suffix] = (
                {**filters, "statistic": statistic},
                bounds,
                ": ".join(path or [label]),
            )
    return result


@pytest.mark.parametrize("table", TABLES)
def test_generator_categories(table):
    spec = generator.build_package(table, "national")
    remaining = expected(table)
    for measure in spec["record_sets"][0]["measures"]:
        filters, bounds, path = remaining.pop(measure["source_column_id"])
        assert measure["filters"] == filters
        assert measure["label"].startswith(path + ": ")
        assert {
            (c["variable"], c["operator"], c["value"], c["unit"])
            for c in measure["constraints"]
            if c["variable"] in FIELDS.values()
        } == bounds
        assert measure["unit"] == ("USD" if table == "B25090" else "count")
    assert not remaining


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("level,area", [("national", "us"), ("state", "state")])
def test_source_cells(table, level, area):
    directory = f"acs1_{table.lower()}_{level}_2024"
    data = DATA / directory
    manifest = yaml.safe_load((data / "manifest.yaml").read_text())
    artifact = manifest["files"][2024]
    name = f"acs1_2024_{table}_{area}.json"
    raw = (data / name).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    url = artifact["source_url"]
    assert "key=" not in url
    assert (
        f"| {name} | {url} | {len(raw)} | {digest} |"
        in (SOURCE / "SOURCE.md").read_text()
    )
    spec = ROOT / "packages/census" / directory / "source_package.yaml"
    assert generator.render_package(table, level) == spec.read_text()
    package = load_source_package(f"census-acs1-{table.lower()}-{level}-2024")
    cells = package.build_source_cells(2024)
    by_key = {build_source_cell_key(cell): cell for cell in cells}
    facts = package.build_facts(2024, cells=cells)
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    categories = expected(table)
    remaining = {
        (row["GEO_ID"], k): int(v)
        for row in responses(table, area)
        for k, v in row.items()
        if k.startswith(table) and k.endswith(("E", "M"))
    }
    assert (
        len(facts)
        == len(remaining)
        == TABLES[table] * 2 * (52 if area == "state" else 1)
    )
    debt = labels("B25081")
    for fact in facts:
        key = fact.layout.source_column_id
        assert fact.value == remaining.pop((fact.geography.id, key))
        assert by_key[fact.source_cell_keys[0]].raw_value == fact.value
        assert by_key[fact.source_cell_keys[1]].raw_value == key
        assert fact.source.source_sha256 == digest
        assert (
            fact.source.raw_r2_uri
            == f"r2://ledger-raw/raw/census_acs/{package.package_id}/2024/{digest}/{name}"
        )
        assert fact.period.value == 2024
        assert fact.entity.name == "dwelling"
        assert fact.measure.unit == ("USD" if table == "B25090" else "count")
        concept = (
            "aggregate_real_estate_taxes_paid"
            if table == "B25090"
            else "housing_unit_count"
        )
        assert fact.measure.concept == "census_acs." + concept + (
            "_margin_of_error" if key.endswith("M") else ""
        )
        filters, bounds, path = categories[key]
        assert fact.filters == filters
        assert fact.layout.measure_label.startswith(path + ": ")
        amounts = {c for c in fact.constraints if c.variable in FIELDS.values()}
        assert {(c.variable, c.operator, c.value, c.unit) for c in amounts} == bounds
        others = [c for c in fact.constraints if c not in amounts]
        assert all(c.operator == "==" for c in others)
        assert {(c.variable, c.value) for c in others} == set(filters.items())
        if status := filters.get("mortgage_status"):
            index = 1 if status == "with_debt" else 8
            assert fact.dimension_value_labels["mortgage_status"][status] == debt[
                index
            ]["Label"].rstrip(":")
    assert not remaining


@pytest.mark.parametrize("table", TABLES)
def test_partitions(table):
    children = defaultdict(list)
    last = {}
    for line in labels(table):
        depth = int(line["Indent"])
        last[depth] = line["Unique ID"] + "E"
        if depth:
            children[last[depth - 1]].append(last[depth])
    (us,) = responses(table, "us")
    states = responses(table, "state")
    domestic = [r for r in states if r["state"] != "72"]
    assert len(domestic) == 51
    for key in us:
        if key.startswith(table) and key.endswith("E"):
            gap = int(us[key]) - sum(int(r[key]) for r in domestic)
            assert abs(gap) <= (400 if table == "B25090" else 0)
    for row in [us, *states]:
        for total, parts in children.items():
            gap = int(row[total]) - sum(int(row[key]) for key in parts)
            assert abs(gap) <= (100 if table == "B25090" else 0)


def test_national_estimates():
    for table, estimates in {
        "B25003": {1: 132737146, 2: 86635506},
        "B25081": {2: 51697973, 8: 1382656},
        "B25090": {1: 370014207600},
        "B25102": {8: 1906778, 15: 2617955},
        "B25141": {3: 4642283, 16: 7584566},
        "B25142": {2: 21619648},
    }.items():
        (row,) = responses(table, "us")
        for line, value in estimates.items():
            assert int(row[f"{table}_{line:03d}E"]) == value


def test_an_amount_of_zero_belongs_to_one_property_tax_line():
    """Homes that pay nothing: 4,524,733 of them, beside 9,061,949 below $800."""
    (row,) = responses("B25102", "us")
    spec = generator.build_package("B25102", "national")
    checks = {
        "==": lambda x, y: x == y,
        ">": lambda x, y: x > y,
        ">=": lambda x, y: x >= y,
        "<": lambda x, y: x < y,
    }

    def homes(amount):
        return sum(
            int(row[measure["source_column_id"]])
            for measure in spec["record_sets"][0]["measures"]
            if measure["filters"]["statistic"] == "estimate"
            and measure["filters"]["acs_line_kind"] == "detail"
            and all(
                checks[c["operator"]](amount, c["value"])
                for c in measure["constraints"]
                if c["variable"] == FIELDS["B25102"]
            )
        )

    assert homes(0) == 1_906_778 + 2_617_955
    assert homes(1) == homes(799) == 9_061_949


def test_band_labels_are_the_census_labels():
    for table, field in FIELDS.items():
        spec = generator.build_package(table, "national")
        texts = {row["Unique ID"]: row["Label"].rstrip(":") for row in labels(table)}
        names = spec["dimension_value_labels"][field + "_band"]
        bands = {
            measure["filters"][field + "_band"]: texts[
                measure["source_column_id"].removesuffix("E")
            ]
            for measure in spec["record_sets"][0]["measures"]
            if field + "_band" in measure["filters"]
            and measure["filters"]["statistic"] == "estimate"
        }
        assert names == bands


@pytest.mark.parametrize("area", ["national", "state"])
@pytest.mark.parametrize("table", TABLES)
def test_every_fact_passes_the_acceptance_check(tmp_path, table, area):
    """The suite finds each fact's categories and limits in its source column."""
    report = build_source_suite(
        f"census-acs1-{table.lower()}-{area}-2024", tmp_path / "suite", year=2024
    )
    assert report.agent_acceptance.errors == ()
    assert report.valid


@pytest.mark.parametrize("fault", ["extra", "missing", "duplicate"])
def test_column_drift(tmp_path, fault):
    folder = DATA / "acs1_b25003_national_2024"
    target = tmp_path / folder.relative_to(ROOT)
    shutil.copytree(folder, target)
    shutil.copytree(SOURCE, tmp_path / SOURCE.relative_to(ROOT))
    path = target / "acs1_2024_B25003_us.json"
    rows = json.loads(path.read_bytes())
    for row in rows:
        if fault == "missing":
            row.pop(2)
        else:
            row.append(row[1] if fault == "duplicate" else "unknown")
    raw = json.dumps(rows).encode()
    path.write_bytes(raw)
    manifest = target / "manifest.yaml"
    payload = yaml.safe_load(manifest.read_text())
    payload["files"][2024].update(
        sha256=hashlib.sha256(raw).hexdigest(), size_bytes=len(raw)
    )
    manifest.write_text(yaml.safe_dump(payload))
    with pytest.raises(ValueError, match="Unexpected source columns"):
        generator.build_package("B25003", "national", tmp_path)
