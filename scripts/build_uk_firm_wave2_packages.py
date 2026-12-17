"""Generate the UK firm source packages of PolicyEngine/chronicle#484, wave 2.

Run from the repository root:

    uv run python scripts/build_uk_firm_wave2_packages.py

``--check`` compares the generated package YAML with the committed files instead of
writing. It reuses the helpers of ``scripts/build_uk_firm_wave1b_packages.py`` and
reads files wave 1 already pinned, so it writes no manifest of its own:

- ONS ASHE Table 4 (industry by two-digit SIC), 2025 revised, Table 4.7b, the
  coefficients of variation for Table 4.7a.
- VOA non-domestic rating stock of properties, March 2026, Table SOP1.2 (property
  types) and Tables SOP3.1 and SOP3.2 (stock by administrative area, 2024 to 2026).

Chronicle stores the published cells only. Sums, shares, ratios and any mapping of
these rows onto the firm model's categories are consumer work (Microcosm).
"""

from __future__ import annotations

import argparse
import io
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_uk_firm_wave1b_packages as wave1b  # noqa: E402
from build_uk_firm_wave1_packages import (  # noqa: E402
    ISSUE as WAVE1_ISSUE,
)
from build_uk_firm_wave1_packages import (  # noqa: E402
    PACKAGES,
    ROOT,
    artifact_block,
    guard,
    measure,
)
from build_uk_firm_wave1_packages import grid_of, metadata  # noqa: E402
from build_uk_occupation_packages import (  # noqa: E402
    ASHE_COLUMNS,
    ASHE_SHEETS,
    CV_NOTES_QUOTES,
    NOTES_QUOTES,
    sheet_text,
    squeeze,
)

from chronicle.geography_names import (  # noqa: E402
    canonical_geography_level,
    canonical_geography_name,
)
from chronicle.sources.rows import (  # noqa: E402
    source_cells_from_source_rows,
    source_rows_from_delimited_text,
)

SCRIPT = "scripts/build_uk_firm_wave2_packages.py"
ISSUE = "PolicyEngine/chronicle#484"
EXTRACTED_AT = "2026-12-17"
assert WAVE1_ISSUE.endswith("#483"), WAVE1_ISSUE

LABELS = wave1b.LABELS
VALUE_LABELS = wave1b.VALUE_LABELS
VALUE_LABELS["statistic"]["coefficient_of_variation"] = "Coefficient of variation"
row = wave1b.row
package = wave1b.package
fact_count = wave1b.fact_count
split_by_markers = wave1b.split_by_markers


# ------------------------------------------------- ONS ASHE Table 4.7b, 2025 revised

ASHE4 = wave1b.ASHE4
ASHE4A_MEMBER = wave1b.ASHE4_MEMBER
ASHE4B_MEMBER = "sic07 Industry (2) Table 4.7b   Annual pay - Gross 2025 CV.xlsx"
ASHE2B_MEMBER = "Occupation SOC20 (2) Table 2.7b   Annual pay - Gross 2025 CV.xlsx"
# Not values: 'x' is a CV over 20 per cent (the estimate is suppressed), ':' not
# applicable, '.' unavailable (the CV key). The Table 2 CV packages treat '.' the same
# way; in this edition it is printed only in the percentage-change columns.
ASHE_CV_MARKERS = {"x", ":", ".", None}


def ashe_cv_measure(sheet: str, population: str, spec: tuple) -> dict:
    measure_id, column, header_row, header = spec
    if measure_id == "jobs":
        concept, label, aggregation = (
            "ons.ashe_annual_pay_jobs",
            "Number of jobs",
            "sum",
        )
        what = (
            "the number of jobs (thousand) in the gross annual pay estimates, which "
            "ONS calls 'for indicative purposes only' (footnote b)"
        )
    elif measure_id in {"median", "mean"}:
        concept, aggregation = "ons.ashe_gross_annual_pay", measure_id
        label = f"{measure_id.capitalize()} gross annual pay"
        what = f"{measure_id} gross annual pay (£)"
    else:
        concept, aggregation = "ons.ashe_gross_annual_pay", "quantile"
        label = f"{header}th percentile of gross annual pay"
        what = f"the {header}th percentile of gross annual pay (£)"
    # A concept of its own, as the Table 2 CV packages have, so a CV is never read
    # as pay or jobs; unit percent and no scale, the jobs CV included.
    return measure(
        measure_id,
        f"Coefficient of variation: {label[0].lower()}{label[1:]}",
        column,
        concept=f"{concept}_coefficient_of_variation",
        evidence_url=ASHE4.source_page,
        notes=(
            f"ASHE Table 4.7b (2025 revised), sheet '{sheet}', column {column}: the "
            f"coefficient of variation (per cent) of {what}, {population}, United "
            "Kingdom."
        ),
        unit="percent",
        aggregation=aggregation,
        ordinal=[item[0] for item in ASHE_COLUMNS].index(measure_id),
        header=header,
        header_row=header_row,
        labels=LABELS,
        filters={"earnings_percentile": header} if aggregation == "quantile" else None,
    )


