"""Council tax support by billing authority in England and Wales (PolicyEngine/chronicle#502).

MHCLG Council Taxbase Tables 3.01 to 3.03 and 3.05 to 3.07, from the Council Tax Support
Data worksheet of the three workbooks that the CTB line packages pin, and the 22 billing
authority rows of Table 2 of the two Welsh Government CTRS annual reports.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from functools import cache
from pathlib import Path
import runpy

from openpyxl import load_workbook
import pandas as pd
import pytest
import yaml

from chronicle.bundle import UK_BUNDLE_SOURCES
from chronicle.consumer_contract import (
    build_semantic_fact_key,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.source_package import (
    SOURCE_PACKAGE_ALIASES,
    load_source_package,
    validate_source_package,
)
from chronicle.suite import build_source_suite

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "db/data"
GENERATOR = runpy.run_path(
    str(ROOT / "scripts/build_uk_council_tax_support_packages.py")
)
EDITIONS = {edition.year: edition for edition in GENERATOR["EDITIONS"]}
TABLES = {GENERATOR["CONCEPT"] + table.slug: table for table in GENERATOR["TABLES"]}
HEADERS = {band: header for _id, band, _suffix, header in GENERATOR["BAND_COLUMNS"]}
ENGLAND_PACKAGES = {
    f"mhclg-council-taxbase-support-england-{year}": year for year in EDITIONS
}
WELSH_PACKAGES = {
    "welshgov-ctrs-annual-report-2024-25": 2025,
    "welshgov-ctrs-annual-report-2025-26": 2026,
}
ENGLAND = "E92000001"
WALES = "W92000004"
AWARDS = "welshgov.council_tax_reduction.total_value_of_awards"
# 296 billing authorities and the England row; 22 billing authorities and the Wales row.
ENGLAND_ROWS = 297
WELSH_ROWS = 23


def _concept(slug: str) -> str:
    return GENERATOR["CONCEPT"] + slug


def _year(package_id: str) -> int:
    return {**ENGLAND_PACKAGES, **WELSH_PACKAGES}[package_id]


@cache
def _facts(package_id: str) -> tuple:
    return tuple(load_source_package(package_id).build_facts(_year(package_id)))


def _values(package_id: str) -> dict[tuple, float]:
    """Facts by (concept, period value, geography id, council tax band)."""
    found = {}
    for fact in _facts(package_id):
        key = (
            fact.measure.concept,
            fact.period.value,
            fact.geography.id,
            fact.filters.get("council_tax_band"),
        )
        assert key not in found, key
        found[key] = fact.value
    return found


def _package(alias: str) -> dict:
    path = ROOT / "packages" / SOURCE_PACKAGE_ALIASES[alias] / "source_package.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@cache
def _support_sheet(year: int) -> tuple[tuple, ...]:
    """The support worksheet's rows, read without Chronicle's parsers."""
    directory = DATA / f"mhclg/council_taxbase_england_{year}"
    manifest = yaml.safe_load((directory / "manifest.yaml").read_text())
    (entry,) = manifest["files"].values()
    path = directory / entry["filename"]
    sheet = EDITIONS[year].support_sheet
    if path.suffix == ".ods":
        frame = pd.read_excel(path, engine="odf", sheet_name=sheet, header=None)
        return tuple(
            tuple(None if pd.isna(value) else value for value in row)
            for row in frame.itertuples(index=False)
        )
    workbook = load_workbook(path, read_only=True, data_only=True)
    return tuple(tuple(row) for row in workbook[sheet].iter_rows(values_only=True))


def _text(value: object) -> str:
    return " ".join(str(value).split())


@pytest.mark.parametrize("package_id", sorted({**ENGLAND_PACKAGES, **WELSH_PACKAGES}))
def test_packages_validate_and_join_the_uk_bundle(package_id):
    year = _year(package_id)
    package_dir = ROOT / "packages" / SOURCE_PACKAGE_ALIASES[package_id]
    report = validate_source_package(package_dir, year=year)
    assert report.valid, report.to_dict()
    assert not report.warnings
    assert package_id in UK_BUNDLE_SOURCES
    text = (package_dir / "source_package.yaml").read_text(encoding="utf-8")
    tokens = Counter(type(token).__name__ for token in yaml.scan(text))
    facts = _facts(package_id)
    if package_id in ENGLAND_PACKAGES:
        # Six tables, ten columns each (nine bands and the Total), at 297 rows; the
        # record sets share one list of rows.
        assert report.counts["record_set_count"] == 6
        assert len(facts) == 6 * 10 * ENGLAND_ROWS
        assert (tokens["AnchorToken"], tokens["AliasToken"]) == (1, 5)
    else:
        # The Wales row and the 22 billing authority rows, for two fiscal years.
        assert report.counts["record_set_count"] == 4
        assert len(facts) == 2 * WELSH_ROWS
        prefix, block = text.split(GENERATOR["BLOCK_MARKER"])
        assert prefix.endswith("\n") and block.startswith("- record_set_id: ")
        assert "wave-3" not in prefix
        assert not tokens["AliasToken"]
    assert validate_facts(list(facts)).valid
    assert validate_consumer_fact_contract(list(facts)).valid
    assert max(Counter(build_semantic_fact_key(fact) for fact in facts).values()) == 1


@pytest.mark.parametrize("package_id", sorted({**ENGLAND_PACKAGES, **WELSH_PACKAGES}))
def test_source_suite_passes_agent_acceptance(package_id, tmp_path):
    suite = build_source_suite(
        package_id, tmp_path / package_id, year=_year(package_id)
    )
    assert suite.agent_acceptance.valid, suite.agent_acceptance.errors[:3]
    assert suite.agent_acceptance.counts["row_semantic_error_count"] == 0


@pytest.mark.parametrize("year", sorted(EDITIONS))
def test_england_facts_are_the_cells_under_their_printed_headers(year):
    """Each fact is the cell under its table's title and its band's column header, on
    the row that prints its ONS code."""
    sheet = _support_sheet(year)
    titles = {_text(value): number for number, value in enumerate(sheet[4]) if value}
    rows = {row[1]: row for row in sheet[6:] if str(row[1]).startswith("E")}
    assert len(rows) == ENGLAND_ROWS
    checked = Counter()
    for fact in _facts(f"mhclg-council-taxbase-support-england-{year}"):
        start = titles[TABLES[fact.measure.concept].title]
        headers = [_text(value) for value in sheet[5][start : start + 10]]
        column = start + headers.index(HEADERS[fact.filters.get("council_tax_band")])
        assert fact.value == pytest.approx(rows[fact.geography.id][column], abs=1e-9)
        assert fact.geography.name == rows[fact.geography.id][3]
        checked[fact.measure.concept] += 1
    assert checked == {concept: 10 * ENGLAND_ROWS for concept in TABLES}


@pytest.mark.parametrize("package_id", sorted(ENGLAND_PACKAGES))
def test_england_bands_and_authorities_add_up(package_id):
    """Bands add to the Total column, and billing authorities to the England row."""
    values = _values(package_id)
    totals = defaultdict(float)
    authorities = defaultdict(float)
    for (concept, period, geography, band), value in values.items():
        if band is not None:
            totals[(concept, period, geography)] += value
        if geography != ENGLAND:
            authorities[(concept, period, band)] += value
    for (concept, period, geography), bands in totals.items():
        assert bands == pytest.approx(
            values[(concept, period, geography, None)], abs=0.01
        )
    for (concept, period, band), summed in authorities.items():
        assert summed == pytest.approx(
            values[(concept, period, ENGLAND, band)], abs=0.01
        )
    assert len(totals) == 6 * ENGLAND_ROWS
    assert len(authorities) == 6 * 10


@pytest.mark.parametrize("package_id", sorted(ENGLAND_PACKAGES))
def test_england_totals_tables_add_their_two_parts(package_id):
    """Table 3.03 is Table 3.01 plus Table 3.02. Table 3.07 is Table 3.05 plus Table 3.06
    up to the rounding of each billing authority's band cell."""
    year = _year(package_id)
    values = _values(package_id)
    rounding = GENERATOR["REDUCTION_ROUNDING"]
    checked = Counter()
    for total, parts, period, bound in (
        (
            "council_tax_foregone",
            (
                "council_tax_foregone_pensioners",
                "council_tax_foregone_working_age_people",
            ),
            year,
            lambda cells: 0.01,
        ),
        (
            "council_tax_base_reduction",
            (
                "council_tax_base_reduction_pensioners",
                "council_tax_base_reduction_working_age_people",
            ),
            f"{year}-10",
            lambda cells: rounding * cells,
        ),
    ):
        for (concept, found, geography, band), value in values.items():
            if concept != _concept(total):
                continue
            assert found == period
            cells = (ENGLAND_ROWS - 1 if geography == ENGLAND else 1) * (
                9 if band is None else 1
            )
            summed = sum(
                values[(_concept(part), period, geography, band)] for part in parts
            )
            assert abs(value - summed) <= bound(cells), (total, geography, band)
            checked[total] += 1
    assert checked == {
        "council_tax_foregone": 10 * ENGLAND_ROWS,
        "council_tax_base_reduction": 10 * ENGLAND_ROWS,
    }


