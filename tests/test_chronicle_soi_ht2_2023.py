"""IRS SOI Historic Table 2 TY2023 national, state broad and state EITC packages.

Each package mirrors its TY2022 twin and reads ``23in55cmcsv.csv``. That file
inserts two columns at DP (N07262/A07262/N07265/A07265 replace N07260/A07260),
so every column from DP on sits two places right of its TY2022 position. Every
measure therefore names its CSV variable and guards its header. The national
package also reads the two education credits, which its TY2022 twin doesn't.

These tests read the publisher CSV with the standard library, so the values
they check do not depend on Chronicle's own row parser.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pytest
import yaml
from openpyxl.utils import column_index_from_string, get_column_letter

from chronicle.core import validate_facts
from chronicle.source_package import SOURCE_PACKAGE_ALIASES, load_source_package
from chronicle.sources.cells import build_source_cell_key, validate_source_cells
from chronicle.sources.rows import validate_source_rows
from chronicle.suite import build_source_suite

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "db" / "data" / "irs_soi" / "historic_table_2"
CSV_2022 = RAW_DIR / "22in55cmcsv.csv"
CSV_2023 = RAW_DIR / "23in55cmcsv.csv"
CSV_SHA256 = "d1f7c8901fcefb2c46f5dd14f22715b7c8513794ce7b9ea6a6a947f1c548668f"
PACKAGES_ROOT = REPO_ROOT / "packages"

# TY2023 package -> (TY2022 twin, fact count)
PACKAGES = {
    "soi-historic-table-2-2023": ("soi-historic-table-2", 693),
    "soi-historic-table-2-state-broad-2023": (
        "soi-historic-table-2-state-broad-2022",
        3213,
    ),
    "soi-historic-table-2-state-eitc-2023": (
        "soi-historic-table-2-state-eitc-2022",
        510,
    ),
}
NATIONAL = "soi-historic-table-2-2023"
BROAD = "soi-historic-table-2-state-broad-2023"
EITC = "soi-historic-table-2-state-eitc-2023"
STUB_BY_INCOME_RANGE = {
    "all": 0, "under_1": 1, "1_to_10k": 2, "10k_to_25k": 3, "25k_to_50k": 4,
    "50k_to_75k": 5, "75k_to_100k": 6, "100k_to_200k": 7, "200k_to_500k": 8,
    "500k_to_1m": 9, "1m_plus": 10,
}  # fmt: skip
# Census state FIPS codes (50 states and DC), independent of the packages.
STATE_BY_FIPS = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO",
    "09": "CT", "10": "DE", "11": "DC", "12": "FL", "13": "GA", "15": "HI",
    "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
    "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN",
    "28": "MS", "29": "MO", "30": "MT", "31": "NE", "32": "NV", "33": "NH",
    "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
    "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD",
    "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA",
    "54": "WV", "55": "WI", "56": "WY",
}  # fmt: skip
# measure_id -> (IRS variable, concept, label), as the TY2023 congressional
# district package declares them.
EDUCATION_CREDITS = {
    "nonrefundable_education_credit_returns": (
        "N07230",
        "irs_soi.returns_with_nonrefundable_education_credit",
        "Returns with nonrefundable education credit",
    ),
    "nonrefundable_education_credit_amount": (
        "A07230",
        "irs_soi.nonrefundable_education_credit",
        "Nonrefundable education credit",
    ),
    "refundable_education_credit_returns": (
        "N10960",
        "irs_soi.returns_with_refundable_education_credit",
        "Returns with refundable education credit",
    ),
    "refundable_education_credit_amount": (
        "A10960",
        "irs_soi.refundable_education_credit",
        "Refundable education credit",
    ),
}
# The CSV variable each measure must read, from the IRS documentation guide
# for the TY2023 state data (23incmdocguide.doc; its TY2022 guide agrees).
# This is the semantic check: the per-cell test only proves each fact equals
# the variable its package names.
DOCUMENTED_VARIABLE = {
    "return_count": "N1",
    "tax_filer_individual_count": "N2",
    "adjusted_gross_income": "A00100",
    "income_tax_before_credits_returns": "N05800",
    "income_tax_before_credits_amount": "A05800",
    "premium_tax_credit_returns": "N85770",
    "premium_tax_credit_amount": "A85770",
    "eitc_claims": "N59660",
    "eitc_amount": "A59660",
    "real_estate_taxes_claims": "N18500",
    "real_estate_taxes_amount": "A18500",
    "limited_state_local_taxes_returns": "N18460",
    "limited_state_local_taxes_amount": "A18460",
    "total_income_returns": "N02650",
    "total_income_amount": "A02650",
    "wages_salaries_returns": "N00200",
    "wages_salaries_amount": "A00200",
    "taxable_interest_returns": "N00300",
    "taxable_interest_amount": "A00300",
    "tax_exempt_interest_returns": "N00400",
    "tax_exempt_interest_amount": "A00400",
    "ordinary_dividends_returns": "N00600",
    "ordinary_dividends_amount": "A00600",
    "qualified_dividends_returns": "N00650",
    "qualified_dividends_amount": "A00650",
    "schedule_c_income_returns": "N00900",
    "schedule_c_income_amount": "A00900",
    "net_capital_gains_returns": "N01000",
    "net_capital_gains_amount": "A01000",
    "taxable_ira_distributions_returns": "N01400",
    "taxable_ira_distributions_amount": "A01400",
    "taxable_pension_income_returns": "N01700",
    "taxable_pension_income_amount": "A01700",
    "unemployment_compensation_returns": "N02300",
    "unemployment_compensation_amount": "A02300",
    "taxable_social_security_returns": "N02500",
    "taxable_social_security_amount": "A02500",
    "partnership_scorp_income_returns": "N26270",
    "partnership_scorp_income_amount": "A26270",
    "itemized_deductions_returns": "N04470",
    "itemized_deductions_amount": "A04470",
    "medical_dental_expense_returns": "N17000",
    "medical_dental_expense_amount": "A17000",
    "taxable_income_returns": "N04800",
    "taxable_income_amount": "A04800",
    "income_tax_liability_returns": "N06500",
    "income_tax_liability_amount": "A06500",
    "net_investment_income_tax_returns": "N85300",
    "net_investment_income_tax_amount": "A85300",
    "qbi_claims": "N04475",
    "qbi_amount": "A04475",
    "rental_royalty_income_returns": "N25870",
    "rental_royalty_income_amount": "A25870",
    "ctc_claims": "N07225",
    "ctc_amount": "A07225",
    "actc_claims": "N11070",
    "actc_amount": "A11070",
    "taxable_state_local_income_tax_refunds_returns": "N00700",
    "taxable_state_local_income_tax_refunds_amount": "A00700",
    "taxes_paid_deduction_returns": "N18300",
    "taxes_paid_deduction_amount": "A18300",
    "mortgage_interest_paid_returns": "N19300",
    "mortgage_interest_paid_amount": "A19300",
    "charitable_returns": "N19700",
    "charitable_amount": "A19700",
    **{
        measure_id: variable
        for measure_id, (variable, _, _) in EDUCATION_CREDITS.items()
    },
    "eitc_no_children_claims": "N59661",
    "eitc_no_children_amount": "A59661",
    "eitc_one_child_claims": "N59662",
    "eitc_one_child_amount": "A59662",
    "eitc_two_children_claims": "N59663",
    "eitc_two_children_amount": "A59663",
    "eitc_three_or_more_children_claims": "N59664",
    "eitc_three_or_more_children_amount": "A59664",
}
# The publisher rounds return counts to tens, so a sum of n count cells can
# miss its published total by up to 5n.
ROUNDING_PER_COUNT_CELL = 5


def _header(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return next(csv.reader(handle))


def _publisher_rows() -> dict[tuple[str, int], dict[str, int]]:
    with CSV_2023.open(newline="", encoding="utf-8-sig") as handle:
        return {
            (row["STATE"], int(row["AGI_STUB"])): {
                key: int(value.replace(",", ""))
                for key, value in row.items()
                if key not in {"STATE", "AGI_STUB"}
            }
            for row in csv.DictReader(handle)
        }


def _package_yaml(package_id: str) -> dict:
    path = PACKAGES_ROOT / SOURCE_PACKAGE_ALIASES[package_id] / "source_package.yaml"
    return yaml.safe_load(path.read_text())


def _build(package_id: str, year: int):
    package = load_source_package(package_id)
    rows = package.build_source_rows(year)
    cells = package.build_source_cells(year, source_rows=rows)
    facts = package.build_facts(year, cells=cells, source_rows=rows)
    return rows, cells, facts


@pytest.fixture(scope="module")
def national():
    return _build(NATIONAL, 2023)


@pytest.fixture(scope="module")
def built(national):
    facts_by_package = {}
    for package_id in PACKAGES:
        rows, cells, facts = (
            national if package_id == NATIONAL else _build(package_id, 2023)
        )
        assert validate_source_rows(rows).valid
        assert validate_source_cells(cells).valid
        assert validate_facts(facts).valid
        facts_by_package[package_id] = facts
    return facts_by_package


def _state(fact) -> str:
    if fact.geography.level == "country":
        assert fact.geography.id == "0100000US"
        return "US"
    assert fact.geography.level == "state"
    return STATE_BY_FIPS[fact.geography.id.removeprefix("0400000US")]


def _stub(fact) -> int:
    return STUB_BY_INCOME_RANGE[fact.filters.get("income_range", "all")]


def _scale(fact) -> int:
    return 1000 if fact.measure.unit == "usd" else 1


def test_manifest_registers_the_publisher_file():
    manifest = yaml.safe_load((RAW_DIR / "manifest.yaml").read_text())
    entry = manifest["files"][2023]

    assert hashlib.sha256(CSV_2023.read_bytes()).hexdigest() == CSV_SHA256
    assert entry["filename"] == "23in55cmcsv.csv"
    assert entry["source_url"] == "https://www.irs.gov/pub/irs-soi/23in55cmcsv.csv"
    assert entry["sha256"] == CSV_SHA256
    assert entry["size_bytes"] == CSV_2023.stat().st_size == 757_078


def test_packages_emit_their_fact_counts_and_published_totals(built):
    for package_id, (_, count) in PACKAGES.items():
        assert len(built[package_id]) == count, package_id

    by_id = {fact.source_record_id: fact for fact in built[NATIONAL]}
    prefix = "irs_soi.ty2023.historic_table_2.us.all"
    # The same totals appear in the TY2023 United States workbook 23in54us.xlsx
    # (rows 9, 26 and 138-139), a separate publisher file.
    assert by_id[f"{prefix}.return_count"].value == 159_949_000
    assert by_id[f"{prefix}.adjusted_gross_income"].value == 15_234_086_106_000
    assert by_id[f"{prefix}.eitc_claims"].value == 23_923_110
    assert by_id[f"{prefix}.eitc_amount"].value == 65_006_308_000
    # The qualified business income deduction (N04475/A04475), not the
    # self-employment health insurance deduction (N03270/A03270).
    assert by_id[f"{prefix}.qbi_claims"].value == 26_391_030
    assert by_id[f"{prefix}.qbi_amount"].value == 213_733_168_000
    # Schedule A line 14 (N19700/A19700), the column pair the state package
    # reads under the same ids.
    assert by_id[f"{prefix}.charitable_returns"].value == 11_562_200
    assert by_id[f"{prefix}.charitable_amount"].value == 210_916_402_000


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_each_fact_is_exactly_one_publisher_cell(built, package_id):
    """Invariant: value == the named CSV cell x scale, one source row per fact,
    with the fact's geography, stub and variable naming that cell."""
    publisher = _publisher_rows()
    seen = set()
    for fact in built[package_id]:
        state, stub = _state(fact), _stub(fact)
        variable = fact.layout.source_column_id
        assert fact.value == publisher[(state, stub)][variable] * _scale(fact), (
            fact.source_record_id
        )
        assert len(fact.source_row_keys) == 1, fact.source_record_id
        assert fact.source_record_id.startswith("irs_soi.ty2023.historic_table_2.")
        assert fact.period.type == "tax_year"
        assert fact.period.value == 2023
        assert fact.source.source_sha256 == CSV_SHA256
        assert fact.source.vintage == "tax_year_2023"
        if fact.measure.legal_vintage is not None:
            assert fact.measure.legal_vintage == "tax_year_2023"
        seen.add((state, stub, variable))
    assert len(seen) == len(built[package_id])


