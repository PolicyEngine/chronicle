"""NY DTF Personal Income Tax Filers, Summary Dataset 2, tax year 2024.

``ny-dtf-pit-summary-dataset-2`` reads the 2024 Full-Year Resident rows of New
York State and its 62 counties, the five New York City boroughs among them, at
each of DTF's 16 "NY Adjusted Gross Income Range (Fed.Col)" values, from the
data.ny.gov CSV export of dataset f3t7-zvbx (PolicyEngine/microcosm#1995).

The tests read the CSV with the standard library, so the values they check do
not depend on Chronicle's parsers.
"""

from __future__ import annotations

import csv
import hashlib
import io
from pathlib import Path

import pytest
import yaml
from openpyxl.utils import column_index_from_string

from chronicle.core import validate_facts
from chronicle.source_package import (
    SOURCE_PACKAGE_ALIASES,
    load_source_package,
    validate_source_package,
)
from chronicle.sources.cells import validate_source_cells
from chronicle.suite import build_source_suite

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "ny-dtf-pit-summary-dataset-2"
PACKAGE_DIR = REPO_ROOT / "packages" / "ny_dtf" / "pit_summary_dataset_2"
RAW_DIR = REPO_ROOT / "db" / "data" / "ny_dtf" / "pit_summary_dataset_2"
CSV_PATH = RAW_DIR / "pit_summary_dataset_2_f3t7-zvbx.csv"
CSV_SHA256 = "bdf50d2c1325b953fb7c188488d51c68cbc9224563781e7fc4572135c61373bc"
CSV_SIZE = 7_087_075
CSV_URL = "https://data.ny.gov/api/views/f3t7-zvbx/rows.csv?accessType=DOWNLOAD"
# The export's other row order, and the id both orders share once their lines are
# sorted bytewise (LC_ALL=C sort).
CSV_OTHER_ORDER_SHA256 = (
    "1c001d4237d3294a9a6f05fa3c8dcc730352fa374f25ea60db08017fc58487b7"
)
CSV_SORTED_LINES_SHA256 = (
    "b68f3b414ec842eed11c39ce31e08e8ccd97a47aad98dfc28e6aba20a3379c6e"
)
# DTF's attachments to the dataset page, kept as manifest entries with no facts:
# key -> (filename, data.ny.gov asset id, sha256, size in bytes)
PDFS = {
    "data_dictionary": (
        "DTF_PersonalIncomeTaxFilersSummaryDataset2_DataDictionary.pdf",
        "1a9f521e-07d6-4797-85f0-9cfe5ab3b7ea",
        "1c9bd5024278ef74ad927c01594c0c24041b725f94e500c9d9412921d60228c6",
        183_165,
    ),
    "overview": (
        "DTF_PersonalIncomeTaxFilers_Overview.pdf",
        "fa69e5ee-c3a7-451f-abf1-88e55721e5ef",
        "b80085798314783c9f904485abcabfef6f2371a6e0c6128fb959dd5732acc210",
        296_415,
    ),
}
YEAR = 2024

