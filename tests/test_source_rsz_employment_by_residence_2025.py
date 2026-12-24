"""Independent checks of RSZ sheet T6: employed workers by district of residence.

The regional and national sums and the four-quarter averages below are test
arithmetic. They are not facts: the package holds single T6 cells only.
"""

from collections import Counter
import csv
import hashlib
import importlib.util
import json
from pathlib import Path

from openpyxl import load_workbook
import pytest
import yaml

from chronicle.consumer_contract import validate_consumer_fact_contract
from chronicle.core import validate_facts
from chronicle.source_package import load_source_package, validate_source_package

ALIAS = "rsz-employment-by-residence-2025"
ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "packages/rsz/employment_by_residence_2025"
DATA = ROOT / "db/data/rsz/employment_by_residence_2025"
WORKBOOK = (
    ROOT / "db/data/rsz/employment_daily_wage_class_2023_2026"
    "/rsz-arbeidsmarktanalyse-per-kwartaal-2024-2026.xlsx"
)
DISTRICT, REGION = "rsz.residence_district", "rsz.residence_region"
SEX, AGE = "rsz.sex", "rsz.age_class"
QUARTER_ENDS = {
    "2025-Q1": "2025-03-31",
    "2025-Q2": "2025-06-30",
    "2025-Q3": "2025-09-30",
    "2025-Q4": "2025-12-31",
}
OUTSIDE = {
    "not_locatable": "Niet-localiseerbaar / Non Localisable",
    "neighbouring_countries": "Buurlanden / Pays Limitrophes",
    "other_european_countries": "Overige Europese landen / Autres pays Européennes",
    "outside_europe": "Niet-Europese landen / Pays non-Européennes",
}
# Written out, so the builder's prefix rule is not its own check.
DISTRICTS = {
    "BE1": {"21000"},
    "BE2": set(
        "11000 12000 13000 23000 24000 31000 32000 33000 34000 35000 36000 37000 "
        "38000 41000 42000 43000 44000 45000 46000 71000 72000 73000".split()
    ),
    "BE3": set(
        "25000 51000 52000 53000 55000 56000 57000 58000 61000 62000 63000 64000 "
        "81000 82000 83000 84000 85000 91000 92000 93000".split()
    ),
}
OUTSIDE_CODES = {
    "00000": "not_locatable",
    "\\": "neighbouring_countries",
    "00008": "other_european_countries",
    "00009": "outside_europe",
}
AGES = {
    "-20", "20-24", "25-29", "30-34", "35-39", "40-44",
    "45-49", "50-54", "55-59", "60-64", "65-69", "70+",
}  # fmt: skip
MEN, WOMEN = "Man-Homme", "Vrouw-Femme"


@pytest.fixture(scope="module")
def facts():
    return load_source_package(ALIAS).build_facts(2025)


@pytest.fixture(scope="module")
def sheets():
    """T6 with formulas visible, and T6 and T17 with cached values."""
    result = {}
    for data_only in (False, True):
        book = load_workbook(WORKBOOK, read_only=True, data_only=data_only)
        try:
            for name, width in (("T6", 8), ("T17", 6))[: 1 + data_only]:
                result[name, data_only] = [
                    tuple(c.value for c in row)
                    for row in book[name].iter_rows(max_col=width)
                ]
        finally:
            book.close()
    return result


