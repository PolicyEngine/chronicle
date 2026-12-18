"""England's 2025-26 area Band D by billing authority, for PolicyEngine/microcosm#2116.

Checks mhclg-council-tax-levels-england-2025-26, which
scripts/build_uk_england_band_d_2025_26_package.py writes from MHCLG's revised 2025-26
Table 10, and the 2026-27 Table 10 package beside it. Table 10 prints line 17, the
average Band D council tax for the area of the billing authority with every precept, for
its current year only, so 2025-26's line 17 comes from the 2025-26 table. The workbooks
are re-read with pandas, columns are found by their printed headers, and each fact's row
by the fact's own geography code, not by the packages' coordinates.
"""

from __future__ import annotations

import hashlib
import re
import runpy
from collections import Counter, defaultdict
from pathlib import Path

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

ROOT = Path(__file__).resolve().parents[1]
LEVELS_2025 = "mhclg-council-tax-levels-england-2025-26"
LEVELS_2026 = "mhclg-council-tax-levels-england-2026-27"
FILENAME = "Table_10_2025-26.ods"
SHA256 = "79766eb7b591a4f49e1e9f95cb6b0a232c7a9165945de9acb076769c002e6e5c"
SHEET = "Data_Billing"
HEADER_ROW = 5
AUTHORITIES = 296
SPEC_2025 = "uk.local_geography.council_tax.levels_england.fy2025.v1"

AREA_BAND_D = "mhclg.council_tax.average_band_d_billing_authority_area"
TAX_BASE = "mhclg.council_tax.council_tax_base"
BEFORE_COLLECTION = "mhclg.council_tax.band_d_equivalents_after_council_tax_reduction"
INCLUDING = "mhclg.council_tax.average_band_d_including_precepts"
EXCLUDING = "mhclg.council_tax.average_band_d_excluding_local_precepts"
# Each concept's line, as Table 10 heads it before its year tag.
LINES = {
    BEFORE_COLLECTION: "4. Tax base (after council tax reduction scheme)",
    TAX_BASE: "7. Council tax base for council tax setting purposes",
    INCLUDING: (
        "8. Average (Band D 2 Adult equivalent) council tax (including Adult Social Care "
        "precept and local precepts)"
    ),
    EXCLUDING: (
        "9. Average (Band D 2 Adult equivalent) council tax (including Adult Social Care "
        "precept and excluding local precepts)"
    ),
}
LINE_17 = (
    "17. Average (Band D 2 adult equivalent) council tax for area of the billing authority "
    "including both local and major precepts. (Lines 8+ 16(a) + 16(b) + 16(c) +16(d))"
)
MAJOR_PRECEPTS = tuple(
    "16. Average council tax of major precepting authorities in the billing authority's "
    f"area ({kind})"
    for kind in ("county or GLA", "police", "fire", "combined authority")
)
CURRENT, PREVIOUS = "(current year)", "(previous year)"
# Lines 1, 5 and 6, which neither package ports: the council tax requirement that line
# 7 sets, and line 7's parts other than line 4.
REQUIREMENT = (
    "1. Council Tax Requirement for billing authority including special expenses, local "
    "precepts and Adult Social Care Precept"
)
COLLECTION_RATE = "5. Estimated collection rate (%)"
CLASS_O = "6. Tax base adjustment (contributions in lieu of Class O exempt dwellings)"


def _squash(text: object) -> str:
    """A header without whitespace: the parsers break and space multi-line cells apart."""
    return re.sub(r"\s+", "", str(text))


def _package_ids() -> list[str]:
    """Every Table 10 package: MHCLG's levels workbooks read on their billing sheet."""
    ids = []
    for package_id, directory in sorted(SOURCE_PACKAGE_ALIASES.items()):
        path = ROOT / "packages" / directory / "source_package.yaml"
        if package_id.startswith("mhclg-council-tax-levels-england-") and path.exists():
            artifact = yaml.safe_load(path.read_text(encoding="utf-8"))["artifact"]
            if artifact.get("sheet_name") == SHEET:
                ids.append(package_id)
    return ids


def _workbook_path(package_id: str) -> Path:
    directory = ROOT / "db/data" / SOURCE_PACKAGE_ALIASES[package_id]
    manifest = yaml.safe_load((directory / "manifest.yaml").read_text(encoding="utf-8"))
    ((_, entry),) = manifest["files"].items()
    return directory / entry["filename"]