RESIDENCY = "Full-Year Resident"
RANGE = "NY Adjusted Gross Income Range (Fed.Col)"
# measure_id -> (column letter, CSV header)
MEASURES = {
    "return_count": ("I", "Number of Returns"),
    "federal_adjusted_gross_income": ("AG", "Federal Adjusted Gross Income"),
    "federal_amount_of_ny_adjusted_gross_income": (
        "J",
        "Federal Amount of NY Adjusted Gross Income",
    ),
    "taxable_income": ("Q", "Taxable Income"),
}
# measure_id -> (unit, aggregation, source_column_id); each measure's concept is
# ny_dtf.<source_column_id> and its source concept ny_dtf.<CSV header>.
MEASURE_SEMANTICS = {
    "return_count": ("count", "sum", "number_of_returns"),
    "federal_adjusted_gross_income": ("usd", "sum", "federal_adjusted_gross_income"),
    "federal_amount_of_ny_adjusted_gross_income": (
        "usd",
        "sum",
        "federal_amount_of_ny_adjusted_gross_income",
    ),
    "taxable_income": ("usd", "sum", "taxable_income"),
}
DICTIONARY_CITATION = (
    "DTF, Personal Income Tax Filers, Summary Dataset 2, Data Dictionary (8/18), "
    "attached to https://data.ny.gov/d/f3t7-zvbx: "
)
# DTF's range labels in its "Sort on Income Range" order, padding included.
RANGES = (
    "Under $1",
    "$        1 - 4,999",
    "$    5,000 - 9,999",
    "$   10,000 - 19,999",
    "$   20,000 - 29,999",
    "$   30,000 - 39,999",
    "$   40,000 - 49,999",
    "$   50,000 - 59,999",
    "$   60,000 - 74,999",
    "$   75,000 - 99,999",
    "$  100,000 - 199,999",
    "$  200,000 - 249,999",
    "$  250,000 - 499,999",
    "$  500,000 - 999,999",
    "$1,000,000 and Over",
    "All Income Ranges",
)
BOROUGHS = {
    "New York City - Bronx": "36005",
    "New York City - Kings": "36047",
    "New York City - Manhattan": "36061",
    "New York City - Queens": "36081",
    "New York City - Richmond": "36085",
}
# Census county FIPS codes for New York's other 57 counties, independent of the
# package; DTF's Place of Residence and County columns both carry these names.
COUNTIES = {
    "Albany": "36001", "Allegany": "36003", "Broome": "36007",
    "Cattaraugus": "36009", "Cayuga": "36011", "Chautauqua": "36013",
    "Chemung": "36015", "Chenango": "36017", "Clinton": "36019",
    "Columbia": "36021", "Cortland": "36023", "Delaware": "36025",
    "Dutchess": "36027", "Erie": "36029", "Essex": "36031", "Franklin": "36033",
    "Fulton": "36035", "Genesee": "36037", "Greene": "36039",
    "Hamilton": "36041", "Herkimer": "36043", "Jefferson": "36045",
    "Lewis": "36049", "Livingston": "36051", "Madison": "36053",
    "Monroe": "36055", "Montgomery": "36057", "Nassau": "36059",
    "Niagara": "36063", "Oneida": "36065", "Onondaga": "36067",
    "Ontario": "36069", "Orange": "36071", "Orleans": "36073",
    "Oswego": "36075", "Otsego": "36077", "Putnam": "36079",
    "Rensselaer": "36083", "Rockland": "36087", "St. Lawrence": "36089",
    "Saratoga": "36091", "Schenectady": "36093", "Schoharie": "36095",
    "Schuyler": "36097", "Seneca": "36099", "Steuben": "36101",
    "Suffolk": "36103", "Sullivan": "36105", "Tioga": "36107",
    "Tompkins": "36109", "Ulster": "36111", "Warren": "36113",
    "Washington": "36115", "Wayne": "36117", "Westchester": "36119",
    "Wyoming": "36121", "Yates": "36123",
}  # fmt: skip
STATE_PLACE = "All Places"
AGGREGATE_PLACES = (
    "All New York City",
    "All Counties Outside of New York City",
    "Other Places- NYS Resident",
)
# The 2024 Full-Year Resident place and range rows DTF blanks ("d/").
SUPPRESSED = {
    ("Hamilton", "$  200,000 - 249,999"),
    ("Hamilton", "$1,000,000 and Over"),
    ("Schuyler", "$  200,000 - 249,999"),
    ("Schuyler", "$1,000,000 and Over"),
}


def _geography_for(place: str) -> tuple[str, str]:
    if place == STATE_PLACE:
        return "state", "0400000US36"
    fips = BOROUGHS.get(place) or COUNTIES[place]
    return "county", f"0500000US{fips}"


def _csv_rows() -> list[dict[str, str]]:
    text = CSV_PATH.read_bytes().decode("utf-8")
    return list(csv.DictReader(io.StringIO(text)))


def _resident_rows() -> dict[tuple[str, str], dict[str, str]]:
    """The 2024 Full-Year Resident rows by (place, range)."""
    rows = {}
    for row in _csv_rows():
        if row["Tax Year"] == str(YEAR) and row["NYS Residency Status"] == RESIDENCY:
            key = (row["Place of Residence"], row[RANGE].strip())
            assert key not in rows, key
            rows[key] = row
    return rows


