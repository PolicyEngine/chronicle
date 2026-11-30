"""Eurostat household tax, contribution and cash-benefit packages for six EU countries.

scripts/build_eurostat_household_benchmark_packages.py writes these packages from
pinned Eurostat dissemination API cubes. They hold administrative and national
accounts totals only: every fact is one published Eurostat cell, and the ESSPROS
packages keep source rows only for their selected cells, so a left-out series
reaches no source row, ledger row, source cell, fact or consumer fact.
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib.util
import json
import re
import sqlite3
import sys
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import pytest
import yaml

from chronicle.bundle import BE_BUNDLE_SOURCES
from chronicle.consumer_contract import consumer_fact_rows
from chronicle.database import build_chronicle_db
from chronicle.harness import build_fixture_source_row_file
from chronicle.source_package import (
    SOURCE_PACKAGE_ALIASES,
    load_source_package,
    validate_source_package,
)
from chronicle.store import load_facts_jsonl, save_facts_jsonl
from chronicle.sources.cells import load_source_cells_jsonl
from chronicle.sources.rows import (
    build_source_row_key,
    load_source_rows_jsonl,
    save_source_rows_jsonl,
)
from chronicle.suite import build_source_suite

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
            facts,
            36,
        )
        # 3 facts (2022-2024) for each series in KEPT.
        for code, periodic, facts in (
            ("ffa", "CASH_P_FAM_ALL", 21),
            ("fol", "CASH_P_OLD_PEN", 15),
            ("fsu", "CASH_P_SRV_PEN", 15),
            ("fdi", "CASH_P_DIS_PEN", 15),
            ("fun", "CASH_P_UNE_FULL", 21),
            ("fex", "CASH_P_INC", 18),
        )
    },
}
# The 35 ESSPROS series the builder's rule keeps, of 72 (6 functions x 6 countries x
# CASH and the periodic code). "C" is CASH, "P" the function's periodic code.
KEPT = {
    ("ffa", "BE"): "P", ("ffa", "IE"): "CP", ("ffa", "LT"): "CP", ("ffa", "NL"): "CP",
    ("fol", "BE"): "CP", ("fol", "FR"): "P", ("fol", "LT"): "CP",
    ("fsu", "BE"): "CP", ("fsu", "FR"): "CP", ("fsu", "LT"): "P",
    ("fdi", "BE"): "P", ("fdi", "FR"): "P", ("fdi", "IE"): "CP", ("fdi", "LT"): "P",
    ("fun", "BE"): "CP", ("fun", "ES"): "P", ("fun", "FR"): "P", ("fun", "IE"): "CP",
    ("fun", "LT"): "P",
    ("fex", "BE"): "P", ("fex", "FR"): "P", ("fex", "IE"): "CP", ("fex", "LT"): "CP",
}
KEPT_SERIES = 35
LEFT_OUT_SERIES = 37
ESSPROS = sorted(alias for alias in PACKAGES if alias.startswith("eurostat-spr-exp-"))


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
    assert _product(cube["size"]) == cube_rows
    # TaxAg exports every cube row; the ESSPROS packages only the rows behind their
    # selected cells, one per fact, with the full parse's row numbers.
    assert len(rows) == (cube_rows if alias == "eurostat-gov-10a-taxag-2026" else fact_count)
    assert all(row.row_number == row.values["source_index"] + 1 for row in rows)
    assert {row.artifact.sha256 for row in rows} == {entry["sha256"]}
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
        # Administrative and national-accounts totals: no fact carries a survey instrument.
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


def _decoded_cube(path: Path) -> tuple[dict, dict[tuple[str, ...], tuple[object, object]]]:
    """Decode a JSON-stat 2.0 cube row-major, without Chronicle's parser.

    Returns the cube and {(code per dimension, in cube order): (value, status)} for
    every published cell.
    """
    cube = json.loads(path.read_bytes())
    codes = []
    for name in cube["id"]:
        index = cube["dimension"][name]["category"]["index"]
        codes.append(sorted(index, key=index.get) if isinstance(index, dict) else index)
    values, statuses = cube["value"], cube.get("status", {})
    cells = {}
    for flat in range(_product(cube["size"])):
        coordinate, rest = [], flat
        for position in reversed(range(len(codes))):
            rest, offset = divmod(rest, cube["size"][position])
            coordinate.append(codes[position][offset])
        value = values.get(str(flat)) if isinstance(values, dict) else values[flat]
        if value is not None:
            status = statuses.get(str(flat)) if isinstance(statuses, dict) else None
            cells[tuple(reversed(coordinate))] = (value, status)
    return cube, cells


def _product(sizes: list[int]) -> int:
    total = 1
    for size in sizes:
        total *= size
    return total


def _datasets():
    return {dataset.package_id: dataset for dataset in _builder().DATASETS}


def _package_note(dataset) -> str:
    path = REPO_ROOT / "packages" / "eurostat" / dataset.directory / "source_package.yaml"
    lines = []
    for line in path.read_text().splitlines():
        if not line.startswith("#"):
            break
        lines.append(line.lstrip("#").strip())
    return " ".join(" ".join(lines).split())


def _coordinate(cube: dict, cell: tuple[str, ...], item_dimension: str) -> tuple[str, str, str]:
    by_name = dict(zip(cube["id"], cell))
    return by_name[item_dimension], by_name["geo"], by_name["time"]


def test_manifest_keys_are_the_keys_publish_raw_expects():
    # publish-raw and verify-raw recompute each entry's R2 key from the manifest's
    # source_id and package_id and refuse a manifest whose recorded key differs.
    from chronicle.artifacts import build_r2_key

    builder = _builder()
    for dataset in builder.DATASETS:
        path = builder.manifest_path(dataset)
        manifest = yaml.safe_load(path.read_text())
        if dataset is builder.TAXAG:
            # The shared manifest keeps the legacy header of its earlier vintages, so
            # the raw-artifact commands need --source-id eurostat and --package-id.
            assert manifest["source_id"] == dataset.manifest_id
            assert "package_id" not in manifest
        else:
            assert (manifest["source_id"], manifest["package_id"]) == (
                "eurostat",
                dataset.manifest_id,
            )
        for year, entry in manifest["files"].items():
            key = build_r2_key(
                source_id="eurostat",
                package_id=dataset.manifest_id,
                year=year,
                sha256=entry["sha256"],
                filename=entry["filename"],
                package_path=path,
            )
            assert entry["storage"]["r2"]["key"] == key, (path, year)
            assert entry["storage"]["r2"]["uri"] == f"r2://ledger-raw/{key}"


def test_taxag_2026_note_discloses_the_values_it_leaves_with_the_2025_vintage():
    directory = REPO_ROOT / "db" / "data" / "eurostat" / "gov_10a_taxag"
    old_cube, old_cells = _decoded_cube(directory / "gov_10a_taxag_2022_2025.json")
    new_cube, new_cells = _decoded_cube(directory / "gov_10a_taxag_household_2022_2025.json")
    old = {
        _coordinate(old_cube, cell, "na_item"): value for cell, (value, _) in old_cells.items()
    }
    new = {
        _coordinate(new_cube, cell, "na_item"): value for cell, (value, _) in new_cells.items()
    }
    excluded = {("D51A_C1", "BE", year) for year in ("2022", "2023", "2024", "2025")}
    revised = {key for key in excluded if old[key] != new[key]}
    note = _package_note(_datasets()["eurostat-gov-10a-taxag-2026"])

    # Eurostat's November 2026 cube revises Belgium's 2024 and 2025 household income tax.
    assert {year for _item, _geo, year in revised} == {"2024", "2025"}
    assert f"revises {len(revised)} of them" in note
    for item, geo, year in sorted(excluded):
        listed = f"{year} {old[(item, geo, year)]} -> {new[(item, geo, year)]}"
        assert (listed in note) == ((item, geo, year) in revised), listed


def test_package_notes_list_every_provisional_cell():
    datasets = _datasets()
    flagged_total = 0
    for alias, (dataset_id, _year, item_dimension, *_rest) in PACKAGES.items():
        dataset = datasets[alias]
        cube, cells = _decoded_cube(dataset.path)
        flagged = sorted(
            coordinate
            for cell, (_value, status) in cells.items()
            if status == "p"
            and (coordinate := _coordinate(cube, cell, item_dimension)) not in dataset.excluded
            and coordinate[:2] not in dataset.left_out_series
        )
        note = _package_note(dataset)
        flagged_total += len(flagged)
        # spr_exp_ffa selects no flagged cell, so its note lists none.
        cells_word = "selected cell" if len(flagged) == 1 else "selected cells"
        assert ("provisional (status p)" in note) == bool(flagged), alias
        assert not flagged or f"flags {len(flagged)} {cells_word} provisional" in note, alias
        for item, geo, time in flagged:
            assert f"{geo} {time} {item}" in note, (alias, item, geo, time)
    # 4 Belgian 2025 contributions, and the 2024 cells of the one Spanish and six
    # French series kept (Eurostat flags ES and FR 2024 in each ESSPROS cube).
    assert flagged_total == 11


def test_left_out_series_reach_nothing_and_are_explained():
    # These packages hold administrative and national-accounts totals only. The package
    # selects no year of a series that does not meet the rule in the builder's
    # docstring, and its note gives the rule and the reason.
    builder = _builder()
    datasets = _datasets()
    left_out_total = 0
    for alias, (_dataset_id, _year, item_dimension, *_rest) in PACKAGES.items():
        dataset = datasets[alias]
        left_out = dataset.left_out_series
        left_out_total += len(left_out)
        package, rows, facts = _outputs(alias)
        rows_by_key = {build_source_row_key(row): row for row in rows}
        selected = {
            (rows_by_key[key].values[item_dimension], rows_by_key[key].values["geo"])
            for fact in facts
            for key in fact.source_row_keys
        }
        cube, cube_cells = _decoded_cube(dataset.path)
        in_cube = {
            _coordinate(cube, cell, item_dimension)[:2] for cell in cube_cells
        }
        assert left_out <= in_cube, alias
        assert not selected & left_out, alias
        # The pinned cube holds every cell, but no source row, source cell or
        # consumer fact (one per fact) carries a left-out series.
        in_rows = {(row.values[item_dimension], row.values["geo"]) for row in rows}
        assert not in_rows & left_out, alias
        cells = package.build_source_cells(PACKAGES[alias][1], source_rows=rows)
        in_cells = {
            (rows_by_key[cell.source_row_key].values[item_dimension],
             rows_by_key[cell.source_row_key].values["geo"])
            for cell in cells
            if cell.source_row_key is not None  # the header row
        }
        assert in_cells == selected, alias
        assert not in_cells & left_out, alias
        assert len(consumer_fact_rows(facts)) == len(facts), alias
        note = _package_note(dataset)
        assert (builder.KEEP_RULE in note) == bool(left_out), alias
        for geo, items, reason in dataset.left_out:
            reason = " ".join(reason.split())
            assert f"{geo} {' and '.join(items)}: {reason}" in note, (alias, geo, items)
    assert left_out_total == LEFT_OUT_SERIES


def _full_parse(alias: str):
    """The package's rows as a full parse of the pinned cube exports them."""
    package = load_source_package(alias)
    year = PACKAGES[alias][1]
    return dataclasses.replace(
        package.artifact, parser="json_stat_2_full_rows"
    ).build_source_rows(year)


