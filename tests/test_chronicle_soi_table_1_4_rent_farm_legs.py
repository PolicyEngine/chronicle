"""Publication 1304 Table 1.4, issue 346. Locate columns by merged headings."""

import csv
from functools import cache

import pytest
import xlrd
import yaml

from chronicle.sources.cells import build_source_cell_key
from tests.test_chronicle_soi_table_1_4_492_lines import (
    IRS_SOI_PACKAGES,
    REPO_ROOT,
    ROWS,
    SAFE_LOADER,
    YEARS,
    _built,
    _fact,
    _header,
    _mark,
    _number,
    _sheet,
)

LINES = {
    "rent": "Rent",
    "royalty": "Royalty",
    "farm_rental": "Farm rental",
    "total_rental_royalty": "Total rental and royalty",
    "farm": "Farm",
}
UNITS = {"returns": "Number of returns", "amount": "Amount"}
EXCLUDED = {"royalty_net_loss", "farm_rental_net_income", "farm_rental_net_loss"}


@cache
def _columns(year):
    """Read all candidate lines, including those excluded for marked cells."""
    columns = {}
    for index in range(_sheet(year).ncols):
        letters = xlrd.colname(index)
        headings = _header(year, letters)
        if headings and headings[0] in LINES.values():
            assert headings not in columns
            columns[headings] = letters

    result = {}
    for line, title in LINES.items():
        for side in ("income", "loss"):
            heading = f"Net {side}"
            if (line, side) == ("rent", "loss"):
                heading += " (includes nondeductible loss)"
            for kind, unit in UNITS.items():
                result[f"{line}_net_{side}_{kind}"] = columns[title, heading, unit]
    return result


@pytest.mark.parametrize("year", YEARS)
def test_only_unmarked_lines_are_selected(year):
    excluded = EXCLUDED | ({"farm_net_loss"} if year == 2020 else set())
    _, facts = _built("soi-table-1-4", year)
    selected = {fact.layout.measure_id for fact in facts}
    for measure, letters in _columns(year).items():
        marked = {row for row in ROWS if _mark(year, row, letters)}
        line = measure.rsplit("_", 1)[0]
        assert bool(marked) == (line in excluded), (measure, marked)
        assert (measure in selected) == (not marked), measure
        if year == 2020 and line == "farm_net_loss":
            assert marked == set(range(23, 29))


@pytest.mark.parametrize("year", YEARS)
def test_facts_match_headings_cells_and_units(year):
    cells, facts = _built("soi-table-1-4", year)
    addresses = {build_source_cell_key(c): c.address for c in cells}
    new = [f for f in facts if f.layout.measure_id in _columns(year)]
    assert len(new) == (240 if year == 2020 else 280)
    for mid in {f.layout.measure_id for f in new}:
        letters = _columns(year)[mid]
        amount = mid.endswith("_amount")
        concept = mid.rsplit("_", 1)[0].replace("net_income", "net_gain")
        if not amount:
            concept = "returns_with_" + concept
        for row, band in ROWS.items():
            fact = _fact(year, band, mid)
            assert fact.measure.concept == f"irs_soi.{concept}"
            assert fact.measure.unit == ("usd" if amount else "count")
            assert {addresses[key] for key in fact.source_cell_keys} == {
                f"{letters}8",
                f"{letters}{row}",
            }, (mid, row)
            value = _number(year, row, letters)
            assert fact.value == value * (1000 if amount else 1), (mid, row)
            assert fact.value >= 0
            assert not _mark(year, row, letters)


def test_evidence_identifies_tax_treatment():
    for fact in _built("soi-table-1-4", 2023)[1]:
        mid = fact.layout.measure_id
        if mid not in _columns(2023):
            continue
        notes = fact.measure.concept_evidence_notes
        assert notes and "Table 1.4" in notes
        if mid.startswith("rent_net_loss"):
            assert "precedes the passive loss limit" in notes
            assert "nondeductible" in notes
        elif mid.startswith("total_rental_royalty"):
            assert "follows the passive loss limit" in notes
            assert "includes Form 4835 farm rental" in notes
            assert "A25870 excludes farm rental" in notes
        elif mid.startswith("farm_net"):
            assert "Schedule F" in notes


def test_concepts_are_distinct_from_signed_series():
    concepts = {
        f.measure.concept
        for f in _built("soi-table-1-4", 2023)[1]
        if f.layout.measure_id in _columns(2023)
    }
    assert len(concepts) == 14
    for path in IRS_SOI_PACKAGES.glob("*/source_package.yaml"):
        if path.parent.name != "table_1_4":
            payload = yaml.load(path.read_text(), Loader=SAFE_LOADER)
            for record in payload["record_sets"]:
                for measure in record.get("measures", ()):
                    assert measure.get("concept") not in concepts, path


def test_classes_sum_to_totals_within_rounding():
    # Largest absolute gaps across the four years, in returns and dollars.
    gaps = {"returns": [], "amount": []}
    for year in YEARS:
        selected = {f.layout.measure_id for f in _built("soi-table-1-4", year)[1]}
        for mid in selected.intersection(_columns(year)):
            total = _fact(year, "all", mid).value
            classes = sum(
                _fact(year, band, mid).value for band in ROWS.values() if band != "all"
            )
            gaps[mid.rsplit("_", 1)[1]].append(abs(classes - total))
    assert max(gaps["returns"]) == 3
    assert max(gaps["amount"]) == 3_000


def test_2022_all_returns():
    for line, pair in {
        "rent_net_income": (4_925_212, 97_314_798_000),
        "rent_net_loss": (4_345_158, 94_660_459_000),
        "royalty_net_income": (1_796_996, 49_429_917_000),
        "farm_net_income": (508_494, 17_264_602_000),
        "farm_net_loss": (1_258_192, 42_607_310_000),
        "total_rental_royalty_net_income": (6_380_131, 148_879_455_000),
        "total_rental_royalty_net_loss": (3_313_901, 55_702_877_000),
    }.items():
        assert (
            tuple(_fact(2022, "all", f"{line}_{kind}").value for kind in UNITS) == pair
        )


@pytest.mark.parametrize("year, ratio", [(2022, 0.919145), (2023, 0.918897)])
def test_historic_table_2_excludes_farm_rental(year, ratio):
    path = REPO_ROOT / "db/data/irs_soi/historic_table_2" / f"{year % 100}in55cmcsv.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        (us,) = [
            row
            for row in csv.DictReader(handle)
            if row["STATE"] == "US" and row["AGI_STUB"] == "0"
        ]
    income = _fact(year, "all", "total_rental_royalty_net_income_amount")
    loss = _fact(year, "all", "total_rental_royalty_net_loss_amount")
    ht2 = int(us["A25870"].replace(",", "")) * 1000
    assert round(ht2 / (income.value - loss.value), 6) == ratio