def _places() -> list[str]:
    return [STATE_PLACE, *BOROUGHS, *COUNTIES]


@pytest.fixture(scope="module")
def built():
    package = load_source_package(PACKAGE)
    rows = package.build_source_rows(YEAR)
    cells = package.build_source_cells(YEAR, source_rows=rows)
    facts = package.build_facts(YEAR, cells=cells, source_rows=rows)
    assert validate_source_cells(cells).valid
    assert validate_facts(facts).valid
    return facts


def _fact_index(facts) -> dict[tuple[str, str, str], object]:
    index = {}
    for fact in facts:
        key = (
            fact.layout.groupby_value_label,
            fact.filters["ny_adjusted_gross_income_range_fed_col"],
            fact.layout.measure_id,
        )
        assert key not in index, key
        index[key] = fact
    return index


def test_alias_points_at_the_package_directory():
    assert REPO_ROOT / "packages" / SOURCE_PACKAGE_ALIASES[PACKAGE] == PACKAGE_DIR


def test_manifest_registers_the_publisher_file():
    manifest = yaml.safe_load((RAW_DIR / "manifest.yaml").read_text())
    entry = manifest["files"][YEAR]

    assert set(manifest["files"]) == {YEAR, *PDFS}
    assert manifest["source_id"] == "ny_dtf"
    assert manifest["package_id"] == PACKAGE
    assert manifest["source_page"] == "https://data.ny.gov/d/f3t7-zvbx"
    assert hashlib.sha256(CSV_PATH.read_bytes()).hexdigest() == CSV_SHA256
    assert entry["filename"] == CSV_PATH.name
    assert entry["source_url"] == CSV_URL
    assert entry["sha256"] == CSV_SHA256
    assert entry["size_bytes"] == CSV_SIZE == CSV_PATH.stat().st_size
    key = f"raw/ny_dtf/{PACKAGE}/{YEAR}/{CSV_SHA256}/{CSV_PATH.name}"
    assert entry["storage"]["r2"]["bucket"] == "ledger-raw"
    assert entry["storage"]["r2"]["key"] == key
    assert entry["storage"]["r2"]["uri"] == f"r2://ledger-raw/{key}"
    assert entry["notes"] == "Last-Modified Thu, 17 Sep 2026 17:55:37 GMT."


@pytest.mark.parametrize("key", PDFS)
def test_manifest_pins_dtfs_attachments(key):
    """The dictionary and overview the measures' notes quote are pinned by sha256,
    so a replaced attachment is detectable; they emit no facts."""
    filename, asset, sha256, size = PDFS[key]
    entry = yaml.safe_load((RAW_DIR / "manifest.yaml").read_text())["files"][key]
    path = RAW_DIR / filename

    assert entry["filename"] == filename
    assert entry["source_url"] == (
        f"https://data.ny.gov/api/views/f3t7-zvbx/files/{asset}"
        f"?download=true&filename={filename}"
    )
    assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"] == sha256
    assert path.stat().st_size == entry["size_bytes"] == size
    assert path.read_bytes().startswith(b"%PDF-")
    assert "Not a fact artifact." in entry["notes"]
    r2_key = f"raw/ny_dtf/{PACKAGE}/{key}/{sha256}/{filename}"
    assert entry["storage"]["r2"]["key"] == r2_key
    assert entry["storage"]["r2"]["uri"] == f"r2://ledger-raw/{r2_key}"


def test_both_export_row_orders_share_an_order_free_id():
    """Sorting the committed file's lines bytewise gives the id the manifest
    records for both row orders the export returns."""
    data = CSV_PATH.read_bytes()
    assert data.endswith(b"\n")
    lines = sorted(line + b"\n" for line in data[:-1].split(b"\n"))
    sorted_sha = hashlib.sha256(b"".join(lines)).hexdigest()
    notes = yaml.safe_load((RAW_DIR / "manifest.yaml").read_text())["notes"]

    assert sorted_sha == CSV_SORTED_LINES_SHA256
    assert CSV_SORTED_LINES_SHA256 in notes
    assert CSV_OTHER_ORDER_SHA256 in notes
    assert CSV_SHA256 in notes