def _left_out_row_keys(alias: str) -> set[str]:
    dataset = _datasets()[alias]
    item_dimension = PACKAGES[alias][2]
    return {
        build_source_row_key(row)
        for row in _full_parse(alias)
        if (row.values[item_dimension], row.values["geo"]) in dataset.left_out_series
    }


def test_esspros_packages_keep_source_rows_for_selected_cells_only():
    for alias in PACKAGES:
        package, rows, facts = _outputs(alias)
        full = _full_parse(alias)
        if alias not in ESSPROS:
            # TaxAg keeps its full parse: its unselected cells are Belgium's income
            # tax, which the 2025 vintage holds, and blank Dutch cells.
            assert package.artifact.parser == "json_stat_2_full_rows", alias
            assert rows == full, alias
            continue
        year = PACKAGES[alias][1]
        assert package.artifact.parser == "json_stat_2_selected_rows", alias
        # The kept rows are the full parse's rows behind the facts, unchanged.
        kept_keys = {build_source_row_key(row) for row in rows}
        assert rows == [row for row in full if build_source_row_key(row) in kept_keys]
        assert kept_keys == {key for fact in facts for key in fact.source_row_keys}
        # Source cells, facts and consumer facts are byte-identical to a build from
        # the full parse.
        cells = package.build_source_cells(year, source_rows=rows)
        full_cells = package.build_source_cells(year, source_rows=full)
        assert cells == full_cells, alias
        full_facts = package.build_facts(year, cells=full_cells, source_rows=full)
        assert consumer_fact_rows(facts) == consumer_fact_rows(full_facts), alias


def test_esspros_facts_serialize_identically_from_kept_and_full_rows(tmp_path):
    for alias in ESSPROS:
        package, rows, facts = _outputs(alias)
        year = PACKAGES[alias][1]
        full = _full_parse(alias)
        full_facts = package.build_facts(
            year, cells=package.build_source_cells(year, source_rows=full), source_rows=full
        )
        save_facts_jsonl(facts, tmp_path / "kept.jsonl")
        save_facts_jsonl(full_facts, tmp_path / "full.jsonl")
        assert (tmp_path / "kept.jsonl").read_bytes() == (
            tmp_path / "full.jsonl"
        ).read_bytes(), alias


def test_no_left_out_series_reaches_rows_cells_facts_or_the_ledger(tmp_path):
    total = 0
    for alias in ESSPROS:
        package, rows, facts = _outputs(alias)
        year = PACKAGES[alias][1]
        left_out_keys = _left_out_row_keys(alias)
        total += len(left_out_keys)
        cells = package.build_source_cells(year, source_rows=rows)
        # Exported source rows, through the suite's writer and the standalone export.
        rows_path = tmp_path / f"{alias}.source_rows.jsonl"
        save_source_rows_jsonl(rows, rows_path)
        standalone = tmp_path / f"{alias}.standalone.jsonl"
        assert build_fixture_source_row_file(alias, standalone, year=year).valid
        for exported in (rows_path, standalone):
            exported_keys = {build_source_row_key(row) for row in load_source_rows_jsonl(exported)}
            assert exported_keys == {build_source_row_key(row) for row in rows}, alias
            assert not exported_keys & left_out_keys, alias
        assert standalone.read_bytes() == rows_path.read_bytes(), alias
        assert not {cell.source_row_key for cell in cells} & left_out_keys, alias
        assert not {key for fact in facts for key in fact.source_row_keys} & left_out_keys
        lineage = {
            key
            for row in consumer_fact_rows(facts)
            for key in row["lineage"]["source_row_keys"]
        }
        assert not lineage & left_out_keys, alias
        # The ledger database the suite writes from the same rows, cells and facts.
        db_path = tmp_path / f"{alias}.ledger.db"
        build_chronicle_db(facts, db_path, source_cells=cells, source_rows=rows)
        with sqlite3.connect(db_path) as connection:
            tables = {name for (name,) in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )}
            assert {"source_rows", "source_row_values"} <= tables
            ledger_rows = {key for (key,) in connection.execute(
                "SELECT source_row_key FROM source_rows"
            )}
            value_rows = {key for (key,) in connection.execute(
                "SELECT DISTINCT source_row_key FROM source_row_values"
            )}
        assert ledger_rows == value_rows == {build_source_row_key(row) for row in rows}
        assert not ledger_rows & left_out_keys, alias
    # 37 series x 3 years: 111 left-out cells, none of them exported.
    assert total == LEFT_OUT_SERIES * 3


