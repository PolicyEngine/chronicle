"""ONEM/RVA unemployment benefit payments and spending, 2025.

The expected values below were typed from ONEM's web page and workbooks, not
read from the packages. The lookup tests find each cell again by ONEM's own
French headings, so a fact that took a neighbouring row or column fails even if
its guards moved with it.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
import xlrd
import yaml

from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package, validate_source_package

DATA = Path(__file__).resolve().parents[1] / "db/data/onem_rva"
TOTAL = "onem-rva-unemployment-2025"
STATUS = "onem-rva-unemployment-status-2025"
SPENDING = "onem-rva-unemployment-spending-2025"
REGION_STATUS = "onem-rva-unemployment-region-status-2025"
REGION_HOUSEHOLD = "onem-rva-unemployment-region-household-2025"
REGION_AGE_DURATION = "onem-rva-unemployment-region-age-duration-2025"
AGE_50_PLUS = "onem-rva-unemployment-age-50-plus-2025"
SEX_HOUSEHOLD = "onem-rva-unemployment-sex-household-2025"
FACT_COUNTS = {
    TOTAL: 4,
    STATUS: 10,
    SPENDING: 10,
    REGION_STATUS: 28,
    REGION_HOUSEHOLD: 15,
    REGION_AGE_DURATION: 10,
    AGE_50_PLUS: 6,
    SEX_HOUSEHOLD: 12,
}
JOB_SEARCH = "onem_rva.job_search_status"
STATUS_DIMENSION = "onem_rva.unemployment_status"
HOUSEHOLD = "onem_rva.household_category"
AGE = "onem_rva.age_group"
DURATION = "onem_rva.unemployment_duration"
WALLONIA = "onem_rva:wallonia_excluding_german_speaking_community"
GERMAN_SPEAKING = "ostbelgien:deutschsprachige_gemeinschaft"
# ONEM's region heading in the workbooks -> Chronicle geography.
REGIONS = {
    "Région flamande": "BE2",
    "Région wallonne à l'excl. de la Com. germanophone": WALLONIA,
    "Communauté germanophone": GERMAN_SPEAKING,
    "Région de Bruxelles-Capitale": "BE1",
    "Pays": "BE",
}
NATIONAL_STATUS_HEADINGS = {
    ("jobseeker", "after_full_time_work"): "CCI-DE, après prestations de travail",
    ("jobseeker", "after_studies"): "CCI-DE, après études",
    ("jobseeker", "voluntary_part_time_work"): (
        "CCI-DE, travailleurs à temps partiel volontaire"
    ),
    ("jobseeker", "company_supplement"): (
        "CCI-DE, chômage avec complément d'entreprise"
    ),
    ("jobseeker", "safeguard_benefit"): "CCI-DE, Allocations de sauvegarde",
    ("jobseeker", "arts_workers"): "CCI-DE, travailleurs d'arts",
    ("non_jobseeker", "older_unemployed"): "CCI-NDE: chômeurs âgés",
    ("non_jobseeker", "carers"): (
        "CCI-NDE, aidants proche (ou dispense pour difficultés sociales et familiales)"
    ),
    ("non_jobseeker", "voluntary_part_time_work"): (
        "CCI-NDE: travailleurs à temps partiel volontaire"
    ),
    ("non_jobseeker", "company_supplement"): (
        "CCI-NDE: chômage avec complément d'entreprise"
    ),
}


@pytest.fixture(scope="module")
def facts():
    return {
        alias: load_source_package(alias).build_facts(2025) for alias in FACT_COUNTS
    }


def _folder(alias: str) -> Path:
    return DATA / alias.removeprefix("onem-rva-").replace("-", "_")


def _artifact(alias: str) -> tuple[Path, dict]:
    folder = _folder(alias)
    manifest = yaml.safe_load((folder / "manifest.yaml").read_text(encoding="utf-8"))
    entry = manifest["files"][2025]
    return folder / entry["filename"], entry


def _sheet(alias: str):
    workbook = xlrd.open_workbook(_artifact(alias)[0])
    assert workbook.nsheets == 1
    return workbook.sheet_by_index(0)


def _row_of(sheet, column: int, text, start: int = 0) -> int:
    return next(
        row
        for row in range(start, sheet.nrows)
        if sheet.cell(row, column).value == text
    )


def _blocks(sheet, block_row: int, heading_row: int) -> dict[tuple[str, str], int]:
    """Map (block heading, heading below it) to a column, reading left to right."""
    columns, block = {}, None
    for column in range(1, sheet.ncols):
        block = sheet.cell(block_row, column).value or block
        heading = sheet.cell(heading_row, column).value
        if heading:
            columns.setdefault((block, heading), column)
    return columns


@pytest.mark.parametrize("alias", FACT_COUNTS)
def test_the_package_is_valid_and_reads_the_pinned_file(alias, facts):
    report = validate_source_package(alias, year=2025)
    assert report.valid, report.to_dict()
    assert not validate_facts(facts[alias]).errors
    assert validate_consumer_fact_contract(facts[alias]).valid
    assert len(facts[alias]) == FACT_COUNTS[alias]

    path, entry = _artifact(alias)
    content = path.read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"]
    assert entry["sha256"] in entry["storage"]["r2"]["key"]
    for fact in facts[alias]:
        assert (fact.period.type, fact.period.value) == ("calendar_year", 2025)
        assert fact.entity.name == "person"
        assert fact.measure.unit == ("eur" if alias == SPENDING else "count")


def test_the_annual_report_row_and_its_total(facts):
    """The page prints 288.077, 7.248, 31.469 and 326.794, dots for thousands."""
    values = {fact.filters.get(JOB_SEARCH): fact.value for fact in facts[TOTAL]}
    assert values == {
        None: 326_794,
        "jobseeker": 288_077,
        "non_jobseeker": 7_248,
        "specific_exemption": 31_469,
    }
    assert sum(v for key, v in values.items() if key) == values[None]


def test_the_total_follows_the_2024_package(facts):
    (earlier,) = load_source_package("onem-rva-unemployment-2024").build_facts(2024)
    (total,) = (fact for fact in facts[TOTAL] if JOB_SEARCH not in fact.filters)
    assert earlier.value == 323_029
    assert total.measure.concept == earlier.measure.concept
    assert total.measure.source_concept == earlier.measure.source_concept
    assert total.measure.unit == earlier.measure.unit
    assert total.geography.id == earlier.geography.id == "BE"
    # ONEM averages monthly payments, so neither year calls the match exact.
    assert total.measure.concept_relation == "approximate"
    assert earlier.measure.concept_relation == "approximate"
    for fact in (earlier, total):
        assert "payments, not people" in fact.measure.concept_evidence_notes


def test_onems_2025_page_prints_the_2024_total_in_the_same_column(facts):
    """So what the 2025 package says of the column holds for the 2024 figure too."""
    package = load_source_package(TOTAL)
    cells = {
        cell.address: cell.raw_value
        for cell in package.build_source_cells(2025)
        if cell.sheet_name == "table_1"
    }
    assert (cells["E1"], cells["A5"], cells["A6"]) == ("Total", 2024, 2025)
    (earlier,) = load_source_package("onem-rva-unemployment-2024").build_facts(2024)
    assert round(cells["E5"] * 1000) == earlier.value == 323_029


@pytest.mark.parametrize(
    ("alias", "scale", "expected"),
    [
        (
            STATUS,
            1,
            [
                234_608.75,
                18_065.25,
                18_938.58,
                4_426.17,
                2_384.0,
                9_654.5,
                67.92,
                307.58,
                2_796.0,
                4_076.33,
            ],
        ),
        (
            SPENDING,
            1000,
            [
                3_677_475.36,
                197_732.9,
                168_746.87,
                86_168.55,
                29_828.98,
                163_592.76,
                1_198.15,
                1_357.45,
                26_615.09,
                80_635.48,
            ],
        ),
    ],
)
def test_national_status_figures(alias, scale, expected, facts):
    sheet = _sheet(alias)
    unit = {
        STATUS: "Unités physiques (moyennes annuelles)",
        SPENDING: "Dépenses en 1000 EUR",
    }
    assert sheet.cell(4, 0).value == unit[alias]
    headings = {sheet.cell(6, column).value: column for column in range(1, sheet.ncols)}
    row = _row_of(sheet, 0, 2025)
    by_status = {
        (fact.filters[JOB_SEARCH], fact.filters[STATUS_DIMENSION]): fact.value
        for fact in facts[alias]
    }
    assert set(by_status) == set(NATIONAL_STATUS_HEADINGS)
    typed = dict(zip(NATIONAL_STATUS_HEADINGS, expected, strict=True))
    for key, heading in NATIONAL_STATUS_HEADINGS.items():
        cell = sheet.cell(row, headings[heading]).value
        assert by_status[key] == pytest.approx(cell * scale, abs=0.01), key
        assert by_status[key] == pytest.approx(typed[key] * scale, abs=0.01), key


@pytest.mark.parametrize(
    ("alias", "dimension", "headings"),
    [
        (
            REGION_STATUS,
            STATUS_DIMENSION,
            {
                "after_full_time_work": "Après un emploi à temps plein",
                "voluntary_part_time_work": (
                    "Après un emploi à temps partiel volontaire (DE)"
                ),
                "after_studies": "Après études",
                "safeguard_benefit": "Allocations de garde",
                "company_supplement": (
                    "Chômage avec complément d'entreprise sans dispense d'IDE"
                ),
                "arts_workers": "Allocations de travail des arts",
                None: "Total",
            },
        ),
        (
            REGION_HOUSEHOLD,
            HOUSEHOLD,
            {
                "head_of_household": "Chefs de ménage",
                "living_alone": "Isolés",
                "cohabiting": "Cohabitants",
            },
        ),
        (REGION_AGE_DURATION, AGE, {"under_25": "CCI-DE moins de 25 ans"}),
        (
            REGION_AGE_DURATION,
            DURATION,
            {"two_years_or_more": "CCI-DE avec durée de 2 ans et plus"},
        ),
    ],
)
def test_each_regional_fact_is_the_cell_under_its_own_headings(
    alias, dimension, headings, facts
):
    sheet = _sheet(alias)
    columns = _blocks(sheet, 6, 7)
    row = _row_of(sheet, 0, 2025)
    # ONEM's national columns by status are the status package's own figures.
    regions = {
        heading: geography
        for heading, geography in REGIONS.items()
        if alias != REGION_STATUS or geography != "BE"
    }
    selected = {
        (fact.filters.get(dimension), fact.geography.id): fact.value
        for fact in facts[alias]
        if dimension in fact.filters or None in headings
    }
    assert selected == {
        (value, geography): pytest.approx(
            sheet.cell(row, columns[block, heading]).value, abs=0.01
        )
        for value, block in headings.items()
        for heading, geography in regions.items()
    }
    assert all(fact.filters[JOB_SEARCH] == "jobseeker" for fact in facts[alias])


def test_the_regional_figures_agree_with_the_national_ones(facts):
    national = {
        fact.filters[STATUS_DIMENSION]: fact.value
        for fact in facts[STATUS]
        if fact.filters[JOB_SEARCH] == "jobseeker"
    }
    regional: dict[str | None, float] = {}
    for fact in facts[REGION_STATUS]:
        status = fact.filters.get(STATUS_DIMENSION)
        regional[status] = regional.get(status, 0) + fact.value
    total = regional.pop(None)
    assert regional == {
        status: pytest.approx(value, abs=0.03) for status, value in national.items()
    }
    assert total == pytest.approx(288_077.25, abs=0.03)
    assert sum(national.values()) == pytest.approx(total, abs=0.03)


def test_people_aged_50_and_over(facts):
    sheet = _sheet(AGE_50_PLUS)
    row = _row_of(sheet, 0, 2025)
    ages = {
        "50_54": "50 - < 55 ans",
        "55_59": "55 - < 60 ans",
        "60_plus": "60 ans et plus",
    }
    # The first "60 ans et plus" in each block is both sexes; women's comes later.
    columns = _blocks(sheet, 6, 8)
    values = {
        (fact.filters[JOB_SEARCH], fact.filters[AGE]): fact.value
        for fact in facts[AGE_50_PLUS]
    }
    assert values == {
        (search, age): pytest.approx(
            sheet.cell(row, columns[block, heading]).value, abs=0.01
        )
        for search, block in (
            ("jobseeker", "CCI-DE à partir de 50 ans"),
            ("non_jobseeker", "CCI-NDE à partir de 50 ans"),
        )
        for age, heading in ages.items()
    }
    # Typed from the workbook's 2025 row, so a changed cell can't agree with itself.
    assert values == {
        ("jobseeker", "50_54"): pytest.approx(28_153.33, abs=0.01),
        ("jobseeker", "55_59"): pytest.approx(29_661.42, abs=0.01),
        ("jobseeker", "60_plus"): pytest.approx(35_731.08, abs=0.01),
        ("non_jobseeker", "50_54"): 0,
        ("non_jobseeker", "55_59"): pytest.approx(104.67, abs=0.01),
        ("non_jobseeker", "60_plus"): pytest.approx(4_039.58, abs=0.01),
    }


@pytest.mark.parametrize(
    ("alias", "dimension", "value"),
    [
        (REGION_HOUSEHOLD, HOUSEHOLD, "head_of_household"),
        (REGION_HOUSEHOLD, HOUSEHOLD, "living_alone"),
        (REGION_HOUSEHOLD, HOUSEHOLD, "cohabiting"),
        (REGION_AGE_DURATION, AGE, "under_25"),
        (REGION_AGE_DURATION, DURATION, "two_years_or_more"),
    ],
)
def test_the_four_regions_add_up_to_the_country(alias, dimension, value, facts):
    by_place = {
        fact.geography.id: fact.value
        for fact in facts[alias]
        if fact.filters.get(dimension) == value
    }
    country = by_place.pop("BE")
    assert len(by_place) == 4
    assert sum(by_place.values()) == pytest.approx(country, abs=0.03)


def test_sex_by_household_category_after_work(facts):
    sheet = _sheet(SEX_HOUSEHOLD)
    assert sheet.cell(6, 0).value == "Année:         2025"
    headings = {sheet.cell(8, column).value: column for column in range(3, 6)}
    values = {
        (fact.filters.get("person.sex"), fact.filters.get(HOUSEHOLD)): fact.value
        for fact in facts[SEX_HOUSEHOLD]
    }
    expected = {}
    for category, heading in (
        ("head_of_household", "Chefs de ménage"),
        ("living_alone", "Isolés"),
        ("cohabiting", "Cohabitants"),
        (None, "Total"),
    ):
        # Each category block ends with a "Total" for all benefit periods.
        block = _row_of(sheet, 0, heading, start=9)
        periods = _row_of(sheet, 1, "Total", start=block)
        row = _row_of(sheet, 2, "Total", start=periods)
        for sex, column in (("male", "Hommes"), ("female", "Femmes"), (None, "Total")):
            expected[sex, category] = pytest.approx(
                sheet.cell(row, headings[column]).value, abs=0.01
            )
    assert values == expected
    assert values["female", "cohabiting"] == pytest.approx(57_376.0, abs=0.01)
    assert values[None, None] == pytest.approx(263_193.5, abs=0.01)
    # The figures can't show who the table covers, so check the labels themselves.
    for fact in facts[SEX_HOUSEHOLD]:
        assert fact.filters["onem_rva.admission_basis"] == "work_sex_household_table"
        assert fact.filters[JOB_SEARCH] == "jobseeker"