def ashe4_rows(estimates: dict, cvs: dict, sheet: str) -> tuple[list[dict], int, int]:
    """Table 4.7a's row specs for ``sheet``, checked against Table 4.7b's labels.

    Returns the rows, the section C row and the 'All Manufacturing' row. The rows
    are those wave 1's ons-ashe-table4-annual-pay-gross-2025-revised reads, so the
    CVs take their estimates' filters.
    """
    (footnote,) = [
        number
        for (name, number, column), value in cvs.items()
        if name == sheet
        and column == "A"
        and isinstance(value, str)
        and squeeze(value).startswith("a Employees")
    ]
    rows: list[dict] = []
    section_c = manufacturing = None
    for row_number in range(7, footnote):
        text = cvs.get((sheet, row_number, "A"))
        code = cvs.get((sheet, row_number, "B"))
        if (
            estimates.get((sheet, row_number, "A")),
            estimates.get((sheet, row_number, "B")),
        ) != (
            text,
            code,
        ):
            raise SystemExit(f"{sheet}!A{row_number}: 4.7b row differs from 4.7a's")
        if text in (None, ""):
            continue
        name = squeeze(text)
        guards = None
        if name in wave1b.ASHE_SUMMARY:
            value = wave1b.ASHE_SUMMARY[name]
            filters = {"sic2007_summary_category": value}
            value_id = f"summary_{value}"
            label = VALUE_LABELS["sic2007_summary_category"][value]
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
                value_id, label = f"section_{bare.lower()}", wave1b.SIC_SECTIONS[bare]
                if bare == "C":
                    section_c = row_number
            elif bare.isdigit():
                division = f"{int(bare):02d}"
                divisions = VALUE_LABELS["sic2007_division"]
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
    return rows, section_c, manufacturing