@pytest.mark.parametrize("package_id", sorted(ENGLAND_PACKAGES))
def test_england_periods_entities_and_rows_follow_the_ctb_line_package(package_id):
    """Amounts are the fiscal year the CT Support form prints; tax base reductions carry
    the CTB count month; the rows and the raw file are the CTB line package's."""
    year = _year(package_id)
    line_package = _package(f"mhclg-council-taxbase-england-{year}")
    (line_22,) = [
        record
        for record in line_package["record_sets"]
        if record["record_set_id"] == f"mhclg.ctb{year}.line_22.dwelling_equivalents"
    ]
    line_rows = {
        (
            row["geography_id"],
            row["geography_level"],
            row["geography_name"],
            row["geography_vintage"],
        )
        for row in line_package["record_sets"][0]["rows"]
    }
    facts = _facts(package_id)
    assert {
        (
            fact.geography.id,
            fact.geography.level,
            fact.geography.name,
            fact.geography.vintage,
        )
        for fact in facts
    } == line_rows
    shapes = Counter()
    for fact in facts:
        amount = TABLES[fact.measure.concept].amount
        shapes[
            (
                amount,
                fact.period.type,
                str(fact.period.value),
                fact.measure.unit,
                fact.entity.name,
                fact.entity.role,
                fact.domain,
            )
        ] += 1
    assert shapes == {
        (
            True,
            "fiscal_year",
            str(year),
            "gbp",
            "government",
            "billing_authority",
            "council_tax_reduction",
        ): 3 * 10 * ENGLAND_ROWS,
        (
            False,
            line_22["period_type"],
            str(line_22["period"]),
            "count",
            "dwelling",
            "chargeable_dwelling",
            "council_tax_reduction",
        ): 3 * 10 * ENGLAND_ROWS,
    }
    artifact = line_package["artifact"]
    assert (
        _package(package_id)["artifact"]["resource_directory"]
        == (artifact["resource_directory"])
    )
    manifest = yaml.safe_load(
        (DATA / f"mhclg/council_taxbase_england_{year}/manifest.yaml").read_text()
    )
    (entry,) = manifest["files"].values()
    assert {fact.source.source_file for fact in facts} == {entry["filename"]}
    (source_table,) = {fact.source.source_table for fact in facts}
    assert source_table.endswith(f", {EDITIONS[year].support_sheet} worksheet")
    assert source_table != artifact["source_table"]
    assert {fact.source.vintage for fact in facts} == {artifact["vintage"]}
    assert all(fact.source.raw_r2_uri for fact in facts)