def test_the_suite_entry_point_writes_no_left_out_series(tmp_path):
    # build_source_suite, the path that writes the published artifacts, hands its writers
    # the package's kept rows: its five outputs hold the same row keys, none left out.
    alias = "eurostat-spr-exp-fex"
    package, rows, facts = _outputs(alias)
    kept = {build_source_row_key(row) for row in rows}
    left_out = _left_out_row_keys(alias)
    assert len(kept) == len(facts) == 18
    assert len(left_out) == 18
    assert not kept & left_out

    report = build_source_suite(alias, tmp_path / alias, year=PACKAGES[alias][1])

    assert report.valid, report.to_dict()
    outputs = report.outputs
    written = {
        "source_rows": {
            build_source_row_key(row) for row in load_source_rows_jsonl(outputs["source_rows"])
        },
        "source_cells": {
            cell.source_row_key
            for cell in load_source_cells_jsonl(outputs["source_cells"])
            if cell.source_row_key is not None  # the header row
        },
        "facts": {
            key for fact in load_facts_jsonl(outputs["facts"]) for key in fact.source_row_keys
        },
        "consumer_facts": {
            key
            for line in Path(outputs["consumer_facts"]).read_text().splitlines()
            for key in json.loads(line)["lineage"]["source_row_keys"]
        },
    }
    with sqlite3.connect(outputs["database"]) as connection:
        for table in ("source_rows", "source_row_values"):
            written[f"ledger {table}"] = {
                key
                for (key,) in connection.execute(f"SELECT DISTINCT source_row_key FROM {table}")
            }
    for name, keys in written.items():
        assert keys == kept, name
        assert not keys & left_out, name


def _esspros_datasets():
    return {
        dataset.dataset_id.removeprefix("spr_exp_"): dataset
        for dataset in _datasets().values()
        if dataset.package_id in ESSPROS
    }


def test_the_rule_sorts_all_72_series():
    # Every series is kept or left out, never both, and the facts are the kept ones.
    datasets = _esspros_datasets()
    every = {
        (code, item, geo) for code, dataset in datasets.items() for item in dataset.items
        for geo in GEOS
    }
    left_out = [
        (code, item, geo)
        for code, dataset in datasets.items()
        for geo, items, _reason in dataset.left_out
        for item in items
    ]
    kept = {
        (code, datasets[code].items["CP".index(letter)], geo)
        for (code, geo), letters in KEPT.items()
        for letter in letters
    }
    assert len(every) == 72
    assert len(left_out) == len(set(left_out)) == LEFT_OUT_SERIES
    assert len(kept) == KEPT_SERIES
    assert kept == every - set(left_out)
    assert set(left_out) <= every
    facts = [
        (code, fact.filters["spdep"], fact.geography.id)
        for code, dataset in datasets.items()
        for fact in _outputs(dataset.package_id)[2]
    ]
    assert set(facts) == kept
    assert len(facts) == KEPT_SERIES * 3


# Every document a note cites, in full: a changed host, path or identifier fails here.
CITED_URLS = {
    "https://circabc.europa.eu/rest/download/01e0a0e4-6a8b-43f4-8f55-cd9edc8ffc80",
    "https://circabc.europa.eu/rest/download/0386c7e7-559c-4973-967c-d4d4af95ee4f",
    "https://circabc.europa.eu/rest/download/08c4f6a9-e6ca-4119-b0cb-1095c36a791f",
    "https://circabc.europa.eu/rest/download/0fd95e4a-0baa-4798-ae4f-973fabd21f83",
    "https://circabc.europa.eu/rest/download/1928fe73-b721-4969-9d5f-a6409fdb5655",
    "https://circabc.europa.eu/rest/download/1bb65c42-9cc9-410f-9e3f-ae4c67251590",
    "https://circabc.europa.eu/rest/download/24051841-994b-4dab-b57f-2348b512985d",
    "https://circabc.europa.eu/rest/download/301cb87a-0924-4441-bb89-a3fa1b17157e",
    "https://circabc.europa.eu/rest/download/3765c7bd-8457-4b3d-95c0-f35daca4997c",
    "https://circabc.europa.eu/rest/download/3fdd32ed-9413-4408-8dc6-73e9fa9e22bc",
    "https://circabc.europa.eu/rest/download/463b6290-0fc4-4c71-add9-d2d336bcddd0",
    "https://circabc.europa.eu/rest/download/53904462-c8ae-4b26-bb2d-915748421d37",
    "https://circabc.europa.eu/rest/download/5cce9991-aba4-466b-b1d9-ccb0fee33e6b",
    "https://circabc.europa.eu/rest/download/76e0af10-e913-4451-8a90-996ccc7f548d",
    "https://circabc.europa.eu/rest/download/7f91cbe5-b143-4bde-89cf-ff045b622467",
    "https://circabc.europa.eu/rest/download/9b997432-8eea-420d-b394-f71ec1f3d79f",
    "https://circabc.europa.eu/rest/download/9fdb4ae9-a7c9-483f-a959-d0dba922b841",
    "https://circabc.europa.eu/rest/download/aa51a227-3b3d-4e31-9572-3398574e3de4",
    "https://circabc.europa.eu/rest/download/baa91027-f837-4e10-acaf-2512a3a56739",
    "https://circabc.europa.eu/rest/download/e52520ef-204e-44b5-97c1-a6294a797e43",
    "https://circabc.europa.eu/rest/download/ea7d3b3e-9465-4351-82fc-d45734c8a208",
    "https://circabc.europa.eu/sd/a/0145f851-88f3-42ad-9fab-8425e5a365d7/ESSPROS_QUALSCH_A_FR_2024.xlsx",
    "https://circabc.europa.eu/sd/a/09345275-f896-47d2-b50f-532b3fa0abd3/ESSPROS_QUALREP_A_LT_2023.pdf",
    "https://circabc.europa.eu/sd/a/635a5270-8b76-4b51-9c01-13c5b431764d/ESSPROS_QUALREP_A_FR_2024.pdf",
    "https://circabc.europa.eu/sd/a/f54fcc50-ba5b-4f47-945c-029b50ba1e1f/ESSPROS_QUALBEN_A_FR_2024.xlsx",
    "https://data.drees.solidarites-sante.gouv.fr/api/explore/v2.1/catalog/datasets/305_les-comptes-de-la-protection-sociale/exports/csv?delimiter=%3B",
    "https://data.drees.solidarites-sante.gouv.fr/explore/dataset/4161_couverture-des-risques-sociaux-a-partir-des-donnees-acpr/",
    "https://drees.solidarites-sante.gouv.fr/sites/default/files/2026-03/La%20protection%20sociale%20en%20France%20et%20en%20Europe%20en%202024.pdf",
    "https://drees.solidarites-sante.gouv.fr/sources-outils-et-enquetes/donnees-sur-la-situation-financiere-des-organismes-complementaires",
    "https://ec.europa.eu/eurostat/documents/728032/8982469/expend_BE.csv",
    "https://ec.europa.eu/eurostat/documents/728032/8982469/expend_ES.csv",
    "https://ec.europa.eu/eurostat/documents/728032/8982469/expend_IE.csv",
    "https://ec.europa.eu/eurostat/documents/728032/8982469/expend_LT.csv",
    "https://ec.europa.eu/eurostat/documents/728032/8982469/expend_NL.csv",
    "https://opendata.cbs.nl/ODataApi/odata/85141NED/DataProperties",
    "https://socialsecurity.belgium.be/sites/default/files/content/docs/en/publications/esspros/2026-01-16_essobs_data_2023_-_eng_update_03-02.pdf",
    "https://socialsecurity.belgium.be/sites/default/files/content/docs/fr/publications/vademecum/vademecum2025_fr.pdf",
    "https://socialsecurity.belgium.be/sites/default/files/content/docs/nl/sz-in-kaart-brengen/budget/at_begroting_2024_-_versie_2023.11.09.pdf",
    "https://socialsecurity.belgium.be/sites/default/files/content/docs/nl/sz-in-kaart-brengen/ecorek/verklarende-nota-economische-rekeningen-nl.pdf",
    "https://www.cbs.nl/-/media/_pdf/2021/39/asa-inventory-nl-2021.pdf",
    "https://www.cbs.nl/nl-nl/onze-diensten/methoden/onderzoeksomschrijvingen/korte-onderzoeksomschrijvingen/financien-gemeenten",
    "https://www.cso.ie/en/media/csoie/methods/governmentfinancestatisticsannual/EDP_Inventory_October_2018.pdf",
    "https://www.cso.ie/en/releasesandpublications/ep/p-spei/socialprotectionexpenditureinireland2024/backgroundnotes/",
    "https://www.dekamer.be/FLWB/PDF/55/3271/55K3271001.pdf",
    "https://www.dekamer.be/FLWB/PDF/56/0852/56K0852001.pdf",
    "https://www.drees.solidarites-sante.gouv.fr/sites/default/files/2025-12/CPS2025%20-%20Annexe%202%20-%20Les%20r%C3%A9gimes%20dans%20les%20comptes%20de%20la%20protection%20sociale.pdf",
    "https://www.dsca.gob.es/sites/default/files/derechos-sociales/INFORME_RRMM2024.pdf",
    "https://www.lachambre.be/flwb/pdf/55/3646/55K3646002.pdf",
    "https://www.lachambre.be/flwb/pdf/56/1279/56K1279002.pdf",
    "https://www.mites.gob.es/estadisticas/seepros/notas_metodologicas.pdf",
}

