"""National Bank of Belgium: household income tax (D51A) and its nine parts.

The amounts below were typed from the bank's file, and the French and Dutch names from
its code list. They are not read from the package.
"""

import csv
from hashlib import sha256
from pathlib import Path

import pytest
import yaml

from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package, validate_source_package

ALIAS = "nbb-income-tax-by-collection-2025"
EUROSTAT_NOVEMBER = "eurostat-gov-10a-taxag-november-2026"
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "db/data/nbb/income_tax_by_collection_2025"
CSV = DATA / "nbb_income_tax_parts_2022_2025.csv"
YEARS = (2023, 2024, 2025)
MILLION = 1_000_000
# EUR million, in YEARS order.
AMOUNTS = {
    "D51A": (69_524.9, 73_712.3, 75_672.7),
    "D51A_1": (4_993.8, 6_655.9, 6_843.9),
    "D51A_2": (60_412.8, 62_486.8, 63_890.7),
    "D51A_3": (1_495.9, 1_618.1, 1_602.4),
    "D51A_4": (1_183.6, 1_486.9, 1_852.2),
    "D51A_5": (37.4, 40.1, 48.5),
    "D51A_6": (1_366.4, 1_370.5, 1_422.8),
    "D51A_7": (0.2, 0.1, 0),
    "D51A_8": (12.5, 11.7, 12.2),
    "D51A_9": (22.3, 42.2, 0),
}
PARTS = tuple(f"D51A_{number}" for number in range(1, 10))
NAMES = {
    "D51A": (
        "Income taxes of natural persons or households (D.51 A)",
        "Impôts sur le revenu des personnes physiques ou des ménages (D.51 A)",
        "Belastingen op het inkomen van natuurlijke personen of huishoudens (D.51 A)",
    ),
    "D51A_1": (
        "Advance tax payment on movable property (PP)",
        "Précompte mobilier (PP)",
        "Roerende voorheffing (Nat P)",
    ),
    "D51A_2": (
        "Business' advance tax payment (PP)",
        "Précompte professionnel (PP)",
        "Bedrijfsvoorheffing (Nat P)",
    ),
    "D51A_3": (
        "Advance payments (PP)",
        "Versements anticipés (PP)",
        "Voorafbetalingen (Nat P)",
    ),
    "D51A_4": ("Assessments (PP)", "Rôles (PP)", "Inkohiering (Nat P)"),
    "D51A_5": (
        "Annual tax on profit sharing",
        "Taxe annuelle sur les participations bénéficiaires",
        "Jaarlijkse taks op winstdeelnemingen",
    ),
    "D51A_6": (
        "Special social contributions",
        "Cotisation spéciale de sécurité sociale",
        "Bijzondere bijdrage sociale zekerheid",
    ),
    "D51A_7": (
        "Contribution large incomes",
        "Cotisation sur les hauts revenus",
        "Bijdrage hoge inkomens",
    ),
    "D51A_8": (
        "Tax on the worker's participation in the benefit or the capital of the company",
        "Taxe sur la participation des travailleurs aux bénéfices ou au capital de la "
        "société",
        "Belasting op de deelname van de werknemers in de winst of in het kapitaal van "
        "de vennootschap",
    ),
    "D51A_9": (
        "Other income taxes",
        "Autres impôts sur le revenu",
        "Overige belastingen op inkomen",
    ),
}


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2025)


@pytest.fixture(scope="module")
def values(facts):
    return {(fact.filters["nbb.item"], fact.period.value): fact.value for fact in facts}


@pytest.fixture(scope="module")
def published():
    """The bank's rows by item code and year, read without Chronicle."""
    with CSV.open(encoding="utf-8", newline="") as stream:
        return {
            (
                row["ITEM: Category"].split(":")[0],
                int(row["TIME_PERIOD: Time period"]),
            ): row
            for row in csv.DictReader(stream)
        }


def test_the_file_keeps_the_banks_bytes():
    entry = yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))[
        "files"
    ][2025]
    content = CSV.read_bytes()
    assert entry["filename"] == CSV.name
    assert sha256(content).hexdigest() == entry["sha256"]
    assert len(content) == entry["size_bytes"] == 6992
    assert entry["sha256"] in entry["storage"]["r2"]["key"]
    # The bank ends its lines with CRLF; .gitattributes keeps Git from changing them.
    assert content.count(b"\r\n") == content.count(b"\n") == 41
    path = CSV.relative_to(ROOT).as_posix()
    attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert f"{path} -diff -text" in attributes


def test_the_package_is_valid(facts):
    report = validate_source_package(ALIAS, year=2025)
    assert report.valid and not report.warnings, report.to_dict()
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid
    for fact in facts:
        assert (fact.geography.level, fact.geography.id) == ("country", "BE")
        assert (fact.entity.name, fact.entity.role) == (
            "government",
            "general_government",
        )
        assert (fact.measure.unit, fact.aggregation.method) == ("eur", "sum")
        assert fact.period.type == "calendar_year"
        assert fact.provenance_class == "administrative"


def test_the_amounts_match_the_typed_figures(facts, values):
    """Every fact is a line the bank publishes: no other sum is stored."""
    assert len(facts) == 30
    assert values == {
        (item, year): pytest.approx(amount * MILLION, abs=1)
        for item, amounts in AMOUNTS.items()
        for year, amount in zip(YEARS, amounts, strict=True)
    }


def test_each_fact_is_the_banks_cell_for_its_code_and_year(facts, published):
    assert len(published) == 40
    assert {year for _, year in published} == {2022, *YEARS}
    for fact in facts:
        row = published[fact.filters["nbb.item"], fact.period.value]
        assert fact.value == pytest.approx(float(row["OBS_VALUE"]) * MILLION, abs=1)
        assert row["SECTOR: Institutional sector"] == "S1300: General government"
        assert row["FREQ: Frequency"] == "A: Annual"


@pytest.mark.parametrize("year", YEARS)
def test_the_parts_add_up_to_the_total(values, year):
    # Ten figures, each rounded to EUR 0.1 million.
    parts = sum(values[part, year] for part in PARTS)
    assert parts == pytest.approx(values["D51A", year], abs=10 * 0.05 * MILLION)


def test_only_2025_is_provisional(facts, published):
    for fact in facts:
        year = fact.period.value
        status = published[fact.filters["nbb.item"], year][
            "OBS_STATUS: Observation status"
        ]
        assert status == ("P: Provisional value" if year == 2025 else "A: Normal")
        assert fact.period_coverage.source_period_label == (
            "2025, P: Provisional value" if year == 2025 else str(year)
        )


def test_each_line_carries_its_code_and_the_banks_three_names(facts, published):
    for fact in facts:
        item = fact.filters["nbb.item"]
        english, french, dutch = NAMES[item]
        label = f"{item}: {english} / {french} / {dutch}"
        assert fact.dimension_value_labels["nbb.item"] == {item: label}
        assert fact.layout.groupby_value_label == label
        # The English name is in the file itself, beside the code.
        row = published[item, fact.period.value]
        assert row["ITEM: Category"] == f"{item}: {english}"


def test_the_total_is_eurostats_november_figure(values):
    """The bank's file states no unit; this is what shows that it is EUR million."""
    eurostat = {
        fact.period.value: fact.value
        for fact in load_source_package(EUROSTAT_NOVEMBER).build_facts(2025)
        if fact.filters["na_item"] == "D51A_C1"
    }
    for year in YEARS:
        assert values["D51A", year] == eurostat[year], year
