"""Publication 1304 Table 1.4, issue 346. Locate columns by merged headings."""

import csv
import re
from functools import cache

import pytest
import xlrd
import yaml

from chronicle.sources.cells import build_source_cell_key
from tests.test_chronicle_soi_table_1_4_492_lines import (
    ADDRESS,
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
LABELS = {
    "rent_net_income_returns": "Returns with rent net income (gain only)",
    "rent_net_income_amount": "Rent net income (gain only)",
    "rent_net_loss_returns": (
        "Returns with rent net loss (includes nondeductible loss)"
    ),
    "rent_net_loss_amount": (
        "Rent net loss (includes nondeductible loss, positive magnitude)"
    ),
    "royalty_net_income_returns": "Returns with royalty net income (gain only)",
    "royalty_net_income_amount": "Royalty net income (gain only)",
    "total_rental_royalty_net_income_returns": (
        "Returns with total rental and royalty net income (gain only)"
    ),
    "total_rental_royalty_net_income_amount": (
        "Total rental and royalty net income (gain only)"
    ),
    "total_rental_royalty_net_loss_returns": (
        "Returns with total rental and royalty net loss"
    ),
    "total_rental_royalty_net_loss_amount": (
        "Total rental and royalty net loss (positive magnitude)"
    ),
    "farm_net_income_returns": "Returns with farm net income (gain only)",
    "farm_net_income_amount": "Farm net income (gain only)",
    "farm_net_loss_returns": "Returns with farm net loss",
    "farm_net_loss_amount": "Farm net loss (positive magnitude)",
}
# The older lines that the package reads although the IRS marks some of their
# cells, by the headings over their columns. Add no line here.
OLDER_MARKED_LINES = {
    ("Alimony received",),
    ("Capital gain distributions reported on Form 1040",),
    ("Estate and trust", "Net loss"),
    ("Statutory adjustments", "Alimony paid"),
    ("Statutory adjustments", "Payments to a Keogh plan"),
}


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
def test_only_older_lines_have_marked_cells(year):
    """Look at every column the package reads, whatever its measure id."""
    cells, facts = _built("soi-table-1-4", year)
    addresses = {build_source_cell_key(c): c.address for c in cells}
    columns = set()
    for fact in facts:
        cells = [
            ADDRESS.fullmatch(addresses[key]).groups() for key in fact.source_cell_keys
        ]
        # Combined facts also carry column A's label for every member.
        labels = {int(row) for col, row in cells if col == "A"}
        values = [
            (col, int(row)) for col, row in cells if col != "A" and int(row) in ROWS
        ]
        (column,) = {col for col, _ in values}
        columns.add(column)
        assert labels == {row for col, row in values if _mark(year, row, col) == "**"}
    assert len(columns) == len({fact.layout.measure_id for fact in facts})
    for letters in columns:
        marked = {row for row in ROWS if _mark(year, row, letters)}
        *line, _ = _header(year, letters)
        assert not marked or tuple(line) in OLDER_MARKED_LINES, (letters, line, marked)


@pytest.mark.parametrize("year", YEARS)
def test_labels_and_aggregation(year):
    facts = _built("soi-table-1-4", year)[1]
    new = [f for f in facts if f.layout.measure_id in _columns(year)]
    assert {f.layout.measure_id for f in new} == {
        mid for mid in LABELS if year != 2020 or not mid.startswith("farm_net_loss")
    }
    for fact in new:
        mid = fact.layout.measure_id
        assert fact.layout.measure_label == LABELS[mid]
        assert fact.aggregation.method == "sum", mid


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


def test_evidence_tells_the_workbook_from_the_issue():
    """The notes quote the headings. What only #346 says stands after its name."""
    from_issue = ("passive loss limit", "4835", "A25870")
    for fact in _built("soi-table-1-4", 2023)[1]:
        mid = fact.layout.measure_id
        if mid not in _columns(2023):
            continue
        line, side, _ = _header(2023, _columns(2023)[mid])
        notes = " ".join(fact.measure.concept_evidence_notes.split())
        workbook, _, issue = notes.partition("chronicle#346 says")
        heads = f'IRS SOI Table 1.4 heads this column "{line}", "{side}"'
        assert workbook.startswith(heads), mid
        quoted = set(re.findall(r'"([^"]*)"', notes)) - {line, side}
        assert not any(words in workbook for words in from_issue), mid
        if line == "Farm":
            assert quoted == {"Farm income / losses (Schedule F)"}
            assert "filing season tables" in workbook
        else:
            assert not quoted, mid
        if mid.startswith("rent_net_loss"):
            assert "precedes the passive loss limit" in issue
        elif mid.startswith("total_rental_royalty"):
            assert "follows the passive loss limit" in issue
            assert "includes farm rental (Form 4835)" in issue
            assert "A25870 excludes farm rental" in issue
        else:
            assert not issue, mid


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


@pytest.mark.parametrize(
    "year, ratio, ratio_without_farm_rental",
    [(2022, 0.919145, 0.983240), (2023, 0.918897, 0.992187)],
)
def test_historic_table_2_excludes_farm_rental(year, ratio, ratio_without_farm_rental):
    """Without farm rental, Table 1.4's total comes close to Historic Table 2."""
    path = REPO_ROOT / "db/data/irs_soi/historic_table_2" / f"{year % 100}in55cmcsv.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        (us,) = [
            row
            for row in csv.DictReader(handle)
            if row["STATE"] == "US" and row["AGI_STUB"] == "0"
        ]
    ht2 = int(us["A25870"].replace(",", ""))

    def net(line):
        """Net income less net loss of all returns, in thousands of dollars."""
        gain, loss = (
            _columns(year)[f"{line}_net_{side}_amount"] for side in ("income", "loss")
        )
        assert not _mark(year, 9, gain) and not _mark(year, 9, loss)
        return _number(year, 9, gain) - _number(year, 9, loss)

    total = net("total_rental_royalty")
    income = _fact(year, "all", "total_rental_royalty_net_income_amount")
    loss = _fact(year, "all", "total_rental_royalty_net_loss_amount")
    assert income.value - loss.value == total * 1000
    assert round(ht2 / total, 6) == ratio
    assert round(ht2 / (total - net("farm_rental")), 6) == ratio_without_farm_rental
