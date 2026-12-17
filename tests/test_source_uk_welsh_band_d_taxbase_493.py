"""Welsh band D and council tax base by billing authority for PolicyEngine/chronicle#493.

Checks the two packages scripts/build_uk_493_packages.py writes from pinned StatsWales
CSV exports: the composition of average band D council tax by billing authority, for
every year StatsWales publishes, and the CT1 council tax base for tax-setting purposes
(line E5) with the band D equivalent dwellings it is built from (line E1), 2023-24 to
2026-27. Values are re-read from the pinned CSVs with the csv module, and each fact's
CSV row is found from the fact's own concept, year and area, not from the package's
coordinates.
"""

from __future__ import annotations

import csv
import hashlib
import re
import runpy
from collections import Counter, defaultdict
from pathlib import Path

import pytest
import yaml
from pypdf import PdfReader

from chronicle.bundle import UK_BUNDLE_SOURCES
from chronicle.consumer_contract import (
    build_semantic_fact_key,
    validate_consumer_fact_contract,
)
from chronicle.core import validate_facts
from chronicle.geography_names import canonical_geography_name
from chronicle.source_package import (
    SOURCE_PACKAGE_ALIASES,
    load_source_package,
    validate_source_package,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "db/data/welshgov"
COMPOSITION = "welshgov-band-d-council-tax-composition-1993-94-to-2026-27"
TAXBASE = "welshgov-council-tax-base-2023-24-to-2026-27"
LEVELS_2026 = "welshgov-council-tax-levels-2026-27"
PACKAGES = {
    COMPOSITION: ("welshgov/band_d_council_tax_composition_1993_94_to_2026_27", 2970),
    TAXBASE: ("welshgov/council_tax_base_2023_24_to_2026_27", 184),
}
COMPOSITION_CSV = (
    DATA
    / "band_d_council_tax_composition_1993_94_to_2026_27"
    / "statswales_band_d_council_tax_composition_by_billing_authority.csv"
)
CT1_CSV = (
    DATA
    / "council_tax_dwellings_2023_24_to_2026_27"
    / "statswales_council_tax_dwellings_by_authority_and_band.csv"
)
RELEASE_2024_PDF = (
    DATA / "council_tax_levels_2024_25" / "council-tax-levels-april-2024-march-2025-482.pdf"
)

WALES = "W92000004"
WALES_ROW = "Total Unitary Authorities"
AVERAGE, COUNTY, COMMUNITY, POLICE, REDUCTION, BASE, BAND_D_EQUIVALENTS = (
    "welshgov.council_tax.average_band_d",
    "welshgov.council_tax.county_council_element",
    "welshgov.council_tax.community_council_element",
    "welshgov.council_tax.police_authority_element",
    "welshgov.council_tax.reorganisation_reduction_scheme_element",
    "welshgov.council_tax.council_tax_base",
    "welshgov.council_tax.band_d_equivalents_after_discounts",
)
# Each concept's StatsWales 'Row' value.
ROWS = {
    AVERAGE: "Total CT for billing authority area",
    COUNTY: "County council CT (exc. community councils)",
    COMMUNITY: "Community council CT",
    POLICE: "Police council tax within county area",
    REDUCTION: "CT Reduction scheme",
}
COUNTY_INC = "County council CT (inc. community councils)"
E5 = "E5 - Tax setting taxbase"
E1, E2, E3, E4 = (
    "E1 - Total band D equivalent dwellings",
    "E2 - Collection rate (percentage)",
    "E3 - E1x E2",
    "E4 - Class O exempt dwellings",
)
C4 = "C4 - Total discounted band D equivalent dwellings"
# Each tax base concept's CT1 line.
LINES = {BASE: E5, BAND_D_EQUIVALENTS: E1}
# Band D ratios; 'A-' is band A with the disability reduction.
BAND_RATIOS = {
    "A-": 5 / 9,
    "A": 6 / 9,
    "B": 7 / 9,
    "C": 8 / 9,
    "D": 1,
    "E": 11 / 9,
    "F": 13 / 9,
    "G": 15 / 9,
    "H": 18 / 9,
    "I": 21 / 9,
}
TAXBASE_YEARS = ("2023-24", "2024-25", "2025-26", "2026-27")


@pytest.fixture(scope="module")
def built():
    facts = {}
    for package_id in PACKAGES:
        package = load_source_package(package_id)
        facts[package_id] = (package, package.build_facts(2026))
    return facts


@pytest.fixture(scope="module")
def levels_2026():
    return load_source_package(LEVELS_2026).build_facts(2026)


@pytest.fixture(scope="module")
def composition_csv() -> dict[tuple[str, str, str], float]:
    """{(StatsWales row, year label, authority): £ per band D}."""
    with COMPOSITION_CSV.open(encoding="utf-8-sig", newline="") as handle:
        return {
            (row["Row"], row["Year"], row["Authority"]): float(row["Data values"])
            for row in csv.DictReader(handle)
            if row["Data description"] == "£ per band D"
        }


@pytest.fixture(scope="module")
def ct1_csv() -> dict[tuple[str, str, str], float]:
    """{(CT1 row, year label, authority): value} for the band 'Total' rows."""
    with CT1_CSV.open(encoding="utf-8-sig", newline="") as handle:
        return {
            (row["Row"], row["Year"], row["Authority"]): float(row["Data values"])
            for row in csv.DictReader(handle)
            if row["Band"] == "Total"
        }


@pytest.fixture(scope="module")
def ct1_bands() -> dict[tuple[str, str, str, str], float]:
    """{(CT1 line code, year label, band, authority): value}, 2023-24 to 2026-27."""
    with CT1_CSV.open(encoding="utf-8-sig", newline="") as handle:
        return {
            (
                row["Row"].split(" - ")[0],
                row["Year"],
                row["Band"],
                row["Authority"],
            ): float(row["Data values"])
            for row in csv.DictReader(handle)
            if row["Band"] in BAND_RATIOS and row["Year"] in TAXBASE_YEARS
        }


def _label(opening: int) -> str:
    return f"{opening}-{(opening + 1) % 100:02d}"


def _area(fact) -> str:
    """The CSV's authority name for a fact's geography."""
    if fact.geography.id == WALES:
        return WALES_ROW
    return canonical_geography_name(fact.geography.id)


def _values(facts) -> dict[tuple[str, int, str], float]:
    """{(concept, opening year, geography id): value}."""
    values = {}
    for fact in facts:
        key = (fact.measure.concept, fact.period.value, fact.geography.id)
        assert key not in values, key
        values[key] = fact.value
    return values


# ---------------------------------------------------------------- registration


@pytest.mark.parametrize("package_id", PACKAGES)
def test_packages_validate_register_and_carry_no_anchors(built, package_id):
    package, facts = built[package_id]
    directory, count = PACKAGES[package_id]
    report = validate_source_package(package.package_path, year=2026)
    assert report.valid, report.to_dict()
    assert not report.warnings
    assert report.counts["source_record_count"] == len(facts) == count
    assert SOURCE_PACKAGE_ALIASES[package_id] == Path(directory)
    assert package_id in UK_BUNDLE_SOURCES
    text = (package.package_path / "source_package.yaml").read_text(encoding="utf-8")
    assert not re.search(r"(:|^\s*-)\s+[&*][A-Za-z_][\w-]*\s*$", text, re.M)
    assert validate_facts(facts).valid
    keys = Counter(build_semantic_fact_key(fact) for fact in facts)
    assert max(keys.values()) == 1
    assert len(package.build_facts(2023)) == count


def test_generator_reproduces_the_committed_packages():
    generator = runpy.run_path(str(ROOT / "scripts/build_uk_493_packages.py"))
    assert set(generator["BUILDERS"]) == {directory for directory, _ in PACKAGES.values()}
    for directory, build in generator["BUILDERS"].items():
        committed = ROOT / "packages" / directory / "source_package.yaml"
        assert build() == committed.read_text(encoding="utf-8"), directory


def test_manifests_pin_the_bytes_both_packages_read():
    composition = yaml.safe_load(
        (COMPOSITION_CSV.parent / "manifest.yaml").read_text(encoding="utf-8")
    )
    assert composition["package_id"] == COMPOSITION
    assert composition["registration_kind"] == "source_facts"
    assert "chronicle#493" in composition["provenance_notes"]
    ct1 = yaml.safe_load((CT1_CSV.parent / "manifest.yaml").read_text(encoding="utf-8"))
    # The tax base package reads the CT1 export that the dwellings package pins.
    assert ct1["package_id"] == "welshgov-council-tax-dwellings-2023-24-to-2026-27"
    pins = {
        COMPOSITION_CSV: (
            composition,
            "b6ea9848bd0fdf4a6310b62a62d614fd4c325b8f8d2e83a4d89eb85886ce552e",
        ),
        CT1_CSV: (
            ct1,
            "fbef9c20c243b0cffe55f1c110bfc8433f71b6fc3599166060a2c4382ad9f081",
        ),
    }
    for path, (manifest, sha256) in pins.items():
        ((_, entry),) = manifest["files"].items()
        assert entry["filename"] == path.name
        assert entry["sha256"] == sha256
        content = path.read_bytes()
        assert hashlib.sha256(content).hexdigest() == sha256
        assert len(content) == entry["size_bytes"]
        assert entry["source_url"].startswith("https://api.stats.gov.wales/v1/")
        assert entry["storage"]["r2"]["key"].endswith(f"/{sha256}/{path.name}")


@pytest.mark.parametrize("package_id", PACKAGES)
def test_consumer_contract_is_valid(built, package_id):
    _, facts = built[package_id]
    report = validate_consumer_fact_contract(facts)
    assert report.valid, report.errors[:3]
    assert all(fact.source.raw_r2_uri for fact in facts)


# ---------------------------------------------------------------- published cells


def test_composition_facts_are_the_published_cells(built, composition_csv):
    _, facts = built[COMPOSITION]
    found = Counter()
    for fact in facts:
        key = (ROWS[fact.measure.concept], _label(fact.period.value), _area(fact))
        assert composition_csv[key] == fact.value, fact.source_record_id
        found[fact.measure.concept] += 1
    # 1993-94 to 1995-96 print Wales alone; the reduction row is 1996-97 to 2000-01.
    assert found == {
        AVERAGE: 3 + 31 * 23,
        COUNTY: 31 * 23,
        COMMUNITY: 31 * 23,
        POLICE: 31 * 23,
        REDUCTION: 5 * 23,
    }
    ported = {(ROWS[f.measure.concept], _label(f.period.value), _area(f)) for f in facts}
    unported_rows = {row for (row, _, _) in composition_csv} - set(ROWS.values())
    assert unported_rows == {COUNTY_INC}
    # Every '£ per band D' cell of the five rows is ported.
    assert ported == {key for key in composition_csv if key[0] != COUNTY_INC}


def test_tax_base_facts_are_the_published_cells(built, ct1_csv):
    _, facts = built[TAXBASE]
    for fact in facts:
        label, area = _label(fact.period.value), _area(fact)
        line = LINES[fact.measure.concept]
        assert ct1_csv[(line, label, area)] == fact.value, fact.source_record_id
        # E5 = E3 + E4, E3 = E1 x E2 (E2 printed to two decimals) and E1 = C4: both
        # carry the long-term empty and second homes adjustment (discounts and
        # premiums), and E1 is before the collection rate and class O.
        e1, e2 = ct1_csv[(E1, label, area)], ct1_csv[(E2, label, area)]
        e4 = ct1_csv.get((E4, label, area), 0.0)
        e3, e5 = ct1_csv[(E3, label, area)], ct1_csv[(E5, label, area)]
        assert abs(e3 + e4 - e5) <= 0.011
        assert abs(e3 - e1 * e2 / 100) <= e1 * 0.005 / 100 + 0.011
        assert abs(e1 - ct1_csv[(C4, label, area)]) <= 0.011
    assert Counter((fact.measure.concept, fact.period.value) for fact in facts) == {
        (concept, year): 23 for concept in LINES for year in (2023, 2024, 2025, 2026)
    }


def test_no_ct1_line_deducts_the_council_tax_reduction_scheme(built, ct1_bands):
    """From the chargeable dwellings to E5, the CT1 lines close with dwellings,
    disability reductions, discounts, premiums, the collection rate and class O only."""
    with CT1_CSV.open(encoding="utf-8-sig", newline="") as handle:
        lines = {row["Row"] for row in csv.DictReader(handle)}
    unwanted = re.compile(r"reduction scheme|support", re.I)
    assert not [line for line in lines if unwanted.search(line)]

    def band(code, label, band_name, area):
        # StatsWales prints no 'A-' cell for some B lines: none counts as zero.
        return ct1_bands.get((code, label, band_name, area), 0.0)

    _, facts = built[TAXBASE]
    checked = Counter()
    for fact in facts:
        if fact.measure.concept != BAND_D_EQUIVALENTS:
            continue
        label, area = _label(fact.period.value), _area(fact)
        c4 = sum(ratio * band("C2", label, b, area) for b, ratio in BAND_RATIOS.items())
        assert abs(c4 - fact.value) <= 0.07, (label, area)
        checked["C4 from C2"] += 1
        for b in BAND_RATIOS:
            assert band("B4", label, b, area) == band("A3", label, b, area)
            built_c2 = (
                band("B4", label, b, area)
                - 0.25 * band("B2a", label, b, area)
                - 0.5 * band("B2b", label, b, area)
                - band("B5", label, b, area)
                - band("B6", label, b, area)
                + band("B7", label, b, area)
            )
            assert abs(built_c2 - band("C2", label, b, area)) <= 0.001, (label, b, area)
            checked["C2 from the B lines"] += 1
    assert checked == {"C4 from C2": 4 * 23, "C2 from the B lines": 4 * 23 * 10}


# ---------------------------------------------------------------- parity


def test_elements_add_to_the_average_band_d(built, composition_csv):
    _, facts = built[COMPOSITION]
    values = _values(facts)
    # The unported 'inc. community councils' row is the county plus community element.
    inc = {key: value for key, value in composition_csv.items() if key[0] == COUNTY_INC}
    assert len(inc) == 31 * 23
    for (_, label, area), value in inc.items():
        exc = composition_csv[(ROWS[COUNTY], label, area)]
        community = composition_csv[(ROWS[COMMUNITY], label, area)]
        assert abs(exc + community - value) <= 0.01, (label, area)
    checked = 0
    for (concept, year, area), total in values.items():
        if concept != AVERAGE or year < 1996:
            continue
        parts = sum(values[(c, year, area)] for c in (COUNTY, COMMUNITY, POLICE))
        reduction = values.get((REDUCTION, year, area), 0)
        assert (REDUCTION, year, area) in values or year > 2000
        assert abs(parts + reduction - total) <= 0.01, (year, area)
        checked += 1
    assert checked == 31 * 23
    # Without the reduction row, 1996-97's elements overshoot the average band D.
    gwynedd = "W06000002"
    parts = sum(values[(c, 1996, gwynedd)] for c in (COUNTY, COMMUNITY, POLICE))
    assert parts - values[(AVERAGE, 1996, gwynedd)] > 40


def test_2026_27_rows_agree_with_the_release_package(built, levels_2026):
    _, facts = built[COMPOSITION]
    ours = _values(facts)
    release = {
        (fact.measure.concept, fact.period.value, fact.geography.id): fact
        for fact in levels_2026
        if fact.measure.concept in (AVERAGE, COUNTY, COMMUNITY, POLICE)
    }
    assert len(release) == 4 * 22
    for key, fact in release.items():
        assert abs(ours[key] - fact.value) <= 1e-6, key
    # The same quantities under the same concepts: the bundle reports the shared keys.
    shared = {build_semantic_fact_key(fact) for fact in release.values()} & {
        build_semantic_fact_key(fact) for fact in facts
    }
    assert len(shared) == 4 * 22


def test_tax_base_adds_up_and_gives_the_published_council_tax_income(
    built, levels_2026
):
    _, base_facts = built[TAXBASE]
    _, composition_facts = built[COMPOSITION]
    values = _values(base_facts)
    band_d = _values(composition_facts)
    # E1, like E5, adds over the authorities to the Wales row.
    for concept in LINES:
        sums = defaultdict(float)
        for (c, year, area), value in values.items():
            if c == concept and area != WALES:
                sums[year] += value
        assert len(sums) == 4
        for year, total in sums.items():
            assert abs(total - values[(concept, year, WALES)]) <= 0.5, (concept, year)
    base = {key: value for key, value in values.items() if key[0] == BASE}
    sums = defaultdict(float)
    for (_, year, area), value in base.items():
        if area != WALES:
            sums[year] += value
    for year, total in sums.items():
        # Wales's band D and its elements are the tax-base-weighted means of the
        # authorities'.
        for concept in (AVERAGE, COUNTY, COMMUNITY, POLICE):
            weighted = sum(
                value * band_d[(concept, year, area)]
                for (_, y, area), value in base.items()
                if y == year and area != WALES
            )
            assert abs(weighted / total - band_d[(concept, year, WALES)]) <= 0.01
    incomes = {
        fact.geography.id: fact.value
        for fact in levels_2026
        if fact.measure.concept == "welshgov.council_tax.council_tax_income"
    }
    assert len(incomes) == 22
    for area, income in incomes.items():
        county = band_d[(COUNTY, 2026, area)] + band_d[(COMMUNITY, 2026, area)]
        assert abs(base[(BASE, 2026, area)] * county / income - 1) <= 1e-5, area


def test_tax_base_gives_the_2024_25_release_council_tax_income(built):
    """Table 3 of the 2024-25 release prints council tax income to £0.1m."""
    _, base_facts = built[TAXBASE]
    _, composition_facts = built[COMPOSITION]
    base = _values(base_facts)
    band_d = _values(composition_facts)
    base = {key: value for key, value in base.items() if key[0] == BASE}
    text = PdfReader(RELEASE_2024_PDF).pages[5].extract_text()
    assert "Table 3:  Budget requirement and council tax income" in text
    printed = {}
    for line in text.splitlines():
        match = re.fullmatch(
            r"([A-Z][A-Za-z ]+?) ([\d,.]+) ([\d,.]+) (-?[\d.]+) (-?[\d.]+) ([\d,.]+) (\d+)\s*",
            line,
        )
        if match:
            printed[match.group(1)] = float(match.group(6).replace(",", ""))
    codes = {
        canonical_geography_name(area): area
        for (_, _, area) in base
        if area != WALES
    }
    assert set(codes) <= set(printed)
    for name, area in codes.items():
        county = band_d[(COUNTY, 2024, area)] + band_d[(COMMUNITY, 2024, area)]
        income = base[(BASE, 2024, area)] * county / 1e6
        assert abs(income - printed[name]) <= 0.05, name


# ---------------------------------------------------------------- semantics


@pytest.mark.parametrize("package_id", PACKAGES)
def test_periods_entities_and_evidence_travel_with_the_facts(built, package_id):
    _, facts = built[package_id]
    for fact in facts:
        year = fact.period.value
        assert fact.period.type == "fiscal_year"
        assert fact.period_coverage.basis == "fiscal"
        assert fact.period_coverage.source_period_label == _label(year)
        assert fact.period_coverage.start_date == f"{year}-04-01"
        assert fact.provenance_class == "administrative"
        assert fact.assertion == "observation"
        assert fact.domain == "council_tax"
        assert (fact.entity.name, fact.entity.role) == ("dwelling", "chargeable_dwelling")
        assert fact.layout.table_record_kind == "total"
        assert fact.filters == {}
        assert fact.measure.concept_authority == "welshgov"
        assert fact.measure.concept_relation == "source_label"
        notes = fact.measure.concept_evidence_notes
        assert f", {_label(year)}." in notes
        if package_id == TAXBASE:
            assert (fact.measure.unit, fact.aggregation.method) == ("count", "sum")
            assert f"row '{LINES[fact.measure.concept]}'" in notes
            assert "E3 + E4" in notes
            assert "No CT1 line deducts council tax reduction scheme" in notes
            if fact.measure.concept == BAND_D_EQUIVALENTS:
                assert "before the authority's collection rate (E2)" in notes
        else:
            assert (fact.measure.unit, fact.aggregation.method) == ("gbp", "mean")
            assert f"row '{ROWS[fact.measure.concept]}'" in notes
            if fact.measure.concept == REDUCTION:
                assert 1996 <= year <= 2000
                assert "SI 1996/309" in notes
                assert "not the council tax reduction scheme" in notes
            if year < 1996:
                assert (fact.measure.concept, fact.geography.id) == (AVERAGE, WALES)


@pytest.mark.parametrize("package_id", PACKAGES)
def test_register_codes_and_one_name_per_area(built, package_id):
    _, facts = built[package_id]
    names = defaultdict(set)
    for fact in facts:
        names[fact.geography.id].add(fact.geography.name)
        assert fact.geography.name == canonical_geography_name(fact.geography.id)
        if fact.geography.id == WALES:
            assert fact.geography.level == "country"
        else:
            assert fact.geography.level == "local_authority"
            assert fact.geography.vintage == "lad_2023"
    assert all(len(spellings) == 1 for spellings in names.values()), names
    assert sum(code.startswith("W06") for code in names) == 22
    assert WALES in names