def test_csv_holds_ten_tax_years_with_the_2024_resident_grid():
    rows = _csv_rows()
    resident = _resident_rows()
    places = {place for place, _range in resident}

    assert len(rows) == 21_439
    assert sorted({row["Tax Year"] for row in rows}) == [
        str(year) for year in range(2015, 2025)
    ]
    assert places == {*_places(), *AGGREGATE_PLACES}
    assert len(resident) == len(places) * len(RANGES) == 66 * 16
    assert {range_ for _place, range_ in resident} == set(RANGES)
    for place in BOROUGHS:
        assert resident[(place, RANGES[0])]["County"] == place.removeprefix(
            "New York City - "
        )
    for place in COUNTIES:
        assert resident[(place, RANGES[0])]["County"] == place
    assert resident[(STATE_PLACE, RANGES[0])]["State"] == "New York"


def test_facts_are_their_publisher_cells(built):
    resident = _resident_rows()
    seen = set()

    for fact in built:
        place = fact.layout.groupby_value_label
        range_ = fact.filters["ny_adjusted_gross_income_range_fed_col"]
        row = resident[(place, range_)]
        _column, header = MEASURES[fact.layout.measure_id]
        assert fact.value == int(row[header]), fact.source_record_id
        unit, aggregation, source_column_id = MEASURE_SEMANTICS[fact.layout.measure_id]
        assert fact.measure.unit == unit, fact.source_record_id
        assert fact.aggregation.method == aggregation, fact.source_record_id
        assert fact.measure.concept == f"ny_dtf.{source_column_id}"
        assert fact.measure.source_concept == f"ny_dtf.{header}"
        level, geography_id = _geography_for(place)
        assert (fact.geography.level, fact.geography.id) == (level, geography_id)
        assert fact.geography.name == (
            row["State"] if level == "state" else row["County"]
        )
        assert fact.geography.vintage == "2024"
        assert fact.period.type == "tax_year"
        assert fact.period.value == YEAR
        assert fact.filters == {
            "nys_residency_status": RESIDENCY,
            "ny_adjusted_gross_income_range_fed_col": row[RANGE].strip(),
        }
        assert {(c.variable, c.operator, c.value) for c in fact.constraints} == {
            ("nys_residency_status", "==", row["NYS Residency Status"]),
            ("ny_adjusted_gross_income_range_fed_col", "==", row[RANGE].strip()),
        }
        assert fact.entity.name == "tax_unit"
        assert fact.provenance_class == "administrative"
        assert fact.layout.table_record_kind == "total"
        assert len(fact.source_row_keys) == 1
        assert fact.source.source_sha256 == CSV_SHA256
        assert fact.source.vintage == "tax_year_2024"
        seen.add((place, range_, fact.layout.measure_id))

    expected = {
        (place, range_, measure_id)
        for place in _places()
        for range_ in RANGES
        for measure_id in MEASURES
        if (place, range_) not in SUPPRESSED
    }
    assert seen == expected
    assert len(built) == (63 * 16 - len(SUPPRESSED)) * len(MEASURES) == 4_016


def test_known_2024_millionaire_cells(built):
    """Full-year residents, "$1,000,000 and Over", as DTF publishes them."""
    index = _fact_index(built)
    top = "$1,000,000 and Over"

    def value(place: str, measure_id: str) -> int:
        return index[(place, top, measure_id)].value

    assert value("New York City - Manhattan", "return_count") == 31_568
    assert (
        value("New York City - Manhattan", "federal_adjusted_gross_income")
        == 156_059_174_534
    )
    assert value("New York City - Kings", "return_count") == 7_292
    assert (
        value("New York City - Kings", "federal_adjusted_gross_income")
        == 19_930_096_666
    )
    assert (
        value("New York City - Kings", "federal_amount_of_ny_adjusted_gross_income")
        == 20_820_638_152
    )
    assert value("New York City - Queens", "return_count") == 1_644
    assert (
        value("New York City - Queens", "federal_adjusted_gross_income")
        == 3_389_835_400
    )
    assert value("New York City - Bronx", "return_count") == 294
    assert (
        value("New York City - Bronx", "federal_adjusted_gross_income") == 749_978_746
    )
    assert value("New York City - Richmond", "return_count") == 524
    assert (
        value("New York City - Richmond", "federal_adjusted_gross_income")
        == 1_122_567_701
    )