def test_education_credits_cite_the_us_cells_and_headers(national):
    _, cells, facts = national
    by_key = {build_source_cell_key(cell): cell for cell in cells}
    header = _header(CSV_2023)
    publisher = _publisher_rows()
    credits = {
        (fact.layout.measure_id, _stub(fact)): fact
        for fact in facts
        if fact.layout.measure_id in EDUCATION_CREDITS
    }
    assert len(credits) == 44
    for measure_id, (field, concept, label) in EDUCATION_CREDITS.items():
        column = get_column_letter(header.index(field) + 1)
        unit, scale = ("count", 1) if field.startswith("N") else ("usd", 1000)
        for stub in range(11):
            fact = credits[measure_id, stub]
            raw = publisher["US", stub][field]
            cited = {
                by_key[key].address: by_key[key].raw_value
                for key in fact.source_cell_keys
            }
            assert cited == {f"{column}1": field, f"{column}{stub + 2}": raw}
            assert fact.layout.source_column_id == field
            assert fact.measure.concept == concept
            assert fact.layout.measure_label == label
            assert fact.measure.unit == unit
            assert fact.value == raw * scale


def test_education_credits_share_the_district_files_declarations():
    """The district package drops these US totals because Historic Table 2 gives
    them under the same semantic key (chronicle#449, rule 1). So each measure
    must keep the district package's concept, label, unit and scale."""
    district = yaml.load(
        (
            PACKAGES_ROOT / "irs_soi/congressional_district_2023/source_package.yaml"
        ).read_text(),
        Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader),
    )
    prefix = "irs_soi.ty2023.congressional_district_2023.all_returns"
    measures = {
        record_set["record_set_id"]: {
            measure["measure_id"]: measure for measure in record_set["measures"]
        }
        for record_set in district["record_sets"]
        if record_set["record_set_id"] in (prefix, f"{prefix}_us_total")
    }
    (national_set,) = load_source_package(NATIONAL).record_sets
    placed_here = ("column", "ordinal")
    for measure in national_set.payload["measures"]:
        measure_id = measure["measure_id"]
        if measure_id not in EDUCATION_CREDITS:
            continue
        assert {k: v for k, v in measure.items() if k not in placed_here} == {
            k: v
            for k, v in measures[prefix][measure_id].items()
            if k not in placed_here
        }
    assert not EDUCATION_CREDITS.keys() & measures[f"{prefix}_us_total"].keys()