# Every share in each text of the notes, in order and as printed there. They are copied
# from the builder, not derived from the sources: a share that changes, moves or drops out
# fails here even after a rebuild, and whoever edits a text re-enters its shares.
SHARES = {
    ("LEFT_OUT", "ffa", ("CASH",), "BE"): "2.92 2.60 2.90",
    ("LEFT_OUT", "fex", ("CASH",), "BE"): "18.6 23.3 21.6",
    ("LEFT_OUT", "ffa", ("CASH",), "ES"): "2.1 1.5 1.5 0.9 32.2 32.8 33.5",
    ("LEFT_OUT", "fol", ("CASH",), "ES"): (
        "0.38 0.22 0.22 0.47 0.45 0.45 0.86 0.98 0.98 0.005 0.004 0.004"
    ),
    ("LEFT_OUT", "fsu", ("CASH",), "ES"): (
        "0.093 0.055 0.055 0.34 0.34 0.35 0.003 0.003 0.002"
    ),
    ("LEFT_OUT", "fdi", ("CASH",), "BE"): "0.0017 0.0014 0.0011",
    ("LEFT_OUT", "fdi", ("CASH",), "ES"): "0.13 0.08 0.08 1.34 1.33 1.44 2.40 2.77 2.91",
    ("LEFT_OUT", "fun", ("CASH",), "ES"): "0.22 0.18 0.15 21.7 21.7 23.4 0.003",
    ("LEFT_OUT", "ffa", ("CASH_P_FAM_ALL",), "ES"): "58.2 59.3 60.5",
    ("LEFT_OUT", "fol", ("CASH_P_OLD_PEN",), "ES"): "0.13 0.12 0.12 0.005 0.005 0.004",
    ("LEFT_OUT", "fdi", ("CASH_P_DIS_PEN",), "ES"): "0.43 0.40 0.45",
    ("LEFT_OUT", "fex", ("CASH", "CASH_P_INC"), "ES"): "44.9 38.3 37.2 42.6 36.6 35.7",
    ("LEFT_OUT", "fsu", ("CASH_P_SRV_PEN",), "ES"): "0.003 0.003 0.002",
    ("LEFT_OUT", "ffa", ("CASH",), "FR"): "4.8 4.9 4.9 9.1 9.1 9.0",
    ("LEFT_OUT", "fol", ("CASH",), "FR"): "0.79 0.80 0.77",
    ("LEFT_OUT", "fun", ("CASH",), "FR"): "15.3 15.7 15.4",
    ("LEFT_OUT", "ffa", ("CASH_P_FAM_ALL",), "FR"): "13.2 12.9 12.8 9.2 8.9 8.8",
    ("LEFT_OUT", "fdi", ("CASH",), "FR"): "1.08 1.06 1.07",
    ("LEFT_OUT", "fex", ("CASH",), "FR"): "0.23 0.26 0.41 2.7 1.4 3.0",
    ("LEFT_OUT", "fol", ("CASH", "CASH_P_OLD_PEN"), "IE"): (
        "22.8 22.3 23.4 23.3 22.7 23.9 16.7031"
    ),
    ("LEFT_OUT", "fsu", ("CASH", "CASH_P_SRV_PEN"), "IE"): (
        "50.6 31.3 32.5 59.4 60.0 59.6 16.7031 8.1 44.4 42.2"
    ),
    ("LEFT_OUT", "fsu", ("CASH",), "LT"): "10.7 11.6 12.7",
    ("LEFT_OUT", "fdi", ("CASH",), "LT"): "0.85 1.00 0.93 0.19 0.88 0.69",
    ("LEFT_OUT", "fun", ("CASH",), "LT"): "31.1 30.2 28.8 3.1 0.1 2.3",
    ("LEFT_OUT", "fol", ("CASH", "CASH_P_OLD_PEN"), "NL"): (
        "44.5 45.4 44.8 6.9 6.9 6.4 0.4 0.6 0.6"
    ),
    ("LEFT_OUT", "fsu", ("CASH", "CASH_P_SRV_PEN"), "NL"): (
        "93.5 93.6 93.5 94.3 94.4 94.3 16.5 16.3 15.4 16.6 16.4 15.5 1.2 1.1 0.9 1.2 1.1 "
        "1.0"
    ),
    ("LEFT_OUT", "fdi", ("CASH", "CASH_P_DIS_PEN"), "NL"): (
        "3.5 3.6 3.2 0.43 0.39 0.35 0.4 0.3 0.3"
    ),
    ("LEFT_OUT", "fun", ("CASH", "CASH_P_UNE_FULL"), "NL"): "19.5 19.6 14.2 15.9",
    ("LEFT_OUT", "fex", ("CASH", "CASH_P_INC"), "NL"): "40.2 34.9 40.2 42.1 36.7 42.9 15.9",
    ("KEPT_EVIDENCE", "fun", "ES"): "99.5 99.6 99.85",
    ("KEPT_EVIDENCE", "fol", "FR"): "0.56 0.52 0.51 24.552",
    ("KEPT_EVIDENCE", "fdi", "FR"): "0.46 0.45 0.46 24.552",
    ("KEPT_EVIDENCE", "fsu", "LT"): "94.4 96.0 95.5",
    ("OPEN_POINTS", "fol", ("CASH", "CASH_P_OLD_PEN"), "BE"): (
        "49.8 50.4 49.5 53.7 54.3 53.7 29.6 28.7 29.4 33.5 32.6 33.6 2.84 3.03 2.71 3.23 "
        "3.44 3.11 0.004 0.005 10.9 11.0 11.3 0.2 0.49 0.47 0.43 0.56 0.53 0.49 1.10 1.15 "
        "1.11"
    ),
    ("OPEN_POINTS", "fsu", ("CASH", "CASH_P_SRV_PEN"), "BE"): (
        "62.7 62.6 62.4 62.9 63.1 62.6 20.6 19.8 20.9 21.9 21.2 22.2 0.86 1.23 0.87 0.91 "
        "1.32 0.92 0.009 3.1 3.9 3.1 1.00 0.98 0.94 1.03 1.00 0.96 0.31 0.27 0.25 0.32 "
        "0.28 0.26 38.4 28.3"
    ),
    ("OPEN_POINTS", "fdi", ("CASH_P_DIS_PEN",), "BE"): (
        "69.3 4.2 69.2 4.3 69.5 4.3 21.3 21.7 21.6 0.48 0.44 0.41 38.4 28.3 0.009 0.10 "
        "0.13 0.11"
    ),
    ("OPEN_POINTS", "fun", ("CASH", "CASH_P_UNE_FULL"), "BE"): (
        "86.4 86.6 84.7 0.007 1.6 2.9 2.1"
    ),
    ("OPEN_POINTS", "ffa", ("CASH_P_FAM_ALL",), "BE"): "0.15 12.2 12.3 12.0",
    ("OPEN_POINTS", "fex", ("CASH_P_INC",), "BE"): "100",
    ("OPEN_POINTS", "fol", ("CASH_P_OLD_PEN",), "FR"): (
        "1.56 1.51 1.30 0.13 0.13 0.12 10.3 10.3 10.4"
    ),
    ("OPEN_POINTS", "fsu", ("CASH", "CASH_P_SRV_PEN"), "FR"): (
        "0.58 0.55 0.54 0.59 0.55 0.55 24.552 1.67 1.61 1.44 1.68 1.62 1.45 9.6 9.5 9.5 "
        "9.6 9.4 9.4 0.1"
    ),
    ("OPEN_POINTS", "fdi", ("CASH_P_DIS_PEN",), "FR"): (
        "7.85 8.12 7.37 4.5 4.3 4.2 0.33 0.28 0.36"
    ),
    ("OPEN_POINTS", "fun", ("CASH_P_UNE_FULL",), "FR"): "0.16 0.16 0.14",
    ("OPEN_POINTS", "fex", ("CASH_P_INC",), "FR"): (
        "40.9 40.4 40.6 40.0 39.5 39.7 1.0 0.9 0.9"
    ),
    ("OPEN_POINTS", "ffa", ("CASH", "CASH_P_FAM_ALL"), "IE"): (
        "3.77 4.67 2.66 4.85 5.92 3.37 1.79 1.45 1.45 0.55 0.57 0.59 2.75 2.49 2.68 0.002"
    ),
    ("OPEN_POINTS", "fdi", ("CASH",), "IE"): (
        "1.23 1.21 1.15 0.56 0.49 0.46 0.22 0.19 0.16 10"
    ),
    ("OPEN_POINTS", "fun", ("CASH",), "IE"): "1.65 1.57 1.79",
    ("OPEN_POINTS", "fex", ("CASH",), "IE"): "0.57 0.57 3.12",
    ("OPEN_POINTS", "fex", ("CASH_P_INC",), "IE"): "0.23 0.22 0.19",
    ("OPEN_POINTS", "fol", ("CASH", "CASH_P_OLD_PEN"), "LT"): (
        "89.9 90.6 90.2 97.7 97.8 97.7 3.27 3.39 3.45 0.74 0.59 0.58"
    ),
    ("OPEN_POINTS", "fdi", ("CASH_P_DIS_PEN",), "LT"): "84.3 83.1 75.4 15.6 16.9 24.6",
    ("OPEN_POINTS", "fsu", ("CASH_P_SRV_PEN",), "LT"): "2.62 1.32 2.36 0.50 0.45 0.43",
    ("OPEN_POINTS", "fex", ("CASH", "CASH_P_INC"), "LT"): (
        "84.1 89.2 82.1 100 14.6 9.4 15.7"
    ),
    ("OPEN_POINTS", "ffa", ("CASH",), "NL"): "3.24 2.73 2.28",
}

