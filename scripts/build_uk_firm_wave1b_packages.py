"""Generate the downloaded-file packages of PolicyEngine/chronicle#483, wave 1.

Run from the repository root:

    uv run python scripts/build_uk_firm_wave1b_packages.py

``--check`` compares the generated manifests and package YAML with the committed
files instead of writing. It reuses the helpers of
``scripts/build_uk_firm_wave1_packages.py`` and covers the six files downloaded for
the wave on 14 December 2026:

- DBT business population estimates 2025, Tables 1, 2, 3 and 5.
- HMRC Corporation Tax statistics 2026, Tables 6A/6B and 9A/9B.
- HMRC Research and Development Tax Credits statistics, September 2026, RD1, RD4
  and RD6 (2024-25).
- HMRC Employment Allowance take-up, 2024 to 2025 tax year, by sector, region and
  employer size.
- ONS ASHE Table 4 (industry by two-digit SIC), 2025 revised, Table 4.7a.
- VOA non-domestic rating stock of properties, March 2026, Tables SOP2.1 to SOP2.3.

Chronicle stores the published cells only. Sums, shares, ratios and any mapping of
these rows onto the firm model's categories are consumer work (Microcosm).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yaml  # noqa: E402
from build_uk_firm_wave1_packages import (  # noqa: E402
    DATA,
    ISSUE,
    PACKAGES,
    ROOT,
    Artifact,
    artifact_block,
    clean,
    grid_of,
    guard,
    measure,
    metadata,
    record_set,
    render,
)

from build_uk_occupation_packages import (  # noqa: E402
    ASHE_COLUMNS,
    ASHE_SHEETS,
    NOTES_QUOTES,
    sheet_text,
    squeeze,
)

from chronicle.geography_names import (  # noqa: E402
    canonical_geography_level,
    canonical_geography_name,
)
from chronicle.sources.cells import (  # noqa: E402
    source_cells_from_ods,
    source_cells_from_xlsx,
)
from chronicle.sources.rows import (  # noqa: E402
    source_cells_from_source_rows,
    source_rows_from_delimited_text,
)

SCRIPT = "scripts/build_uk_firm_wave1b_packages.py"

GOV_UK_LICENCE = (
    "The GOV.UK publication page ({page}) states: 'All content is available under "
    "the Open Government Licence v3.0, except where otherwise stated.'"
)
DOWNLOADED = (
    "Downloaded from source_url on 14 December 2026 for this registration; the sha256 "
    "and size match the pin in Microcosm's UK firm fixture {fixture}, whose provenance "
    "records the same link."
)


def gov_uk(
    *,
    source_id: str,
    directory: str,
    filename: str,
    sha256: str,
    size_bytes: int,
    year: int,
    package_id: str,
    source_url: str,
    source_page: str,
    table: str,
    publisher: str,
    title: str,
    fetched_at: str,
    fixture: str,
) -> Artifact:
    return Artifact(
        directory=directory,
        filename=filename,
        sha256=sha256,
        size_bytes=size_bytes,
        year=year,
        package_id=package_id,
        source_url=source_url,
        source_page=source_page,
        table=table,
        attribution=(
            f"Source: {publisher}, {title}. Contains public sector information "
            "licensed under the Open Government Licence v3.0."
        ),
        fetched_at=fetched_at,
        provenance_notes=DOWNLOADED.format(fixture=fixture),
        source_id=source_id,
        license_evidence=GOV_UK_LICENCE.format(page=source_page),
    )


BPE_PAGE = "https://www.gov.uk/government/statistics/business-population-estimates-2025"
BPE = gov_uk(
    source_id="dbt",
    directory="dbt/business_population_estimates_2025",
    filename="BPE_2025_detailed_tables.xlsx",
    sha256="223790dfd61d41d5866b747f2ea24535cef0db754ee261ae9a2d88bba9f478d7",
    size_bytes=634622,
    year=2025,
    package_id="dbt-business-population-estimates-2025",
    source_url=(
        "https://assets.publishing.service.gov.uk/media/68dbccc9c487360cc70c9f4e/"
        "BPE_2025_detailed_tables.xlsx"
    ),
    source_page=BPE_PAGE,
    table="Business population estimates for the UK and regions 2025: detailed tables "
    "(published 2 October 2025)",
    publisher="Department for Business and Trade",
    title="Business population estimates 2025",
    fetched_at="2026-12-14T10:10:49+00:00",
    fixture="firm_bpe_2025",
)
CT_PAGE = "https://www.gov.uk/government/statistics/corporation-tax-statistics-2026"
CT = gov_uk(
    source_id="hmrc",
    directory="hmrc/corporation_tax_statistics_2026",
    filename="corporation_tax_data_tables_2026.ods",
    sha256="d1a1ea0e9ae5c8e3045c99d5b1aad242b659d955d9569df4d202feac9b24aa21",
    size_bytes=71415,
    year=2026,
    package_id="hmrc-corporation-tax-statistics-2026",
    source_url=(
        "https://assets.publishing.service.gov.uk/media/6aabc7c52f29b38884818639/"
        "corporation_tax_data_tables_2026.ods"
    ),
    source_page=CT_PAGE,
    table="Corporation Tax statistics 2026: data tables (published 24 September 2026)",
    publisher="HM Revenue and Customs",
    title="Corporation Tax statistics 2026",
    fetched_at="2026-12-14T10:10:49+00:00",
    fixture="firm_ct_2024",
)
RD_PAGE = (
    "https://www.gov.uk/government/statistics/"
    "corporate-tax-research-and-development-tax-credit"
)
RD = gov_uk(
    source_id="hmrc",
    directory="hmrc/rd_tax_credits_2026",
    filename="rd_tax_credits_main_tables_2026.ods",
    sha256="efc2238695c40dc4273acc8846f9057bbe582ff04c951c75085c32632c004324",
    size_bytes=24793,
    year=2026,
    package_id="hmrc-rd-tax-credits-2026",
    source_url=(
        "https://assets.publishing.service.gov.uk/media/6ab52b118cb3c0580e501188/"
        "rd_tax_credits_main_tables_2026.ods"
    ),
    source_page=RD_PAGE,
    table="Research and Development Tax Credits statistics: main tables 2026 "
    "(published 29 September 2026)",
    publisher="HM Revenue and Customs",
    title="Research and Development Tax Credits statistics, September 2026",
    fetched_at="2026-12-14T10:10:49+00:00",
    fixture="firm_rd_tax_credits_2024_25",
)
EA_PAGE = (
    "https://www.gov.uk/government/statistics/"
    "employment-allowance-take-up-2024-to-2025-tax-year-estimate"
)
EA = gov_uk(
    source_id="hmrc",
    directory="hmrc/employment_allowance_take_up_2024_25",
    filename="Employment_Allowance_2024-2025.ods",
    sha256="3848abed310515a0882c5f59a34b0b5e2f350155965f22ff3b173b55a0ceaaf0",
    size_bytes=32709,
    year=2024,
    package_id="hmrc-employment-allowance-take-up-2024-25",
    source_url=(
        "https://assets.publishing.service.gov.uk/media/684bf34372e2ed81c079700c/"
        "Employment_Allowance_2024-2025.ods"
    ),
    source_page=EA_PAGE,
    table="Employment Allowance take-up: 2024 to 2025 tax year estimate "
    "(published 25 June 2025)",
    publisher="HM Revenue and Customs",
    title="Employment Allowance take-up statistics, 2024 to 2025 tax year",
    fetched_at="2026-12-14T10:10:50+00:00",
    fixture="firm_employment_allowance_takeup_2024_25",
)
ASHE4_PAGE = (
    "https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/"
    "earningsandworkinghours/datasets/industry2digitsicashetable4"
)
ASHE4 = Artifact(
    directory="ons/ashe_table4_2025_revised",
    filename="ashetable42025revised.zip",
    sha256="df87c313d1cb40bf499f1ec001076bcb9c9884c6443d76b186f09e84ff614bc3",
    size_bytes=2961773,
    year=2025,
    package_id="ons-ashe-table4-2025-revised",
    source_url=(
        "https://www.ons.gov.uk/file?uri=/employmentandlabourmarket/peopleinwork/"
        "earningsandworkinghours/datasets/industry2digitsicashetable4/2025revised/"
        "ashetable42025revised.zip"
    ),
    source_page=ASHE4_PAGE,
    table="ASHE Table 4: earnings and hours worked, industry by two-digit SIC, 2025 "
    "revised",
    attribution=(
        "Source: Office for National Statistics, Annual Survey of Hours and Earnings, "
        "Table 4, 2025 revised. Contains public sector information licensed under the "
        "Open Government Licence v3.0."
    ),
    fetched_at="2026-12-14T10:10:50+00:00",
    provenance_notes=DOWNLOADED.format(fixture="firm_paybill_2024"),
)
VOA_PAGE = (
    "https://www.gov.uk/government/statistics/"
    "non-domestic-rating-stock-of-properties-march-2026"
)
VOA = gov_uk(
    source_id="voa",
    directory="voa/ndr_stock_of_properties_2026",
    filename="ndr_stock_of_properties_2026.zip",
    sha256="722d59ae5894ba77e08f5eea39f7eb8cf69285b2ef93bf5e2c7b6a21ff643961",
    size_bytes=1076301,
    year=2026,
    package_id="voa-ndr-stock-of-properties-2026",
    source_url=(
        "https://assets.publishing.service.gov.uk/media/69f9bdf9a96f4d06cda76fbf/"
        "ndr_stock_of_properties_2026.zip"
    ),
    source_page=VOA_PAGE,
    table="Non-domestic rating: stock of properties, March 2026, CSV tables "
    "(published 14 May 2026)",
    publisher="HM Revenue & Customs (Valuation Office)",
    title="Non-domestic rating: stock of properties, March 2026",
    fetched_at="2026-12-14T10:10:50+00:00",
    fixture="firm_rateable_value_2024",
)
ARTIFACTS = (BPE, CT, RD, EA, ASHE4, VOA)


# ------------------------------------------------------------------ labels

SIC_SECTIONS = {
    "A": "Agriculture, Forestry and Fishing",
    "B": "Mining and Quarrying",
    "C": "Manufacturing",
    "D": "Electricity, Gas, Steam and Air Conditioning Supply",
    "E": "Water supply; sewerage, waste management and remediation activities",
    "F": "Construction",
    "G": "Wholesale and retail trade; repair of motor vehicles and motorcycles",
    "H": "Transportation and storage",
    "I": "Accommodation and food service activities",
    "J": "Information and communication",
    "K": "Financial and insurance activities",
    "L": "Real estate activities",
    "M": "Professional, scientific and technical activities",
    "N": "Administrative and support service activities",
    "O": "Public administration and defence; compulsory social security",
    "P": "Education",
    "Q": "Human health and social work activities",
    "R": "Arts, entertainment and recreation",
    "S": "Other service activities",
    "T": (
        "Activities of households as employers; undifferentiated goods- and "
        "services-producing activities of households for own use"
    ),
    "U": "Activities of extraterritorial organisations and bodies",
}
LABELS = {
    "geography": "Geography",
    "sic2007_section": "SIC 2007 section",
    "sic2007_summary_category": "SIC 2007 summary category",
    "sic2007_division": "SIC 2007 division",
    "sic2007_industry": "SIC 2007 industry",
    "publication_status": "Publication status",
    "sex": "Sex",
    "working_pattern": "Working pattern",
    "statistic": "Statistic",
    "earnings_percentile": "Earnings percentile",
    "dbt_bpe_sector": "BPE sector",
    "dbt_bpe_employee_size_band": "BPE employee size band",
    "dbt_bpe_employer_status": "BPE employer status",
    "dbt_bpe_legal_status": "BPE legal status",
    "dbt_bpe_industry_group": "BPE combined industry sections",
    "hmrc_ct_liability_band": "Corporation Tax liability band",
    "hmrc_ct_liability_status": "Corporation Tax liability status",
    "hmrc_ct_sector": "HMRC Corporation Tax sector group",
    "hmrc_rd_financial_year": "Financial year",
    "hmrc_rd_scheme": "R&D tax credit scheme",
    "hmrc_rd_scheme_group": "R&D tax credit scheme group",
    "hmrc_rd_sme_claim_type": "R&D SME scheme claim type",
    "hmrc_rd_sector": "HMRC R&D sector group",
    "hmrc_ea_sector": "HMRC Employment Allowance sector group",
    "hmrc_ea_employer_size_band": "Employment Allowance employer size band",
    "ashe_industry_classification": "ASHE industry classification",
    "voa_ndr_rateable_value_band": "Rateable value band",
    "voa_ndr_sector": "Non-domestic rating sector",
}
VALUE_LABELS: dict[str, dict[str, str]] = {
    "sic2007_section": dict(SIC_SECTIONS),
    "sic2007_summary_category": {
        "all_classified": "All Industries and Services, as ASHE Table 4 prints it",
        "index_of_production": (
            "All Index of Production industries (SIC 2007 sections B to E)"
        ),
        "service_industries": "All service industries (SIC 2007 sections G to U)",
    },
    "sic2007_division": {},  # filled from ASHE Table 4.7a, sheet All
    "publication_status": {"provisional": "Provisional"},
    "sex": {"all": "All", "male": "Male", "female": "Female"},
    "working_pattern": {
        "all": "Full-time and part-time",
        "full_time": "Full-time",
        "part_time": "Part-time",
    },
    "statistic": {"estimate": "Estimate"},
    "dbt_bpe_sector": {
        "private_sector": "Private sector",
        "central_and_local_government": "Central and local government",
        "non_profit": "Non-profit organisations",
    },
    "dbt_bpe_employee_size_band": {},  # filled below
    "dbt_bpe_employer_status": {"employer": "All employers"},
    "dbt_bpe_legal_status": {
        "companies": "Companies (including public corporations and nationalised bodies)",
        "ordinary_partnerships": "Ordinary partnerships",
        "sole_proprietorships": "Sole proprietorships",
    },
    "dbt_bpe_industry_group": {
        "b_d_e": (
            "B, D and E: mining and quarrying; electricity, gas, steam and air "
            "conditioning supply; water supply, sewerage, waste management and "
            "remediation activities"
        )
    },
    "hmrc_ct_liability_band": {},  # filled from Table 9A/9B
    "hmrc_ct_liability_status": {"positive": "Companies with more than £0 tax payable"},
    "hmrc_ct_sector": {
        "overseas_unclassified_dormant_non_trading": (
            "Overseas; unclassified, dormant and non-trading (HMRC row U)"
        )
    },
    "hmrc_rd_scheme": {
        "sme_scheme": "SME scheme",
        "sme_intensive_eris": "SME scheme intensives and ERIS",
        "rdec_large_companies": "RDEC by large companies",
        "rdec_smes": "RDEC claims by SMEs",
        "merged_rdec_large_companies": "Merged RDEC by large companies",
        "merged_rdec_smes": "Merged RDEC by SMEs",
    },
    "hmrc_rd_scheme_group": {
        "sme": "SME total (SME scheme and SME intensives and ERIS)",
        "rdec_and_merged_rdec": "RDEC and merged RDEC total",
    },
    "hmrc_rd_sme_claim_type": {
        "deductions": "SME deductions",
        "payable_credits": "SME payable credits",
        "combination": "SME combination",
    },
    "hmrc_rd_sector": {"unknown_or_other": "Unknown or other sector"},
    "hmrc_ea_sector": {
        "b_d_e_o_u_other": (
            "Other: SIC 2007 sections B, D, E, O and U combined (HMRC 'Other')"
        )
    },
    "hmrc_ea_employer_size_band": {
        "1_9": "1 to 9 employees",
        "10_49": "10 to 49 employees",
        "50_249": "50 to 249 employees",
        "250_plus": "250 or more employees",
    },
    "ashe_industry_classification": {"not_classified": "Not classified"},
    "voa_ndr_rateable_value_band": {},  # filled from Table SOP2.1
    "voa_ndr_sector": {
        "retail": "Retail",
        "offices": "Offices",
        "industry": "Industry",
        "other": "Other",
    },
}


# ------------------------------------------------------------------ shared builder


def is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def constraints(filters: dict) -> list[dict]:
    """A constraint for each filter but 'all', which constrains nothing."""
    return [
        {"variable": key, "operator": "==", "value": value, "label": LABELS[key]}
        for key, value in filters.items()
        if value != "all"
    ]


def row(
    value_id: str,
    label: str,
    row_number: int,
    header: object,
    *,
    ordinal: int,
    column: str = "A",
    filters: dict | None = None,
    kind: str | None = None,
    geography: dict | None = None,
    guards: list[dict] | None = None,
) -> dict:
    spec = {
        "value_id": value_id,
        "label": label,
        "ordinal": ordinal,
        "row_number": row_number,
        "expected_row_header_column": column,
        "expected_row_header": header,
    }
    if geography:
        spec.update(geography)
    spec["table_record_kind"] = kind or ("detail" if filters or geography else "total")
    if filters:
        spec["filters"] = dict(filters)
        if constraints(filters):
            spec["constraints"] = constraints(filters)
    if guards:
        spec["guard_cells"] = list(guards)
    return spec


def geography(code: str) -> dict:
    return {
        "geography_id": code,
        "geography_level": canonical_geography_level(code),
        "geography_name": canonical_geography_name(code),
        "geography_vintage": "current",
    }


def finish(record: dict, place: dict | None = None) -> dict:
    """Drop the constraints 'all' filters got, and set a non-UK geography."""
    if "shared_constraints" in record:
        kept = [c for c in record["shared_constraints"] if c["value"] != "all"]
        if kept:
            record["shared_constraints"] = kept
        else:
            del record["shared_constraints"]
    if place:
        record.update(place)
    return record


def split_by_markers(
    base_id: str,
    grid: dict,
    sheet: str,
    rows: list[dict],
    measures: list[dict],
    markers: set,
    first_row_guards: list[dict],
    *,
    name_missing: bool = True,
    per_measure: bool = False,
    place: dict | None = None,
    **record_kwargs,
) -> tuple[list[dict], int]:
    """Record sets over ``rows`` x ``measures``, leaving every marked cell out.

    A row whose cells are all numbers sits in ``base_id``. A row with marked cells
    sits in a record set whose measures leave those columns out
    (``<base_id>.without_<measure>...``), so its other cells are still read. A row
    marked in every column is left out. Any cell that is neither a number nor one of
    ``markers`` (None stands for a blank cell) stops the build. Returns the record
    sets and the count of marked cells left out. With ``per_measure`` each measure
    gets a record set of its own (``<base_id>.<measure>``) holding the rows whose
    cell in that column is a number.
    """
    groups: dict[tuple[str, ...], list[dict]] = {}
    marked = 0
    for spec_row in rows:
        missing = []
        for spec in measures:
            value = grid.get((sheet, spec_row["row_number"], spec["column"]))
            if is_number(value):
                continue
            text = None if value in (None, "") else str(value).strip()
            if text not in markers:
                raise SystemExit(
                    f"{sheet}!{spec['column']}{spec_row['row_number']}: unexpected "
                    f"cell {value!r}"
                )
            missing.append(spec["measure_id"])
            marked += 1
        if len(missing) < len(measures):
            groups.setdefault(tuple(missing), []).append(spec_row)
    if per_measure:
        groups = {}
        for spec in measures:
            others = tuple(m["measure_id"] for m in measures if m is not spec)
            kept_rows = [
                spec_row
                for spec_row in rows
                if is_number(grid.get((sheet, spec_row["row_number"], spec["column"])))
            ]
            if kept_rows:
                groups[others] = kept_rows
    if not name_missing and len(groups) > 1:
        raise SystemExit(f"{base_id}: rows differ in their marked columns")
    record_sets = []
    for missing, group in groups.items():
        record_set_id = base_id
        if per_measure:
            (only,) = [
                m["measure_id"] for m in measures if m["measure_id"] not in missing
            ]
            record_set_id += f".{only}"
        elif missing and name_missing:
            record_set_id += ".without_" + "_".join(missing)
        kept = [spec for spec in measures if spec["measure_id"] not in missing]
        group = [dict(item) for item in group]
        group[0]["guard_cells"] = list(first_row_guards) + group[0].get(
            "guard_cells", []
        )
        record_sets.append(
            finish(
                record_set(
                    record_set_id,
                    rows=group,
                    measures=kept,
                    labels=LABELS,
                    **record_kwargs,
                ),
                place,
            )
        )
    return record_sets, marked


def declarations(record_sets: list[dict]) -> tuple[dict, dict]:
    """The dimension and value labels the record sets' facts use."""
    used: dict[str, set[str]] = {}
    for record in record_sets:
        used.setdefault(record["groupby_dimension"], set())
        mappings = [record.get("shared_filters", {})]
        mappings += [item.get("filters", {}) for item in record["rows"]]
        mappings += [item.get("filters", {}) for item in record["measures"]]
        for mapping in mappings:
            for key, value in mapping.items():
                used.setdefault(key, set()).add(str(value))
    dimension_labels = {key: LABELS[key] for key in LABELS if key in used}
    missing = set(used) - set(dimension_labels)
    if missing:
        raise SystemExit(f"No label for dimensions {sorted(missing)}")
    value_labels = {}
    for key in LABELS:
        if key in VALUE_LABELS and used.get(key):
            value_labels[key] = {
                value: VALUE_LABELS[key][value]
                for value in VALUE_LABELS[key]
                if value in used[key]
            }
            unlabelled = used[key] - set(value_labels[key])
            if unlabelled:
                raise SystemExit(f"No label for {key} values {sorted(unlabelled)}")
    return dimension_labels, value_labels