def test_welsh_authorities_add_up_to_the_wales_row():
    """The 22 billing authority rows sum to the Wales row up to each row's rounding to
    GBP 1 thousand."""
    checked = 0
    for package_id in WELSH_PACKAGES:
        values = _values(package_id)
        for period in {period for _concept, period, _geography, _band in values}:
            authorities = [
                value
                for (concept, found, geography, _band), value in values.items()
                if found == period and geography.startswith("W06")
            ]
            assert len(authorities) == WELSH_ROWS - 1
            gap = sum(authorities) - values[(AWARDS, period, WALES, None)]
            assert abs(gap) <= (WELSH_ROWS - 1) * 500, (package_id, period, gap)
            checked += 1
    assert checked == 4


def test_welsh_reports_print_the_same_values_for_the_year_they_share():
    earlier = _values("welshgov-ctrs-annual-report-2024-25")
    later = _values("welshgov-ctrs-annual-report-2025-26")
    shared = {key for key in earlier if key[1] == 2024}
    assert len(shared) == WELSH_ROWS
    assert shared == {key for key in later if key[1] == 2024}
    assert {key: earlier[key] for key in shared} == {key: later[key] for key in shared}


def test_welsh_rows_are_the_collection_packages_rows():
    """The authority rows carry the same ONS codes, row ids and names as the Welsh
    council tax collection packages' billing authority rows."""
    expected = set()
    for alias in (
        "welshgov-council-tax-collection-2024-25",
        "welshgov-council-tax-collection-2025-26",
    ):
        for record in _package(alias)["record_sets"]:
            for row in record["rows"]:
                if str(row.get("geography_id", "")).startswith("W06"):
                    expected.add((row["value_id"], row["label"], row["geography_id"]))
    assert len(expected) == WELSH_ROWS - 1
    for package_id in WELSH_PACKAGES:
        found = set()
        for record in _package(package_id)["record_sets"]:
            assert record["groupby_dimension"] == "welshgov.geography_row"
            for row in record["rows"]:
                if str(row.get("geography_id", "")).startswith("W06"):
                    found.add((row["value_id"], row["label"], row["geography_id"]))
        assert found == expected


