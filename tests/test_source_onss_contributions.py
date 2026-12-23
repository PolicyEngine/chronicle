"""ONSS declared contributions 2025 and quarterly personal reductions.

The expected values below were typed from ONSS's workbooks, not read from the
packages.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from openpyxl import load_workbook
import pytest
import yaml

from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package, validate_source_package

DATA = Path(__file__).resolve().parents[1] / "db/data/onss"
CONTRIBUTIONS = "onss-contributions-2025"
REDUCTIONS = "onss-personal-contribution-reductions-2023-2026"
FOLDERS = {
    CONTRIBUTIONS: "contributions_2025",
    REDUCTIONS: "personal_contribution_reductions_2023_2026",
}
CONTRIBUTION = "onss.worker_contribution"
REDUCTION = "onss.personal_contribution_reduction"


@pytest.fixture(scope="module")
def facts():
    return {alias: load_source_package(alias).build_facts(2025) for alias in FOLDERS}


@pytest.mark.parametrize("alias", FOLDERS)
def test_the_package_is_valid_and_reads_the_pinned_workbook(alias, facts):
    report = validate_source_package(alias, year=2025)
    assert report.valid, report.to_dict()
    assert not report.warnings
    assert not validate_facts(facts[alias]).errors
    assert validate_consumer_fact_contract(facts[alias]).valid

    folder = DATA / FOLDERS[alias]
    entry = yaml.safe_load((folder / "manifest.yaml").read_text(encoding="utf-8"))[
        "files"
    ][2025]
    content = (folder / entry["filename"]).read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"]
    assert entry["sha256"] in entry["storage"]["r2"]["key"]


def test_the_2025_contributions_match_table_6(facts):
    by_line = {fact.filters[CONTRIBUTION]: fact for fact in facts[CONTRIBUTIONS]}
    assert {line: fact.value for line, fact in by_line.items()} == {
        "personal_social_security": pytest.approx(21_567_379_042.372, abs=0.01),
        "special_social_security": pytest.approx(1_333_313_993.189, abs=0.01),
    }
    for fact in by_line.values():
        assert (fact.period.type, fact.period.value) == ("calendar_year", 2025)
        assert (fact.geography.level, fact.geography.id) == ("country", "BE")
        assert fact.measure.unit == "eur"
    # Consumers can select the personal line alike for 2024 and 2025.
    (earlier,) = load_source_package("onss-contributions-2024").build_facts(2024)
    personal = by_line["personal_social_security"]
    assert personal.measure.concept == earlier.measure.concept
    assert personal.measure.source_concept == earlier.measure.source_concept
    assert personal.measure.concept_relation == "approximate"
    assert earlier.measure.concept_relation == "approximate"


def test_table_6_agrees_with_the_quarters_in_table_7(facts):
    """ONSS prints both totals a second time, by quarter."""
    workbook = load_workbook(
        DATA / FOLDERS[CONTRIBUTIONS] / "contributions-val-fr-2025.xlsx",
        data_only=True,
    )
    quarters = workbook["T7_série temporelle"]
    assert [quarters.cell(5, column).value for column in range(2, 6)] == [
        "2025/1",
        "2025/2",
        "2025/3",
        "2025/4",
    ]
    values = {fact.filters[CONTRIBUTION]: fact.value for fact in facts[CONTRIBUTIONS]}
    for line, row in (("personal_social_security", 7), ("special_social_security", 9)):
        total = sum(quarters.cell(row, column).value for column in range(2, 6))
        assert values[line] == pytest.approx(total * 1000, abs=1)


def test_the_reductions_cover_every_published_quarter_and_add_up(facts):
    cells = {
        (fact.period.value, fact.filters[REDUCTION]): fact.value
        for fact in facts[REDUCTIONS]
    }
    quarters = [
        f"{year}-Q{quarter}" for year in (2023, 2024, 2025) for quarter in (1, 2, 3, 4)
    ]
    quarters += ["2026-Q1", "2026-Q2"]
    lines = ("work_bonus", "restructuring", "sport_bonus", "care_sector_pensioners")
    assert set(cells) == {(q, line) for q in quarters for line in (*lines, "total")}
    assert len(facts[REDUCTIONS]) == 70
    assert {fact.period.type for fact in facts[REDUCTIONS]} == {"quarter"}
    for quarter in quarters:
        assert cells[quarter, "total"] == pytest.approx(
            sum(cells[quarter, line] for line in lines), abs=1
        )
    assert cells["2023-Q1", "work_bonus"] == pytest.approx(395_285_301.62, abs=0.01)
    assert cells["2025-Q1", "work_bonus"] == pytest.approx(451_685_836.81, abs=0.01)
    assert cells["2025-Q4", "work_bonus"] == pytest.approx(412_480_571.14, abs=0.01)
    assert cells["2026-Q2", "total"] == pytest.approx(465_814_281.42, abs=0.01)


def test_each_reduction_is_the_cell_under_its_own_line_and_quarter(facts):
    """Find every cell again by ONSS's French label and quarter heading.

    A fact that took a neighbouring line or quarter, with its guards moved to
    match, would pass the package's own checks and the sums above.
    """
    french = {
        "work_bonus": "Bonus à l'emploi ou réduction",
        "restructuring": "Réduction des cotisations personnelles visant à encourager",
        "sport_bonus": "Bonus sport",
        "care_sector_pensioners": "Réduction de la cotisation personnelle des pensionnés",
        "total": "Total",
    }
    sheet = load_workbook(
        DATA / FOLDERS[REDUCTIONS] / "reductions-valtijdsreeks-new-fr.xlsx",
        data_only=True,
    )["pers - €"]
    rows = {}
    for line, start in french.items():
        (rows[line],) = (
            row
            for row in range(6, 11)
            if str(sheet.cell(row, 1).value).startswith(start)
        )
    columns = {sheet.cell(5, column).value: column for column in range(3, 17)}
    assert len(columns) == 14
    for fact in facts[REDUCTIONS]:
        year, quarter = fact.period.value.split("-Q")
        line = fact.filters[REDUCTION]
        cell = sheet.cell(rows[line], columns[f"{year}/{quarter}"]).value
        assert fact.value == pytest.approx(cell * 1000, abs=0.01), (year, quarter, line)