# The rule as the builder states it, complete: the keep, leave and stay paragraphs.
RULE_TEXT = (
    "The ESSPROS cash-benefit packages keep a country's series only if three things hold "
    "for every amount in it in 2022-2024: a published document names an administrative, "
    "accounting or national-accounts source for the amount; where the amount is divided "
    "between benefits or functions, a document states the division or names the data it "
    "was computed from; and no document ties a survey, a sample-based model or a "
    "collection that covers only some units by design to the amount, by saying that it "
    "supplies, estimates or divides the amount, or that it may do so without saying which "
    "amounts.",
    "A series leaves, for every year and however small the amount, when",
    "1. a document calls the amount's source a survey, or a collection that covers only "
    "some units by design, and ties that source to the amount; or the document that "
    "describes how the amount is compiled says that a survey or a sample-based model "
    "estimates or divides it, or may do so without saying which amounts. That document is "
    "the ESSPROS quality report or methodology, the methodology of the accounts ESSPROS is "
    "compiled from, or a document that one of these names as the amount's source; a page "
    "on another dataset is none of them. A survey that is one input of the national "
    "accounts as a whole, or that gives first estimates until accounts arrive, counts only "
    "when a document ties it to the amount;",
    "2. a document or the published figures show that a key divides the amount, and no "
    "document names what the key was computed from. A source named for a scheme's total "
    "does not name the key's input. Shares carried forward from earlier years count as "
    "named only if a document names the source of the earlier shares;",
    "3. no document names a source for the amount. A source counts as administrative or "
    "accounting when it is a public body's, a regulator's or a scheme manager's own "
    "accounts, records, returns or budget, also where the quality report types it \"Budget "
    "data\", \"Statistical data\" or \"Statistics data\" or gives no type. A document that "
    "names the national accounts for all of a country's schemes names a source for each of "
    "those schemes' amounts; it does not name a key's input.",
    "A series stays, with an open point that gives the share affected, when the source and "
    "the key's input are named and only the method or the size is unpublished. That covers "
    "a missing or late administrative reporter, a provisional or budget figure from a "
    "named administrative source (Eurostat's provisional flags are listed in each package "
    "note), and an amount repeated or projected from earlier years whose source a document "
    "names. Where documents differ, the one closest to the amount decides: first a "
    "document that names the benefit or the transaction, then one that names its scheme in "
    "the accounts ESSPROS is compiled from, then one on a related dataset or module; the "
    "note reports each. Whether a published comparison uses a series plays no part.",
    "\"No document\" and \"unpublished\" mean that the review found none in the public "
    "documents it could open.",
)


# Why each left-out series leaves: its grounds, the documents it cites and the shares of
# the cells it rests on. Written by hand and compared with the builder's reasons, so a
# reason that names another ground, document or amount fails here even after a rebuild.
_BE_81 = {"expend_BE.csv", "9b997432-8eea-420d-b394-f71ec1f3d79f", "56K1279002.pdf",
          "55K3646002.pdf"}
_BE_87 = {"expend_BE.csv", "9b997432-8eea-420d-b394-f71ec1f3d79f",
          "3fdd32ed-9413-4408-8dc6-73e9fa9e22bc", "463b6290-0fc4-4c71-add9-d2d336bcddd0"}
_ES_REPORTS = {"1928fe73-b721-4969-9d5f-a6409fdb5655", "5cce9991-aba4-466b-b1d9-ccb0fee33e6b",
               "76e0af10-e913-4451-8a90-996ccc7f548d"}
_ES = {"expend_ES.csv", "notas_metodologicas.pdf", *_ES_REPORTS}
_FR = {"dataset 305", "Annexe 2"}
_FR_PUBLIC = {*_FR, "ESSPROS_QUALREP_A_FR_2024.pdf"}
_IE = {"expend_IE.csv", "3765c7bd-8457-4b3d-95c0-f35daca4997c"}
_LT = {"expend_LT.csv", "301cb87a-0924-4441-bb89-a3fa1b17157e", "ESSPROS_QUALREP_A_LT_2023.pdf",
       "7f91cbe5-b143-4bde-89cf-ff045b622467"}
_NL_PENSIONS = {"expend_NL.csv", "asa-inventory-nl-2021.pdf",
                "9fdb4ae9-a7c9-483f-a959-d0dba922b841", "0386c7e7-559c-4973-967c-d4d4af95ee4f",
                "baa91027-f837-4e10-acaf-2512a3a56739", "e52520ef-204e-44b5-97c1-a6294a797e43",
                "01e0a0e4-6a8b-43f4-8f55-cd9edc8ffc80", "0fd95e4a-0baa-4798-ae4f-973fabd21f83",
                "08c4f6a9-e6ca-4119-b0cb-1095c36a791f"}