def fact_count(record_sets: list[dict]) -> int:
    return sum(len(item["rows"]) * len(item["measures"]) for item in record_sets)


def package(
    *,
    package_id: str,
    label: str,
    header: str,
    block: dict,
    record_sets: list[dict],
) -> str:
    dimension_labels, value_labels = declarations(record_sets)
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": package_id,
        "label": label,
        "dimension_labels": dimension_labels,
    }
    if value_labels:
        payload["dimension_value_labels"] = value_labels
    payload["artifact"] = block
    payload["record_sets"] = record_sets
    return render(header, payload)


def fiscal_year(label: str, notes: str) -> dict:
    opening = int(label[:4])
    if label != f"{opening}-{str(opening + 1)[2:]}":
        raise SystemExit(f"Not a financial year label: {label!r}")
    return {
        "period_type": "fiscal_year",
        "period": opening,
        "period_coverage": {
            "start_date": f"{opening}-04-01",
            "end_date": f"{opening + 1}-03-31",
            "basis": "fiscal",
            "source_period_label": label,
            "notes": notes,
        },
    }


def tax_year(opening: int, label: str, notes: str) -> dict:
    return {
        "period_type": "tax_year",
        "period": opening,
        "period_coverage": {
            "start_date": f"{opening}-04-06",
            "end_date": f"{opening + 1}-04-05",
            "basis": "tax",
            "source_period_label": label,
            "notes": notes,
        },
    }


def fy_slug(label: str) -> str:
    return "fy" + label.replace("-", "_")


# ------------------------------------------------- HMRC Corporation Tax statistics 2026

CT9 = "Tables_9A,B"
CT6 = "Tables_6A,B"
CT2 = "Tables_2A,B"
CT_COLUMNS = "BCDEFG"
CT_COMMON = {
    "provenance_class": "administrative",
    "entity": "firm",
    "entity_role": "company",
    "domain": "corporation_tax",
}


def ct_band(text: str) -> str:
    if text == "0":
        return "zero"
    return "over_" + "_".join(
        part for part in re.split(r"-", text.lstrip(">").replace(",", "").lower())
    )


def ct_section(text: str) -> tuple[dict, str, str]:
    """(filters, value id, label) for a Table 6A/6B row."""
    match = re.fullmatch(r"([A-Z])\. (.+)", text)
    if match is None:
        raise SystemExit(f"{CT6}: unexpected section row {text!r}")
    letter = match.group(1)
    if letter == "U":
        value = "overseas_unclassified_dormant_non_trading"
        return {"hmrc_ct_sector": value}, value, VALUE_LABELS["hmrc_ct_sector"][value]
    if letter not in SIC_SECTIONS:
        raise SystemExit(f"{CT6}: unknown section {letter!r}")
    return (
        {"sic2007_section": letter},
        f"section_{letter.lower()}",
        SIC_SECTIONS[letter],
    )


def ct_measure(
    kind: str, column: str, header_row: int, label: str, sheet_note: str
) -> dict:
    if kind == "liability":
        return measure(
            "liability",
            f"Corporation Tax liability, {label}",
            column,
            concept="hmrc.ct_liability",
            evidence_url=CT.source_page,
            notes=sheet_note,
            unit="gbp",
            aggregation="sum",
            ordinal=0,
            header=label,
            header_row=header_row,
            labels=LABELS,
            value_scale=1_000_000,
            authority="hmrc",
        )
    return measure(
        "companies",
        f"Number of companies, {label}",
        column,
        concept="hmrc.ct_companies",
        evidence_url=CT.source_page,
        notes=sheet_note,
        unit="count",
        aggregation="sum",
        ordinal=0,
        header=label,
        header_row=header_row,
        labels=LABELS,
        authority="hmrc",
    )