def build_ashe4_cv(estimates: dict, cvs: dict, table2_cvs: dict) -> dict[Path, str]:
    notes = sheet_text(estimates, "Notes")
    for quote in NOTES_QUOTES:
        if squeeze(quote) not in notes:
            raise SystemExit(f"ASHE Table 4.7a Notes: missing {quote!r}")
    cv_notes = sheet_text(cvs, "CV notes")
    for quote in CV_NOTES_QUOTES:
        if squeeze(quote) not in cv_notes:
            raise SystemExit(f"ASHE Table 4.7b CV notes: missing {quote!r}")
    record_sets: list[dict] = []
    marked_total = 0
    zero_jobs_cvs = 0
    unavailable = 0
    for sheet, sex, pattern, population in ASHE_SHEETS:
        title = cvs[(sheet, 1, "A")]
        if (
            "Coefficients of variation for Annual pay - Gross (£) - For "
            f"{population}a: United Kingdom 2025"
        ) not in title:
            raise SystemExit(f"{sheet}: title {title!r}")
        for _, column, header_row, header in ASHE_COLUMNS:
            if cvs[(sheet, header_row, column)] != header:
                raise SystemExit(f"{sheet}!{column}{header_row}: header moved")
        # The ALL EMPLOYEES row repeats Table 2.7b's All employees row, cell for cell.
        if cvs[(sheet, 6, "A")] != "ALL EMPLOYEES" or table2_cvs[(sheet, 6, "A")] != (
            "All employees"
        ):
            raise SystemExit(f"{sheet}: all employees rows moved")
        for _, column, _, _ in ASHE_COLUMNS:
            if cvs.get((sheet, 6, column)) != table2_cvs.get((sheet, 6, column)):
                raise SystemExit(f"{sheet}!{column}6 differs from Table 2.7b's")
        rows, section_c, manufacturing = ashe4_rows(estimates, cvs, sheet)
        for _, column, _, _ in ASHE_COLUMNS:
            if cvs.get((sheet, manufacturing, column)) != cvs.get(
                (sheet, section_c, column)
            ):
                raise SystemExit(
                    f"{sheet}!{column}{manufacturing} differs from section C"
                )
        # A CV is a fact exactly where its estimate is one in the 4.7a package, and
        # an estimate ONS suppresses ('x') has its CV printed 'x' too, and only then.
        for item in rows:
            for _, column, _, _ in ASHE_COLUMNS:
                key = (sheet, item["row_number"], column)
                if (estimates.get(key) == "x") != (cvs.get(key) == "x"):
                    raise SystemExit(f"{sheet}!{column}{key[1]}: 'x' differs")
                if wave1b.is_number(estimates.get(key)) != wave1b.is_number(
                    cvs.get(key)
                ):
                    raise SystemExit(f"{sheet}!{column}{key[1]}: CV without estimate")
                if cvs.get(key) == ".":
                    unavailable += 1
                if column == "C" and cvs.get(key) == 0:
                    zero_jobs_cvs += 1
        sheet_slug = sheet.lower().replace("-", "_").replace(" ", "_")
        sets, marked = split_by_markers(
            f"ons.ashe_table4.2025_revised.annual_pay_gross_cv.{sheet_slug}",
            cvs,
            sheet,
            rows,
            [ashe_cv_measure(sheet, population, spec) for spec in ASHE_COLUMNS],
            ASHE_CV_MARKERS,
            [guard("A", 1, title, "table title")],
            provenance_class="survey_aggregate",
            survey_instrument="Annual Survey of Hours and Earnings",
            sheet_name=sheet,
            period_type="tax_year",
            period=2024,
            period_coverage=wave1b.ASHE_COVERAGE,
            entity="person",
            entity_role="employee_job",
            domain="employment_earnings",
            groupby_dimension="sic2007_industry",
            shared_filters={
                "sex": sex,
                "working_pattern": pattern,
                "statistic": "coefficient_of_variation",
            },
        )
        record_sets += sets
        marked_total += marked
    if not zero_jobs_cvs:
        raise SystemExit("Table 4.7b prints no jobs CV of 0: check the parse")
    facts = fact_count(record_sets)
    block = artifact_block(
        ASHE4,
        "ASHE Table 4 (industry by two-digit SIC 2007), Table 4.7b Coefficients of "
        "variation for Annual pay - Gross (£), United Kingdom, 2025 revised",
        "ashe_table4_2025_revised",
        "zip_xlsx_used_range",
        f"ZIP member xlsx used-range cell parse ({ASHE4B_MEMBER})",
    )
    block["extracted_at"] = EXTRACTED_AT
    block["archive_member"] = ASHE4B_MEMBER
    text = package(
        package_id="ons-ashe-table4-annual-pay-gross-cv-2025-revised",
        label=(
            "ONS ASHE Table 4.7b: coefficients of variation for gross annual pay by SIC "
            "2007 section and two-digit division, sex and working pattern, United "
            "Kingdom, 2025 revised"
        ),
        header=f"""
            ONS Annual Survey of Hours and Earnings (ASHE) Table 4, industry by two-digit
            SIC 2007, Table 4.7b 'Coefficients of variation for Annual pay - Gross (£)',
            United Kingdom, 2025 revised, for {ISSUE}. Written by {SCRIPT} from the
            member '{ASHE4B_MEMBER}' of the zip wave 1 pinned
            (db/data/ons/ashe_table4_2025_revised), as
            scripts/build_uk_occupation_packages.py writes Table 2.7b.

            The coefficient of variation (CV) ONS publishes for each estimate in Table
            4.7a (ons-ashe-table4-annual-pay-gross-2025-revised): 'The CV is the ratio
            of the standard error of an estimate to the estimate itself and is expressed
            as a percentage' (CV notes). Every sheet but the CV notes is ported, with the
            same rows, filters and groupby (sic2007_industry) as the 4.7a package: the
            SIC 2007 sections and two-digit divisions, the three summary rows and NOT
            CLASSIFIED. Table 4.7b prints the same labels and codes in the same rows as
            4.7a (the generator checks this). Each fact takes its estimate's concept with
            the suffix _coefficient_of_variation, so a CV is never read as pay or jobs,
            and keeps the estimate's aggregation and dimensions, with statistic
            coefficient_of_variation and unit percent (the jobs CV included: it is a
            percentage, not thousands of jobs). ONS colours the estimates by these CVs
            and suppresses those over 20 per cent; Chronicle reads no colours, so these
            facts carry the bands.

            Not read here: each sheet's 'ALL EMPLOYEES' row, which equals the 'All
            employees' row of ons-ashe-table2-annual-pay-gross-cv-2025-revised cell for
            cell on every sheet (the generator checks this) and is read there; and 'All
            Manufacturing', which equals section C cell for cell on every sheet (checked)
            and is read as section C. A cell marked 'x' (CV over 20 per cent; the
            estimate is suppressed, and 4.7a prints 'x' in exactly the same cells,
            checked) or ':' (not applicable), and blank cells, carry no fact
            ({marked_total} cells); a row with such cells sits in a record set whose
            measures leave those columns out. The CVs of the annual percentage changes
            are not ported (the changes are not ported either). A CV printed '.'
            ('unavailable' in the CV key) would carry no fact, as in the Table 2 CV
            packages; {unavailable} ported cells print it in this edition. Every CV fact
            sits in a cell whose 4.7a estimate is a fact, and the reverse (checked). A CV printed 0 (the jobs CV of
            'All Industries and Services' on sheets All, Male and Female) is a value and
            is ported. {facts} facts.
        """,
        block=block,
        record_sets=record_sets,
    )
    return {
        PACKAGES
        / "ons/ashe_table4_annual_pay_gross_cv_2025_revised/source_package.yaml": text
    }


# ------------------------------------------------- VOA non-domestic rating stock, 2026

VOA = wave1b.VOA
VOA_ENTITY = {
    "provenance_class": "administrative",
    "entity": "firm",
    "entity_role": "non_domestic_rateable_property",
    "domain": "non_domestic_rating_stock",
}
# The release's metadata zip, downloaded on 17 December 2026 (at Vahid's approval) to
# read its variable names; it holds no figures, so it is cited, not registered.
VOA_METADATA = (
    "the release's Metadata zip on its GOV.UK page (ndr_stock_metadata_2026.zip, "
    "134,689 bytes, sha256 2580175a…a446f, read 17 December 2026), whose "
    "ndr_sop_variable_names.csv"
)
VOA_UNIT_NOTE = (
    "The CSV states no unit. Total rateable value is in £ thousand: "
    f"{VOA_METADATA} reads 'Total rateable value (GBP thousands)' for Tables SOP1 "
    "and SOP2."
)
SOP3_RV_UNIT_NOTE = (
    "The CSV states no unit. Total rateable value is in £ thousand: each country's "
    "2026 cell equals the Total row of Table SOP2.1, SOP2.2 or SOP2.3 (checked), whose "
    f"total rateable value {VOA_METADATA} gives in 'GBP thousands'. The file has no "
    "entry for SOP3.2's year columns."
)
COUNT_NOTE = (
    "Every count is printed as a multiple of 10 (checked); the release's commentary "
    "says its counts are rounded to the nearest 10."
)
NORTH_NORTHAMPTONSHIRE = (
    "E06000061",
    ("E07000150", "E07000152", "E07000153", "E07000156"),
)
# The three countries' Total rows of Tables SOP2.1, SOP2.2 and SOP2.3, which wave 1's
# voa-ndr-rv-bands-sector-* packages read.
SOP2_TOTALS = {
    "K04000001": "table_SOP2_1.csv",
    "E92000001": "table_SOP2_2.csv",
    "W92000004": "table_SOP2_3.csv",
}
LABELS.update(
    {
        "voa_ndr_property_type_group": "VOA broad property type",
        "voa_ndr_property_type": "VOA property type",
        "voa_ndr_shop_type": "VOA shop type",
        "voa_ndr_property_classification": "VOA property type (any level)",
        "voa.geography_row": "Geography",
    }
)
VALUE_LABELS.update(
    {
        "voa_ndr_property_type_group": {},
        "voa_ndr_property_type": {},
        "voa_ndr_shop_type": {},
    }
)