class Workbook:
    """A Table 10 workbook's billing sheet, read with pandas."""

    def __init__(self, package_id: str) -> None:
        sheet = pd.read_excel(
            _workbook_path(package_id), sheet_name=SHEET, header=None, engine="odf"
        )
        note = re.search(
            r"relates\s+to\s+financial\s+year\s+(\d{4})-\d{2}\.", sheet.iat[3, 0]
        )
        self.current_year = int(note.group(1))
        self.headers = [_squash(header) for header in sheet.iloc[HEADER_ROW - 1]]
        assert len(set(self.headers)) == len(self.headers)
        body = sheet.iloc[HEADER_ROW:].set_axis(self.headers, axis=1)
        codes = body[_squash("ONS Code")].astype(str)
        self.authorities = body[codes.str.fullmatch(r"E0[6-9]\d{6}")].set_index(
            _squash("ONS Code")
        )
        assert len(self.authorities) == AUTHORITIES

    def column(self, header: str) -> pd.Series:
        """The authorities' numbers under ``header``, by ONS code."""
        return self.authorities[_squash(header)].astype(float)

    def header_at(self, letter: str) -> str:
        index = 0
        for character in letter:
            index = index * 26 + ord(character) - 64
        return self.headers[index - 1]


@pytest.fixture(scope="module")
def workbooks() -> dict[str, Workbook]:
    return {package_id: Workbook(package_id) for package_id in _package_ids()}


@pytest.fixture(scope="module")
def built():
    package = load_source_package(LEVELS_2025)
    return package, package.build_facts(2026)


@pytest.fixture(scope="module")
def levels_2026():
    return load_source_package(LEVELS_2026).build_facts(2026)


# ---------------------------------------------------------------- registration


def test_both_table_10_packages_are_found():
    assert _package_ids() == [LEVELS_2025, LEVELS_2026]


def test_package_validates_registers_and_builds_at_2023(built):
    package, facts = built
    report = validate_source_package(package.package_path, year=2026)
    assert report.valid, report.to_dict()
    assert not report.warnings
    assert report.counts["source_record_count"] == len(facts) == AUTHORITIES
    assert SOURCE_PACKAGE_ALIASES[LEVELS_2025] == Path(
        "mhclg/council_tax_levels_england_2025_26"
    )
    assert LEVELS_2025 in UK_BUNDLE_SOURCES
    text = (package.package_path / "source_package.yaml").read_text(encoding="utf-8")
    assert not re.search(r"(:|^\s*-)\s+[&*][A-Za-z_][\w-]*\s*$", text, re.M)
    assert validate_facts(facts).valid
    assert max(Counter(build_semantic_fact_key(fact) for fact in facts).values()) == 1
    # The bundle builds at 2023: the package reads its 2026 file and stamps fiscal
    # 2025 at any build year, so it is not skipped there.
    assert len(package.build_facts(2023)) == AUTHORITIES


def test_generator_reproduces_the_committed_package():
    generator = runpy.run_path(
        str(ROOT / "scripts/build_uk_england_band_d_2025_26_package.py")
    )
    committed = (
        ROOT / "packages/mhclg/council_tax_levels_england_2025_26/source_package.yaml"
    )
    assert generator["build"]() == committed.read_text(encoding="utf-8")


def test_manifest_pins_the_bytes_the_package_reads():
    path = _workbook_path(LEVELS_2025)
    manifest = yaml.safe_load(
        (path.parent / "manifest.yaml").read_text(encoding="utf-8")
    )
    assert manifest["package_id"] == LEVELS_2025
    ((year, entry),) = manifest["files"].items()
    assert (year, entry["filename"], path.name) == (2026, FILENAME, FILENAME)
    content = path.read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"] == SHA256
    assert len(content) == entry["size_bytes"]
    assert entry["source_url"].startswith("https://assets.publishing.service.gov.uk/")
    assert entry["storage"]["r2"]["bucket"] == "ledger-raw"
    assert entry["storage"]["r2"]["key"] == (
        f"raw/uk/mhclg/{LEVELS_2025}/2026/{SHA256}/{FILENAME}"
    )


def test_consumer_contract_is_valid(built):
    _, facts = built
    report = validate_consumer_fact_contract(facts)
    assert report.valid, report.errors[:3]
    assert all(fact.source.raw_r2_uri for fact in facts)


# ---------------------------------------------------------------- published cells


