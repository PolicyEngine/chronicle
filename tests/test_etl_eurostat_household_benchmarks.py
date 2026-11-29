"""Eurostat household tax, contribution and cash-benefit packages for six EU countries.

scripts/build_eurostat_household_benchmark_packages.py writes these packages from
pinned Eurostat dissemination API cubes. They hold administrative and national
accounts totals only: every fact is one published Eurostat cell.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import pytest
import yaml

from chronicle.bundle import BE_BUNDLE_SOURCES
from chronicle.source_package import (
    SOURCE_PACKAGE_ALIASES,
    load_source_package,
    validate_source_package,
)
from chronicle.sources.rows import build_source_row_key

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = REPO_ROOT / "scripts" / "build_eurostat_household_benchmark_packages.py"
GEOS = {"BE", "ES", "FR", "IE", "LT", "NL"}
# alias -> (dataset id, artifact year, item dimension, item codes, years, facts, cube rows)
PACKAGES = {
    "eurostat-gov-10a-taxag-2026": (
        "gov_10a_taxag",
        2026,
        "na_item",
        {"D51A_C1", "D611C", "D613CE", "D613CS", "D613CN"},
        {"2022", "2023", "2024", "2025"},
        108,
        120,
    ),
    **{
        f"eurostat-spr-exp-{code}": (
            f"spr_exp_{code}",
            2024,
            "spdep",
            {"CASH", periodic},
            {"2022", "2023", "2024"},
            36,
            36,
        )
        for code, periodic in (
            ("ffa", "CASH_P_FAM_ALL"),
            ("fol", "CASH_P_OLD_PEN"),
            ("fsu", "CASH_P_SRV_PEN"),
            ("fdi", "CASH_P_DIS_PEN"),
            ("fun", "CASH_P_UNE_FULL"),
            ("fex", "CASH_P_INC"),
        )
    },
}


@lru_cache
def _outputs(alias: str):
    year = PACKAGES[alias][1]
    package = load_source_package(alias)
    rows = package.build_source_rows(year)
    cells = package.build_source_cells(year, source_rows=rows)
    facts = package.build_facts(year, cells=cells, source_rows=rows)
    return package, rows, facts


def _builder():
    spec = importlib.util.spec_from_file_location("eurostat_household_builder", BUILDER_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve annotations through it
    spec.loader.exec_module(module)
    return module


def test_builder_reproduces_the_committed_packages_and_manifests():
    assert _builder().main(["--check"]) == 0


@pytest.mark.parametrize("alias", sorted(PACKAGES))
def test_package_validates_and_joins_the_be_suite(alias):
    _dataset, year, *_rest, fact_count, _cube_rows = PACKAGES[alias]
    report = validate_source_package(alias, year=year)

    assert alias in SOURCE_PACKAGE_ALIASES
    assert report.valid, report.to_dict()
    assert report.counts["row_count"] == fact_count
    # Every package reports for Belgium, so it is a member of the BE suite.
    assert alias in BE_BUNDLE_SOURCES


@pytest.mark.parametrize("alias", sorted(PACKAGES))
def test_every_fact_is_one_published_cell_of_the_pinned_cube(alias):
    dataset_id, _year, item_dimension, items, years, fact_count, cube_rows = PACKAGES[alias]
    package, rows, facts = _outputs(alias)
    rows_by_key = {build_source_row_key(row): row for row in rows}
    manifest = yaml.safe_load(
        (REPO_ROOT / "db" / "data" / "eurostat" / dataset_id / "manifest.yaml").read_text()
    )
    entry = manifest["files"][package.artifact.artifact_year]
    content = (
        REPO_ROOT / "db" / "data" / "eurostat" / dataset_id / entry["filename"]
    ).read_bytes()
    cube = json.loads(content)

    assert hashlib.sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"]
    assert entry["storage"]["r2"]["key"].endswith(f"/{entry['sha256']}/{entry['filename']}")
    assert cube["id"][-2:] == ["geo", "time"]
    assert len(rows) == cube_rows
    assert len(facts) == fact_count
    seen = set()
    for fact in facts:
        (row_key,) = fact.source_row_keys
        row = rows_by_key[row_key].values
        coordinate = (row[item_dimension], row["geo"], str(row["time"]))
        assert coordinate not in seen
        seen.add(coordinate)
        assert row[item_dimension] in items
        assert row["geo"] in GEOS
        assert str(row["time"]) in years
        # Administrative totals only: no survey or model figures.
        assert fact.provenance_class == "administrative"
        assert fact.survey_instrument is None
        assert fact.geography.id == row["geo"]
        assert fact.geography.level == "country"
        assert fact.period.value == int(row["time"])
        assert fact.filters[item_dimension] == row[item_dimension]
        assert fact.filters["unit"] == "MIO_EUR"
        # The published value in million euro, scaled and never computed.
        assert row["value"] is not None
        assert Decimal(fact.value) == Decimal(str(row["value"])) * 1_000_000


def test_taxag_2026_selects_coordinates_disjoint_from_earlier_vintages():
    def coordinates(alias, year):
        package = load_source_package(alias)
        rows = package.build_source_rows(year)
        cells = package.build_source_cells(year, source_rows=rows)
        facts = package.build_facts(year, cells=cells, source_rows=rows)
        by_key = {build_source_row_key(row): row for row in rows}
        return {
            (
                str(by_key[fact.source_row_keys[0]].values["time"]),
                str(by_key[fact.source_row_keys[0]].values["na_item"]),
                str(by_key[fact.source_row_keys[0]].values["geo"]),
                str(by_key[fact.source_row_keys[0]].values["unit"]),
            )
            for fact in facts
        }

    earlier = coordinates("eurostat-gov-10a-taxag", 2024) | coordinates(
        "eurostat-gov-10a-taxag-2025", 2025
    )
    new = coordinates("eurostat-gov-10a-taxag-2026", 2026)

    assert earlier.isdisjoint(new)
    # Belgium's household income tax stays with the 2025 vintage.
    assert not any(item == "D51A_C1" and geo == "BE" for _time, item, geo, _unit in new)


def test_blank_eurostat_cells_are_left_out():
    _package, rows, facts = _outputs("eurostat-gov-10a-taxag-2026")
    blank = {
        (row.values["na_item"], row.values["geo"], str(row.values["time"]))
        for row in rows
        if row.values["value"] is None
    }

    # Eurostat publishes no self-employed or non-employed split for the Netherlands.
    assert blank == {
        (item, "NL", year)
        for item in ("D613CS", "D613CN")
        for year in ("2022", "2023", "2024", "2025")
    }