_NL_WWB = {"expend_NL.csv", "85141NED", "asa-inventory-nl-2021.pdf", "financien-gemeenten"}
REASONS = {
    ("ffa", "C", "BE"): ("1", _BE_81, "(scheme 81) is 2.92%, 2.60% and 2.90%"),
    ("fex", "C", "BE"): ("1", _BE_81, "(scheme 81) are 18.6%, 23.3% and 21.6%"),
    ("fdi", "C", "BE"): ("2", _BE_87, "are 0.0017%, 0.0014% and 0.0011% of the 2022-2024"),
    ("ffa", "C", "ES"): ("12", _ES, "scheme 18 is 2.1%, 1.5% and 1.5%"),
    ("fol", "C", "ES"): ("12", _ES, "scheme 18 is 0.38%, 0.22% and 0.22%"),
    ("fsu", "C", "ES"): ("12", _ES, "scheme 18 is 0.093%, 0.055% and 0.055%"),
    ("fdi", "C", "ES"): ("12", _ES, "scheme 18 is 0.13%, 0.08% and 0.08%"),
    ("fun", "C", "ES"): ("12", _ES, "redundancy compensation is 21.7%, 21.7% and 23.4%"),
    ("ffa", "P", "ES"): ("2", _ES, "Scheme 30 is 58.2%, 59.3% and 60.5%"),
    ("fol", "P", "ES"): ("2", _ES, "Schemes 30 and 31 are 0.13%, 0.12% and 0.12%"),
    ("fsu", "P", "ES"): ("2", {"expend_ES.csv", "76e0af10-e913-4451-8a90-996ccc7f548d"},
                         "Scheme 25 is 0.003%, 0.003% and 0.002%"),
    ("fdi", "P", "ES"): ("2", _ES, "Schemes 30 and 31 are 0.43%, 0.40% and 0.45%"),
    ("fex", "CP", "ES"): ("2", {*_ES, "INFORME_RRMM2024.pdf"},
                          "Schemes 30 and 31 are 44.9%, 38.3% and 37.2%"),
    ("ffa", "C", "FR"): ("12", _FR, "is 4.8%, 4.9% and 4.9%"),
    ("fol", "C", "FR"): ("1", _FR, "line E11-21.9, which also covers SCH016 and so bounds the "
                                   "share, is 0.79%, 0.80% and 0.77%"),
    ("fun", "C", "FR"): ("1", _FR, "line E11-42.9, which also covers SCH016 and so bounds the "
                                   "share, is 15.3%, 15.7% and 15.4%"),
    ("ffa", "P", "FR"): ("2", {*_FR_PUBLIC, "ESSPROS_QUALBEN_A_FR_2024.xlsx"},
                         "E11-30.5.12) are 13.2%, 12.9% and 12.8%"),
    ("fdi", "C", "FR"): ("2", _FR_PUBLIC, "about 1.08%, 1.06% and 1.07%"),
    ("fex", "C", "FR"): ("2", {*_FR_PUBLIC, "ESSPROS_QUALBEN_A_FR_2024.xlsx"},
                         "upper bounds of 2.7%, 1.4% and 3.0%"),
    ("fol", "CP", "IE"): ("2", _IE, "Scheme 27 (government employment) is 22.8%, 22.3% and 23.4%"),
    ("fsu", "CP", "IE"): ("2", {*_IE, "53904462-c8ae-4b26-bb2d-915748421d37"},
                          "Scheme 27 (government employment) is 50.6%, 31.3% and 32.5%"),
    ("fsu", "C", "LT"): ("1", _LT, "(scheme 28) are 10.7%, 11.6% and 12.7%"),
    ("fdi", "C", "LT"): ("1", _LT, "(scheme 28) are 0.85%, 1.00% and 0.93%"),
    ("fun", "C", "LT"): ("1", {*_LT, "24051841-994b-4dab-b57f-2348b512985d",
                               "ea7d3b3e-9465-4351-82fc-d45734c8a208"},
                         "(scheme 28) are 31.1%, 30.2% and 28.8%"),
    ("fol", "CP", "NL"): ("12", _NL_PENSIONS, "(schemes 1-5) are 44.5%, 45.4% and 44.8%"),
    ("fsu", "CP", "NL"): ("12", _NL_PENSIONS, "(schemes 1-5) are 93.5%, 93.6% and 93.5%"),
    ("fdi", "CP", "NL"): ("12", _NL_PENSIONS, "(schemes 1-5) are 3.5%, 3.6% and 3.2%"),
    ("fun", "CP", "NL"): ("2", _NL_WWB, "(WWB, scheme 44) is 19.5%, 19.6% and 14.2%"),
    ("fex", "CP", "NL"): ("2", _NL_WWB, "(WWB, scheme 44) is 40.2%, 34.9% and 40.2%"),
}


def _document(url: str) -> str:
    """The part of a cited URL that identifies the document."""
    for name, part in (
        ("dataset 305", "/datasets/305_"),
        ("Annexe 2", "Annexe%202"),
        ("85141NED", "/85141NED/"),
    ):
        if part in url:
            return name
    return url.rsplit("/", 1)[-1]


def test_each_left_out_series_gives_its_expected_ground_documents_and_share():
    reasons = {
        (code, "".join("CP"[datasets.items.index(item)] for item in items), geo): reason
        for (code, items, geo), reason in _builder().LEFT_OUT.items()
        for datasets in [_esspros_datasets()[code]]
    }
    assert set(reasons) == set(REASONS)
    assert sum(len(letters) for _code, letters, _geo in REASONS) == LEFT_OUT_SERIES
    for key, (grounds, documents, share) in REASONS.items():
        reason = reasons[key]
        found = re.findall(r"\bground ([123])\b", reason, flags=re.IGNORECASE)
        assert "".join(sorted(set(found))) == grounds, key
        cited = {_document(url) for url in re.findall(URL, reason)}
        assert cited == documents, key
        assert share in reason, key


URL = r"https://[^\s,;()]+"


def _texts():
    """(dict name, key, text) for every reason, kept-evidence and open-point text."""
    builder = _builder()
    for name in ("LEFT_OUT", "KEPT_EVIDENCE", "OPEN_POINTS"):
        for key, text in getattr(builder, name).items():
            yield name, key, " ".join(text.split())


def test_every_text_cites_only_the_pinned_documents():
    cited = {url for *_name, text in _texts() for url in re.findall(URL, text)}
    assert cited == CITED_URLS


def test_every_text_prints_the_pinned_shares():
    printed = {
        (name, *key): " ".join(re.findall(r"\d[\d.,]*(?=%)", re.sub(URL, "", text)))
        for name, key, text in _texts()
    }
    assert {key: shares for key, shares in printed.items() if shares} == SHARES


def test_every_reason_and_open_point_cites_a_document_and_a_share():
    builder = _builder()
    for texts in (builder.LEFT_OUT, builder.OPEN_POINTS):
        for key, text in texts.items():
            assert "https://" in text, key
            assert re.search(r"\d%", text), key
    # Each text uses one name per item.
    for key in (*builder.LEFT_OUT, *builder.OPEN_POINTS):
        code, items, geo = key
        assert items and set(items) <= set(_esspros_datasets()[code].items), key
        assert geo in GEOS, key


def test_the_notes_repeat_the_rule_in_the_builder_docstring():
    builder = _builder()
    assert tuple(builder.RULE) == RULE_TEXT
    assert " ".join(builder.RULE) in " ".join(builder.__doc__.split())
    assert builder.KEEP_RULE == builder.RULE[0]
    # The clauses the sorting turns on, pinned here so that a reworded rule fails.
    openings = (
        "The ESSPROS cash-benefit packages keep a country's series only if three things hold",
        "A series leaves, for every year and however small the amount, when",
        "1. a document calls the amount's source a survey",
        "2. a document or the published figures show that a key divides the amount",
        "3. no document names a source for the amount.",
        "A series stays, with an open point that gives the share affected,",
        '"No document" and "unpublished" mean that the review found none',
    )
    assert len(builder.RULE) == len(openings)
    for paragraph, opening in zip(builder.RULE, openings):
        assert paragraph.startswith(opening), opening
    for number, clause in (
        (0, "where the amount is divided between benefits or functions, a document states "
            "the division or names the data it was computed from"),
        (2, "estimates or divides it, or may do so without saying which amounts."),
        (2, "That document is the ESSPROS quality report or methodology, the methodology of "
            "the accounts ESSPROS is compiled from, or a document that one of these names as "
            "the amount's source; a page on another dataset is none of them."),
        (3, "A source named for a scheme's total does not name the key's input."),
        (3, "Shares carried forward from earlier years count as named only if a document "
            "names the source of the earlier shares;"),
        (4, "A document that names the national accounts for all of a country's schemes "
            "names a source for each of those schemes' amounts; it does not name a key's "
            "input."),
        (5, "when the source and the key's input are named and only the method or the size "
            "is unpublished."),
        (5, "Where documents differ, the one closest to the amount decides: first a document "
            "that names the benefit or the transaction, then one that names its scheme in "
            "the accounts ESSPROS is compiled from, then one on a related dataset or module; "
            "the note reports each."),
        (5, "Whether a published comparison uses a series plays no part."),
    ):
        assert clause in builder.RULE[number], clause
    leave_scope = (
        "A series that does not meet this rule leaves for every year, "
        "however small the amount:"
    )
    for dataset in _esspros_datasets().values():
        note = _package_note(dataset)
        for text in (*builder.RULE, leave_scope):
            assert note.count(text) == 1, (dataset.package_id, text[:40])