CT_PERIOD_NOTE = (
    "HMRC labels the column by financial year (1 April to 31 March); all tables of "
    "the 2026 edition were updated in September 2026 (Cover sheet)."
)
CT_LIABILITY_NOTE = (
    "The tables' 'tax liability' is onshore and offshore Corporation Tax: each year's "
    "Table 9A and Table 6A totals equal Table 2A's 'Total onshore and offshore "
    "Corporation Tax' row, and Table 9B's 'Companies with > £0 tax payable' row "
    "equals Table 2B's (sheet {two}, rows 8 and 18; the generator checks both). "
    "Tables 2A and 6A are 'in £ millions' (A3 of each sheet); Table 9A itself states "
    "only that 'Values of the bands are in £' (A4)."
).format(two=CT2)
CT_COMPANIES_NOTE = "Companies, 'rounded to the nearest 5' (A3 of the sheet)."


def ct_years(grid: dict) -> list[tuple[str, str]]:
    years = []
    for column in CT_COLUMNS:
        label = grid[(CT9, 5, column)]
        for sheet, header_row in ((CT9, 20), (CT6, 5), (CT6, 28)):
            if grid[(sheet, header_row, column)] != label:
                raise SystemExit(f"{sheet}!{column}{header_row}: year {label!r} moved")
        years.append((column, label))
    return years


def require_quotes(grid: dict, quotes: dict[str, list[str]]) -> None:
    """Fail if a sentence a header quotes is no longer on its sheet."""
    for sheet, wanted in quotes.items():
        text = sheet_text(grid, sheet)
        for quote in wanted:
            if squeeze(quote) not in text:
                raise SystemExit(f"{sheet}: quoted text {quote!r} not found")


def build_ct(grid: dict) -> dict[Path, str]:
    require_quotes(
        grid,
        {
            "Cover": ["All tables were updated in September 2026"],
            CT6: [
                "Some SIC sections have been combined to protect taxpayer "
                "confidentiality"
            ],
        },
    )
    expected = {
        (CT9, 5, "A"): "Table 9A: Total tax liability per band",
        (CT9, 19, "A"): "Total",
        (CT9, 20, "A"): "Table 9B: Number of companies per band",
        (CT9, 21, "A"): "0",
        (CT9, 35, "A"): "Companies with > £0 tax payable",
        (CT9, 36, "A"): "All companies who submitted a tax return",
        (CT6, 5, "A"): "Table 6A: Tax liability by SIC section",
        (CT6, 27, "A"): "Total",
        (
            CT6,
            28,
            "A",
        ): "Table 6B: Number of companies by SIC section with > £0 CT payable",
        (CT6, 50, "A"): "Total",
        (CT2, 8, "A"): "Total onshore and offshore Corporation Tax",
        (CT2, 18, "A"): "Total onshore and offshore Corporation Tax",
    }
    for key, text in expected.items():
        if grid.get(key) != text:
            raise SystemExit(f"{key}: {grid.get(key)!r}, expected {text!r}")
    years = ct_years(grid)
    for column, label in years:
        if grid[(CT9, 19, column)] != grid[(CT6, 27, column)]:
            raise SystemExit(f"{label}: Table 9A and 6A totals differ")
        if grid[(CT9, 35, column)] != grid[(CT6, 50, column)]:
            raise SystemExit(f"{label}: Table 9B > £0 row and 6B total differ")
        if grid[(CT2, 5, column)] != label or [
            grid[(CT2, 8, column)],
            grid[(CT2, 18, column)],
        ] != [grid[(CT9, 19, column)], grid[(CT9, 35, column)]]:
            raise SystemExit(f"{label}: Tables 2A/2B onshore and offshore rows differ")
    bands = [(row_number, grid[(CT9, row_number, "A")]) for row_number in range(6, 19)]
    for offset, (_, text) in enumerate(bands):
        if grid[(CT9, 22 + offset, "A")] != text:
            raise SystemExit(f"{CT9}!A{22 + offset}: band {text!r} moved")
    VALUE_LABELS["hmrc_ct_liability_band"] = {"zero": "Liability band 0 (£)"} | {
        ct_band(text): f"Liability band {text} (£)" for _, text in bands
    }
    sections = [
        (row_number, grid[(CT6, row_number, "A")]) for row_number in range(6, 27)
    ]
    for offset, (_, text) in enumerate(sections):
        if grid[(CT6, 29 + offset, "A")] != text:
            raise SystemExit(f"{CT6}!A{29 + offset}: section {text!r} moved")

    band_sets: list[dict] = []
    section_sets: list[dict] = []
    for column, label in years:
        period = fiscal_year(label, CT_PERIOD_NOTE)
        # Table 9A: liability by band, and the Total row.
        rows_9a = [
            row(
                ct_band(text),
                VALUE_LABELS["hmrc_ct_liability_band"][ct_band(text)],
                row_number,
                text,
                ordinal=ordinal,
                filters={"hmrc_ct_liability_band": ct_band(text)},
            )
            for ordinal, (row_number, text) in enumerate(bands)
        ]
        rows_9a.append(row("total", "All companies", 19, "Total", ordinal=len(bands)))
        sets, _ = split_by_markers(
            f"hmrc.ct_statistics_2026.table9a.{fy_slug(label)}",
            grid,
            CT9,
            rows_9a,
            [ct_measure("liability", column, 5, label, CT_LIABILITY_NOTE)],
            set(),
            [
                guard("A", 1, grid[(CT9, 1, "A")], "sheet title"),
                guard("A", 4, grid[(CT9, 4, "A")], "band units"),
                guard("A", 5, expected[(CT9, 5, "A")], "table title"),
            ],
            sheet_name=CT9,
            groupby_dimension="hmrc_ct_liability_band",
            **period,
            **CT_COMMON,
        )
        band_sets += sets
        # Table 9B: companies by band, the > £0 row and all companies.
        rows_9b = [
            row(
                "zero",
                "Liability band 0 (£)",
                21,
                "0",
                ordinal=0,
                filters={"hmrc_ct_liability_band": "zero"},
            )
        ]
        rows_9b += [
            row(
                ct_band(text),
                VALUE_LABELS["hmrc_ct_liability_band"][ct_band(text)],
                22 + offset,
                text,
                ordinal=1 + offset,
                filters={"hmrc_ct_liability_band": ct_band(text)},
            )
            for offset, (_, text) in enumerate(bands)
        ]
        rows_9b.append(
            row(
                "positive",
                "Companies with more than £0 tax payable",
                35,
                expected[(CT9, 35, "A")],
                ordinal=len(rows_9b),
                filters={"hmrc_ct_liability_status": "positive"},
            )
        )
        rows_9b.append(
            row(
                "total",
                "All companies",
                36,
                expected[(CT9, 36, "A")],
                ordinal=len(rows_9b),
            )
        )
        sets, _ = split_by_markers(
            f"hmrc.ct_statistics_2026.table9b.{fy_slug(label)}",
            grid,
            CT9,
            rows_9b,
            [ct_measure("companies", column, 20, label, CT_COMPANIES_NOTE)],
            set(),
            [
                guard("A", 3, grid[(CT9, 3, "A")], "sheet description"),
                guard("A", 20, expected[(CT9, 20, "A")], "table title"),
            ],
            sheet_name=CT9,
            groupby_dimension="hmrc_ct_liability_band",
            **period,
            **CT_COMMON,
        )
        band_sets += sets
        # Tables 6A and 6B: sections; their Total rows are read from 9A and 9B.
        for table, first, header_row, kind, note, shared in (
            ("6a", 6, 5, "liability", CT_LIABILITY_NOTE, None),
            (
                "6b",
                29,
                28,
                "companies",
                CT_COMPANIES_NOTE,
                {"hmrc_ct_liability_status": "positive"},
            ),
        ):
            rows_6 = []
            for offset, (_, text) in enumerate(sections):
                filters, value_id, row_label = ct_section(text)
                rows_6.append(
                    row(
                        value_id,
                        row_label,
                        first + offset,
                        text,
                        ordinal=offset,
                        filters=filters,
                    )
                )
            sets, _ = split_by_markers(
                f"hmrc.ct_statistics_2026.table{table}.{fy_slug(label)}",
                grid,
                CT6,
                rows_6,
                [ct_measure(kind, column, header_row, label, note)],
                set(),
                [
                    guard("A", 3, grid[(CT6, 3, "A")], "sheet description"),
                    guard(
                        "A", header_row, expected[(CT6, header_row, "A")], "table title"
                    ),
                ],
                sheet_name=CT6,
                groupby_dimension="sic2007_industry",
                shared_filters=shared,
                **period,
                **CT_COMMON,
            )
            section_sets += sets

    edition = (
        "HMRC Corporation Tax statistics 2026 (Accredited Official Statistics, "
        "published 24 September 2026)"
    )
    band_facts = fact_count(band_sets)
    section_facts = fact_count(section_sets)
    bands_text = package(
        package_id="hmrc-corporation-tax-liability-bands-2026",
        label=(
            "HMRC Corporation Tax statistics 2026, Tables 9A and 9B: tax liability and "
            "number of companies by liability band, 2019-20 to 2024-25"
        ),
        header=f"""
            {edition}, sheet '{CT9}': Table 9A, total Corporation Tax liability per
            liability band, and Table 9B, the number of companies per band, financial
            years 2019-20 to 2024-25, for {ISSUE}. Written by {SCRIPT} from the pinned
            workbook, which hmrc-corporation-tax-sic-sections-2026 shares.

            One record set per table and financial year. Each row is a liability band
            as printed (the bands are in £, A4); Table 9B also prints the band 0, the
            companies with more than £0 tax payable (filter hmrc_ct_liability_status:
            positive) and all companies who submitted a tax return (the total row).
            Table 9A's total is the total-kind row of its record sets. {band_facts}
            facts.

            Liability is GBP million as published: Table 9A states no unit, and its
            total equals Table 6A's, which is in £ millions, in every year (checked by
            the generator). Company counts are rounded to the nearest 5 (A3). The two
            totals Tables 6A and 6B repeat are read here once. The firm build reads the
            2024-25 column; every printed year is registered.
        """,
        block=artifact_block(
            CT,
            "Corporation Tax statistics 2026, Tables 9A and 9B: tax liability and "
            "companies by liability band",
            "corporation_tax_statistics_2026",
            "ods_used_range",
            f"ods used-range cell parse of sheet '{CT9}'",
        ),
        record_sets=band_sets,
    )
    sections_text = package(
        package_id="hmrc-corporation-tax-sic-sections-2026",
        label=(
            "HMRC Corporation Tax statistics 2026, Tables 6A and 6B: tax liability and "
            "companies with liability by SIC section, 2019-20 to 2024-25"
        ),
        header=f"""
            {edition}, sheet '{CT6}': Table 6A, Corporation Tax liability by SIC
            section (£ million), and Table 6B, the number of companies by SIC section
            with more than £0 Corporation Tax payable, financial years 2019-20 to
            2024-25, for {ISSUE}. Written by {SCRIPT} from the pinned workbook, which
            hmrc-corporation-tax-liability-bands-2026 shares.

            One record set per table and financial year. Each row is a section as
            HMRC prints it: A to T carry sic2007_section; HMRC's row 'U. Overseas;
            Unclassified, Dormant and Non-trading' is not SIC section U and carries
            hmrc_ct_sector instead. 'Some SIC sections have been combined to protect
            taxpayer confidentiality' (A4). Table 6B's facts carry
            hmrc_ct_liability_status: positive, as its title limits it. {section_facts}
            facts.

            The Total rows of Tables 6A and 6B are not read here: they equal Table 9A's
            Total and Table 9B's 'Companies with > £0 tax payable' in every year (the
            generator checks this), and hmrc-corporation-tax-liability-bands-2026
            carries them. Company counts are rounded to the nearest 5 (A3).
        """,
        block=artifact_block(
            CT,
            "Corporation Tax statistics 2026, Tables 6A and 6B: tax liability and "
            "companies by SIC section",
            "corporation_tax_statistics_2026",
            "ods_used_range",
            f"ods used-range cell parse of sheet '{CT6}'",
        ),
        record_sets=section_sets,
    )
    return {
        PACKAGES
        / "hmrc/corporation_tax_liability_bands_2026/source_package.yaml": bands_text,
        PACKAGES
        / "hmrc/corporation_tax_sic_sections_2026/source_package.yaml": sections_text,
    }


# ------------------------------------------------- HMRC R&D tax credit statistics 2026