@pytest.mark.parametrize("range_", RANGES)
def test_boroughs_add_up_to_the_all_new_york_city_row(built, range_):
    """DTF's "All New York City" row, which the package does not read, equals
    the sum of the five borough facts for every range and measure."""
    index = _fact_index(built)
    nyc = _resident_rows()[("All New York City", range_)]

    for measure_id, (_column, header) in MEASURES.items():
        boroughs = sum(index[(place, range_, measure_id)].value for place in BOROUGHS)
        assert boroughs == int(nyc[header]), (range_, measure_id)
    if range_ == "$1,000,000 and Over":
        assert int(nyc["Number of Returns"]) == 41_322
        assert int(nyc["Federal Amount of NY Adjusted Gross Income"]) == (
            189_661_071_619
        )
        assert int(nyc["Taxable Income"]) == 185_940_603_836


def test_state_ranges_add_up_to_all_income_ranges():
    resident = _resident_rows()
    for _column, header in MEASURES.values():
        parts = sum(int(resident[(STATE_PLACE, r)][header]) for r in RANGES[:-1])
        assert parts == int(resident[(STATE_PLACE, RANGES[-1])][header]), header


@pytest.mark.parametrize("range_", RANGES)
def test_all_places_is_new_york_city_counties_outside_and_other_places(range_):
    """DTF's three aggregate places add up to its All Places (state) row, so the
    rest of the state is the state row less the five boroughs: the counties
    outside New York City plus 'Other Places- NYS Resident'."""
    resident = _resident_rows()
    for _column, header in MEASURES.values():
        parts = sum(
            int(resident[(place, range_)][header]) for place in AGGREGATE_PLACES
        )
        assert parts == int(resident[(STATE_PLACE, range_)][header]), header
        boroughs = sum(int(resident[(place, range_)][header]) for place in BOROUGHS)
        assert boroughs == int(resident[("All New York City", range_)][header])


@pytest.mark.parametrize("range_", RANGES)
def test_other_counties_fall_short_of_counties_outside_by_suppressed_cells(
    built, range_
):
    """The 57 county facts outside New York City add up to DTF's 'All Counties
    Outside of New York City' row, except in the two ranges where DTF blanks
    Hamilton and Schuyler: there they fall short, by cells DTF does not show."""
    index = _fact_index(built)
    outside = _resident_rows()[("All Counties Outside of New York City", range_)]
    suppressed = {place for place, r in SUPPRESSED if r == range_}

    for measure_id, (_column, header) in MEASURES.items():
        counties = sum(
            index[(place, range_, measure_id)].value
            for place in COUNTIES
            if place not in suppressed
        )
        if suppressed:
            assert counties < int(outside[header]), (range_, measure_id)
        else:
            assert counties == int(outside[header]), (range_, measure_id)


def test_other_places_holds_millionaire_returns_outside_any_county():
    """At $1,000,000 and over, 'Other Places- NYS Resident' (returns DTF could
    not place in a county) holds 75 returns, which no county fact includes."""
    row = _resident_rows()[("Other Places- NYS Resident", "$1,000,000 and Over")]
    assert int(row["Number of Returns"]) == 75
    assert int(row["Federal Adjusted Gross Income"]) == 491_461_485


def test_2019_has_no_hamilton_millionaire_row():
    """2019's one missing row: Hamilton's full-year residents at $1,000,000 and
    over are absent, not blanked, so a 2019 row list must leave it out."""
    rows = _csv_rows()

    def keys(year: int) -> set[tuple[str, str, str]]:
        return {
            (row["NYS Residency Status"], row["Place of Residence"], row[RANGE].strip())
            for row in rows
            if row["Tax Year"] == str(year)
        }

    assert keys(2024) - keys(2019) == {(RESIDENCY, "Hamilton", "$1,000,000 and Over")}
    assert keys(2019) <= keys(2024)