def test_every_record_set_reads_its_own_year(workbooks):
    """A measure of the workbook's previous year reads a '(previous year)' column.

    Every other column of a Table 10 workbook, lines 16 and 17 included, is its
    current year's. The 2026-27 package's fy2025 record set once read line 16(d), the
    2026-27 combined authority precept, as 2025-26's area Band D.
    """
    for package_id, workbook in workbooks.items():
        package = yaml.safe_load(
            (
                ROOT
                / "packages"
                / SOURCE_PACKAGE_ALIASES[package_id]
                / "source_package.yaml"
            ).read_text(encoding="utf-8")
        )
        for record_set in package["record_sets"]:
            year = record_set["period"]
            assert year in (workbook.current_year - 1, workbook.current_year)
            for measure in record_set["measures"]:
                header = workbook.header_at(measure["column"])
                assert header == _squash(measure["expected_column_header"])
                assert (_squash(PREVIOUS) in header) == (
                    year == workbook.current_year - 1
                ), (package_id, record_set["record_set_id"], measure["measure_id"])


def test_every_fact_is_its_published_cell(built, levels_2026, workbooks):
    """Each fact of both packages is the cell under its measure's printed header.

    The cell's row is found by the fact's own geography code, not by the packages'
    coordinates, and every measure of every record set gives all 296 authorities.
    """
    _, facts_2025 = built
    for package_id, facts in ((LEVELS_2025, facts_2025), (LEVELS_2026, levels_2026)):
        package = yaml.safe_load(
            (
                ROOT
                / "packages"
                / SOURCE_PACKAGE_ALIASES[package_id]
                / "source_package.yaml"
            ).read_text(encoding="utf-8")
        )
        headers = {}
        for record_set in package["record_sets"]:
            for measure in record_set["measures"]:
                key = (record_set["period"], measure["concept"])
                headers[key] = measure["expected_column_header"]
        workbook = workbooks[package_id]
        read = Counter()
        for fact in facts:
            header = headers[(fact.period.value, fact.measure.concept)]
            cell = workbook.column(header)[fact.geography.id]
            assert fact.value == cell, fact.source_record_id
            read[header] += 1
        assert read == {header: AUTHORITIES for header in headers.values()}


def test_line_17_is_the_published_cell(built, workbooks):
    _, facts = built
    line_17 = workbooks[LEVELS_2025].column(LINE_17)
    assert {fact.geography.id for fact in facts} == set(line_17.index)
    for fact in facts:
        assert fact.value == line_17[fact.geography.id], fact.source_record_id
        assert fact.value > 0


def test_line_17_is_line_8_plus_the_major_precepts(workbooks):
    """As line 17's header says, in both workbooks, for each authority."""
    for workbook in workbooks.values():
        parts = workbook.column(f"{LINES[INCLUDING]} {CURRENT}").copy()
        for header in MAJOR_PRECEPTS:
            parts += workbook.column(header)
        gap = (workbook.column(LINE_17) - parts).abs()
        assert gap.max() <= 1e-6


def test_line_7_is_after_the_collection_rate(workbooks):
    """Line 7 = line 4 x line 5 + line 6, in both workbooks, for both printed years.

    Line 4 is the tax base after the council tax reduction scheme, line 5 the estimated
    collection rate and line 6 the contributions in lieu of class O exempt dwellings.
    Line 5 has four decimals, so the product is exact to line 4 x 0.00005; lines 6 and
    7 are printed to two decimals.
    """
    for workbook in workbooks.values():
        for year in (CURRENT, PREVIOUS):
            base = workbook.column(f"{LINES[BEFORE_COLLECTION]} {year}")
            rate = workbook.column(f"{COLLECTION_RATE} {year}")
            class_o = workbook.column(f"{CLASS_O} {year}")
            line_7 = workbook.column(f"{LINES[TAX_BASE]} {year}")
            assert ((rate > 0.9) & (rate <= 1)).all()
            assert ((rate * 1e4 - (rate * 1e4).round()).abs() <= 1e-6).all()
            gap = (base * rate + class_o - line_7).abs()
            assert (gap <= base * 0.00005 + 0.01).all(), gap.idxmax()