@pytest.fixture(scope="module")
def builder():
    spec = importlib.util.spec_from_file_location(
        "rsz_residence_builder", PACKAGE / "build_package.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def quarter_of(fact):
    return fact.period.value


def average(facts, **wanted):
    """Four-quarter average of the facts matching the given region and sex."""
    return (
        sum(
            f.value
            for f in facts
            if all(
                f.filters.get({"region": REGION, "sex": SEX}[k]) == v
                for k, v in wanted.items()
            )
        )
        / 4
    )


def test_build_script_returns_the_committed_bytes(builder):
    outputs = builder.build()
    assert set(outputs) == {
        DATA / "rsz_employment_by_residence_2025.csv",
        DATA / "manifest.yaml",
        PACKAGE / "source_package.yaml",
    }
    for path, content in outputs.items():
        assert path.read_bytes() == content, path
        assert b"\r" not in content


def test_manifest_hashes_and_licence():
    manifest = yaml.safe_load((DATA / "manifest.yaml").read_text(encoding="utf-8"))
    capture = manifest["source_capture_reference"]
    assert (DATA / capture["filename"]).resolve() == WORKBOOK
    assert hashlib.sha256(WORKBOOK.read_bytes()).hexdigest() == capture["sha256"]
    entry = manifest["files"][2025]
    data = (DATA / entry["filename"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == entry["sha256"]
    assert len(data) == entry["size_bytes"]
    assert manifest["license"] == "CC BY 4.0"


def test_package_and_contract(facts):
    report = validate_source_package(ALIAS, year=2025)
    assert report.valid and not report.warnings, report.to_dict()
    assert validate_facts(facts).valid
    assert validate_consumer_fact_contract(facts).valid


def test_each_fact_declares_the_same_measure(facts):
    for f in facts:
        assert (f.entity.name, f.entity.role) == ("person", "employee")
        assert f.measure.concept == f.measure.source_concept == "rsz.employed_workers"
        assert f.measure.unit == "count"
        assert f.aggregation.method == "sum"
        assert f.assertion == "observation"
        assert (f.geography.level, f.geography.id) == ("country", "BE")
        assert f.period.type == "quarter"
        assert (
            f.period_coverage.start_date
            == f.period_coverage.end_date
            == QUARTER_ENDS[quarter_of(f)]
        )


def test_every_typed_2025_cell_is_one_fact(facts, sheets):
    expected = {}
    youngest = set()
    for typed, cached in zip(sheets["T6", False], sheets["T6", True], strict=True):
        if not (isinstance(typed[0], int) and typed[0] // 10 == 2025):
            continue
        assert type(typed[7]) is int and typed[7] == cached[7]
        if str(typed[5]) == "-20":
            youngest.add((typed[0], type(typed[5])))
        code = str(typed[1])
        district = OUTSIDE_CODES.get(code) or f"nis_{code}"
        key = f"2025-Q{typed[0] % 10}", district, typed[4], str(typed[5])
        assert key not in expected
        expected[key] = typed[7]
    # The youngest class is a number in three quarters and text in the fourth.
    assert youngest == {(20251, int), (20252, int), (20253, int), (20254, str)}
    actual = {
        (quarter_of(f), f.filters[DISTRICT], f.filters[SEX], f.filters[AGE]): f.value
        for f in facts
    }
    assert len(facts) == len(actual) == 4 * 1128
    assert actual == expected
    assert Counter(quarter_of(f) for f in facts) == dict.fromkeys(QUARTER_ENDS, 1128)


def test_each_locator_names_the_cell_it_was_read_from(sheets):
    path = DATA / "rsz_employment_by_residence_2025.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    seen = set()
    for row in rows:
        cell = json.loads(row["source_locator"])["cell"]
        assert cell[0] == "H"
        printed = sheets["T6", False][int(cell[1:]) - 1]
        quarter = f"2025Q{printed[0] % 10}"
        assert (quarter, printed[4], str(printed[5]), printed[7]) == (
            row["quarter"],
            row[SEX],
            row[AGE],
            int(row["employed_workers"]),
        )
        code = str(printed[1])
        assert row[DISTRICT] == (OUTSIDE_CODES.get(code) or f"nis_{code}")
        seen.add(cell)
    assert len(seen) == len(rows) == 4 * 1128


def test_a_careless_prefix_filter_counts_belgian_districts_only(facts):
    """Every nis_ value is a district with a region, and no other value is."""
    for f in facts:
        assert f.filters[DISTRICT].startswith("nis_") == (REGION in f.filters)


def test_subtotals_are_formulas_and_equal_the_facts(facts, sheets):
    totals = Counter()
    for f in facts:
        totals[quarter_of(f)] += f.value
    seen = {}
    for typed, cached in zip(sheets["T6", False], sheets["T6", True], strict=True):
        if str(typed[0]).startswith("Totaal 2025"):
            assert typed[7].startswith("=SUBTOTAL(9,")
            seen[f"2025-Q{typed[0][-1]}"] = cached[7]
    assert seen == totals
    assert totals["2025-Q1"] == 4_133_126


def test_districts_regions_and_labels(facts):
    region_of = {f"nis_{d}": r for r, districts in DISTRICTS.items() for d in districts}
    assert len(region_of) == 43
    assert {f.filters[DISTRICT] for f in facts} == region_of.keys() | OUTSIDE.keys()
    assert {f.filters[AGE] for f in facts} == AGES
    assert {f.filters[SEX] for f in facts} == {MEN, WOMEN}
    names = {
        "BE1": "Brussels Capital Region",
        "BE2": "Flemish Region",
        "BE3": "Walloon Region",
    }
    for f in facts:
        district = f.filters[DISTRICT]
        assert f.layout.groupby_value_id == district
        assert f.filters.get(REGION) == region_of.get(district)
        constraints = {c.variable: c.value for c in f.constraints}
        assert constraints == dict(f.filters)
        if district in OUTSIDE:
            assert f.layout.groupby_value_label == OUTSIDE[district]
        else:
            region = region_of[district]
            assert f.dimension_value_labels[REGION] == {region: names[region]}
    label = {f.filters[DISTRICT]: f.layout.groupby_value_label for f in facts}
    assert label["nis_25000"] == "Nijvel / Nivelles"
    # Each residence, the four outside Belgium included, has all 24 cells a quarter.
    assert set(
        Counter((quarter_of(f), f.filters[DISTRICT]) for f in facts).values()
    ) == {24}


def test_owner_figures(facts):
    residents = [f for f in facts if REGION in f.filters]
    # The owner typed 4,023,741, the whole-number rounding of 4,023,740.5.
    assert average(residents) == 4_023_740.5
    assert average(residents, region="BE1") == 353_558.00
    assert average(residents, region="BE1", sex=MEN) == 176_680.75
    assert average(residents, region="BE1", sex=WOMEN) == 176_877.25
    assert average(residents, region="BE2") == 2_486_419.75
    assert average(residents, region="BE2", sex=MEN) == 1_241_553.00
    assert average(residents, region="BE2", sex=WOMEN) == 1_244_866.75
    under_20 = Counter()
    for f in facts:
        if f.filters[AGE] == "-20":
            under_20[quarter_of(f)] += f.value
    assert under_20 == {
        "2025-Q1": 31_673,
        "2025-Q2": 29_403,
        "2025-Q3": 31_808,
        "2025-Q4": 34_324,
    }


def test_quarters_equal_sheet_t17_by_age_and_sex(facts, sheets):
    t6, t17 = Counter(), Counter()
    for f in facts:
        t6[quarter_of(f), f.filters[AGE], f.filters[SEX]] += f.value
    for row in sheets["T17", True]:
        if isinstance(row[0], int) and row[0] // 10 == 2025:
            t17[f"2025-Q{row[0] % 10}", str(row[2]), row[3]] += row[5]
    assert len(t6) == 4 * 12 * 2
    assert t6 == t17
