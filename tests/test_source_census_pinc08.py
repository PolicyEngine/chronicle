"""Check PINC-08 against the workbooks independently of the package builder."""

import hashlib
import re
from collections import Counter
from functools import cache
from pathlib import Path

import openpyxl
import pytest
import yaml

from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.source_package import load_source_package, validate_source_package
from chronicle.sources.cells import build_source_cell_key

DATA = Path(__file__).resolve().parents[1] / "db/data/census/pinc08_source_of_income"
CODES = ("1_1_1", "2_1_1", "3_1_1", "1_3_1", "1_8_1")
COUNTS = {2024: (254, 248, 254, 254, 236), 2025: (260, 248, 260, 254, 242)}
COLUMNS = ("B", "AR", "AS", "AT", "AU", "AV", "AW")


def _alias(year, code):
    return f"census-pinc08-{year}-{code.replace('_', '-')}"


@cache
def _build(alias):
    package = load_source_package(alias)
    cells = package.build_source_cells(2023)
    facts = package.build_facts(2023, cells=cells)
    return package, {build_source_cell_key(c): c for c in cells}, facts


def _headings(sheet):
    headings = {}
    for column in COLUMNS:
        if sheet[f"{column}10"].value:
            heading = sheet[f"{column}10"].value
        name, unit, method = {
            "Total with income": ("people_with_income", "count", "sum"),
            "Median income": ("median_income", "USD", "median"),
            "Mean income": ("mean_income", "USD", "mean"),
            "Gini index": ("gini_index", "ratio", "ratio"),
        }[heading]
        subheading = sheet[f"{column}11"].value or ""
        error = subheading.startswith("Standard error")
        assert ("(Dol.)" in subheading) == (unit == "USD")
        headings[column] = (
            name + ("_standard_error" if error else ""),
            unit,
            method,
            "standard_error" if error else "estimate",
        )
    return headings


@pytest.mark.parametrize("year", COUNTS)
@pytest.mark.parametrize("code", CODES)
def test_every_cell(year, code):
    alias = _alias(year, code)
    report = validate_source_package(alias, year=2023)
    assert report.valid, report.errors
    package, cells, facts = _build(alias)
    spec = yaml.safe_load((package.package_path / "source_package.yaml").read_text())
    path = DATA / f"asec{year + 1}_pinc08_{code}.xlsx"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    workbook = openpyxl.load_workbook(path, data_only=True)
    assert workbook.sheetnames == ["pinc08"]
    sheet = workbook.active
    workbook.close()
    assert sheet["A5"].value in spec["notes"]
    assert sheet["A6"].value in spec["notes"]
    assert "mean is per person with that income" in spec["notes"]
    assert "Do not add" in spec["notes"]
    assert "C:AQ" in spec["notes"]
    assert (
        "The Bureau marks a cell (B) where the number of people is too small "
        "for it to publish a figure." in spec["notes"]
    )
    assert sheet["A9"].value == "All Races"
    sex = {"Both Sexes": "all", "Male": "male", "Female": "female"}[sheet["A7"].value]
    age = {
        "15 Years and Over": "15_and_over",
        "25 to 64 Years": "25_to_64",
        "65 Years and Over": "65_and_over",
    }[sheet["A8"].value]
    headings = _headings(sheet)
    guards = {"A2", "A7", "A8", "A9"} | {
        f"{col}{row}"
        for row in (10, 11)
        for col in COLUMNS
        if sheet[f"{col}{row}"].value
    }
    by_address = {cells[f.source_cell_keys[0]].address: f for f in facts}
    assert len(by_address) == len(facts) == COUNTS[year][CODES.index(code)]
    unavailable = []
    ids = set()
    for row in range(12, 50):
        header = sheet[f"A{row}"].value
        if not header.startswith("."):
            parent = row
        label = header.lstrip(".")
        required = guards | {f"A{row}"}
        if row != 12 and header.startswith("."):
            label = f"{sheet[f'A{parent}'].value}: {label}"
            required.add(f"A{parent}")
        source = "_".join(re.findall("[a-z0-9]+", label.lower()))
        ids.add(source)
        kind = "total" if row in (12, 13, 25, 29, 38) else "detail"
        for col, (name, unit, method, statistic) in headings.items():
            address = f"{col}{row}"
            value = sheet[address].value
            if value == "(B)":
                unavailable.append({"address": address, "publisher_code": value})
                assert address not in by_address
                continue
            assert type(value) in (int, float)
            fact = by_address.pop(address)
            lineage = [cells[k] for k in fact.source_cell_keys]
            assert required <= {c.address for c in lineage}
            assert lineage[0].sheet_name == "pinc08"
            assert lineage[0].raw_value == value
            assert fact.value == value * (1000 if col == "B" else 1)
            assert fact.source.source_file == path.name
            assert fact.source.source_sha256 == digest
            assert fact.source.source_size_bytes == path.stat().st_size
            assert fact.source.source_table == sheet["A2"].value
            assert (fact.period.type, fact.period.value) == ("calendar_year", year)
            assert fact.survey_instrument == "CPS ASEC"
            assert fact.provenance_class == "survey_aggregate"
            assert fact.assertion == "observation"
            assert fact.entity.name == "person"
            assert fact.layout.measure_id == name
            assert fact.measure.concept == f"census_cps_asec.pinc08.{name}"
            assert fact.measure.source_concept == fact.measure.concept
            assert fact.measure.unit == unit
            assert fact.aggregation.method == method
            assert fact.layout.table_record_kind == kind
            assert fact.layout.groupby_value_id == source
            assert fact.layout.groupby_value_label == label
            assert fact.dimension_value_labels["income_source"] == {source: label}
            assert fact.filters == {
                "income_source": source,
                "statistic": statistic,
                "sex": sex,
                "age_band": age,
                "race": "all",
            }
    assert len(ids) == 38
    assert not by_address
    assert spec["unavailable_cells"] == unavailable


@pytest.mark.parametrize(
    "year, totals, alimony",
    [
        (2024, (246500000, 45140, 246, 67080, 401, 0.52, 0.0021), (206000, 13830)),
        (2025, (248300000, 46960, 226, 70390, 424, 0.524, 0.0021), (155000, 19090)),
    ],
)
def test_published_values(year, totals, alimony):
    def values(code, source):
        facts = _build(_alias(year, code))[2]
        return tuple(f.value for f in facts if f.filters["income_source"] == source)

    assert values("1_1_1", "total") == totals
    assert values("1_1_1", "alimony")[:2] == alimony
    if year == 2024:
        assert values("2_1_1", "alimony") == (7000,)


@pytest.mark.parametrize("year", COUNTS)
@pytest.mark.parametrize("code", CODES)
def test_consumer_contract(year, code):
    facts = _build(_alias(year, code))[2]
    report = validate_consumer_fact_contract(facts)
    assert report.valid, Counter((e.code, e.field) for e in report.errors)