def test_band_d_times_line_7_is_the_council_tax_requirement(workbooks):
    """Line 1 = line 8 x line 7, in both workbooks, for both printed years.

    So Band D times line 7 is what the authorities set council tax to raise, after the
    collection rate, not the collectable debit.
    """
    for workbook in workbooks.values():
        for year in (CURRENT, PREVIOUS):
            band_d = workbook.column(f"{LINES[INCLUDING]} {year}")
            line_7 = workbook.column(f"{LINES[TAX_BASE]} {year}")
            requirement = workbook.column(f"{REQUIREMENT} {year}")
            gap = (band_d * line_7 / requirement - 1).abs()
            assert gap.max() <= 1e-4, gap.idxmax()


def test_2026_27_previous_year_columns_restate_the_2025_26_table(
    workbooks, levels_2026
):
    """Lines 4 and 7 to 9 for 2025-26 are ported once, from the 2026-27 table.

    That table prints them as its previous year, and they equal the 2025-26 table's
    current-year columns in every row.
    """
    current = workbooks[LEVELS_2025]
    found = Counter()
    for fact in levels_2026:
        if fact.period.value != 2025:
            continue
        published = current.column(f"{LINES[fact.measure.concept]} {CURRENT}")
        assert fact.value == published[fact.geography.id], fact.source_record_id
        found[fact.measure.concept] += 1
    assert found == {concept: AUTHORITIES for concept in LINES}


def test_one_selection_gives_each_authority_one_value_per_line(built, levels_2026):
    """Under the fy2025 spec id, the two packages give the 2025-26 levels once each."""
    _, facts = built
    selected = [
        fact
        for fact in [*facts, *levels_2026]
        if fact.layout.record_set_spec_id == SPEC_2025
    ]
    keys = Counter((fact.measure.concept, fact.geography.id) for fact in selected)
    assert set(keys.values()) == {1}
    assert Counter(concept for concept, _ in keys) == {
        BEFORE_COLLECTION: AUTHORITIES,
        TAX_BASE: AUTHORITIES,
        INCLUDING: AUTHORITIES,
        EXCLUDING: AUTHORITIES,
        AREA_BAND_D: AUTHORITIES,
    }
    area = Counter(
        (fact.period.value, fact.geography.id)
        for fact in [*facts, *levels_2026]
        if fact.measure.concept == AREA_BAND_D
    )
    assert set(area.values()) == {1}
    assert Counter(year for year, _ in area) == {2025: AUTHORITIES, 2026: AUTHORITIES}


# ---------------------------------------------------------------- semantics


def test_periods_entities_and_evidence_travel_with_the_facts(built):
    _, facts = built
    for fact in facts:
        assert (fact.period.type, fact.period.value) == ("fiscal_year", 2025)
        assert fact.period_coverage.start_date == "2025-04-01"
        assert fact.period_coverage.end_date == "2026-03-31"
        assert fact.period_coverage.basis == "fiscal"
        assert fact.period_coverage.source_period_label == "2025-26"
        assert fact.provenance_class == "administrative"
        assert fact.assertion == "observation"
        assert fact.domain == "council_tax"
        assert (fact.entity.name, fact.entity.role) == (
            "dwelling",
            "chargeable_dwelling",
        )
        assert fact.layout.table_record_kind == "total"
        assert fact.layout.record_set_spec_id == SPEC_2025
        assert fact.filters == {}
        assert (fact.measure.concept, fact.measure.source_concept) == (
            AREA_BAND_D,
            AREA_BAND_D,
        )
        assert (fact.measure.unit, fact.aggregation.method) == ("gbp", "mean")
        assert fact.measure.concept_authority == "mhclg"
        assert fact.measure.concept_relation == "source_label"
        notes = fact.measure.concept_evidence_notes
        assert "column AL" in notes and ", 2025-26." in notes
        assert "lines 16 and 17 for the current year only" in notes


def test_codes_and_names_are_those_of_the_2026_27_package(built, levels_2026):
    _, facts = built
    names = defaultdict(set)
    for fact in levels_2026:
        names[fact.geography.id].add(
            (fact.geography.name, fact.geography.level, fact.geography.vintage)
        )
    assert all(len(spellings) == 1 for spellings in names.values())
    assert {fact.geography.id for fact in facts} == set(names)
    for fact in facts:
        assert {
            (fact.geography.name, fact.geography.level, fact.geography.vintage)
        } == names[fact.geography.id]
    printed = {fact.geography.name: fact.geography.id for fact in facts}
    assert (printed["Barnsley"], printed["Sheffield"]) == ("E08000038", "E08000039")