def test_notes_give_the_evidence_for_kept_series():
    # Where a CASH total is left out, the note says, per benefit code, why the
    # function's periodic code stays; kept series with an open point say so.
    builder = _builder()
    datasets = _esspros_datasets()
    # A periodic code stays where only the CASH total leaves; where both leave (FR
    # CASH_P_FAM_ALL), nothing is kept to explain.
    cash_only = {
        (code, geo)
        for code, dataset in datasets.items()
        for geo in GEOS
        if ("CASH", geo) in dataset.left_out_series
        and (dataset.items[1], geo) not in dataset.left_out_series
    }
    assert set(builder.KEPT_EVIDENCE) == cash_only
    assert ("ffa", "FR") not in builder.KEPT_EVIDENCE
    for code, dataset in datasets.items():
        note = _package_note(dataset)
        for geo, text in dataset.kept_evidence:
            text = " ".join(text.split())
            assert (
                f"{geo} {dataset.items[1]} is kept although CASH leaves: {text}" in note
            ), (code, geo)
        for geo, items, text in dataset.open_points:
            verb = "is" if len(items) == 1 else "are"
            text = " ".join(text.split())
            assert (
                f"{geo} {' and '.join(items)} {verb} kept with an open point: {text}" in note
            ), (code, geo, items)


def test_open_points_sit_on_kept_series():
    builder = _builder()
    assert set(builder.OPEN_POINTS) == {
        ("ffa", ("CASH_P_FAM_ALL",), "BE"),
        ("fol", ("CASH", "CASH_P_OLD_PEN"), "BE"),
        ("fsu", ("CASH", "CASH_P_SRV_PEN"), "BE"),
        ("fdi", ("CASH_P_DIS_PEN",), "BE"),
        ("fun", ("CASH", "CASH_P_UNE_FULL"), "BE"),
        ("fex", ("CASH_P_INC",), "BE"),
        ("fol", ("CASH_P_OLD_PEN",), "FR"),
        ("fsu", ("CASH", "CASH_P_SRV_PEN"), "FR"),
        ("fdi", ("CASH_P_DIS_PEN",), "FR"),
        ("fun", ("CASH_P_UNE_FULL",), "FR"),
        ("fex", ("CASH_P_INC",), "FR"),
        ("ffa", ("CASH", "CASH_P_FAM_ALL"), "IE"),
        ("fdi", ("CASH",), "IE"),
        ("fun", ("CASH",), "IE"),
        ("fex", ("CASH",), "IE"),
        ("fex", ("CASH_P_INC",), "IE"),
        ("fol", ("CASH", "CASH_P_OLD_PEN"), "LT"),
        ("fsu", ("CASH_P_SRV_PEN",), "LT"),
        ("fdi", ("CASH_P_DIS_PEN",), "LT"),
        ("fex", ("CASH", "CASH_P_INC"), "LT"),
        ("ffa", ("CASH",), "NL"),
    }
    for code, dataset in _esspros_datasets().items():
        for geo, items, _text in dataset.open_points:
            assert not {(item, geo) for item in items} & dataset.left_out_series, (
                code,
                geo,
                items,
            )
        # Every kept series with an open point is a selected one.
        assert {
            (item, geo) for geo, items, _text in dataset.open_points for item in items
        } <= {
            (dataset.items["CP".index(letter)], geo)
            for (kept_code, geo), letters in KEPT.items()
            if kept_code == code
            for letter in letters
        }


def test_package_labels_name_the_countries_they_select():
    names = {
        "BE": "Belgium", "ES": "Spain", "FR": "France",
        "IE": "Ireland", "LT": "Lithuania", "NL": "Netherlands",
    }
    for code, dataset in _esspros_datasets().items():
        label = load_source_package(dataset.package_id).label
        for geo, name in names.items():
            assert (name in label) == ((code, geo) in KEPT), (code, geo)
        assert "six EU countries" not in label


def test_dimension_and_row_labels_are_the_cube_labels():
    datasets = _datasets()
    for alias, (_dataset_id, _year, item_dimension, *_rest) in PACKAGES.items():
        dataset = datasets[alias]
        cube = json.loads(dataset.path.read_bytes())
        package = yaml.safe_load(
            (
                REPO_ROOT / "packages" / "eurostat" / dataset.directory / "source_package.yaml"
            ).read_text()
        )
        geo_labels = cube["dimension"]["geo"]["category"]["label"]
        item_labels = cube["dimension"][item_dimension]["category"]["label"]

        assert package["dimension_labels"] == {
            name: cube["dimension"][name]["label"] for name in package["dimension_labels"]
        }
        for record_set in package["record_sets"]:
            geo = record_set["geography_id"]
            for row in record_set["rows"]:
                label = item_labels[row["expected_row_header"]]
                assert row["label"] == f"{geo_labels[geo]} {label[:1].lower()}{label[1:]}"


def _isolated_builder(tmp_path, monkeypatch):
    builder = _builder()
    monkeypatch.setattr(builder, "ROOT", tmp_path)
    monkeypatch.setattr(builder, "DATA", tmp_path / "db" / "data")
    return builder


def _pin(builder, dataset, content: bytes) -> None:
    path = builder.manifest_path(dataset)
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(content).hexdigest()
    path.write_text(yaml.safe_dump({"files": {dataset.artifact_year: {"sha256": digest}}}))


def test_fetch_refuses_bytes_that_differ_from_a_pinned_vintage(tmp_path, monkeypatch):
    builder = _isolated_builder(tmp_path, monkeypatch)
    committed, revised = b'{"pinned": true}', b'{"revised": true}'
    kept = builder.esspros("ffa", "Family/children function", "CASH_P_FAM_ALL")
    absent = builder.esspros("fol", "Old age function", "CASH_P_OLD_PEN")
    _pin(builder, kept, committed)
    kept.path.write_bytes(committed)
    # A manifest can pin bytes whose file is not checked out; the pin still binds.
    _pin(builder, absent, committed)
    monkeypatch.setattr(builder, "download", lambda dataset: revised)

    for dataset in (kept, absent):
        with pytest.raises(SystemExit, match="Refusing to overwrite a pinned vintage"):
            builder.fetch([dataset])

    assert kept.path.read_bytes() == committed
    assert not absent.path.exists()


def test_fetch_writes_nothing_when_any_cube_conflicts(tmp_path, monkeypatch):
    builder = _isolated_builder(tmp_path, monkeypatch)
    pinned = builder.esspros("ffa", "Family/children function", "CASH_P_FAM_ALL")
    new = builder.esspros("fol", "Old age function", "CASH_P_OLD_PEN")
    _pin(builder, pinned, b"old")
    monkeypatch.setattr(builder, "download", lambda dataset: b"new")

    with pytest.raises(SystemExit):
        builder.fetch([new, pinned])

    assert not new.path.exists()
    assert not pinned.path.exists()


def test_fetch_keeps_matching_bytes_and_writes_unpinned_cubes(tmp_path, monkeypatch):
    builder = _isolated_builder(tmp_path, monkeypatch)
    pinned = builder.esspros("ffa", "Family/children function", "CASH_P_FAM_ALL")
    new = builder.esspros("fol", "Old age function", "CASH_P_OLD_PEN")
    _pin(builder, pinned, b"same")
    pinned.path.write_bytes(b"same")
    monkeypatch.setattr(builder, "download", lambda dataset: b"same")

    builder.fetch([pinned, new])

    assert pinned.path.read_bytes() == b"same"
    assert new.path.read_bytes() == b"same"


def test_fetch_and_check_cannot_run_together(monkeypatch):
    builder = _builder()
    monkeypatch.setattr(builder, "download", lambda dataset: pytest.fail("downloaded"))

    with pytest.raises(SystemExit) as raised:
        builder.main(["--fetch", "--check"])

    assert raised.value.code == 2


def test_taxag_rebuild_replaces_only_its_own_manifest_entry():
    builder = _builder()
    text = builder.manifest_path(builder.TAXAG).read_text()
    later = "  2027:\n    filename: later.json\n    sha256: later\n"
    entry = "  2026:\n    filename: rebuilt.json\n"

    rebuilt = builder.replace_file_entry(text + later, 2026, entry)

    assert rebuilt.startswith(text[: text.index("\n  2026:\n") + 1])
    assert rebuilt.endswith(entry + later)
    assert yaml.safe_load(rebuilt)["files"].keys() == {2024, 2025, 2026, 2027}