RD_COMMON = {
    "provenance_class": "administrative",
    "entity": "firm",
    "entity_role": "company",
    "domain": "research_and_development_tax_credits",
}
SME = {"hmrc_rd_scheme": "sme_scheme"}
# RD1: column, measure id, concept, filters, label.
RD1_COLUMNS = (
    (
        "C",
        "sme_deductions",
        "hmrc.rd_claims",
        SME | {"hmrc_rd_sme_claim_type": "deductions"},
        "Claims: SME deductions",
    ),
    (
        "D",
        "sme_payable_credits",
        "hmrc.rd_claims",
        SME | {"hmrc_rd_sme_claim_type": "payable_credits"},
        "Claims: SME payable credits",
    ),
    (
        "E",
        "sme_combination",
        "hmrc.rd_claims",
        SME | {"hmrc_rd_sme_claim_type": "combination"},
        "Claims: SME combination",
    ),
    (
        "F",
        "sme_intensive_eris",
        "hmrc.rd_claims",
        {"hmrc_rd_scheme": "sme_intensive_eris"},
        "Claims: SME scheme intensives and ERIS",
    ),
    (
        "G",
        "sme_total",
        "hmrc.rd_claims",
        {"hmrc_rd_scheme_group": "sme"},
        "Claims: SME total",
    ),
    (
        "H",
        "rdec_large_companies",
        "hmrc.rd_claims",
        {"hmrc_rd_scheme": "rdec_large_companies"},
        "Claims: RDEC by large companies",
    ),
    (
        "I",
        "rdec_smes",
        "hmrc.rd_claims",
        {"hmrc_rd_scheme": "rdec_smes"},
        "Claims: RDEC by SMEs",
    ),
    (
        "J",
        "merged_rdec_large_companies",
        "hmrc.rd_claims",
        {"hmrc_rd_scheme": "merged_rdec_large_companies"},
        "Claims: merged RDEC by large companies",
    ),
    (
        "K",
        "merged_rdec_smes",
        "hmrc.rd_claims",
        {"hmrc_rd_scheme": "merged_rdec_smes"},
        "Claims: merged RDEC by SMEs",
    ),
    (
        "L",
        "rdec_total",
        "hmrc.rd_claims",
        {"hmrc_rd_scheme_group": "rdec_and_merged_rdec"},
        "Claims: RDEC and merged RDEC total",
    ),
    ("M", "total_claims", "hmrc.rd_claims", {}, "Total claims"),
    (
        "N",
        "total_returns",
        "hmrc.rd_company_tax_returns_with_claims",
        {},
        "Total company tax returns with a claim",
    ),
    (
        "O",
        "total_companies",
        "hmrc.rd_claimant_companies",
        {},
        "Total companies claiming",
    ),
)
RD4_COLUMNS = (
    ("C", "sme_scheme", SME, "SME scheme"),
    (
        "D",
        "sme_intensive_eris",
        {"hmrc_rd_scheme": "sme_intensive_eris"},
        "SME scheme intensives and ERIS",
    ),
    (
        "E",
        "rdec_large_companies",
        {"hmrc_rd_scheme": "rdec_large_companies"},
        "RDEC by large companies",
    ),
    ("F", "rdec_smes", {"hmrc_rd_scheme": "rdec_smes"}, "RDEC by SMEs"),
    (
        "G",
        "merged_rdec_large_companies",
        {"hmrc_rd_scheme": "merged_rdec_large_companies"},
        "Merged RDEC by large companies",
    ),
    (
        "H",
        "merged_rdec_smes",
        {"hmrc_rd_scheme": "merged_rdec_smes"},
        "Merged RDEC by SMEs",
    ),
    ("I", "all_schemes", {}, "All R&D schemes"),
)
RD6_SCHEMES = (
    ("B", "C", "sme_scheme", SME, "SME scheme"),
    (
        "D",
        "E",
        "sme_intensive_eris",
        {"hmrc_rd_scheme": "sme_intensive_eris"},
        "SME scheme intensives and ERIS",
    ),
    (
        "F",
        "G",
        "rdec_large_companies",
        {"hmrc_rd_scheme": "rdec_large_companies"},
        "RDEC by large companies",
    ),
    ("H", "I", "rdec_smes", {"hmrc_rd_scheme": "rdec_smes"}, "RDEC by SMEs"),
    (
        "J",
        "K",
        "merged_rdec_large_companies",
        {"hmrc_rd_scheme": "merged_rdec_large_companies"},
        "Merged RDEC by large companies",
    ),
    (
        "L",
        "M",
        "merged_rdec_smes",
        {"hmrc_rd_scheme": "merged_rdec_smes"},
        "Merged RDEC by SMEs",
    ),
)
RD_MARKERS = {"<10", "N/A"}


def rd_measure(
    measure_id: str,
    label: str,
    column: str,
    *,
    concept: str,
    filters: dict,
    header: object,
    header_row: int,
    ordinal: int,
    money: bool,
    note: str,
) -> dict:
    return measure(
        measure_id,
        label,
        column,
        concept=concept,
        evidence_url=RD.source_page,
        notes=note,
        unit="gbp" if money else "count",
        aggregation="sum",
        ordinal=ordinal,
        header=header,
        header_row=header_row,
        labels=LABELS,
        filters=filters or None,
        value_scale=1_000_000 if money else None,
        authority="hmrc",
    )


def rd_period(grid: dict, sheet: str, label: str, status: str | None) -> dict:
    notes = [f"Financial year {label}, as the sheet labels its rows."]
    if status is not None:
        notes.append(f"Status as printed: '{status}'.")
    for row_number in range(2, 6):
        text = grid.get((sheet, row_number, "A"), "")
        if "provisional" in text or "uplifted" in text or "24 months" in text:
            notes.append(f"'{text}' ({sheet} A{row_number})")
    return fiscal_year(label, " ".join(notes))


def build_rd(grid: dict) -> dict[Path, str]:
    require_quotes(
        grid,
        {
            "Notes": [
                "RD1, RD2 and RD4 are classed as Accredited Official Statistics",
                "In 2024-25 the new Merged RDEC scheme was introduced",
                "SME-level figures in 2024-25 are not comparable with previous years",
            ],
            "RD1": ["the scheme was not available in that year"],
            "RD6_2425": [
                "might not correspond to the industry sector of the R&D activity",
                "uplifted to include estimates for claims not yet received. "
                "Revisions are expected",
                "Numbers of claims are represented by actual figures",
                "Cost amounts are shown in £ million",
            ],
        },
    )
    record_sets: list[dict] = []
    marked_total = 0
    for sheet, header_row, first, last in (("RD1", 6, 7, 15), ("RD4", 5, 6, 14)):
        if grid[(sheet, header_row, "A")] != "Financial Year":
            raise SystemExit(f"{sheet}: header row moved")
        title = grid[(sheet, 1, "A")]
        for row_number in range(first, last + 1):
            label = grid[(sheet, row_number, "A")]
            status = grid[(sheet, row_number, "B")]
            provisional = "Provisional" in status
            if sheet == "RD1":
                measures = [
                    rd_measure(
                        measure_id,
                        text,
                        column,
                        concept=concept,
                        filters=filters,
                        header=grid[(sheet, header_row, column)],
                        header_row=header_row,
                        ordinal=ordinal,
                        money=False,
                        note=f"{title} ({sheet}), column {column}.",
                    )
                    for ordinal, (
                        column,
                        measure_id,
                        concept,
                        filters,
                        text,
                    ) in enumerate(RD1_COLUMNS)
                ]
            else:
                measures = [
                    rd_measure(
                        measure_id,
                        f"R&D expenditure used to claim: {text}",
                        column,
                        concept="hmrc.rd_expenditure_claimed",
                        filters=filters,
                        header=grid[(sheet, header_row, column)],
                        header_row=header_row,
                        ordinal=ordinal,
                        money=True,
                        note=f"{title} ({sheet}), column {column}: £ million (title).",
                    )
                    for ordinal, (column, measure_id, filters, text) in enumerate(
                        RD4_COLUMNS
                    )
                ]
            sets, marked = split_by_markers(
                f"hmrc.rd_tax_credits_2026.{sheet.lower()}.{fy_slug(label)}",
                grid,
                sheet,
                [
                    # One row per financial year, labelled as printed; the
                    # schemes are columns, so each measure carries its own.
                    row(
                        fy_slug(label),
                        str(label),
                        row_number,
                        label,
                        ordinal=0,
                        kind="total",
                        guards=[guard("B", row_number, status, "status")],
                    )
                ],
                measures,
                {None},
                [guard("A", 1, title, "table title")],
                name_missing=False,
                sheet_name=sheet,
                groupby_dimension="hmrc_rd_financial_year",
                shared_filters={"publication_status": "provisional"}
                if provisional
                else None,
                **rd_period(grid, sheet, label, status),
                **RD_COMMON,
            )
            record_sets += sets
            marked_total += marked
    blank_cells = marked_total
    # RD6, 2024-25: claims, cost and expenditure by sector.
    sheet = "RD6_2425"
    title = grid[(sheet, 1, "A")]
    if grid[(sheet, 6, "A")] != "Sector":
        raise SystemExit(f"{sheet}: header row moved")
    measures = []
    for number, cost, scheme, filters, text in RD6_SCHEMES:
        measures.append(
            rd_measure(
                f"{scheme}_claims",
                f"Number of claims: {text}",
                number,
                concept="hmrc.rd_claims",
                filters=filters,
                header=grid[(sheet, 6, number)],
                header_row=6,
                ordinal=len(measures),
                money=False,
                note=f"{title}, column {number}: 'Numbers of claims are "
                "represented by actual figures' (A5).",
            )
        )
        measures.append(
            rd_measure(
                f"{scheme}_cost",
                f"Cost of claims: {text}",
                cost,
                concept="hmrc.rd_tax_credit_cost",
                filters=filters,
                header=grid[(sheet, 6, cost)],
                header_row=6,
                ordinal=len(measures),
                money=True,
                note=f"{title}, column {cost}: 'Cost amounts are shown in "
                "£ million' (A5).",
            )
        )
    measures.append(
        rd_measure(
            "total_claims",
            "Total claims",
            "N",
            concept="hmrc.rd_claims",
            filters={},
            header=grid[(sheet, 6, "N")],
            header_row=6,
            ordinal=len(measures),
            money=False,
            note=f"{title}, column N.",
        )
    )
    measures.append(
        rd_measure(
            "total_cost",
            "Total cost of claims",
            "O",
            concept="hmrc.rd_tax_credit_cost",
            filters={},
            header=grid[(sheet, 6, "O")],
            header_row=6,
            ordinal=len(measures),
            money=True,
            note=f"{title}, column O: £ million (A5).",
        )
    )
    measures.append(
        rd_measure(
            "total_expenditure",
            "Total R&D expenditure used to claim",
            "P",
            concept="hmrc.rd_expenditure_claimed",
            filters={},
            header=grid[(sheet, 6, "P")],
            header_row=6,
            ordinal=len(measures),
            money=True,
            note=(
                f"{title}, column P. The sheet gives no unit for expenditure; the "
                "column sums to within rounding of RD4's 2024-25 'All R&D schemes' "
                "cell, which RD4's title gives in £ million (the generator checks this)."
            ),
        )
    )
    rows_6 = []
    for offset, row_number in enumerate(range(7, 27)):
        text = grid[(sheet, row_number, "A")]
        if text == "Unknown or other":
            filters, value_id, label = (
                {"hmrc_rd_sector": "unknown_or_other"},
                "unknown_or_other",
                VALUE_LABELS["hmrc_rd_sector"]["unknown_or_other"],
            )
        else:
            match = re.fullmatch(r"([A-S])\. (.+)", text)
            if match is None:
                raise SystemExit(f"{sheet}!A{row_number}: unexpected row {text!r}")
            letter = match.group(1)
            filters, value_id, label = (
                {"sic2007_section": letter},
                f"section_{letter.lower()}",
                SIC_SECTIONS[letter],
            )
        rows_6.append(
            row(value_id, label, row_number, text, ordinal=offset, filters=filters)
        )
    expenditure = sum(grid[(sheet, number, "P")] for number in range(7, 27))
    if abs(expenditure - grid[("RD4", 14, "I")]) > 5 * 20:
        raise SystemExit(f"RD6 expenditure {expenditure} is far from RD4's total")
    sets, rd6_marked = split_by_markers(
        "hmrc.rd_tax_credits_2026.rd6.fy2024_25",
        grid,
        sheet,
        rows_6,
        measures,
        RD_MARKERS,
        [
            guard("A", 1, title, "table title"),
            guard("A", 3, grid[(sheet, 3, "A")], "sector basis"),
            guard("A", 5, grid[(sheet, 5, "A")], "units"),
        ],
        per_measure=True,
        sheet_name=sheet,
        groupby_dimension="sic2007_industry",
        shared_filters={"publication_status": "provisional"},
        **rd_period(grid, sheet, "2024-25", None),
        **RD_COMMON,
    )
    record_sets += sets
    facts = fact_count(record_sets)
    text = package(
        package_id="hmrc-rd-tax-credits-2026",
        label=(
            "HMRC Research and Development Tax Credits statistics, September 2026: "
            "claims and expenditure by scheme (RD1, RD4) and by sector, 2024-25 (RD6)"
        ),
        header=f"""
            HMRC Research and Development Tax Credits statistics, September 2026 (main
            tables 2026, published 29 September 2026), for {ISSUE}. Written by {SCRIPT}
            from the pinned workbook. Three sheets: RD1, the number of claims by scheme
            and financial year, 2016-17 to 2024-25, with total returns and total
            companies; RD4, the R&D expenditure used to claim by scheme and financial
            year (£ million); and RD6_2425, the number and cost of claims by scheme,
            and the total expenditure, by industry sector, 2024-25. RD2, RD5, the other
            RD6 years, RD7 and RD8 are not ported.

            RD1 and RD4: one record set per financial year, with the year's single row
            and a measure per scheme column. The 'SME scheme' of RD4 and RD6 is the SME
            deductions, payable credits and combination claims RD1 lists separately
            (hmrc_rd_sme_claim_type); 'SME Total' and 'RDEC & Merged RDEC Total' are
            the scheme groups (hmrc_rd_scheme_group). Cells left blank because 'the
            scheme was not available in that year' carry no fact ({blank_cells} cells).
            Years whose status the sheet prints as provisional (2022-23 to 2024-25)
            carry publication_status: provisional, and so does all of RD6_2425: its
            sheet says only that 2024-25 is 'uplifted to include estimates for claims
            not yet received. Revisions are expected' (A4), so its status is taken from
            RD1 and RD4, which print 2024-25 as 'Provisional, Uplifted'. Each record
            set's period notes quote the status and the sheet's provisional and uplift
            sentences. RD1, RD2 and RD4 are Accredited Official Statistics (Notes).
            'In 2024-25 the new Merged RDEC scheme was introduced ... SME-level figures
            in 2024-25 are not comparable with previous years' (Notes A4).

            RD6_2425: rows are sections A to S of the claimant's 'primary SIC2007
            coding of registered company', which 'might not correspond to the industry
            sector of the R&D activity' (A3), and 'Unknown or other'
            (hmrc_rd_sector); the sheet prints no total row. Cells HMRC suppresses
            ('<10') or prints 'N/A' carry no fact ({rd6_marked} cells). One record set per
            column, holding the rows whose cell in it is a number. The
            costs of claims are the cost of the relief to the Exchequer, the
            amendment's row for estimates of the effect of a tax provision. Figures
            are rounded to the nearest 5 or £5 million and components may not sum to
            totals. {facts} facts.
        """,
        block=artifact_block(
            RD,
            "Research and Development Tax Credits statistics, main tables 2026: RD1, "
            "RD4 and RD6 (2024-25)",
            "rd_tax_credits_2026",
            "ods_numeric_text_used_range",
            "ods used-range cell parse, reading number text with thousands separators "
            "as numbers",
        ),
        record_sets=record_sets,
    )
    return {PACKAGES / "hmrc/rd_tax_credits_2026/source_package.yaml": text}