@pytest.mark.parametrize(
    "field", [variable for variable, _, _ in EDUCATION_CREDITS.values()]
)
def test_education_credit_guard_rejects_a_shifted_column(national, field):
    rows, cells, _ = national
    package = load_source_package(NATIONAL)
    header = _header(CSV_2023)
    index = header.index(field)
    measures = package.record_sets[0].payload["measures"]
    measure = next(m for m in measures if m["source_column_id"] == field)
    measure["column"] = get_column_letter(index + 2)
    error = f"expected column header '{field}', got '{header[index + 1]}'"
    with pytest.raises(ValueError, match=error):
        package.build_facts(2023, source_rows=rows, cells=cells)


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_every_measure_column_heads_its_variable(package_id):
    header = _header(CSV_2023)
    spec = _package_yaml(package_id)
    text = (
        PACKAGES_ROOT / SOURCE_PACKAGE_ALIASES[package_id] / "source_package.yaml"
    ).read_text()

    assert "{year}" not in text
    assert "2022" not in text
    for record_set in spec["record_sets"]:
        for measure in record_set["measures"]:
            variable = measure["source_column_id"]
            assert header[column_index_from_string(measure["column"]) - 1] == variable
            assert measure["expected_column_header_row"] == 1
            assert measure["expected_column_header"] == variable


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_every_measure_reads_its_documented_variable(package_id):
    for record_set in _package_yaml(package_id)["record_sets"]:
        for measure in record_set["measures"]:
            assert (
                measure["source_column_id"]
                == DOCUMENTED_VARIABLE[measure["measure_id"]]
            ), (package_id, measure["measure_id"])


