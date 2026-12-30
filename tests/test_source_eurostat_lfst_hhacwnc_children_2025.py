"""Belgian women with a youngest child under six by number of children and work."""

import json
from hashlib import sha256
from pathlib import Path

import yaml

from chronicle.consumer_contract import (
    consumer_fact_rows,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package, validate_source_package
from chronicle.suite import build_source_suite

ALIAS = "eurostat-lfst-hhacwnc-children-2025"
DATA = (
    Path(__file__).resolve().parents[1] / "db/data/eurostat/lfst_hhacwnc_children_2025"
)
PUBLISHED = {"POP": [203_400, 203_900, 112_800], "EMP": [155_200, 161_300, 62_000]}
CHILDREN = [1, 2, "GE3"]


def _published_cube():
    entry = yaml.safe_load((DATA / "manifest.yaml").read_bytes())["files"][2025]
    content = (DATA / entry["filename"]).read_bytes()
    assert len(content) == entry["size_bytes"] == 3798
    assert sha256(content).hexdigest() == entry["sha256"]
    assert entry["sha256"] in entry["storage"]["r2"]["key"]
    cube = json.loads(content)
    assert cube["extension"]["id"] == "LFST_HHACWNC"
    assert cube["updated"].startswith("2026-12-10")
    assert "status" not in cube and len(cube["value"]) == 6
    return cube


def _check_dimensions(spec, status):
    shared = {
        "freq": "A",
        "sex": "F",
        "age": "Y25-49",
        "agechild": "Y_LT6",
        "wstatus": status,
        "unit": "THS_PER",
        "geo": "BE",
        "time": 2025,
    }
    assert spec.groupby_dimension == "n_child"
    assert spec.shared_filters == shared
    assert len(spec.shared_constraints) == len(shared)
    assert {c.variable: c.value for c in spec.shared_constraints} == shared
    for row, number in zip(spec.rows, CHILDREN, strict=True):
        assert row.filters == {"n_child": number}
        (constraint,) = row.constraints
        assert (constraint.variable, constraint.value) == ("n_child", number)
        assert type(constraint.value) is type(number)


def test_population_and_employment_by_number_of_children(tmp_path):
    cube = _published_cube()
    package = load_source_package(ALIAS)
    specs = package.build_source_record_set_specs(2025)
    facts = package.build_facts(2025)
    assert len(facts) == 6
    for spec, status in zip(specs, PUBLISHED, strict=True):
        _check_dimensions(spec, status)
        group = [f for f in facts if f.filters["wstatus"] == status]
        assert [f.value for f in group] == PUBLISHED[status]
        concept = "population" if status == "POP" else "employed_persons"
        role = "private_household_resident"
        if status == "EMP":
            role = "employed_" + role
        for fact, number in zip(group, CHILDREN, strict=True):
            assert type(fact.value) is int
            assert fact.filters == {**spec.shared_filters, "n_child": number}
            assert type(fact.filters["n_child"]) is type(number)
            assert len(fact.constraints) == len(fact.filters)
            assert all(c.operator == "==" for c in fact.constraints)
            assert {c.variable: c.value for c in fact.constraints} == fact.filters
            assert fact.layout.table_record_kind == "detail"
            assert fact.measure.concept == f"eurostat.lfst_hhacwnc.{concept}"
            assert (fact.measure.unit, fact.aggregation.method) == ("count", "sum")
            assert (fact.entity.name, fact.entity.role) == ("person", role)
            assert (fact.period.type, fact.period.value) == ("calendar_year", 2025)
            assert fact.period_coverage.basis == "survey_reference"
            assert (fact.geography.level, fact.geography.id) == ("country", "BE")
            assert fact.provenance_class == "survey_aggregate"
            assert fact.survey_instrument == "EU Labour Force Survey"
            position = 0
            for name, size in zip(cube["id"], cube["size"], strict=True):
                index = cube["dimension"][name]["category"]["index"]
                position = position * size + index[str(fact.filters[name])]
            assert fact.value == round(cube["value"][str(position)] * 1000)

    rows = consumer_fact_rows(facts)
    for key in ("aggregate_fact_key", "semantic_fact_key"):
        assert len({row[key] for row in rows}) == 6
    for row in rows:
        code = str(row["dimensions"]["n_child"])
        label = cube["dimension"]["n_child"]["category"]["label"][code]
        assert row["layout"]["groupby_value_label"] == label
        assert "youngest child" in json.dumps(row)
    report = validate_source_package(ALIAS, year=2025)
    assert report.valid and not report.warnings, report.to_dict()
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    suite = build_source_suite(ALIAS, tmp_path / "suite", year=2025)
    assert suite.valid and suite.agent_acceptance.valid, suite.to_dict()