# ------------------------------------------------- HMRC Employment Allowance take-up

EA_SECTOR = "2_Sector_breakdown"
EA_REGION = "3_Regional_breakdown"
EA_SIZE = "5_Employer_size_breakdown"
EA_OVERVIEW = "1_Overview"
EA_YEARS = ((2022, "2022 to 2023"), (2023, "2023 to 2024"), (2024, "2024 to 2025"))
EA_PSEUDO = {
    "W99999999": "W92000004",
    "S99999999": "S92000003",
    "N99999999": "N92000002",
}
EA_SIZES = {"1-9": "1_9", "10-49": "10_49", "50-249": "50_249", "250+": "250_plus"}
EA_COMMON = {
    "provenance_class": "administrative",
    "entity": "firm",
    "entity_role": "employer",
    "domain": "employment_allowance",
}


def ea_measure(column: str, header: str, label: str, sheet: str) -> dict:
    return measure(
        "employers_benefitting",
        "Employers benefitting from the Employment Allowance",
        column,
        concept="hmrc.employment_allowance_employers_benefitting",
        evidence_url=EA.source_page,
        notes=(
            f"Sheet '{sheet}', column {column}: employers benefitting from the "
            f"Employment Allowance in the {label} tax year, 'rounded to the nearest "
            "1,000'."
        ),
        unit="count",
        aggregation="sum",
        ordinal=0,
        header=header,
        header_row=6,
        labels=LABELS,
        authority="hmrc",
    )


def build_ea(grid: dict) -> dict[Path, str]:
    columns = {EA_SECTOR: "CEG", EA_REGION: "CEG", EA_SIZE: "BDF"}
    totals = {EA_SECTOR: 24, EA_REGION: 19, EA_SIZE: 11}
    overview = {
        grid[(EA_OVERVIEW, row_number, "A")]: grid[(EA_OVERVIEW, row_number, "B")]
        for row_number in range(4, 15)
    }
    for sheet, total_row in totals.items():
        if grid[(sheet, total_row, "A")] != "Total":
            raise SystemExit(f"{sheet}!A{total_row} is not 'Total'")
        for (_, label), column in zip(EA_YEARS, columns[sheet]):
            if grid[(sheet, total_row, column)] != overview[label]:
                raise SystemExit(f"{sheet} {label}: total differs from {EA_OVERVIEW}")
    record_sets: list[dict] = []
    marked_total = 0
    for sheet in (EA_SECTOR, EA_REGION, EA_SIZE):
        for (opening, label), column in zip(EA_YEARS, columns[sheet]):
            header = grid[(sheet, 6, column)]
            if header != f"{label} tax year: Employers benefitting from EA":
                raise SystemExit(f"{sheet}!{column}6: {header!r}")
            period = tax_year(
                opening,
                f"{label} tax year",
                f"Tax year {opening}-{str(opening + 1)[2:]} (6 April to 5 April). "
                + " ".join(
                    f"'{grid[(sheet, number, 'A')]}' (A{number})."
                    for number in range(2, 6)
                    if (sheet, number, "A") in grid
                    and "apportioned" in grid[(sheet, number, "A")]
                ),
            )
            rows: list[dict] = []
            kwargs: dict = {}
            if sheet == EA_SECTOR:
                for offset, row_number in enumerate(range(7, 24)):
                    code = grid[(sheet, row_number, "A")]
                    if code == "B,D,E,O,U":
                        filters = {"hmrc_ea_sector": "b_d_e_o_u_other"}
                        value_id = "b_d_e_o_u_other"
                        text = VALUE_LABELS["hmrc_ea_sector"][value_id]
                    else:
                        if code not in SIC_SECTIONS:
                            raise SystemExit(f"{sheet}!A{row_number}: {code!r}")
                        filters = {"sic2007_section": code}
                        value_id = f"section_{code.lower()}"
                        text = SIC_SECTIONS[code]
                    rows.append(
                        row(
                            value_id,
                            text,
                            row_number,
                            code,
                            ordinal=offset,
                            filters=filters,
                            guards=[
                                guard(
                                    "B",
                                    row_number,
                                    grid[(sheet, row_number, "B")],
                                    "sector description",
                                )
                            ],
                        )
                    )
                rows.append(
                    row("total", "All employers", 24, "Total", ordinal=len(rows))
                )
                kwargs["groupby_dimension"] = "sic2007_industry"
            elif sheet == EA_REGION:
                for offset, row_number in enumerate(range(7, 19)):
                    code = grid[(sheet, row_number, "A")]
                    place = geography(EA_PSEUDO.get(code, code))
                    rows.append(
                        row(
                            place["geography_id"].lower(),
                            place["geography_name"],
                            row_number,
                            code,
                            ordinal=offset,
                            geography=place,
                            guards=[
                                guard(
                                    "B",
                                    row_number,
                                    grid[(sheet, row_number, "B")],
                                    "region description",
                                )
                            ],
                        )
                    )
                kwargs["groupby_dimension"] = "geography"
            else:
                for offset, row_number in enumerate(range(7, 11)):
                    band = grid[(sheet, row_number, "A")]
                    value = EA_SIZES[band]
                    rows.append(
                        row(
                            value,
                            VALUE_LABELS["hmrc_ea_employer_size_band"][value],
                            row_number,
                            band,
                            ordinal=offset,
                            filters={"hmrc_ea_employer_size_band": value},
                        )
                    )
                kwargs["groupby_dimension"] = "hmrc_ea_employer_size_band"
            sheet_slug = sheet.split("_", 1)[1].lower()
            sets, marked = split_by_markers(
                f"hmrc.employment_allowance_2024_25.{sheet_slug}.ty{opening}_{str(opening + 1)[2:]}",
                grid,
                sheet,
                rows,
                [ea_measure(column, header, label, sheet)],
                {"<500"},
                [
                    guard("A", 1, grid[(sheet, 1, "A")], "sheet title"),
                    guard(
                        "A",
                        2 if sheet != EA_SECTOR else 3,
                        grid[(sheet, 2 if sheet != EA_SECTOR else 3, "A")],
                        "rounding",
                    ),
                ],
                sheet_name=sheet,
                **kwargs,
                **period,
                **EA_COMMON,
            )
            record_sets += sets
            marked_total += marked
    facts = fact_count(record_sets)
    text = package(
        package_id="hmrc-employment-allowance-take-up-2024-25",
        label=(
            "HMRC Employment Allowance take-up, 2024 to 2025 tax year estimate: "
            "employers benefitting by sector, region and employer size, 2022-23 to 2024-25"
        ),
        header=f"""
            HMRC Employment Allowance take-up statistics: 2024 to 2025 tax year estimates
            (published 25 June 2025), for {ISSUE}. Written by {SCRIPT} from the pinned
            workbook. The number of employers benefitting from the Employment Allowance
            in the 2022-23, 2023-24 and 2024-25 tax years, by sector (sheet
            '{EA_SECTOR}'), by region (sheet '{EA_REGION}') and by employer size (sheet
            '{EA_SIZE}'). One record set per sheet and tax year. {facts} facts.

            Newer edition: HMRC published 'Employment Allowance take-up: 2025 to 2026
            tax year estimate' on 30 June 2026. This package registers the 2024 to 2025
            edition the firm build pins, as an exception to Chronicle's rule of keeping
            each period from the newest release. The 2025 to 2026 edition is registered
            as hmrc-employment-allowance-take-up-2025-26 (PolicyEngine/chronicle#484) for
            its new tax year only: every cell it reprints for the years here equals this
            edition's (its generator checks this), so these facts stand.

            Counts are 'rounded to the nearest 1,000'; the percentage shares the sheets
            print beside them are not ported. Cases without sector, region or size
            information 'have been apportioned' across the known ones (each sheet's
            notes, quoted in the period notes). The sheets' Total rows are equal in
            every year, and equal the 1_Overview sheet; they are read once, from the
            sector sheet (the generator checks this). Sector rows A to T carry
            sic2007_section, and HMRC's 'Other' row, sections B, D, E, O and U combined,
            carries hmrc_ea_sector. Region rows carry the GSS code of the region or
            country as geography: HMRC prints W99999999, S99999999 and N99999999 for
            Wales, Scotland and Northern Ireland, read here as W92000004, S92000003 and
            N92000002 (a guard keeps the printed code). Location 'is taken from the BLT
            which contains details of enterprise level addresses' ({EA_REGION} A5). The
            250+ size row prints '<500' and carries no fact ({marked_total} cells).
            Employer size is 'the number of employees being employed by the PAYE scheme
            at the end of the tax year' ({EA_SIZE} A5).
        """,
        block=artifact_block(
            EA,
            "Employment Allowance take-up statistics, 2024 to 2025 tax year estimates: "
            "sector, regional and employer size breakdowns",
            "employment_allowance_take_up_2024_25",
            "ods_used_range",
            "ods used-range cell parse",
        ),
        record_sets=record_sets,
    )
    return {
        PACKAGES / "hmrc/employment_allowance_take_up_2024_25/source_package.yaml": text
    }


# ------------------------------------------------- DBT business population estimates 2025