def test_documented_variables_cover_exactly_the_packaged_measures():
    measure_ids = {
        measure["measure_id"]
        for package_id in PACKAGES
        for record_set in _package_yaml(package_id)["record_sets"]
        for measure in record_set["measures"]
    }
    assert measure_ids == set(DOCUMENTED_VARIABLE)


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_packages_mirror_their_2022_twins(package_id):
    """Differential: with year labels removed and each column replaced by the
    variable it heads in its own year's file, the TY2023 declarations equal the
    TY2022 ones, apart from the new guards and national education credits."""
    twin_id = PACKAGES[package_id][0]
    headers = {2022: _header(CSV_2022), 2023: _header(CSV_2023)}

    def normalised(spec: dict, year: int) -> dict:
        spec = json.loads(json.dumps(spec))
        for key in ("package_id", "label"):
            spec.pop(key)
        for key in ("vintage", "extracted_at", "artifact_year"):
            spec["artifact"].pop(key)
        for record_set in spec["record_sets"]:
            for key in ("record_set_id", "source_record_id_prefix", "period"):
                assert str(year) in str(record_set.pop(key))
            if package_id == NATIONAL and year == 2023:
                record_set["measures"] = [
                    m
                    for m in record_set["measures"]
                    if m["measure_id"] not in EDUCATION_CREDITS
                ]
            for measure in record_set["measures"]:
                # The 2023 education credits occupy ordinals 57 through 60.
                if package_id == NATIONAL and measure["measure_id"] in {
                    "net_investment_income_tax_returns",
                    "net_investment_income_tax_amount",
                }:
                    first = 57 if year == 2022 else 61
                    assert measure["ordinal"] == first + measure["measure_id"].endswith(
                        "_amount"
                    )
                    measure["ordinal"] -= first - 57
                column = measure.pop("column")
                variable = headers[year][column_index_from_string(column) - 1]
                measure["variable"] = variable
                measure.pop("legal_vintage", None)
                for key in (
                    "source_column_id",
                    "expected_cell_type",
                    "expected_column_header_row",
                    "expected_column_header",
                ):
                    measure.pop(key, None)
        return spec

    assert normalised(_package_yaml(package_id), 2023) == normalised(
        _package_yaml(twin_id), 2022
    )