def voa_month(year: int) -> dict:
    return {
        "start_date": f"{year}-03-31",
        "end_date": f"{year}-03-31",
        "basis": "calendar",
        "source_period_label": f"as at 31 March {year}",
        "notes": (
            f"Stock as at 31 March {year} on the 2023 local rating list: the release's "
            "background information says the time series' figures for '2024 onwards "
            "are based on the 2023 rating list'."
            if year < 2026
            else "Stock as at 31 March 2026; the release describes its stock as on "
            "the 2023 central and local rating lists, and these tables give the local "
            "list."
        ),
    }


def voa_grid(content: bytes, member: str) -> dict:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        payload = archive.read(member)
    return grid_of(
        source_cells_from_source_rows(
            source_rows_from_delimited_text(
                payload, metadata(member), sheet_name=member
            ),
            selected_rows=(),
        )
    )


def column_letter(index: int) -> str:
    return chr(ord("A") + index)


def sop2_totals(content: bytes) -> dict[str, tuple[int, int]]:
    """Each country's SOP2.x Total row: (properties, total rateable value)."""
    totals = {}
    for code, member in SOP2_TOTALS.items():
        grid = voa_grid(content, member)
        last = max(number for (_, number, _) in grid)
        if grid[(member, last, "A")] != "Total":
            raise SystemExit(f"{member}: last row is not Total")
        totals[code] = (grid[(member, last, "B")], grid[(member, last, "C")])
    return totals


def voa_count_measure(column: str, header: str, table: str, member: str, ordinal: int):
    return measure(
        "count",
        "Number of rateable properties",
        column,
        concept="voa.ndr_rateable_properties",
        evidence_url=VOA.source_page,
        notes=(
            f"Table {table} ({member}), column {header}: the number of rateable "
            "properties (hereditaments)."
        ),
        unit="count",
        aggregation="sum",
        ordinal=ordinal,
        header=header,
        header_row=1,
        labels=LABELS,
        authority="voa",
    )


def voa_rv_measure(column: str, header: str, table: str, member: str, ordinal: int):
    return measure(
        "total_rv",
        "Total rateable value",
        column,
        concept="voa.ndr_total_rateable_value",
        evidence_url=VOA.source_page,
        notes=(
            f"Table {table} ({member}), column {header}: total rateable value, in £ "
            "thousand (see the package header)."
        ),
        unit="gbp",
        aggregation="sum",
        ordinal=ordinal,
        header=header,
        header_row=1,
        labels=LABELS,
        value_scale=1000,
        authority="voa",
    )


# ------------------------------------------------- Table SOP1.2, property types

SOP12 = "table_SOP1_2.csv"
SOP12_PLACES = (("engwal", "K04000001"), ("eng", "E92000001"), ("wal", "W92000004"))
SOP12_HEADER = ["prop_type_code", "description"] + [
    f"{statistic}_{place}"
    for place, _ in SOP12_PLACES
    for statistic in ("count", "total_rv", "mean_rv", "median_rv")
]
SOP12_MARKERS = {"[c]"}


def sop12_rows(grid: dict) -> tuple[int, list[dict], dict]:
    """The All Properties row number, the other rows, and each row's parent."""
    last = max(number for (name, number, _) in grid if name == SOP12)
    if (grid[(SOP12, 2, "A")], grid[(SOP12, 2, "B")]) != ("[z]", "All Properties"):
        raise SystemExit(f"{SOP12}: row 2 is not All Properties")
    rows: list[dict] = []
    parents: dict[int, int] = {}
    group = detail = None
    for number in range(3, last + 1):
        code = str(grid[(SOP12, number, "A")])
        name = grid[(SOP12, number, "B")]
        # The level is the code's form; the parent is the row above at the next
        # level up (FD, FE, NT and NX sit under U), as the table orders them.
        if len(code) == 1 and code.isalpha():
            dimension, group, parent = "voa_ndr_property_type_group", number, 2
            label = name
        elif len(code) == 2 and code.isalpha():
            if group is None:
                raise SystemExit(f"{SOP12}!A{number}: detailed type before a group")
            dimension, detail, parent = "voa_ndr_property_type", number, group
            label = f"{name} ({grid[(SOP12, group, 'B')]})"
        elif len(code) == 3 and code[:2].isalpha() and code[2].isdigit():
            if detail is None or str(grid[(SOP12, detail, "A")]) != code[:2]:
                raise SystemExit(f"{SOP12}!A{number}: shop type not under its type")
            dimension, parent = "voa_ndr_shop_type", detail
            label = f"{name} ({grid[(SOP12, detail, 'B')]})"
        else:
            raise SystemExit(f"{SOP12}!A{number}: unexpected code {code!r}")
        value = code.lower()
        VALUE_LABELS[dimension][value] = label
        parents[number] = parent
        spec = row(
            value,
            label,
            number,
            name,
            ordinal=len(rows),
            column="B",
            filters={dimension: value},
            guards=[guard("A", number, code, "property type code")],
        )
        # CSV rows are checked against the row's own values: declare the type each
        # row prints, as wave 1's VOA packages declare their bands.
        spec["source_row_dimensions"] = dict(spec["filters"])
        rows.append(spec)
    return last, rows, parents