BPE_BANDS = {
    "With no employees (unregistered)": (
        "no_employees_unregistered",
        "With no employees (unregistered)",
    ),
    "With no employees (registered)": (
        "no_employees_registered",
        "With no employees (registered)",
    ),
    "Zero or 1 employee": ("0_or_1", "Zero or 1 employee"),
    "1": ("exactly_1", "1 employee"),
    "2 to 4": ("2_to_4", "2 to 4 employees"),
    "5 to 9": ("5_to_9", "5 to 9 employees"),
    "10 to 19": ("10_to_19", "10 to 19 employees"),
    "20 to 49": ("20_to_49", "20 to 49 employees"),
    "50 to 99": ("50_to_99", "50 to 99 employees"),
    "100 to 199": ("100_to_199", "100 to 199 employees"),
    "200 to 249": ("200_to_249", "200 to 249 employees"),
    "250 to 499": ("250_to_499", "250 to 499 employees"),
    "500 to 999": ("500_to_999", "500 to 999 employees"),
    "1000 or more": ("1000_or_more", "1000 or more employees"),
    "500 or more": ("500_or_more", "500 or more employees"),
}
VALUE_LABELS["dbt_bpe_employee_size_band"] = {
    value: label for value, label in BPE_BANDS.values()
}
BPE_MARKERS = {"[c]", "[x]"}
PRIVATE = {"dbt_bpe_sector": "private_sector"}
BPE_COMMON = {
    "provenance_class": "model_output",
    "entity": "firm",
    "entity_role": "business",
    "domain": "business_population",
    "period_type": "calendar_year",
    "period": 2025,
    "period_coverage": {
        "basis": "calendar",
        "source_period_label": "start 2025",
        "notes": (
            "The tables' titles give the reference as 'start 2025'; the workbook states "
            "no date."
        ),
    },
}
# Measure id, concept, unit, scale, label.
BPE_MEASURES = {
    "business_number": ("dbt.bpe_businesses", "count", None, "Number of businesses"),
    "employment": (
        "dbt.bpe_employment",
        "count",
        1000,
        "Employment (employees and working proprietors)",
    ),
    "employees": ("dbt.bpe_employees", "count", 1000, "Employees"),
    "working_proprietors": (
        "dbt.bpe_working_proprietors",
        "count",
        1000,
        "Working proprietors",
    ),
    "turnover": ("dbt.bpe_turnover", "gbp", 1_000_000, "Turnover"),
}


def bpe_text(value: object) -> str:
    return re.sub(r"\s*\[Note \d+\]", "", clean(value)).strip()


def bpe_measures(grid: dict, sheet: str, header_row: int, columns: dict) -> list[dict]:
    specs = []
    for ordinal, (measure_id, column) in enumerate(columns.items()):
        concept, unit, scale, label = BPE_MEASURES[measure_id]
        header = grid[(sheet, header_row, column)]
        specs.append(
            measure(
                measure_id,
                label,
                column,
                concept=concept,
                evidence_url=BPE.source_page,
                notes=f"{sheet}, column {column}: '{clean(header)}'."
                + (
                    " Totals across industries exclude SIC 2007 section K, 'where "
                    "turnover is not available on a comparable basis' (notes)."
                    if measure_id == "turnover"
                    else ""
                ),
                unit=unit,
                aggregation="sum",
                ordinal=ordinal,
                header=header,
                header_row=header_row,
                labels=LABELS,
                value_scale=scale,
                authority="dbt",
            )
        )
    return specs


def bpe_rows(grid: dict, sheet: str, first: int, last: int) -> list[dict]:
    rows = []
    for offset, row_number in enumerate(range(first, last + 1)):
        printed = grid[(sheet, row_number, "A")]
        text = bpe_text(printed)
        if text in {"All businesses", "All"}:
            rows.append(
                row("all", "All", row_number, printed, ordinal=offset, kind="total")
            )
        elif text == "All employers":
            rows.append(
                row(
                    "all_employers",
                    "All employers",
                    row_number,
                    printed,
                    ordinal=offset,
                    filters={"dbt_bpe_employer_status": "employer"},
                )
            )
        else:
            value, label = BPE_BANDS[text]
            rows.append(
                row(
                    value,
                    label,
                    row_number,
                    printed,
                    ordinal=offset,
                    filters={"dbt_bpe_employee_size_band": value},
                )
            )
    return rows


def same_cells(grid: dict, here: tuple, there: tuple, pairs: dict) -> None:
    """Every (column here -> column there) cell of row ``here`` equals ``there``'s."""
    sheet, row_number = here
    other_sheet, other_row = there
    for column, other_column in pairs.items():
        mine = grid.get((sheet, row_number, column))
        theirs = grid.get((other_sheet, other_row, other_column))
        if mine != theirs:
            raise SystemExit(
                f"{sheet}!{column}{row_number} {mine!r} differs from "
                f"{other_sheet}!{other_column}{other_row} {theirs!r}"
            )


def table1_row(grid: dict, text: str) -> int:
    (found,) = [
        number
        for number in range(5, 20)
        if bpe_text(grid[("Table 1", number, "A")])
        in ({text} | ({"All businesses"} if text == "All" else set()))
    ]
    return found


BPE_TABLES = {
    "1": (
        "dbt-bpe-2025-table-1",
        "dbt/bpe_2025_table1_private_sector_size",
        "private sector businesses by number of employees, with employment, employees, "
        "working proprietors and turnover",
    ),
    "2": (
        "dbt-bpe-2025-table-2",
        "dbt/bpe_2025_table2_whole_economy_size",
        "businesses and other organisations by sector and number of employees, with "
        "employment, employees and turnover",
    ),
    "3": (
        "dbt-bpe-2025-table-3",
        "dbt/bpe_2025_table3_legal_status_size",
        "private sector businesses by legal status and number of employees, with "
        "employment and turnover",
    ),
    "5": (
        "dbt-bpe-2025-table-5",
        "dbt/bpe_2025_table5_industry_size",
        "private sector businesses by industry section and number of employees, with "
        "employment and turnover",
    ),
}


def build_bpe(grid: dict) -> dict[Path, str]:
    require_quotes(
        grid,
        {
            "Contents": [
                "Official statistics in development",
                "The smallest size class (zero employees) contains estimates of "
                "unregistered businesses",
                "self-assessment data from the HMRC",
                "Labour Force Survey",
            ],
            "notes for accessible tables": [
                "DBT impute the turnover of unregistered businesses",
                "where turnover is not available on a comparable basis",
                "treated as being equivalent to a \u201cworking proprietor\u201d",
            ],
        },
    )
    out: dict[Path, str] = {}
    sets_by_table: dict[str, list[dict]] = {}
    marked_by_table: dict[str, int] = {}
    omitted_by_table: dict[str, int] = {}

    def add(
        table: str,
        base: str,
        sheet: str,
        rows: list[dict],
        measures: list[dict],
        shared: dict | None,
    ) -> None:
        title = grid[(sheet, 1, "A")]
        sets, marked = split_by_markers(
            base,
            grid,
            sheet,
            rows,
            measures,
            BPE_MARKERS,
            [guard("A", 1, title, "table title")],
            sheet_name=sheet,
            groupby_dimension="dbt_bpe_employee_size_band",
            shared_filters=shared,
            **BPE_COMMON,
        )
        sets_by_table.setdefault(table, []).extend(sets)
        marked_by_table[table] = marked_by_table.get(table, 0) + marked

    # Table 1: the private sector.
    sheet = "Table 1"
    if bpe_text(grid[(sheet, 4, "A")]) != "Employee size band":
        raise SystemExit("Table 1: header row moved")
    add(
        "1",
        "dbt.bpe_2025.table1.private_sector",
        sheet,
        bpe_rows(grid, sheet, 5, 19),
        bpe_measures(
            grid,
            sheet,
            4,
            {
                "business_number": "B",
                "employment": "C",
                "employees": "D",
                "working_proprietors": "E",
                "turnover": "F",
            },
        ),
        PRIVATE,
    )

    # Table 2: whole economy, central and local government, non-profit; the private
    # sector block repeats Table 1 but for its 'Zero or 1 employee' row.
    sheet = "Table 2"
    columns_2 = {
        "business_number": "B",
        "employment": "C",
        "employees": "D",
        "turnover": "E",
    }
    blocks_2 = {
        "Whole economy": (9, None, "whole_economy"),
        "Private sector": (22, PRIVATE, "private_sector"),
        "Central and Local Government": (
            35,
            {"dbt_bpe_sector": "central_and_local_government"},
            "central_and_local_government",
        ),
        "Non-profit Organisations": (
            48,
            {"dbt_bpe_sector": "non_profit"},
            "non_profit",
        ),
    }
    omitted = 0
    for name, (heading, shared, block_slug) in blocks_2.items():
        if bpe_text(grid[(sheet, heading, "A")]) != name:
            raise SystemExit(f"Table 2!A{heading}: block {name!r} moved")
        rows = bpe_rows(grid, sheet, heading + 1, heading + 12)
        if block_slug == "private_sector":
            kept = []
            for item in rows:
                text = bpe_text(item["expected_row_header"])
                if text == "Zero or 1 employee":
                    kept.append(item)
                    continue
                same_cells(
                    grid,
                    (sheet, item["row_number"]),
                    ("Table 1", table1_row(grid, text)),
                    {"B": "B", "C": "C", "D": "D", "E": "F"},
                )
                omitted += 4
            rows = kept
        add(
            "2",
            f"dbt.bpe_2025.table2.{block_slug}",
            sheet,
            rows,
            bpe_measures(grid, sheet, 8, columns_2),
            shared,
        )
    omitted_by_table["2"] = omitted

    # Table 3: legal status; the private sector block repeats Table 1.
    sheet = "Table 3"
    columns_3 = {"business_number": "B", "employment": "C", "turnover": "D"}
    omitted = 0
    for number in range(9, 24):
        same_cells(
            grid,
            (sheet, number),
            ("Table 1", table1_row(grid, bpe_text(grid[(sheet, number, "A")]))),
            {"B": "B", "C": "C", "D": "F"},
        )
        omitted += 3
    for heading, value in (
        (24, "companies"),
        (40, "ordinary_partnerships"),
        (56, "sole_proprietorships"),
    ):
        printed = bpe_text(grid[(sheet, heading, "A")])
        expected = {
            "companies": "Companies (including public corporations and nationalised bodies)",
            "ordinary_partnerships": "Ordinary Partnerships",
            "sole_proprietorships": "Sole proprietorships",
        }[value]
        if printed != expected:
            raise SystemExit(f"Table 3!A{heading}: {printed!r}")
        add(
            "3",
            f"dbt.bpe_2025.table3.{value}",
            sheet,
            bpe_rows(grid, sheet, heading + 1, heading + 15),
            bpe_measures(grid, sheet, 7, columns_3),
            PRIVATE | {"dbt_bpe_legal_status": value},
        )
    omitted_by_table["3"] = omitted

    # Table 5: industry sections; the All Industries block repeats Table 1 but for
    # its '500 or more' row.
    sheet = "Table 5"
    omitted = 0
    if bpe_text(grid[(sheet, 8, "A")]) != "All Industries":
        raise SystemExit("Table 5: All Industries block moved")
    all_rows = bpe_rows(grid, sheet, 9, 22)
    kept = []
    for item in all_rows:
        text = bpe_text(item["expected_row_header"])
        if text == "500 or more":
            kept.append(item)
            continue
        same_cells(
            grid,
            (sheet, item["row_number"]),
            ("Table 1", table1_row(grid, text)),
            {"B": "B", "C": "C", "D": "F"},
        )
        omitted += 3
    add(
        "5",
        "dbt.bpe_2025.table5.all_industries",
        sheet,
        kept,
        bpe_measures(grid, sheet, 7, columns_3),
        PRIVATE,
    )
    heading = 23
    while grid.get((sheet, heading, "A")) not in (None, "") and heading < 260:
        printed = bpe_text(grid[(sheet, heading, "A")])
        match = re.fullmatch(r"([A-S]) (.+)", printed)
        if printed.startswith("B, D and E "):
            filters, block_slug = {"dbt_bpe_industry_group": "b_d_e"}, "sections_b_d_e"
        elif match is not None:
            letter = match.group(1)
            filters, block_slug = (
                {"sic2007_section": letter},
                f"section_{letter.lower()}",
            )
        else:
            raise SystemExit(f"Table 5!A{heading}: unexpected heading {printed!r}")
        add(
            "5",
            f"dbt.bpe_2025.table5.{block_slug}",
            sheet,
            bpe_rows(grid, sheet, heading + 1, heading + 14),
            bpe_measures(grid, sheet, 7, columns_3),
            PRIVATE | filters,
        )
        heading += 15
    if heading != 263 or grid.get((sheet, heading, "A")) not in (None, ""):
        raise SystemExit(f"Table 5: blocks end at row {heading}")
    omitted_by_table["5"] = omitted

    notes_common = """
        Business population estimates are 'Official statistics in development'
        (Contents). Registered businesses come from the Inter-Departmental Business
        Register; 'The smallest size class (zero employees) contains estimates of
        unregistered businesses', based on HMRC self-assessment data and the ONS Labour
        Force Survey (Contents), and 'DBT impute the turnover of unregistered
        businesses' (notes); hence provenance_class model_output. Companies with only
        one PAYE employee are counted with no employees, the employee being treated as
        a working proprietor (notes). Business counts are in businesses; employment,
        employees and working proprietors in thousands of people; turnover in £ million
        (column headers). Turnover excludes SIC 2007 section K 'where turnover is not
        available on a comparable basis' (notes). Business counts are rounded, so totals
        may not equal the sum of their parts. Printed zeros are facts. The percentage
        columns are not ported. Every Table 1, 3 and 5 fact carries dbt_bpe_sector:
        private_sector, so it never shares a key with Table 2's whole-economy cells.
        'All employers' is a row of its own (dbt_bpe_employer_status: employer), not a
        band. Table 2's 'Zero or 1 employee' and Table 5's '500 or more' bands overlap
        Table 1's finer bands; never sum across them.
    """
    for table, (package_id, directory, title) in BPE_TABLES.items():
        sets = sets_by_table[table]
        facts = fact_count(sets)
        sheet = f"Table {table}"
        repeats = {
            "1": "Table 1 is the copy kept of the cells Tables 2, 3 and 5 repeat.",
            "2": (
                "The private sector block repeats Table 1 cell for cell, except its "
                "'Zero or 1 employee' row; only that row is read here "
                f"({omitted_by_table.get('2', 0)} repeated cells left to Table 1, checked "
                "by the generator). The whole economy block carries no sector filter."
            ),
            "3": (
                "The private sector block repeats Table 1 cell for cell and is left to it "
                f"({omitted_by_table.get('3', 0)} cells, checked by the generator). "
                "Companies include public corporations and nationalised bodies, so the "
                "legal status is dbt_bpe_legal_status, not uk.firm.legal_status."
            ),
            "5": (
                "The All Industries block repeats Table 1 cell for cell, except its "
                "'500 or more' row, which is read here "
                f"({omitted_by_table.get('5', 0)} repeated cells left to Table 1, checked "
                "by the generator). Section blocks carry sic2007_section; the combined "
                "block 'B, D and E' carries dbt_bpe_industry_group."
            ),
        }[table]
        out[PACKAGES / directory / "source_package.yaml"] = package(
            package_id=package_id,
            label=f"DBT business population estimates 2025, Table {table}: {title}, UK, "
            "start 2025",
            header=f"""
                Department for Business and Trade, Business population estimates for the
                UK and regions 2025 (published 2 October 2025), Table {table}: {title},
                for {ISSUE}. Written by {SCRIPT} from the pinned workbook, which the
                four dbt-bpe-2025-table-* packages share.

                {repeats} Cells marked '[c]' (disclosive) or '[x]' carry no fact
                ({marked_by_table.get(table, 0)} cells); a row with such cells sits in a
                record set whose measures leave those columns out. {facts} facts.

                {notes_common}
            """,
            block=artifact_block(
                BPE,
                f"Business population estimates 2025, Table {table}: {title}",
                "business_population_estimates_2025",
                "xlsx_used_range",
                f"xlsx used-range cell parse of sheet '{sheet}'",
                sheets=(sheet,),
            ),
            record_sets=sets,
        )
    return out