@pytest.mark.parametrize("build_year", [2022, 2024])
def test_building_at_another_year_does_not_relabel_the_2023_file(built, build_year):
    """The artifact is pinned and every label is literal, so any build year
    yields the same TY2023 facts."""
    for package_id in PACKAGES:
        _, _, other = _build(package_id, build_year)
        assert sorted((f.source_record_id, f.value, f.period.value) for f in other) == (
            sorted(
                (f.source_record_id, f.value, f.period.value) for f in built[package_id]
            )
        )


def _gap_ok(fact_total: int, published: int, cells: int, unit: str) -> bool:
    if unit == "usd":
        return fact_total == published
    return abs(fact_total - published) <= ROUNDING_PER_COUNT_CELL * cells


def test_national_agi_bands_add_up_to_the_all_returns_row(national):
    """Invariant: per measure, the ten AGI bands sum to the all-returns fact:
    dollars exactly, rounded counts within their rounding."""
    by_measure: dict[str, dict[str, object]] = {}
    _, _, facts = national
    for fact in facts:
        entry = by_measure.setdefault(fact.layout.measure_id, {"bands": 0})
        if _stub(fact) == 0:
            entry["total"] = fact
        else:
            entry["bands"] += fact.value
    assert len(by_measure) == 63
    for measure_id, entry in by_measure.items():
        total = entry["total"]
        assert _gap_ok(entry["bands"], total.value, 11, total.measure.unit), measure_id


def test_state_totals_add_up_to_the_national_total(built):
    """Invariant: for every measure of the state broad and state EITC
    packages, the 50 states and DC plus the file's two non-state rows (OA, PR)
    sum to the national all-returns fact, or, for a measure the national
    package does not carry, to the file's US row."""
    publisher = _publisher_rows()
    national = {
        fact.layout.source_column_id: fact
        for fact in built[NATIONAL]
        if _stub(fact) == 0
    }
    for package_id in (BROAD, EITC):
        sums: dict[str, int] = {}
        states: dict[str, set[str]] = {}
        units: dict[str, str] = {}
        for fact in built[package_id]:
            variable = fact.layout.source_column_id
            sums[variable] = sums.get(variable, 0) + fact.value
            states.setdefault(variable, set()).add(_state(fact))
            units[variable] = fact.measure.unit
        assert set(sums) & set(national), package_id
        for variable, state_sum in sums.items():
            assert len(states[variable]) == 51
            unit = units[variable]
            scale = 1000 if unit == "usd" else 1
            other = sum(publisher[(row, 0)][variable] * scale for row in ("OA", "PR"))
            if variable in national:
                published = national[variable].value
            else:
                published = publisher[("US", 0)][variable] * scale
            assert _gap_ok(state_sum + other, published, 54, unit), (
                package_id,
                variable,
            )


def test_eitc_child_counts_add_up_to_each_states_eitc_total(built):
    """Invariant: no, one, two and three-or-more qualifying children partition
    each state's EITC returns and amount. Each of the five cells is rounded
    separately; the published file's largest gap is 20 returns and $4,000."""
    by_state: dict[tuple[str, str], dict[str, int]] = {}
    for fact in built[EITC]:
        variable = fact.layout.source_column_id
        kind = variable[0]  # N = returns, A = amount
        entry = by_state.setdefault((_state(fact), kind), {})
        entry[variable[1:]] = fact.value
    assert len(by_state) == 51 * 2
    for (state, kind), values in by_state.items():
        children = sum(values[f"5966{k}"] for k in (1, 2, 3, 4))
        tolerance = 25 if kind == "N" else 5_000
        assert abs(children - values["59660"]) <= tolerance, (state, kind)


@pytest.mark.parametrize("package_id", sorted(PACKAGES))
def test_source_suite_passes_agent_acceptance(package_id, tmp_path):
    suite = build_source_suite(package_id, tmp_path / package_id, year=2023)

    assert suite.agent_acceptance.valid
    assert suite.agent_acceptance.counts["row_semantic_error_count"] == 0
