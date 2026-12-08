"""Historic Table 2's US rows for Schedule A line 14, tax years 2022 and 2023.

``soi-historic-table-2`` (``22in55cmcsv.csv``) and ``soi-historic-table-2-2023``
(``23in55cmcsv.csv``) read ``N19700``/``A19700`` at the US row of each AGI
class. The IRS documentation guides of both years define the pair as "Total
charitable contributions", Schedule A line 14. The state packages read the same
pair for each state under the same ids, concepts and labels (chronicle#350), so
the new US facts are the totals of the file that holds those state rows.

These tests read the publisher CSV with the csv module alone, so the values
they check do not depend on Chronicle's own row parser.
"""

from __future__ import annotations

import csv
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from chronicle.source_package import load_source_package

REPO_ROOT = Path(__file__).resolve().parents[1]
HT2_DIR = REPO_ROOT / "db" / "data" / "irs_soi" / "historic_table_2"
# tax year -> (national package, state package, publisher file)
EDITIONS = {
    2022: (
        "soi-historic-table-2",
        "soi-historic-table-2-state-broad-2022",
        "22in55cmcsv.csv",
    ),
    2023: (
        "soi-historic-table-2-2023",
        "soi-historic-table-2-state-broad-2023",
        "23in55cmcsv.csv",
    ),
}
# measure_id -> (IRS variable, concept, label), as Table 2.1 declares them.
LINE_14 = {
    "charitable_returns": (
        "N19700",
        "irs_soi.returns_with_contributions_deduction",
        "Returns with contributions deduction",
    ),
    "charitable_amount": (
        "A19700",
        "irs_soi.contributions_deduction",
        "Contributions deduction amount",
    ),
}
# The package's AGI class value ids by the file's AGI_STUB.
INCOME_RANGE_BY_STUB = {
    0: "all", 1: "under_1", 2: "1_to_10k", 3: "10k_to_25k", 4: "25k_to_50k",
    5: "50k_to_75k", 6: "75k_to_100k", 7: "100k_to_200k", 8: "200k_to_500k",
    9: "500k_to_1m", 10: "1m_plus",
}  # fmt: skip
# The publisher rounds each return count to tens, the total too, so n cells
# can miss their published total by up to 5(n + 1).
ROUNDING_PER_COUNT_CELL = 5


@cache
def _csv_rows(filename: str) -> dict[tuple[str, int], dict[str, str]]:
    with (HT2_DIR / filename).open(newline="", encoding="utf-8-sig") as handle:
        return {
            (row["STATE"], int(row["AGI_STUB"])): row for row in csv.DictReader(handle)
        }


def _cell(row: dict[str, str], variable: str) -> int:
    scale = 1000 if variable.startswith("A") else 1
    return int(row[variable].replace(",", "")) * scale


@cache
def _facts(package_id: str, build_year: int) -> dict[str, Any]:
    """The package's facts, built at the tax year they publish."""
    package = load_source_package(package_id)
    return {fact.source_record_id: fact for fact in package.build_facts(build_year)}


def _us_fact(year: int, income_range: str, measure_id: str) -> Any:
    national = EDITIONS[year][0]
    prefix = f"irs_soi.ty{year}.historic_table_2.us"
    return _facts(national, year)[f"{prefix}.{income_range}.{measure_id}"]


@pytest.mark.parametrize("year", sorted(EDITIONS))
def test_every_new_fact_is_its_published_us_cell(year):
    """Exhaustive: two measures at the US row of all 11 AGI classes."""
    rows = _csv_rows(EDITIONS[year][2])
    national = EDITIONS[year][0]
    line_14 = [
        fact
        for fact in _facts(national, year).values()
        if fact.layout.measure_id in LINE_14
    ]

    assert len(line_14) == 22
    for stub, income_range in INCOME_RANGE_BY_STUB.items():
        for measure_id, (variable, concept, label) in LINE_14.items():
            fact = _us_fact(year, income_range, measure_id)
            where = f"{year}:{income_range}:{measure_id}"
            assert fact.value == _cell(rows[("US", stub)], variable), where
            assert fact.layout.source_column_id == variable, where
            assert fact.measure.concept == concept, where
            assert fact.layout.measure_label == label, where
            assert fact.measure.unit == (
                "usd" if variable.startswith("A") else "count"
            ), where
            assert fact.geography.id == "0100000US", where
            assert fact.period.type == "tax_year", where
            assert fact.period.value == year, where


@pytest.mark.parametrize("year", sorted(EDITIONS))
def test_agi_classes_add_up_to_the_all_returns_fact(year):
    """Amounts add exactly; ten rounded counts and their rounded total miss
    by at most 5 x 11."""
    for measure_id, (variable, _, _) in LINE_14.items():
        total = _us_fact(year, "all", measure_id).value
        classes = sum(
            _us_fact(year, income_range, measure_id).value
            for income_range in INCOME_RANGE_BY_STUB.values()
            if income_range != "all"
        )
        if variable.startswith("A"):
            assert classes == total, (year, measure_id)
        else:
            assert abs(classes - total) <= ROUNDING_PER_COUNT_CELL * 11, (
                year,
                measure_id,
            )


@pytest.mark.parametrize("year", sorted(EDITIONS))
def test_the_state_facts_add_up_to_the_new_us_fact(year):
    """Accounting identity of the published file, checked through the facts.

    The 51 state facts plus the file's other-areas (OA) and Puerto Rico (PR)
    cells equal the new US fact: amounts exactly, rounded counts within 5 x 54
    (53 rounded cells and the rounded US cell).
    """
    _, state_package, filename = EDITIONS[year]
    rows = _csv_rows(filename)
    state_prefix = f"irs_soi.ty{year}.historic_table_2.state_broad."
    for measure_id, (variable, _, _) in LINE_14.items():
        states = [
            fact
            for record_id, fact in _facts(state_package, year).items()
            if record_id.startswith(state_prefix)
            and record_id.endswith(f".all.{measure_id}")
        ]
        assert len(states) == 51, (year, measure_id)
        total = sum(fact.value for fact in states)
        total += sum(_cell(rows[(row, 0)], variable) for row in ("OA", "PR"))
        us = _us_fact(year, "all", measure_id).value
        if variable.startswith("A"):
            assert total == us, (year, measure_id)
        else:
            assert abs(total - us) <= ROUNDING_PER_COUNT_CELL * 54, (year, measure_id)


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2022, {"charitable_returns": 0.9931, "charitable_amount": 0.9937}),
        (2023, {"charitable_returns": 0.9842, "charitable_amount": 0.9950}),
    ],
)
def test_the_us_facts_track_table_2_1_line_14(year, expected):
    """Differential check against the national publication's same line.

    Table 2.1 (Publication 1304) tabulates itemized returns from the SOI
    sample; Historic Table 2 tabulates the state files. Their line 14 totals
    for one tax year differ by under 2%. A column pair one place over would
    not: on the US row, ``N19570``/``A19570`` and ``N20950``/``A20950`` are 7%
    to 25% of these totals in both years.
    """
    table_2_1 = _facts("soi-table-2-1", year)
    prefix = f"irs_soi.ty{year}.table_2_1.itemized_all_returns.all."
    ratios = {
        measure_id: round(
            _us_fact(year, "all", measure_id).value
            / table_2_1[prefix + measure_id].value,
            4,
        )
        for measure_id in LINE_14
    }

    assert ratios == expected