def test_taxag_rebuild_keeps_the_committed_manifest_bytes():
    builder = _builder()
    text = builder.manifest_path(builder.TAXAG).read_text()
    content = builder.TAXAG.path.read_bytes()

    assert builder.manifest_text(builder.TAXAG, content) == text


@pytest.mark.parametrize(
    "later",
    [
        "  '2027':\n    filename: later.json\n    sha256: later\n",
        '  "2027":\n    filename: later.json\n    sha256: later\n',
        "  2027:\n    filename: later.json\n    sha256: later",  # no final newline
        "  2027:\n    filename: later.json\n    sha256: later\nnotes: kept\n",
        "  2027:\n    filename: later.json\n\n  # the next vintage\n  2028:\n    filename: x\n",
    ],
)
def test_taxag_rebuild_keeps_every_byte_outside_its_entry(later):
    builder = _builder()
    text = builder.manifest_path(builder.TAXAG).read_text()
    entry = "  2026:\n    filename: rebuilt.json\n"
    head = text[: text.index("\n  2026:\n") + 1]

    rebuilt = builder.replace_file_entry(text + later, 2026, entry)

    assert rebuilt == head + entry + later


@pytest.mark.parametrize(
    "later",
    [
        "  '2027':\n    filename: later.json\n    sha256: later\n",
        "  2027:\n    filename: later.json\n    sha256: later",  # no final newline
        "  2027:\n    filename: later.json\n    sha256: later\nnotes: kept\n",
    ],
)
def test_taxag_rebuild_keeps_crlf_line_endings_outside_its_entry(later):
    # read_text() would turn CRLF into LF; the splice works on the original text and
    # gives the new entry the manifest's own line endings.
    builder = _builder()
    text = builder.manifest_path(builder.TAXAG).read_text()
    entry = "  2026:\n    filename: rebuilt.json\n"
    head = text[: text.index("\n  2026:\n") + 1]
    crlf = (text + later).replace("\n", "\r\n")

    rebuilt = builder.replace_file_entry(crlf, 2026, entry)

    assert rebuilt == (head + entry + later).replace("\n", "\r\n")
    assert rebuilt.startswith(head.replace("\n", "\r\n"))
    assert rebuilt.endswith(later.replace("\n", "\r\n"))


@pytest.mark.parametrize(
    "text",
    [
        "files:\r\n  2026:\n    filename: a\r\n",  # CRLF and LF mixed
        "files:\r\n  2026:\r    filename: a\r\n",  # a bare CR
    ],
)
def test_taxag_rebuild_refuses_mixed_line_endings(text):
    builder = _builder()

    with pytest.raises(SystemExit, match="mixes line endings"):
        builder.replace_file_entry(text, 2026, "  2026:\n    filename: c\n")


def test_taxag_manifest_renders_from_its_crlf_bytes(tmp_path, monkeypatch):
    builder = _builder()
    committed = builder.manifest_path(builder.TAXAG).read_bytes()
    content = builder.TAXAG.path.read_bytes()
    builder = _isolated_builder(tmp_path, monkeypatch)
    manifest = builder.manifest_path(builder.TAXAG)
    manifest.parent.mkdir(parents=True)
    manifest.write_bytes(committed.replace(b"\n", b"\r\n"))

    # The rebuild of an unchanged vintage writes the CRLF manifest back byte for byte.
    assert builder.manifest_text(builder.TAXAG, content).encode() == manifest.read_bytes()


def test_rebuild_reads_each_cube_once_and_renders_the_checked_bytes(monkeypatch):
    # The reviewer's reproduction: the pinned bytes on the first read and a changed,
    # well-formed cube on any later read. The rebuild must check and render the same
    # bytes, so --check still matches every committed file.
    builder = _builder()
    cubes = {dataset.path: dataset.path.read_bytes() for dataset in builder.DATASETS}
    changed = {}
    for path, content in cubes.items():
        cube = json.loads(content)
        first = next(iter(cube["value"]))
        cube["value"][first] = cube["value"][first] + 1
        changed[path] = json.dumps(cube).encode()
    reads: dict[Path, int] = {}
    real_read_bytes = Path.read_bytes

    def read_bytes(self):
        if self in cubes:
            reads[self] = reads.get(self, 0) + 1
            return cubes[self] if reads[self] == 1 else changed[self]
        return real_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)

    assert builder.main(["--check"]) == 0
    assert reads == {path: 1 for path in cubes}


def test_rebuild_refuses_a_changed_owner_cube(tmp_path, monkeypatch):
    builder = _isolated_builder(tmp_path, monkeypatch)
    owner, filename = builder.TAXAG.excluded_owner
    path = builder.TAXAG.path.parent / filename
    path.parent.mkdir(parents=True)
    path.write_bytes(b"changed")
    builder.manifest_path(builder.TAXAG).write_text(
        yaml.safe_dump({"files": {2025: {"filename": filename, "sha256": "pinned"}}})
    )

    with pytest.raises(SystemExit, match="pins"):
        builder.owner_cube(builder.TAXAG)


def test_taxag_rebuild_inserts_a_missing_year_in_order():
    builder = _builder()
    text = "files:\n  2024:\n    filename: a\n  2027:\n    filename: d\nnotes: kept\n"

    rebuilt = builder.replace_file_entry(text, 2026, "  2026:\n    filename: c\n")

    assert rebuilt == (
        "files:\n  2024:\n    filename: a\n  2026:\n    filename: c\n"
        "  2027:\n    filename: d\nnotes: kept\n"
    )


@pytest.mark.parametrize(
    "text",
    [
        "files: {2026: {filename: a}}\n",
        "files:\n  2026:\n    filename: a\n  2026:\n    filename: b\n",
        "files:\n  2026: {filename: a}\n",
        "files:\n  latest: 2026\n",
    ],
)
def test_taxag_rebuild_refuses_a_files_block_it_cannot_read(text):
    builder = _builder()

    with pytest.raises(SystemExit):
        builder.replace_file_entry(text, 2026, "  2026:\n    filename: c\n")


def test_rebuild_refuses_a_changed_cube_under_an_existing_pin(tmp_path, monkeypatch):
    builder = _isolated_builder(tmp_path, monkeypatch)
    monkeypatch.setattr(builder, "PACKAGES", tmp_path / "packages")
    same = builder.esspros("ffa", "Family/children function", "CASH_P_FAM_ALL")
    changed = builder.esspros("fol", "Old age function", "CASH_P_OLD_PEN")
    _pin(builder, same, b"same")
    same.path.write_bytes(b"same")
    _pin(builder, changed, b"pinned")
    changed.path.write_bytes(b"a well-formed newer cube")
    manifests = {
        path: path.read_bytes() for path in map(builder.manifest_path, (same, changed))
    }
    monkeypatch.setattr(builder, "DATASETS", (same, changed))
    monkeypatch.setattr(
        builder, "outputs", lambda dataset, content: pytest.fail("built outputs")
    )

    for argv in ([], ["--check"]):
        with pytest.raises(SystemExit, match="changed pinned vintage"):
            builder.main(argv)

    assert {path: path.read_bytes() for path in manifests} == manifests
    assert not (tmp_path / "packages").exists()
    assert builder.pin_mismatches((same,)) == []


def test_check_catches_drift_in_an_esspros_manifest_header(tmp_path, monkeypatch):
    builder = _builder()
    dataset = next(d for d in builder.DATASETS if d is not builder.TAXAG)
    committed = builder.manifest_path(dataset).read_text()
    content = dataset.path.read_bytes()
    builder = _isolated_builder(tmp_path, monkeypatch)
    drifted = builder.manifest_path(dataset)
    drifted.parent.mkdir(parents=True)
    drifted.write_text(committed.replace("publisher: Eurostat", "publisher: Someone else"))

    # The ESSPROS manifest renders from the dataset definition alone, so --check
    # compares the drifted header with the committed one and reports it stale.
    assert builder.manifest_text(dataset, content) == committed
    assert drifted.read_text() != builder.manifest_text(dataset, content)