def test_suppressed_rows_are_blank_in_the_csv_and_emit_no_fact(built):
    resident = _resident_rows()
    blank = {
        key
        for key, row in resident.items()
        if key[0] not in AGGREGATE_PLACES and not row["Number of Returns"].strip()
    }
    index = _fact_index(built)

    assert blank == SUPPRESSED
    for place, range_ in SUPPRESSED:
        row = resident[(place, range_)]
        assert "d/" in row["Notes"]
        assert all(not row[header].strip() for _column, header in MEASURES.values())
        assert not any((place, range_, m) in index for m in MEASURES)
    for place in (STATE_PLACE, *BOROUGHS):
        for range_ in RANGES:
            assert not resident[(place, range_)]["Notes"].strip()


def test_aggregates_and_nonresidents_emit_no_fact(built):
    labels = {fact.layout.groupby_value_label for fact in built}
    assert labels == set(_places())
    assert not labels & set(AGGREGATE_PLACES)
    assert {fact.filters["nys_residency_status"] for fact in built} == {RESIDENCY}
    assert {fact.geography.level for fact in built} == {"state", "county"}


def test_selected_rows_and_record_sets_line_up():
    package = yaml.safe_load(
        (PACKAGE_DIR / "source_package.yaml").read_text(encoding="utf-8")
    )
    header = list(_csv_rows()[0])
    selected = package["artifact"]["selected_rows"]
    record_sets = package["record_sets"]

    assert [
        rs["shared_filters"]["ny_adjusted_gross_income_range_fed_col"]
        for rs in record_sets
    ] == list(RANGES)
    rows = [row for rs in record_sets for row in rs["rows"]]
    assert [row["row_number"] for row in rows] == list(range(2, 2 + len(selected)))
    for record_set in record_sets:
        range_ = record_set["shared_filters"]["ny_adjusted_gross_income_range_fed_col"]
        for row in record_set["rows"]:
            criteria = selected[row["row_number"] - 2]
            assert criteria == {
                "Tax Year": "{year}",
                "NYS Residency Status": RESIDENCY,
                "Place of Residence": row["expected_row_header"],
                RANGE: range_,
            }
            assert row["expected_row_header_column"] == "C"
            assert row["label"] == row["expected_row_header"]
            guards = {
                guard["column"]: guard["expected_value"] for guard in row["guard_cells"]
            }
            assert guards["G"] == range_
            assert guards["B"] == RESIDENCY
        for measure in record_set["measures"]:
            column, csv_header = MEASURES[measure["measure_id"]]
            assert measure["column"] == column
            assert header[column_index_from_string(column) - 1] == csv_header
            assert measure["expected_column_header"] == csv_header
            unit, aggregation, source_column_id = MEASURE_SEMANTICS[
                measure["measure_id"]
            ]
            assert measure["unit"] == unit
            assert measure["aggregation"] == aggregation
            assert measure["source_column_id"] == source_column_id
            assert measure["concept"] == f"ny_dtf.{source_column_id}"
            assert measure["source_concept"] == f"ny_dtf.{csv_header}"
            assert measure["concept_relation"] == "source_label"
            assert measure["concept_authority"] == "ny_dtf"
            assert measure["concept_evidence_notes"].startswith(
                f"{DICTIONARY_CITATION}'{csv_header}' is "
            )


@pytest.mark.parametrize("year", [2023, 2025])
def test_other_build_years_have_no_artifact(year):
    """Only tax year 2024 is registered: no build year relabels the file's
    other years, and the 2023 bundle skips the package."""
    with pytest.raises(ValueError, match=f"No source artifact for year {year}"):
        load_source_package(PACKAGE).build_source_rows(year)


def test_validate_source_package_reports_counts():
    report = validate_source_package(PACKAGE, year=YEAR)

    assert report.valid
    assert report.counts == {
        "record_set_count": 16,
        "row_count": 1_004,
        "measure_count": 64,
        "source_record_count": 4_016,
        "source_region_count": 16,
    }


def test_source_suite_passes_agent_acceptance(tmp_path):
    suite = build_source_suite(PACKAGE, tmp_path / PACKAGE, year=YEAR)

    assert suite.agent_acceptance.valid
    assert suite.agent_acceptance.counts["row_semantic_error_count"] == 0
