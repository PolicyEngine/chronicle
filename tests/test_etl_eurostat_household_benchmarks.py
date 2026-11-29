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
from chronicle.consumer_contract import consumer_fact_rows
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
            facts,
            36,
        )
        # 36 cells, less three years of each CASH total left out as mixed-source:
        # ES in ffa, fol, fsu, fdi and fun; FR in ffa, fol and fun; LT in fsu, fdi
        # and fun.
        for code, periodic, facts in (
            ("ffa", "CASH_P_FAM_ALL", 30),
            ("fol", "CASH_P_OLD_PEN", 30),
            ("fsu", "CASH_P_SRV_PEN", 30),
            ("fdi", "CASH_P_DIS_PEN", 30),
            ("fun", "CASH_P_UNE_FULL", 27),
            ("fex", "CASH_P_INC", 36),
        )
    },
}
LEFT_OUT_SERIES = 11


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
        left_out = {(item, geo) for item, geo, _reason in dataset.left_out}
        flagged = sorted(
            coordinate
            for cell, (_value, status) in cells.items()
            if status == "p"
            and (coordinate := _coordinate(cube, cell, item_dimension)) not in dataset.excluded
            and coordinate[:2] not in left_out
        )
        note = _package_note(dataset)
        flagged_total += len(flagged)
        assert f"flags {len(flagged)} selected cells provisional" in note, alias
        for item, geo, time in flagged:
            assert f"{geo} {time} {item}" in note, (alias, item, geo, time)
    # 4 Belgian 2025 contributions, and ES and FR 2024 in each ESSPROS cube, less
    # the 2024 CASH cells of the five Spanish and three French series left out.
    assert flagged_total == 20


def test_mixed_source_series_are_left_out_and_explained():
    # Chronicle holds administrative and national-accounts totals only. Where a
    # national ESSPROS methodology estimates part of a series from a survey, the
    # package selects no year of it and its note says why.
    datasets = _datasets()
    left_out_total = 0
    for alias, (_dataset_id, _year, item_dimension, *_rest) in PACKAGES.items():
        dataset = datasets[alias]
        left_out = {(item, geo) for item, geo, _reason in dataset.left_out}
        left_out_total += len(left_out)
        package, rows, facts = _outputs(alias)
        rows_by_key = {build_source_row_key(row): row for row in rows}
        selected = {
            (rows_by_key[key].values[item_dimension], rows_by_key[key].values["geo"])
            for fact in facts
            for key in fact.source_row_keys
        }
        in_cube = {(row.values[item_dimension], row.values["geo"]) for row in rows}
        assert left_out <= in_cube, alias
        assert not selected & left_out, alias
        # The parsed source rows keep the whole pinned cube; no source cell or
        # consumer fact (one per fact) carries a left-out series.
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
        for item, geo, reason in dataset.left_out:
            assert f"{geo} {item}: {' '.join(reason.split())}" in note, (alias, item, geo)
    assert left_out_total == LEFT_OUT_SERIES


def test_notes_give_the_evidence_for_kept_series():
    # Where a CASH total is left out, the note says, per benefit code, why the
    # function's periodic code stays; kept series with a documentation gap say so.
    builder = _builder()
    datasets = _datasets()
    left_out = {
        (dataset.dataset_id.removeprefix("spr_exp_"), geo)
        for dataset in datasets.values()
        for _item, geo, _reason in dataset.left_out
    }
    assert set(builder.KEPT_EVIDENCE) == left_out
    for dataset in datasets.values():
        note = _package_note(dataset)
        periodic = [item for item in dataset.items if item != "CASH"]
        for geo, text in dataset.kept_evidence + dataset.open_points:
            assert f"{geo} {' '.join(text.split())}" in note, (dataset.package_id, geo)
        for geo, text in dataset.kept_evidence:
            assert text.startswith(f"{periodic[0]} is kept: "), (dataset.package_id, geo)
    assert {key for key in builder.OPEN_POINTS} == {
        ("ffa", "FR"), ("fdi", "FR"), ("fex", "FR"),
        ("fol", "IE"), ("fsu", "IE"), ("ffa", "IE"),
    }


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
    monkeypatch.setattr(builder, "outputs", lambda dataset: pytest.fail("built outputs"))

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