# ------------------------------------------------- ONS ASHE Table 4, 2025 revised

ASHE4_MEMBER = "sic07 Industry (2) Table 4.7a   Annual pay - Gross 2025.xlsx"
ASHE2_DIRECTORY = "ons/ashe_table2_2025_revised"
ASHE2_MEMBER = "Occupation SOC20 (2) Table 2.7a   Annual pay - Gross 2025.xlsx"
ASHE_MARKERS = {"x", ":", None}
ASHE_SUMMARY = {
    "All Industries and Services": "all_classified",
    "All Index of Production Industries": "index_of_production",
    "All Service Industries": "service_industries",
}
ASHE_COVERAGE = {
    "start_date": "2024-04-06",
    "end_date": "2025-04-05",
    "basis": "tax",
    "source_period_label": "Tax year ending 5 April 2025",
    "notes": (
        "'Annual estimates are provided for the tax year that ended on 5th April in the "
        "reference year' (Notes sheet), here 2025; employees on adult rates who have "
        "been in the same job for more than a year (table footnote a)."
    ),
}


def zip_member_grid(content: bytes, member: str) -> dict:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        member_content = archive.read(member)
    return grid_of(source_cells_from_xlsx(member_content, metadata(member)))


def table2_zip() -> bytes:
    """The pinned ASHE Table 2 (2025 revised) zip, checked against its manifest."""
    manifest = yaml.safe_load(
        (DATA / ASHE2_DIRECTORY / "manifest.yaml").read_text(encoding="utf-8")
    )
    (entry,) = [
        item
        for item in manifest["files"].values()
        if item["filename"] == "ashetable22025revised.zip"
    ]
    content = (DATA / ASHE2_DIRECTORY / entry["filename"]).read_bytes()
    if hashlib.sha256(content).hexdigest() != entry["sha256"]:
        raise SystemExit(f"{ASHE2_DIRECTORY}: sha256 does not match its manifest")
    return content


def ashe_measure_spec(sheet: str, population: str, spec: tuple) -> dict:
    measure_id, column, header_row, header = spec
    if measure_id == "jobs":
        concept, label, unit, aggregation, scale = (
            "ons.ashe_annual_pay_jobs",
            "Number of jobs",
            "count",
            "sum",
            1000,
        )
        what = (
            "the number of jobs (thousand) in the gross annual pay estimates, which "
            "ONS calls 'for indicative purposes only' (footnote b)"
        )
    elif measure_id in {"median", "mean"}:
        concept, unit, aggregation, scale = (
            "ons.ashe_gross_annual_pay",
            "gbp",
            measure_id,
            None,
        )
        label = f"{measure_id.capitalize()} gross annual pay"
        what = f"{measure_id} gross annual pay (£)"
    else:
        concept, unit, aggregation, scale = (
            "ons.ashe_gross_annual_pay",
            "gbp",
            "quantile",
            None,
        )
        label = f"{header}th percentile of gross annual pay"
        what = f"the {header}th percentile of gross annual pay (£)"
    spec_out = measure(
        measure_id,
        label,
        column,
        concept=concept,
        evidence_url=ASHE4.source_page,
        notes=(
            f"ASHE Table 4.7a (2025 revised), sheet '{sheet}', column {column}: {what}, "
            f"{population}, United Kingdom."
        ),
        unit=unit,
        aggregation=aggregation,
        ordinal=[item[0] for item in ASHE_COLUMNS].index(measure_id),
        header=header,
        header_row=header_row,
        labels=LABELS,
        value_scale=scale,
        filters={"earnings_percentile": header} if aggregation == "quantile" else None,
    )
    return spec_out


def build_ashe4(grid: dict, table2: dict) -> dict[Path, str]:
    notes = sheet_text(grid, "Notes")
    for quote in NOTES_QUOTES:
        if squeeze(quote) not in notes:
            raise SystemExit(f"ASHE Table 4 Notes: missing {quote!r}")
    record_sets: list[dict] = []
    marked_total = 0
    divisions: dict[str, str] = {}
    for sheet, sex, pattern, population in ASHE_SHEETS:
        title = grid[(sheet, 1, "A")]
        if (
            f"Annual pay - Gross (£) - For {population}a: United Kingdom 2025"
            not in title
        ):
            raise SystemExit(f"{sheet}: title {title!r}")
        for _, column, header_row, header in ASHE_COLUMNS:
            if grid[(sheet, header_row, column)] != header:
                raise SystemExit(f"{sheet}!{column}{header_row}: header moved")
        # The ALL EMPLOYEES row repeats Table 2's All employees row, cell for cell.
        if grid[(sheet, 6, "A")] != "ALL EMPLOYEES" or table2[(sheet, 6, "A")] != (
            "All employees"
        ):
            raise SystemExit(f"{sheet}: all employees rows moved")
        for _, column, _, _ in ASHE_COLUMNS:
            if grid.get((sheet, 6, column)) != table2.get((sheet, 6, column)):
                raise SystemExit(f"{sheet}!{column}6 differs from Table 2's")
        rows: list[dict] = []
        section_c = None
        manufacturing = None
        (footnote,) = [
            number
            for (name, number, column), value in grid.items()
            if name == sheet
            and column == "A"
            and isinstance(value, str)
            and squeeze(value).startswith("a Employees")
        ]
        row_number = 6
        while row_number + 1 < footnote:
            row_number += 1
            text = grid.get((sheet, row_number, "A"))
            if text in (None, ""):
                continue
            code = grid.get((sheet, row_number, "B"))
            name = squeeze(text)
            guards = None
            if name in ASHE_SUMMARY:
                filters = {"sic2007_summary_category": ASHE_SUMMARY[name]}
                value_id = f"summary_{ASHE_SUMMARY[name]}"
                label = VALUE_LABELS["sic2007_summary_category"][ASHE_SUMMARY[name]]
            elif name == "All Manufacturing":
                manufacturing = row_number
                continue
            elif name == "NOT CLASSIFIED":
                filters = {"ashe_industry_classification": "not_classified"}
                value_id, label = "not_classified", "Not classified"
            else:
                bare = str(code).strip().lstrip("'").strip()
                guards = [guard("B", row_number, code, "SIC 2007 code")]
                if bare.isalpha() and len(bare) == 1:
                    filters = {"sic2007_section": bare}
                    value_id, label = f"section_{bare.lower()}", SIC_SECTIONS[bare]
                    if bare == "C":
                        section_c = row_number
                elif bare.isdigit():
                    division = f"{int(bare):02d}"
                    if sheet == "All":
                        divisions[division] = name
                    elif divisions.get(division) != name:
                        raise SystemExit(f"{sheet}!A{row_number}: division {name!r}")
                    filters = {"sic2007_division": division}
                    value_id, label = f"division_{division}", name
                else:
                    raise SystemExit(f"{sheet}!B{row_number}: unexpected code {code!r}")
            rows.append(
                row(
                    value_id,
                    label,
                    row_number,
                    text,
                    ordinal=len(rows),
                    filters=filters,
                    guards=guards,
                )
            )
        if section_c is None or manufacturing is None:
            raise SystemExit(f"{sheet}: section C or All Manufacturing row missing")
        for _, column, _, _ in ASHE_COLUMNS:
            if grid.get((sheet, manufacturing, column)) != grid.get(
                (sheet, section_c, column)
            ):
                raise SystemExit(
                    f"{sheet}!{column}{manufacturing} differs from section C"
                )
        if sheet == "All":
            VALUE_LABELS["sic2007_division"] = dict(divisions)
        sheet_slug = sheet.lower().replace("-", "_").replace(" ", "_")
        sets, marked = split_by_markers(
            f"ons.ashe_table4.2025_revised.annual_pay_gross.{sheet_slug}",
            grid,
            sheet,
            rows,
            [ashe_measure_spec(sheet, population, spec) for spec in ASHE_COLUMNS],
            ASHE_MARKERS,
            [guard("A", 1, title, "table title")],
            provenance_class="survey_aggregate",
            survey_instrument="Annual Survey of Hours and Earnings",
            sheet_name=sheet,
            period_type="tax_year",
            period=2024,
            period_coverage=ASHE_COVERAGE,
            entity="person",
            entity_role="employee_job",
            domain="employment_earnings",
            groupby_dimension="sic2007_industry",
            shared_filters={
                "sex": sex,
                "working_pattern": pattern,
                "statistic": "estimate",
            },
        )
        record_sets += sets
        marked_total += marked
    facts = fact_count(record_sets)
    block = artifact_block(
        ASHE4,
        "ASHE Table 4 (industry by two-digit SIC 2007), Table 4.7a Annual pay - Gross "
        "(£), United Kingdom, 2025 revised",
        "ashe_table4_2025_revised",
        "zip_xlsx_used_range",
        f"ZIP member xlsx used-range cell parse ({ASHE4_MEMBER})",
    )
    block["archive_member"] = ASHE4_MEMBER
    text = package(
        package_id="ons-ashe-table4-annual-pay-gross-2025-revised",
        label=(
            "ONS ASHE Table 4.7a: gross annual pay by SIC 2007 section and two-digit "
            "division, sex and working pattern, United Kingdom, 2025 revised"
        ),
        header=f"""
            ONS Annual Survey of Hours and Earnings (ASHE) Table 4, industry by two-digit
            SIC 2007, Table 4.7a 'Annual pay - Gross (£)', United Kingdom, 2025 revised,
            for {ISSUE}. Written by {SCRIPT} from the member '{ASHE4_MEMBER}' of the
            pinned zip, as scripts/build_uk_occupation_packages.py writes Table 2.

            Every sheet but the notes is ported: all employee jobs, male, female,
            full-time, part-time, and the four sex by working-pattern sheets. Rows are
            the SIC 2007 sections (sic2007_section) and two-digit divisions
            (sic2007_division), the summary rows 'All Industries and Services', 'All
            Index of Production Industries' and 'All Service Industries'
            (sic2007_summary_category) and 'NOT CLASSIFIED'
            (ashe_industry_classification); groupby sic2007_industry. Sections and
            divisions are both detail rows: select one level by its filter and never sum
            across levels. 'All Industries and Services' is all_classified, not all: on
            sheet 'All' it prints 24,882 thousand jobs against 24,889 thousand for all
            employees, and its sections sum to about the same. That it leaves out the
            jobs ONS could not classify to an industry is Chronicle's reading of those
            figures: the NOT CLASSIFIED row's jobs are printed 'x' on every sheet. The number
            of jobs (thousand; 'for indicative purposes only',
            footnote b), the median, the mean and the 10th to 90th percentiles of annual
            pay, with statistic estimate; the annual percentage changes are not ported,
            nor is Table 4.7b's CVs (a later wave).

            Not read here: each sheet's 'ALL EMPLOYEES' row, which equals the 'All
            employees' row of ons-ashe-table2-annual-pay-gross-2025-revised cell for cell
            on every sheet (the generator checks this) and is read there; and 'All
            Manufacturing', which equals section C cell for cell on every sheet (checked)
            and is read as section C. Cells ONS marks 'x' (CV over 20 per cent) or ':' (not
            applicable), and blank cells, carry no fact ({marked_total} cells); a row with such cells sits in a record
            set whose measures leave those columns out. {facts} facts.

            ASHE counts employee jobs, not people, from a 1% sample of HMRC PAYE records,
            and does not cover the self-employed (Notes sheet). The firm build reads the
            section rows' jobs and mean on sheet 'All'.
        """,
        block=block,
        record_sets=record_sets,
    )
    return {
        PACKAGES
        / "ons/ashe_table4_annual_pay_gross_2025_revised/source_package.yaml": text
    }