def sop12_check_sums(grid: dict, rows: list[dict], parents: dict, last: int) -> None:
    """Children sum to their parent, within the VOA's rounding."""
    for place, _ in SOP12_PLACES:
        for statistic, tolerance in (("count", 10), ("total_rv", 1)):
            column = column_letter(SOP12_HEADER.index(f"{statistic}_{place}"))
            sums: dict[int, int] = {}
            children: dict[int, int] = {}
            suppressed: set[int] = set()
            for number, parent in parents.items():
                value = grid[(SOP12, number, column)]
                if value == "[c]":
                    suppressed.add(parent)
                    continue
                sums[parent] = sums.get(parent, 0) + value
                children[parent] = children.get(parent, 0) + 1
            for parent, total in sums.items():
                printed = grid[(SOP12, parent, column)]
                if parent in suppressed:
                    if total > printed + tolerance * children[parent]:
                        raise SystemExit(f"{SOP12}!{column}{parent}: children exceed")
                    continue
                if abs(total - printed) > tolerance * children[parent]:
                    raise SystemExit(
                        f"{SOP12}!{column}{parent}: children sum to {total}, "
                        f"not {printed}"
                    )


def build_sop12(content: bytes, totals: dict) -> dict[Path, str]:
    grid = voa_grid(content, SOP12)
    header = [grid[(SOP12, 1, column_letter(i))] for i in range(len(SOP12_HEADER))]
    if header != SOP12_HEADER:
        raise SystemExit(f"{SOP12}: header {header!r}")
    last, rows, parents = sop12_rows(grid)
    levels = [next(iter(item["filters"])) for item in rows]
    levels_wanted = ("voa_ndr_property_type_group", "voa_ndr_property_type")
    if [levels.count(name) for name in (*levels_wanted, "voa_ndr_shop_type")] != [
        6,
        35,
        4,
    ]:
        raise SystemExit(f"{SOP12}: expected 6 broad, 35 detailed and 4 shop types")
    sop12_check_sums(grid, rows, parents, last)
    for place, _ in SOP12_PLACES:
        column = column_letter(SOP12_HEADER.index(f"count_{place}"))
        for number in range(2, last + 1):
            value = grid[(SOP12, number, column)]
            if value != "[c]" and value % 10:
                raise SystemExit(f"{SOP12}!{column}{number}: count {value}")
    # Mean and median are in £ thousand, as total rateable value is: the mean checks
    # against total / count, and Table SOP1.2's hypermarkets print a median of 1510
    # against a mean of 1320.2, which only thousands of pounds can be.
    (cs8,) = [item["row_number"] for item in rows if item["value_id"] == "cs8"]
    if (grid[(SOP12, cs8, "E")], grid[(SOP12, cs8, "F")]) != (1320.2, 1510):
        raise SystemExit(f"{SOP12}: CS8 mean and median moved")
    record_sets: list[dict] = []
    marked_total = 0
    for place, code in SOP12_PLACES:
        columns = {
            statistic: column_letter(SOP12_HEADER.index(f"{statistic}_{place}"))
            for statistic in ("count", "total_rv", "mean_rv", "median_rv")
        }
        count = grid[(SOP12, 2, columns["count"])]
        value = grid[(SOP12, 2, columns["total_rv"])]
        if (count, value) != totals[code]:
            raise SystemExit(f"{SOP12}: All Properties differs from SOP2 ({place})")
        mean = grid[(SOP12, 2, columns["mean_rv"])]
        if abs(value / count - mean) > 0.1:
            raise SystemExit(f"{SOP12}: All Properties mean {mean} ({place})")
        measures = [
            voa_count_measure(columns["count"], f"count_{place}", "SOP1.2", SOP12, 0),
            voa_rv_measure(
                columns["total_rv"], f"total_rv_{place}", "SOP1.2", SOP12, 1
            ),
        ]
        for ordinal, statistic in ((2, "mean"), (3, "median")):
            measures.append(
                measure(
                    f"{statistic}_rv",
                    f"{statistic.capitalize()} rateable value",
                    columns[f"{statistic}_rv"],
                    concept="voa.ndr_rateable_value",
                    evidence_url=VOA.source_page,
                    notes=(
                        f"Table SOP1.2 ({SOP12}), column {statistic}_rv_{place}: the "
                        f"{statistic} rateable value of a property, in £ thousand (see "
                        "the package header)."
                    ),
                    unit="gbp",
                    aggregation=statistic,
                    ordinal=ordinal,
                    header=f"{statistic}_rv_{place}",
                    header_row=1,
                    labels=LABELS,
                    value_scale=1000,
                    authority="voa",
                )
            )
        place_block = dict(wave1b.geography(code))
        common = dict(
            sheet_name=SOP12,
            period_type="month",
            period="2026-03",
            period_coverage=voa_month(2026),
            groupby_dimension="voa_ndr_property_classification",
            **VOA_ENTITY,
        )
        guards = [guard("A", 2, "[z]", "property type code")]
        # All Properties: its count and total rateable value repeat SOP2's Total row
        # (checked above) and are read there; its mean and median are read here.
        all_row = row(
            "all", "All properties", 2, "All Properties", ordinal=0, column="B"
        )
        sets, _ = split_by_markers(
            f"voa.ndr_stock_2026.sop1_2.{place}.all_properties",
            grid,
            SOP12,
            [all_row],
            measures[2:],
            set(),
            guards,
            place=place_block,
            **common,
        )
        record_sets += sets
        sets, marked = split_by_markers(
            f"voa.ndr_stock_2026.sop1_2.{place}",
            grid,
            SOP12,
            rows,
            measures,
            SOP12_MARKERS,
            [],
            place=place_block,
            **common,
        )
        record_sets += sets
        marked_total += marked
    facts = fact_count(record_sets)
    block = artifact_block(
        VOA,
        "Non-domestic rating: stock of properties, March 2026, Table SOP1.2: number of "
        "rateable properties and rateable value by property type, England and Wales "
        "together, England, and Wales",
        "ndr_stock_of_properties_2026",
        "zip_delimited_text_full_rows",
        "zip archive CSV member full-row parse with source-row cells",
    )
    block["extracted_at"] = EXTRACTED_AT
    block["archive_member"] = SOP12
    block["sheet_name"] = SOP12
    text = package(
        package_id="voa-ndr-property-types-2026",
        label=(
            "VOA non-domestic rating stock of properties, March 2026, Table SOP1.2: "
            "properties and rateable value by property type, England and Wales "
            "together, England, and Wales"
        ),
        header=f"""
            HM Revenue & Customs (Valuation Office), Non-domestic rating: stock of
            properties, March 2026 (published 14 May 2026), Table SOP1.2 ({SOP12}): the
            number of rateable properties, their total rateable value and the mean and
            median rateable value, by property type, for England and Wales together,
            England, and Wales, as at 31 March 2026 on the 2023 rating list, for {ISSUE}. Written by
            {SCRIPT} from the zip wave 1 pinned (db/data/voa/ndr_stock_of_properties_2026).

            The release's background information says common primary descriptions 'are
            grouped together to form Property Type', with '6 broad property types and 35
            more detailed property types as shown in Table SOP1.2', a classification
            separate from the special category (SCat) codes behind wave 1's
            voa_ndr_sector. So these rows use dimensions of their own, one per level,
            each row carrying only its own level's filter:
            voa_ndr_property_type_group (the six broad types, codes C, E, U, I, L and
            M), voa_ndr_property_type (the 35 two-letter types) and voa_ndr_shop_type
            (CS7, CS8, CS9 and CS1, the four kinds of shop under CS); groupby
            voa_ndr_property_classification. Each level is a partition of its parent:
            select one level by its filter and never sum across levels. A type's parent
            is the row above it at the next level up, as the table orders them (Docks,
            Electricity companies, Bus stations and Other utilities sit under U
            Utilities); value labels name the parent. Children sum to their parent
            within the rounding (checked). Microcosm's 'sector' level for this table is
            voa_ndr_property_type_group, not voa_ndr_sector.

            {VOA_UNIT_NOTE} The same file gives the mean and median in £ thousand
            ('Average rateable value (GBP thousands) ... total rateable value divided by
            total number of rateable properties'; 'Median rateable value (GBP
            thousands)'), and the table agrees: each country's mean checks against its
            total rateable value over its count, and the 30 hypermarkets (CS8) in
            England and Wales print a mean of 1320.2 and a median of 1510. The generator
            checks both. {COUNT_NOTE}

            Not read here: the All Properties row's count and total rateable value,
            which equal the Total rows of Tables SOP2.1, SOP2.2 and SOP2.3 that wave 1's
            voa-ndr-rv-bands-sector-* packages read (checked); its mean and median are
            read here. Cells the VOA prints '[c]' (Wales's hypermarkets, all four
            columns) carry no fact ({marked_total} cells); they are not derived from the
            other cells either. {facts} facts.

            The unit counted is a rateable property (hereditament), not a firm: the facts
            carry entity firm only because Chronicle has no property entity, with
            entity_role non_domestic_rateable_property, as wave 1's VOA packages do.
            England and Wales only, local rating list: Table SOP1.1 lists the central
            rating list separately.
        """,
        block=block,
        record_sets=record_sets,
    )
    return {PACKAGES / "voa/ndr_property_types_2026/source_package.yaml": text}