def test_generator_reproduces_the_committed_packages():
    for directory, build_package in GENERATOR["BUILDERS"].items():
        committed = ROOT / "packages" / directory / "source_package.yaml"
        assert build_package() == committed.read_text(encoding="utf-8"), directory


@pytest.mark.parametrize(
    ("package_id", "concept", "geography", "band", "value"),
    [
        # Table 3.03, England, all bands, in each edition.
        (
            "mhclg-council-taxbase-support-england-2023",
            "council_tax_foregone",
            ENGLAND,
            None,
            4_070_953_773.83,
        ),
        (
            "mhclg-council-taxbase-support-england-2024",
            "council_tax_foregone",
            ENGLAND,
            None,
            4_215_322_094.37589,
        ),
        (
            "mhclg-council-taxbase-support-england-2025",
            "council_tax_foregone",
            ENGLAND,
            None,
            4_322_307_805.77,
        ),
        # Tables 3.01 and 3.02, England, all bands, 2025.
        (
            "mhclg-council-taxbase-support-england-2025",
            "council_tax_foregone_pensioners",
            ENGLAND,
            None,
            1_816_394_216.91,
        ),
        (
            "mhclg-council-taxbase-support-england-2025",
            "council_tax_foregone_working_age_people",
            ENGLAND,
            None,
            2_505_913_588.86,
        ),
        # Hertsmere, the authority the 21 January 2026 revision corrected.
        (
            "mhclg-council-taxbase-support-england-2025",
            "council_tax_foregone",
            "E07000098",
            None,
            9_872_064,
        ),
        (
            "mhclg-council-taxbase-support-england-2024",
            "council_tax_foregone",
            "E07000223",
            "D",
            496_102,
        ),
        # Table 3.07, England, all bands, in each edition.
        (
            "mhclg-council-taxbase-support-england-2023",
            "council_tax_base_reduction",
            ENGLAND,
            None,
            2_537_162.79,
        ),
        (
            "mhclg-council-taxbase-support-england-2024",
            "council_tax_base_reduction",
            ENGLAND,
            None,
            2_497_326.01,
        ),
        (
            "mhclg-council-taxbase-support-england-2025",
            "council_tax_base_reduction",
            ENGLAND,
            None,
            2_435_814.43,
        ),
        # Table 3.07 as published, where 2023's CTB line 28 prints 26.5.
        (
            "mhclg-council-taxbase-support-england-2023",
            "council_tax_base_reduction",
            "E07000175",
            "A-",
            26.45,
        ),
    ],
)
def test_england_fixed_examples(package_id, concept, geography, band, value):
    (found,) = [
        found_value
        for (
            found_concept,
            _period,
            found_geography,
            found_band,
        ), found_value in _values(package_id).items()
        if (found_concept, found_geography, found_band)
        == (_concept(concept), geography, band)
    ]
    assert found == pytest.approx(value, abs=1e-6)


@pytest.mark.parametrize(
    ("package_id", "period", "geography", "value"),
    [
        ("welshgov-ctrs-annual-report-2025-26", 2024, "W06000001", 6_617_000),
        ("welshgov-ctrs-annual-report-2025-26", 2025, "W06000001", 7_201_000),
        ("welshgov-ctrs-annual-report-2025-26", 2024, "W06000002", 10_502_000),
        ("welshgov-ctrs-annual-report-2025-26", 2025, "W06000002", 11_821_000),
    ],
)
def test_welsh_fixed_examples(package_id, period, geography, value):
    assert _values(package_id)[(AWARDS, period, geography, None)] == value