# ------------------------------------------------- VOA non-domestic rating stock, 2026

VOA_TABLES = (
    (
        "SOP2.1",
        "table_SOP2_1.csv",
        "K04000001",
        "voa-ndr-rv-bands-sector-england-wales-2026",
        "voa/ndr_rv_bands_sector_england_wales_2026",
        "england_and_wales",
    ),
    (
        "SOP2.2",
        "table_SOP2_2.csv",
        "E92000001",
        "voa-ndr-rv-bands-sector-england-2026",
        "voa/ndr_rv_bands_sector_england_2026",
        "england",
    ),
    (
        "SOP2.3",
        "table_SOP2_3.csv",
        "W92000004",
        "voa-ndr-rv-bands-sector-wales-2026",
        "voa/ndr_rv_bands_sector_wales_2026",
        "wales",
    ),
)
VOA_SECTORS = (
    ("all", None),
    ("retail", "retail"),
    ("offices", "offices"),
    ("industry", "industry"),
    ("other", "other"),
)
VOA_HEADER = [
    "rv_band",
    "count_all",
    "total_rv_all",
    "count_retail",
    "total_rv_retail",
    "count_offices",
    "total_rv_offices",
    "count_industry",
    "total_rv_industry",
    "count_other",
    "total_rv_other",
]


def voa_band(text: str) -> str:
    if text.endswith(" and over"):
        return text[: -len(" and over")].replace(",", "") + "_and_over"
    low, high = (part.strip().replace(",", "") for part in text.split(" - "))
    return f"{low}_to_{high}"


def members_csv_rows(content: bytes, member: str) -> list[list[str]]:
    """The rows of one CSV member of the VOA zip, as printed."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        text = archive.read(member).decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text)))


def build_voa(content: bytes) -> dict[Path, str]:
    out: dict[Path, str] = {}
    totals = {}
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        members = {member: archive.read(member) for _, member, *_ in VOA_TABLES}
    for table, member, code, package_id, directory, place_slug in VOA_TABLES:
        cells = source_cells_from_source_rows(
            source_rows_from_delimited_text(
                members[member], metadata(member), sheet_name=member
            ),
            selected_rows=(),
        )
        grid = grid_of(cells)
        header = [grid[(member, 1, chr(ord("A") + index))] for index in range(11)]
        if header != VOA_HEADER:
            raise SystemExit(f"{member}: header {header!r}")
        last = max(number for (_, number, _) in grid)
        if grid[(member, last, "A")] != "Total":
            raise SystemExit(f"{member}: last row is not Total")
        totals[place_slug] = (grid[(member, last, "B")], grid[(member, last, "C")])
        bands = [(number, grid[(member, number, "A")]) for number in range(2, last)]
        labels = {voa_band(text): f"£{text}" for _, text in bands}
        if VALUE_LABELS["voa_ndr_rateable_value_band"]:
            if VALUE_LABELS["voa_ndr_rateable_value_band"] != labels:
                raise SystemExit(f"{member}: bands differ from Table SOP2.1")
        VALUE_LABELS["voa_ndr_rateable_value_band"] = labels
        rows = [
            row(
                voa_band(text),
                labels[voa_band(text)],
                number,
                text,
                ordinal=offset,
                filters={"voa_ndr_rateable_value_band": voa_band(text)},
            )
            for offset, (number, text) in enumerate(bands)
        ]
        # CSV rows are checked against the row's own values: declare the band each
        # row prints, as the MBIE bond rent packages do.
        for item in rows:
            item["source_row_dimensions"] = dict(item["filters"])
        rows.append(
            row("total", "All rateable value bands", last, "Total", ordinal=len(rows))
        )
        measures = []
        for sector, value in VOA_SECTORS:
            filters = {"voa_ndr_sector": value} if value else None
            name = (
                "all sectors"
                if value is None
                else VALUE_LABELS["voa_ndr_sector"][value]
            )
            count_column = chr(ord("A") + VOA_HEADER.index(f"count_{sector}"))
            rv_column = chr(ord("A") + VOA_HEADER.index(f"total_rv_{sector}"))
            measures.append(
                measure(
                    f"count_{sector}",
                    f"Number of rateable properties, {name}",
                    count_column,
                    concept="voa.ndr_rateable_properties",
                    evidence_url=VOA.source_page,
                    notes=(
                        f"Table {table} ({member}), column count_{sector}: the number "
                        "of rateable properties (hereditaments)."
                    ),
                    unit="count",
                    aggregation="sum",
                    ordinal=len(measures),
                    header=f"count_{sector}",
                    header_row=1,
                    labels=LABELS,
                    filters=filters,
                    authority="voa",
                )
            )
            measures.append(
                measure(
                    f"total_rv_{sector}",
                    f"Total rateable value, {name}",
                    rv_column,
                    concept="voa.ndr_total_rateable_value",
                    evidence_url=VOA.source_page,
                    notes=(
                        f"Table {table} ({member}), column total_rv_{sector}: total "
                        "rateable value, in £ thousand (see the package header)."
                    ),
                    unit="gbp",
                    aggregation="sum",
                    ordinal=len(measures),
                    header=f"total_rv_{sector}",
                    header_row=1,
                    labels=LABELS,
                    filters=filters,
                    value_scale=1000,
                    authority="voa",
                )
            )
        place = geography(code)
        sets, _ = split_by_markers(
            f"voa.ndr_stock_2026.{table.lower().replace('.', '_')}",
            grid,
            member,
            rows,
            measures,
            set(),
            [],
            place=place,
            provenance_class="administrative",
            sheet_name=member,
            period_type="month",
            period="2026-03",
            period_coverage={
                "start_date": "2026-03-31",
                "end_date": "2026-03-31",
                "basis": "calendar",
                "source_period_label": "as at 31 March 2026",
                "notes": (
                    "Stock as at 31 March 2026; the release describes it as the stock "
                    "on the 2023 central and local rating lists."
                ),
            },
            entity="firm",
            entity_role="non_domestic_rateable_property",
            domain="non_domestic_rating_stock",
            groupby_dimension="voa_ndr_rateable_value_band",
        )
        facts = fact_count(sets)
        block = artifact_block(
            VOA,
            f"Non-domestic rating: stock of properties, March 2026, Table {table}: number "
            "of rateable properties and total rateable value by sector and rateable value "
            f"band, {place['geography_name']}",
            "ndr_stock_of_properties_2026",
            "zip_delimited_text_full_rows",
            "zip archive CSV member full-row parse with source-row cells",
        )
        block["archive_member"] = member
        block["sheet_name"] = member
        out[PACKAGES / directory / "source_package.yaml"] = package(
            package_id=package_id,
            label=(
                f"VOA non-domestic rating stock of properties, March 2026, Table {table}: "
                f"properties and rateable value by sector and rateable value band, "
                f"{place['geography_name']}"
            ),
            header=f"""
                HM Revenue & Customs (Valuation Office), Non-domestic rating: stock of
                properties, March 2026 (published 14 May 2026), Table {table}
                ({member}): the number of rateable properties and their total rateable
                value by sector and rateable value band, {place["geography_name"]}, as
                at 31 March 2026 on the 2023 rating list, for {ISSUE}. Written by
                {SCRIPT} from the pinned zip, which the three voa-ndr-rv-bands-sector-*
                packages share.

                One record set: each row is a rateable value band as printed (£), or the
                Total row; each measure is a count or a total rateable value, for all
                sectors or for one of the VOA's four sector groups: retail, offices,
                industry and other. The CSV states no unit. Total rateable value is in
                £ thousand: the VOA's variable names file for the release,
                ndr_sop_variable_names.csv (not in this zip), reads 'Total rateable
                value (GBP thousands)', and the release commentary gives 2.14 million
                properties and £70.9 billion for Table SOP2.1's Total, which the
                generator checks. {facts} facts.

                The unit counted is a rateable property (hereditament), not a firm: the
                facts carry entity firm only because Chronicle has no property entity,
                with entity_role non_domestic_rateable_property. England and Wales only:
                Scotland and Northern Ireland keep their own valuation rolls. Table
                SOP1.1 lists the central rating list's rateable value separately.
                Tables SOP2.2 (England) and SOP2.3 (Wales) are rounded on their own,
                so their sum need not equal SOP2.1. Table SOP2.1's Total equals Table
                SOP1.2's 'All Properties' row (the generator checks this); SOP1.2 and
                SOP3 are not ported in this wave.
            """,
            block=block,
            record_sets=sets,
        )
    properties, value = totals["england_and_wales"]
    sop12 = members_csv_rows(content, "table_SOP1_2.csv")
    (all_properties,) = [line for line in sop12 if line[1] == "All Properties"]
    if [all_properties[2], all_properties[3]] != [str(properties), str(value)]:
        raise SystemExit("SOP2.1 Total no longer equals SOP1.2's All Properties")
    if round(properties / 10_000) != 214 or round(value / 100_000) != 709:
        raise SystemExit(
            "SOP2.1 total no longer matches 2.14 million and £70.9 billion"
        )
    return out


def ods_grid(source: Artifact, *, numeric_text: bool = False) -> dict:
    return grid_of(
        source_cells_from_ods(
            source.read(), metadata(source.filename), coerce_numeric_text=numeric_text
        )
    )


def outputs() -> dict[Path, str]:
    files: dict[Path, str] = {}
    for source in ARTIFACTS:
        source.read()
        files[source.path.parent / "manifest.yaml"] = source.manifest()
    files.update(build_ct(ods_grid(CT)))
    files.update(build_rd(ods_grid(RD, numeric_text=True)))
    files.update(build_ea(ods_grid(EA)))
    files.update(
        build_bpe(
            grid_of(
                source_cells_from_xlsx(
                    BPE.read(),
                    metadata(BPE.filename),
                    sheets=(
                        "Contents",
                        "notes for accessible tables",
                        *(f"Table {table}" for table in BPE_TABLES),
                    ),
                )
            )
        )
    )
    files.update(
        build_ashe4(
            zip_member_grid(ASHE4.read(), ASHE4_MEMBER),
            zip_member_grid(table2_zip(), ASHE2_MEMBER),
        )
    )
    files.update(build_voa(VOA.read()))
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare the generated files with the committed ones instead of writing",
    )
    args = parser.parse_args(argv)
    stale = []
    for path, text in outputs().items():
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(path.relative_to(ROOT))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    if stale:
        print("Out of date:", *stale, sep="\n  ")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