# ------------------------------------------------- Tables SOP3.1 and SOP3.2, by area

SOP3_TABLES = (
    (
        "SOP3.1",
        "table_SOP3_1.csv",
        "count",
        "voa-ndr-stock-count-by-area-2026",
        "ndr_stock_count_by_area_2026",
        "number of rateable properties",
        "properties",
    ),
    (
        "SOP3.2",
        "table_SOP3_2.csv",
        "total_rv",
        "voa-ndr-stock-rv-by-area-2026",
        "ndr_stock_rv_by_area_2026",
        "total rateable value",
        "total rateable value",
    ),
)
SOP3_HEADER = ["geography", "abolished_year", "ba_code", "area_code", "area_name"] + [
    str(year) for year in range(2011, 2027)
]
SOP3_YEARS = (2024, 2025, 2026)
# Geography kinds as the tables name them, and the level and vintage each takes, as
# the council tax stock packages (scripts/build_uk_408_packages.py) type them.
SOP3_KINDS = {
    "ENGWAL": ("country", "gss_2025"),
    "NATL": ("country", "gss_2025"),
    "REGL": ("region", "gss_2025"),
    "CTYMET": ("county", "gss_2025"),
    "LAUA": ("local_authority", "lad_2025"),
}
SOP3_ABOLISHED = 36


def sop3_geography(kind: str, code: str, name: str) -> dict:
    level, vintage = SOP3_KINDS[kind]
    if code.startswith("E13"):
        # Inner and Outer London print among the CTYMET rows; other packages type
        # them as regions.
        level = "region"
    known = canonical_geography_level(code)
    if known is not None and known != level:
        raise SystemExit(f"{code}: register level {known}, table kind {kind}")
    return {
        "geography_id": code,
        "geography_level": level,
        "geography_name": canonical_geography_name(code) or name,
        "geography_vintage": vintage,
    }


def build_sop3(content: bytes, totals: dict) -> dict[Path, str]:
    out: dict[Path, str] = {}
    for table, member, statistic, package_id, directory, what, short in SOP3_TABLES:
        record_sets: list[dict] = []
        kinds: dict[str, int] = {}
        grid = voa_grid(content, member)
        header = [grid[(member, 1, column_letter(i))] for i in range(len(SOP3_HEADER))]
        if header != SOP3_HEADER:
            raise SystemExit(f"{member}: header {header!r}")
        last = max(number for (name, number, _) in grid if name == member)
        year_columns = {
            year: column_letter(SOP3_HEADER.index(str(year))) for year in SOP3_YEARS
        }
        current: list[tuple[int, str, str, str]] = []
        abolished = 0
        for number in range(2, last + 1):
            kind = grid[(member, number, "A")]
            for year in range(2011, 2027):
                value = grid.get(
                    (member, number, column_letter(SOP3_HEADER.index(str(year))))
                )
                if not wave1b.is_number(value):
                    raise SystemExit(f"{member} row {number} {year}: {value!r}")
            if grid[(member, number, "B")] != "[z]":
                # An authority abolished in a reorganisation: the tables keep printing
                # it beside its successor, so its area is counted twice at this level.
                if kind != "LAUA":
                    raise SystemExit(f"{member} row {number}: abolished {kind}")
                abolished += 1
                continue
            if kind not in SOP3_KINDS:
                raise SystemExit(f"{member} row {number}: kind {kind!r}")
            current.append(
                (number, kind, grid[(member, number, "D")], grid[(member, number, "E")])
            )
        if abolished != SOP3_ABOLISHED:
            raise SystemExit(f"{member}: {abolished} abolished rows")
        codes = {grid[(member, number, "D")]: number for number in range(2, last + 1)}
        successor, predecessors = NORTH_NORTHAMPTONSHIRE
        for year, column in year_columns.items():
            if statistic == "count":
                for number in codes.values():
                    if grid[(member, number, column)] % 10:
                        raise SystemExit(f"{member} row {number}: count not in tens")
            if year == 2026 and statistic == "count":
                parts = sum(grid[(member, codes[c], column)] for c in predecessors)
                if parts != grid[(member, codes[successor], column)]:
                    raise SystemExit(f"{member}: abolished rows no longer overlap")
        for _, kind, _, _ in current:
            kinds[kind] = kinds.get(kind, 0) + 1
        by_code = {code: number for number, _, code, _ in current}
        index = 0 if statistic == "count" else 1
        for code in SOP2_TOTALS:
            printed = grid[(member, by_code[code], year_columns[2026])]
            if printed != totals[code][index]:
                raise SystemExit(f"{member}: {code} 2026 differs from SOP2's Total")
        # The current authorities, and the nine regions, sum to their country within
        # the rounding; counties and Inner and Outer London are not a partition.
        for year, column in year_columns.items():
            for country, members in (
                ("K04000001", [n for n, k, c, _ in current if k == "LAUA"]),
                ("E92000001", [n for n, k, c, _ in current if k == "REGL"]),
            ):
                total = sum(grid[(member, n, column)] for n in members)
                printed = grid[(member, by_code[country], column)]
                tolerance = (5 if statistic == "count" else 1) * len(members)
                if abs(total - printed) > tolerance:
                    raise SystemExit(f"{member} {year}: {country} sums to {total}")
        for year, column in year_columns.items():
            rows = []
            for number, kind, code, name in current:
                if year == 2026 and code in SOP2_TOTALS:
                    # Read as SOP2's Total row (checked above).
                    continue
                spec = row(
                    code.lower(),
                    name,
                    number,
                    code,
                    ordinal=len(rows),
                    column="D",
                    kind="total",
                    geography=sop3_geography(kind, code, name),
                    guards=[
                        guard("A", number, kind, "geography kind"),
                        guard("B", number, "[z]", "abolished year"),
                        guard("E", number, name, "area name"),
                    ],
                )
                rows.append(spec)
            build = voa_count_measure if statistic == "count" else voa_rv_measure
            sets, _ = split_by_markers(
                f"voa.ndr_stock_2026.{table.lower().replace('.', '_')}.{year}",
                grid,
                member,
                rows,
                [build(column, str(year), table, member, 0)],
                set(),
                [],
                place=sop3_geography("ENGWAL", "K04000001", "England and Wales"),
                sheet_name=member,
                period_type="month",
                period=f"{year}-03",
                period_coverage=voa_month(year),
                groupby_dimension="voa.geography_row",
                **VOA_ENTITY,
            )
            record_sets += sets
        facts = fact_count(record_sets)
        county_rows, authority_rows = kinds["CTYMET"], kinds["LAUA"]
        unit_note = SOP3_RV_UNIT_NOTE if statistic == "total_rv" else COUNT_NOTE
        (other,) = [item for item in SOP3_TABLES if item[0] != table]
        block = artifact_block(
            VOA,
            f"Non-domestic rating: stock of properties, March 2026, Table {table}: {what} "
            "by administrative area, England and Wales, 31 March 2024 to 2026",
            "ndr_stock_of_properties_2026",
            "zip_delimited_text_full_rows",
            "zip archive CSV member full-row parse with source-row cells",
        )
        block["extracted_at"] = EXTRACTED_AT
        block["archive_member"] = member
        block["sheet_name"] = member
        text = package(
            package_id=package_id,
            label=(
                f"VOA non-domestic rating stock of properties, March 2026, Table {table}: "
                f"{short} by administrative area, England and Wales, 31 March 2024 to "
                "2026"
            ),
            header=f"""
                HM Revenue & Customs (Valuation Office), Non-domestic rating: stock of
                properties, March 2026 (published 14 May 2026), Table {table} ({
                member
            }): the
                {what} by administrative area, as at 31 March 2024, 2025 and 2026, for
                {ISSUE}. Written by {SCRIPT} from the zip wave 1 pinned
                (db/data/voa/ndr_stock_of_properties_2026). Table {
                other[0]
            } is the package {other[3]}, with the
                same rows.

                A record set per year, each row an area: England and Wales, the
                two countries, the nine English regions, {county_rows} county rows
                (counties, metropolitan counties, and Inner and Outer London) and the
                {authority_rows} current local authorities, typed as
                the council tax stock packages type the same areas (Inner and Outer London
                as regions, beside London; vintage gss_2025, and lad_2025 for local
                authorities). Each row is a total for its area; groupby voa.geography_row.
                The current local authorities and the nine regions each sum to their country
                within the rounding (checked); counties cover only part of England, and
                Inner and Outer London overlap London, so neither is a partition.

                {unit_note}

                Ported years: 2024 to 2026, the years on the 2023 rating list (the release's
                background information: figures for 2011 to 2017 'are based on the 2010
                rating list; 2018–2023 are based on the 2017 rating list, and 2024 onwards
                are based on the 2023 rating list'); the firm build reads these years. The
                columns for 2011 to 2023 and the tables' '_reval' versions are published but
                not ported: they sit on earlier lists, at a different level of rateable
                value.

                Not read here: the 2026 cells of England and Wales together, England,
                and Wales, which equal the Total rows of Tables SOP2.1, SOP2.2 and SOP2.3 that wave 1's
                voa-ndr-rv-bands-sector-* packages read (checked); and the
                {abolished} rows of authorities with an abolished year (2019, 2021 or
                2023), such as Corby or Allerdale. The tables keep printing those through
                2026 beside the unitary authorities that replaced them (Corby, East
                Northamptonshire, Kettering and Wellingborough sum to North
                Northamptonshire). The metadata defines abolished_year, the column these
                tables share with the revaluation tables it lists, as the 'Calendar year
                that abolished areas were replaced with new areas due to local authority
                structural changes' ({VOA_METADATA}), so those rows would double count
                their successors. {facts} facts.

                The unit counted is a rateable property (hereditament), not a firm: the facts
                carry entity firm only because Chronicle has no property entity, with
                entity_role non_domestic_rateable_property, as wave 1's VOA packages do.
                England and Wales only, local rating list.
            """,
            block=block,
            record_sets=record_sets,
        )
        out[PACKAGES / "voa" / directory / "source_package.yaml"] = text
    return out


# ------------------------------------------------------------------ outputs


def outputs() -> dict[Path, str]:
    files: dict[Path, str] = {}
    content = ASHE4.read()
    files.update(
        build_ashe4_cv(
            wave1b.zip_member_grid(content, ASHE4A_MEMBER),
            wave1b.zip_member_grid(content, ASHE4B_MEMBER),
            wave1b.zip_member_grid(wave1b.table2_zip(), ASHE2B_MEMBER),
        )
    )
    voa = VOA.read()
    totals = sop2_totals(voa)
    files.update(build_sop12(voa, totals))
    files.update(build_sop3(voa, totals))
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
