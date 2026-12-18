"""Generate the HMRC Corporation Tax statistics 2026 packages of PolicyEngine/chronicle#484.

Run from the repository root:

    uv run python scripts/build_uk_firm_wave2_ct_packages.py

``--check`` compares the generated package YAML with the committed files instead of
writing. It reuses the helpers of ``scripts/build_uk_firm_wave1b_packages.py`` and reads
the workbook wave 1 pinned (db/data/hmrc/corporation_tax_statistics_2026), so it writes
no manifest of its own. One package per sheet:

- Table_1A: Corporate Tax receipts by type, 2020-21 to 2025-26.
- Table_1B: onshore and offshore Corporation Tax receipts by SIC section.
- Tables_3A,B: profits, losses, deductions and tax liabilities, 2019-20 to 2024-25.
- Tables_5A,B: the same by SIC section, 2024-25.
- Tables_10A,B: trading turnover by turnover band.
- Tables_11A,B: tax liability by estimated company size.
- Tables_12A,B: capital allowances by type.
- Tables_14A,B: capital allowances qualifying expenditure by type.

Wave 1 registered Tables 6A/6B and 9A/9B. A cell these sheets repeat from a table
already read is checked equal here and not read again. Chronicle stores the published
cells only; sums, shares and any mapping onto the firm model are consumer work.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_uk_firm_wave1b_packages as wave1b  # noqa: E402
from build_uk_firm_wave1_packages import (  # noqa: E402
    PACKAGES,
    ROOT,
    artifact_block,
    guard,
    measure,
)

SCRIPT = "scripts/build_uk_firm_wave2_ct_packages.py"
ISSUE = "PolicyEngine/chronicle#484"
EXTRACTED_AT = "2026-12-17"

CT = wave1b.CT
LABELS = wave1b.LABELS
VALUE_LABELS = wave1b.VALUE_LABELS
row = wave1b.row
package = wave1b.package
fact_count = wave1b.fact_count
fiscal_year = wave1b.fiscal_year
fy_slug = wave1b.fy_slug
is_number = wave1b.is_number
split_by_markers = wave1b.split_by_markers
require_quotes = wave1b.require_quotes
CT_COMMON = wave1b.CT_COMMON
CT9, CT6 = wave1b.CT9, wave1b.CT6

T1A, T1B = "Table_1A", "Table_1B"
T3, T5, T10, T11, T12, T14 = (
    "Tables_3A,B",
    "Tables_5A,B",
    "Tables_10A,B",
    "Tables_11A,B",
    "Tables_12A,B",
    "Tables_14A,B",
)
YEAR_COLUMNS = "BCDEFG"
PREFIX = "hmrc.ct_statistics_2026"
EDITION = (
    "HMRC Corporation Tax statistics 2026 (Accredited Official Statistics, published "
    "24 September 2026)"
)

# The OBR's October 2026 EFO (obr-efo-receipts-october-2026, table 4.8, cash receipts)
# prints 2025-26 outturn for eight of Table 1A's rows in £ billion to three places,
# equal to Table 1A's cells to the nearest £ million (checked below). The two are
# different publishers' assertions under different concepts, so they share no semantic
# key; set this to True to leave Table 1A's eight 2025-26 cells out instead.
LEAVE_OUT_OBR_OVERLAP = False
# Table 1A row -> OBR table 4.8 row, 2025-26 (OBR column D).
OBR_4_8_ROWS = {6: 16, 7: 19, 8: 14, 9: 38, 10: 39, 11: 45, 12: 46, 13: 47}

LABELS.update(
    {
        "hmrc_corporate_tax_type": "HMRC Corporate Tax type",
        "hmrc_ct_return_line": "Corporation Tax computation line",
        "hmrc_ct_rate_category": "Corporation Tax rate category",
        "hmrc_ct_turnover_band": "Trading turnover band",
        "hmrc_ct_company_size": "HMRC estimated company size",
        "hmrc_ct_capital_allowance_type": "Capital allowance type",
        "hmrc_ct_qualifying_expenditure_type": (
            "Capital allowances qualifying expenditure type"
        ),
    }
)
VALUE_LABELS["hmrc_ct_sector"].update(
    {
        "sections_n_and_o": (
            "N. Admin and Support Services; O. Public Admin, Defence and Social "
            "Services (HMRC's combined row in Table 1B)"
        ),
        "overseas_unclassified": "Overseas; unclassified (HMRC row U of Table 1B)",
    }
)


# ------------------------------------------------------------------ shared helpers


def expect(grid: dict, sheet: str, cells: dict[tuple[int, str], object]) -> None:
    """Fail unless each (row, column) of ``sheet`` holds the text given."""
    for (row_number, column), text in cells.items():
        value = grid.get((sheet, row_number, column))
        if value != text:
            raise SystemExit(
                f"{sheet}!{column}{row_number}: {value!r}, expected {text!r}"
            )


def same(grid: dict, here: tuple, there: tuple, *, tolerance: float = 0.0) -> None:
    """Fail unless two cells hold the same value (the same marker, or numbers within
    ``tolerance``)."""
    a, b = grid.get(here), grid.get(there)
    if a == b:
        return
    if is_number(a) and is_number(b) and abs(a - b) <= tolerance:
        return
    raise SystemExit(f"{here} = {a!r} but {there} = {b!r}")


def years(grid: dict, sheet: str, header_row: int, first: str, last: str) -> list:
    """The (column, financial-year label) pairs of a header row, checked."""
    labels = [grid.get((sheet, header_row, column)) for column in YEAR_COLUMNS]
    opening = int(first[:4])
    wanted = [f"{y}-{str(y + 1)[2:]}" for y in range(opening, opening + 6)]
    if labels != wanted or wanted[-1] != last:
        raise SystemExit(f"{sheet} row {header_row}: years {labels!r}")
    return list(zip(YEAR_COLUMNS, labels, strict=True))


def money(
    measure_id: str,
    label: str,
    column: str,
    header_row: int,
    header: object,
    *,
    concept: str,
    notes: str,
    filters: dict | None = None,
    ordinal: int = 0,
) -> dict:
    return measure(
        measure_id,
        label,
        column,
        concept=concept,
        evidence_url=CT.source_page,
        notes=notes,
        unit="gbp",
        aggregation="sum",
        ordinal=ordinal,
        header=header,
        header_row=header_row,
        labels=LABELS,
        filters=filters,
        value_scale=1_000_000,
        authority="hmrc",
    )


def count(
    measure_id: str,
    label: str,
    column: str,
    header_row: int,
    header: object,
    *,
    notes: str,
    filters: dict | None = None,
    ordinal: int = 0,
) -> dict:
    return measure(
        measure_id,
        label,
        column,
        concept="hmrc.ct_companies",
        evidence_url=CT.source_page,
        notes=notes,
        unit="count",
        aggregation="sum",
        ordinal=ordinal,
        header=header,
        header_row=header_row,
        labels=LABELS,
        filters=filters,
        authority="hmrc",
    )


def block(sheet: str, title: str) -> dict:
    result = artifact_block(
        CT,
        f"Corporation Tax statistics 2026, {title}",
        "corporation_tax_statistics_2026",
        "ods_used_range",
        f"ods used-range cell parse of sheet '{sheet}'",
    )
    result["extracted_at"] = EXTRACTED_AT
    return result


def sheet_guards(grid: dict, sheet: str, cells: dict[int, str]) -> list[dict]:
    """Guard cells in column A, from the rows and labels given."""
    return [
        guard("A", row_number, grid[(sheet, row_number, "A")], label)
        for row_number, label in cells.items()
    ]


def period_counts(record_sets: list[dict]) -> str:
    counts: dict[int, int] = {}
    for record in record_sets:
        counts[record["period"]] = counts.get(record["period"], 0) + len(
            record["rows"]
        ) * len(record["measures"])
    return ", ".join(
        f"{year}-{str(year + 1)[2:]}: {counts[year]}" for year in sorted(counts)
    )


LIABILITY_PERIOD_NOTE = wave1b.CT_PERIOD_NOTE
RECEIPTS_PERIOD_NOTE = (
    "Receipts in the financial year (1 April to 31 March) that heads the column. The "
    "sheet says no more about the year than its title, 'Corporate Tax receipts by type, "
    "2020-21 to 2025-26' (Table_1A A1); all tables of the 2026 edition were updated in "
    "September 2026 (Cover sheet)."
)
COMPANIES_NOTE = "rounded to the nearest 5 (A3 of the sheet)"


# ------------------------------------------------------------------ Table 1A

RECEIPT_TYPES = {
    6: (
        "Onshore Corporation Tax (excluding BL, BS, RPDT, EGL)",
        "onshore_corporation_tax",
        "Onshore Corporation Tax (excluding Bank Levy, Bank Surcharge, RPDT and EGL)",
    ),
    7: (
        "Offshore Corporation Tax (excluding EPL)",
        "offshore_corporation_tax",
        "Offshore Corporation Tax (excluding Energy Profits Levy)",
    ),
    8: (
        "Total onshore and offshore Corporation Tax",
        "onshore_and_offshore_corporation_tax",
        "Total onshore and offshore Corporation Tax",
    ),
    9: ("Bank Levy (BL)", "bank_levy", "Bank Levy"),
    10: ("Bank Surcharge (BS)", "bank_surcharge", "Bank Surcharge"),
    11: (
        "Residential Property Developer Tax (RPDT)",
        "residential_property_developer_tax",
        "Residential Property Developer Tax",
    ),
    12: ("Energy Profits Levy (EPL)", "energy_profits_levy", "Energy Profits Levy"),
    13: (
        "Electricity Generator Levy (EGL)",
        "electricity_generator_levy",
        "Electricity Generator Levy",
    ),
}
VALUE_LABELS["hmrc_corporate_tax_type"] = {
    value_id: label for _, value_id, label in RECEIPT_TYPES.values()
}
RECEIPTS = "hmrc.corporate_tax_receipts"


def obr_overlap(grid: dict) -> None:
    """Check the OBR's 2025-26 cash receipts outturn against Table 1A's column G."""
    import build_obr_efo_october_2026 as obr

    table = obr.october_workbook("receipts")["4.8"]
    if table.get((5, "D")) != "2025-26" or table.get((4, "D")) != "Outturn":
        raise SystemExit("OBR table 4.8: 2025-26 outturn column moved")
    for here, there in OBR_4_8_ROWS.items():
        hmrc = grid[(T1A, here, "G")]
        outturn = table[(there, "D")]
        if round(hmrc / 1000, 3) != round(outturn, 3):
            raise SystemExit(f"{T1A}!G{here} = {hmrc!r}; OBR 4.8 D{there} = {outturn}")


def build_1a(grid: dict) -> dict[Path, str]:
    require_quotes(
        grid,
        {
            T1A: [
                "Amounts in £ millions",
                "Some cells in this table are empty to indicate the tax or charge was "
                "not in operation that year",
            ]
        },
    )
    expect(
        grid,
        T1A,
        {(5, "A"): "Table 1A: Corporate Tax receipts by tax type"}
        | {(r, "A"): text for r, (text, _, _) in RECEIPT_TYPES.items()}
        | {(14, "A"): "All Corporate Taxes", (15, "A"): "End of worksheet"},
    )
    obr_overlap(grid)
    record_sets: list[dict] = []
    for column, label in years(grid, T1A, 5, "2020-21", "2025-26"):
        rows = [
            row(
                value_id,
                display,
                row_number,
                text,
                ordinal=offset,
                filters={"hmrc_corporate_tax_type": value_id},
                # The onshore and offshore rows sum to it.
                kind=(
                    "subtotal"
                    if value_id == "onshore_and_offshore_corporation_tax"
                    else None
                ),
            )
            for offset, (row_number, (text, value_id, display)) in enumerate(
                RECEIPT_TYPES.items()
            )
            if not (
                LEAVE_OUT_OBR_OVERLAP
                and label == "2025-26"
                and row_number in OBR_4_8_ROWS
            )
        ]
        rows.append(
            row("total", "All Corporate Taxes", 14, "All Corporate Taxes", ordinal=8)
        )
        sets, _ = split_by_markers(
            f"{PREFIX}.table1a.{fy_slug(label)}",
            grid,
            T1A,
            rows,
            [
                money(
                    "receipts",
                    f"Corporate Tax receipts, {label}",
                    column,
                    5,
                    label,
                    concept=RECEIPTS,
                    notes=(
                        f"Table 1A (sheet '{T1A}'), column {column}: Corporate Tax "
                        "receipts by tax type, 'Amounts in £ millions' (A3). An empty "
                        "cell means 'the tax or charge was not in operation that year' "
                        "(A4) and is no fact."
                    ),
                )
            ],
            {None},
            sheet_guards(
                grid,
                T1A,
                {1: "sheet title", 3: "unit", 4: "empty-cell key", 5: "table title"},
            ),
            sheet_name=T1A,
            groupby_dimension="hmrc_corporate_tax_type",
            **fiscal_year(label, RECEIPTS_PERIOD_NOTE),
            **CT_COMMON,
        )
        record_sets += sets
    facts = fact_count(record_sets)
    overlap = (
        "They are left out here (LEAVE_OUT_OBR_OVERLAP in the generator)."
        if LEAVE_OUT_OBR_OVERLAP
        else (
            "Both are kept: the OBR facts carry the OBR's concepts "
            "(obr.cash_receipts.*) and the rounded £ billion figure, these carry "
            "HMRC's own cells, so no semantic key is shared. Setting "
            "LEAVE_OUT_OBR_OVERLAP in the generator drops these eight 2025-26 cells."
        )
    )
    text = package(
        package_id="hmrc-corporation-tax-receipts-by-type-2026",
        label=(
            "HMRC Corporation Tax statistics 2026, Table 1A: Corporate Tax receipts by "
            "tax type, 2020-21 to 2025-26"
        ),
        header=f"""
            {EDITION}, sheet '{T1A}': Table 1A, Corporate Tax receipts by tax type,
            financial years 2020-21 to 2025-26, for {ISSUE}. Written by {SCRIPT} from
            the workbook wave 1 pinned (db/data/hmrc/corporation_tax_statistics_2026).

            One record set per financial year. Each row is a tax as HMRC prints it and
            carries hmrc_corporate_tax_type; 'All Corporate Taxes' is the total-kind
            row. 'Total onshore and offshore Corporation Tax' is the sum of the onshore
            and offshore rows, so never sum across hmrc_corporate_tax_type. Concept
            {RECEIPTS}, GBP million ('Amounts in £ millions', A3), as stored: the sheet displays whole £ millions, but every cell stores more decimal places (B6 stores 49,988.381475620568 and displays 49,988). These are
            receipts, not the liabilities of Tables 2 to 11: the period is the
            financial year of receipt, and the sheet says no more about it than
            its title ('Corporate Tax receipts by type, 2020-21 to 2025-26'). 'Some
            cells in this table are empty to indicate the tax or charge was not in
            operation that year' (A4): an empty cell is no fact. {facts} facts
            ({period_counts(record_sets)}).

            The OBR's October 2026 EFO (obr-efo-receipts-october-2026, table 4.8,
            cash receipts) prints 2025-26 outturn, in £ billion to three places, for
            the eight rows above 'All Corporate Taxes'; each equals this sheet's
            2025-26 cell to the nearest £ million (the generator checks this). {overlap}
            Table 1B's Total row is this sheet's 'Total onshore and offshore
            Corporation Tax' row and is read here only.
        """,
        block=block(sheet=T1A, title="Table 1A: Corporate Tax receipts by tax type"),
        record_sets=record_sets,
    )
    return {
        PACKAGES
        / "hmrc/corporation_tax_receipts_by_type_2026/source_package.yaml": text
    }


# ------------------------------------------------------------------ Table 1B

T1B_SPECIAL = {
    "N. Admin and Support Services; O. Public Admin, Defence and Social Services": (
        "sections_n_and_o"
    ),
    "U. Overseas; Unclassified": "overseas_unclassified",
}


def receipts_section(text: str) -> tuple[dict, str, str]:
    if text in T1B_SPECIAL:
        value = T1B_SPECIAL[text]
        return {"hmrc_ct_sector": value}, value, VALUE_LABELS["hmrc_ct_sector"][value]
    match = re.fullmatch(r"([A-T])\. (.+)", text)
    if match is None or match.group(1) in "NOU":
        raise SystemExit(f"{T1B}: unexpected section row {text!r}")
    letter = match.group(1)
    return (
        {"sic2007_section": letter},
        f"section_{letter.lower()}",
        wave1b.SIC_SECTIONS[letter],
    )


def build_1b(grid: dict) -> dict[Path, str]:
    require_quotes(
        grid,
        {
            T1B: [
                "Some SIC sections have been combined to protect taxpayer "
                "confidentiality",
                "Amounts are in £ millions",
            ]
        },
    )
    expect(
        grid,
        T1B,
        {
            (5, "A"): "Table 1B: Onshore and offshore CT receipts payments by SIC "
            "section",
            (26, "A"): "Total",
            (27, "A"): "End of worksheet",
        },
    )
    sections = [(r, grid[(T1B, r, "A")]) for r in range(6, 26)]
    parsed = [receipts_section(text) for _, text in sections]
    letters = [f.get("sic2007_section") for f, _, _ in parsed]
    if [x for x in letters if x] != [x for x in "ABCDEFGHIJKLMPQRST"]:
        raise SystemExit(f"{T1B}: sections {letters!r}")
    record_sets: list[dict] = []
    for column, label in years(grid, T1B, 5, "2020-21", "2025-26"):
        # The Total row is Table 1A's onshore and offshore row; the floats differ in
        # the eleventh significant figure, so the check allows 1e-6 (£ million).
        same(grid, (T1B, 26, column), (T1A, 8, column), tolerance=1e-6)
        if grid[(T1A, 5, column)] != label:
            raise SystemExit(f"{T1A}!{column}5: year differs from {T1B}'s")
        rows = [
            row(
                value_id,
                display,
                row_number,
                text,
                ordinal=offset,
                filters=filters,
            )
            for offset, ((row_number, text), (filters, value_id, display)) in enumerate(
                zip(sections, parsed, strict=True)
            )
        ]
        sets, _ = split_by_markers(
            f"{PREFIX}.table1b.{fy_slug(label)}",
            grid,
            T1B,
            rows,
            [
                money(
                    "receipts",
                    f"Onshore and offshore Corporation Tax receipts, {label}",
                    column,
                    5,
                    label,
                    concept=RECEIPTS,
                    notes=(
                        f"Table 1B (sheet '{T1B}'), column {column}: onshore and "
                        "offshore Corporation Tax receipts by SIC section, 'Amounts "
                        "are in £ millions' (A4)."
                    ),
                )
            ],
            set(),
            sheet_guards(
                grid,
                T1B,
                {1: "sheet title", 3: "combined sections", 4: "unit", 5: "table title"},
            ),
            sheet_name=T1B,
            groupby_dimension="sic2007_industry",
            shared_filters={
                "hmrc_corporate_tax_type": "onshore_and_offshore_corporation_tax"
            },
            **fiscal_year(label, RECEIPTS_PERIOD_NOTE),
            **CT_COMMON,
        )
        record_sets += sets
    facts = fact_count(record_sets)
    text = package(
        package_id="hmrc-corporation-tax-receipts-by-sic-section-2026",
        label=(
            "HMRC Corporation Tax statistics 2026, Table 1B: onshore and offshore "
            "Corporation Tax receipts by SIC section, 2020-21 to 2025-26"
        ),
        header=f"""
            {EDITION}, sheet '{T1B}': Table 1B, onshore and offshore Corporation Tax
            receipts by SIC section, financial years 2020-21 to 2025-26, for {ISSUE}.
            Written by {SCRIPT} from the workbook wave 1 pinned, which
            hmrc-corporation-tax-receipts-by-type-2026 shares.

            One record set per financial year of receipt (the sheet's title gives the
            years; it says no more about them). Concept {RECEIPTS} with
            hmrc_corporate_tax_type: onshore_and_offshore_corporation_tax, as the
            table's title ('Onshore and offshore CT receipts payments by SIC section')
            limits it, GBP million ('Amounts are in £ millions', A4), as stored: the sheet displays whole £ millions, but every cell stores more decimal places, as in Table 1A. Rows A to M and
            P to T carry sic2007_section. 'Some SIC sections have been combined to
            protect taxpayer confidentiality' (A3): the row 'N. Admin and Support
            Services; O. Public Admin, Defence and Social Services' carries
            hmrc_ct_sector: sections_n_and_o, and HMRC's row 'U. Overseas;
            Unclassified', which is not SIC section U and is worded differently from
            the liability tables' 'U. Overseas; Unclassified, Dormant and
            Non-trading', carries hmrc_ct_sector: overseas_unclassified. {facts} facts
            ({period_counts(record_sets)}).

            The Total row is not read: in every year it equals Table 1A's 'Total
            onshore and offshore Corporation Tax' row, which
            hmrc-corporation-tax-receipts-by-type-2026 carries (the generator checks
            this to within £1e-6 million; the stored floats differ in the eleventh
            significant figure).
        """,
        block=block(
            sheet=T1B,
            title="Table 1B: onshore and offshore Corporation Tax receipts by SIC "
            "section",
        ),
        record_sets=record_sets,
    )
    return {
        PACKAGES
        / "hmrc/corporation_tax_receipts_by_sic_section_2026/source_package.yaml": text
    }


# ------------------------------------------------------------------ Tables 3A and 3B

# row -> (printed label, line id, concept). Concepts follow the CT600 computation
# lines; 'Corporation Tax payable' is wave 1's hmrc.ct_liability and is not read.
LINES_3A = {
    8: ("Trading Profits", "trading_profits", "hmrc.ct_trading_profits"),
    9: (
        "Gross chargeable gains",
        "gross_chargeable_gains",
        "hmrc.ct_gross_chargeable_gains",
    ),
    10: (
        "Other taxable income",
        "other_taxable_income",
        "hmrc.ct_other_taxable_income",
    ),
    11: (
        "Total taxable income",
        "total_taxable_income",
        "hmrc.ct_total_taxable_income",
    ),
    13: (
        "In-year and brought forward losses claimed against profits",
        "in_year_and_brought_forward_losses",
        "hmrc.ct_in_year_and_brought_forward_losses_claimed",
    ),
    14: (
        "Carried back losses claimed against profits",
        "carried_back_losses",
        "hmrc.ct_carried_back_losses_claimed",
    ),
    15: (
        "Group relief including carried forward group relief",
        "group_relief",
        "hmrc.ct_group_relief",
    ),
    16: ("Other deductions", "other_deductions", "hmrc.ct_other_deductions"),
    17: (
        "Total deductions and reliefs",
        "total_deductions_and_reliefs",
        "hmrc.ct_total_deductions_and_reliefs",
    ),
    19: (
        "Profits chargeable to Corporation Tax",
        "profits_chargeable",
        "hmrc.ct_profits_chargeable",
    ),
    20: (
        "Corporation Tax chargeable at 19%",
        "ct_chargeable_at_19_percent",
        "hmrc.ct_chargeable_at_19_percent",
    ),
    21: (
        "Corporation Tax at taper rate",
        "ct_at_taper_rate",
        "hmrc.ct_chargeable_at_taper_rate",
    ),
    22: (
        "Corporation Tax at 25%",
        "ct_at_25_percent",
        "hmrc.ct_chargeable_at_25_percent",
    ),
    23: (
        "Corporation Tax at other rates",
        "ct_at_other_rates",
        "hmrc.ct_chargeable_at_other_rates",
    ),
    24: ("Corporation Tax chargeable", "ct_chargeable", "hmrc.ct_chargeable"),
    25: (
        "Double taxation relief",
        "double_taxation_relief",
        "hmrc.ct_double_taxation_relief",
    ),
    26: (
        "Other charges and reliefs",
        "other_charges_and_reliefs",
        "hmrc.ct_other_charges_and_reliefs",
    ),
    29: (
        "Trading Losses arising in-year",
        "trading_losses_arising_in_year",
        "hmrc.ct_trading_losses_arising_in_year",
    ),
    30: (
        "Non-trade deficits on loan relationships and derivative contracts",
        "non_trade_deficits",
        "hmrc.ct_non_trade_deficits",
    ),
}
# Table 3B prints its own list: no rate rows, and 'Other reliefs, tax outstanding or
# overpaid' where 3A prints 'Other charges and reliefs'.
LINES_3B = {
    33: ("Trading Profits", "trading_profits"),
    34: ("Gross chargeable gains", "gross_chargeable_gains"),
    35: ("Other taxable income", "other_taxable_income"),
    36: ("Total taxable income", "total_taxable_income"),
    38: (
        "In-year and brought forward losses claimed against profits",
        "in_year_and_brought_forward_losses",
    ),
    39: ("Carried back losses claimed against profits", "carried_back_losses"),
    40: ("Group relief including carried forward group relief", "group_relief"),
    41: ("Other deductions", "other_deductions"),
    42: ("Total deductions and reliefs", "total_deductions_and_reliefs"),
    44: ("Profits chargeable to Corporation Tax", "profits_chargeable"),
    45: ("Corporation Tax chargeable", "ct_chargeable"),
    46: ("Double taxation relief", "double_taxation_relief"),
    47: (
        "Other reliefs, tax outstanding or overpaid",
        "other_reliefs_tax_outstanding_or_overpaid",
    ),
    50: ("Trading Losses arising in-year", "trading_losses_arising_in_year"),
    51: (
        "Non-trade deficits on loan relationships and derivative contracts",
        "non_trade_deficits",
    ),
}
# One label per line id, whichever table prints it (3A, 3B and 5A differ in case).
VALUE_LABELS["hmrc_ct_return_line"] = {
    "trading_profits": "Trading profits",
    "gross_chargeable_gains": "Gross chargeable gains",
    "other_taxable_income": "Other taxable income",
    "total_taxable_income": "Total taxable income",
    "in_year_and_brought_forward_losses": (
        "In-year and brought forward losses claimed against profits"
    ),
    "carried_back_losses": "Carried back losses claimed against profits",
    "group_relief": "Group relief including carried forward group relief",
    "other_deductions": "Other deductions",
    "total_deductions_and_reliefs": "Total deductions and reliefs",
    "profits_chargeable": "Profits chargeable to Corporation Tax",
    "ct_chargeable_at_19_percent": "Corporation Tax chargeable at 19%",
    "ct_at_taper_rate": "Corporation Tax at taper rate",
    "ct_at_25_percent": "Corporation Tax at 25%",
    "ct_at_other_rates": "Corporation Tax at other rates",
    "ct_chargeable": "Corporation Tax chargeable",
    "double_taxation_relief": "Double taxation relief",
    "other_charges_and_reliefs": "Other charges and reliefs",
    "other_reliefs_tax_outstanding_or_overpaid": (
        "Other reliefs, tax outstanding or overpaid"
    ),
    "capital_allowances": "Capital allowances included in profits and losses",
    "trading_losses_arising_in_year": "Trading losses arising in-year",
    "non_trade_deficits": (
        "Non-trade deficits on loan relationships and derivative contracts"
    ),
}
LINE_LABELS = VALUE_LABELS["hmrc_ct_return_line"]
SECTION_HEADS_3 = {
    7: "Income",
    12: "Deductions and reliefs",
    18: "Tax calculation",
    28: "Losses",
    32: "Income",
    37: "Deductions and reliefs",
    43: "Tax calculation",
    49: "Losses",
}
T3_MARKERS = {"[z]", "[i]"}
T3_MARKER_TEXT = (
    "'[i] = incomplete, insufficient time has passed to carry back losses to "
    "financial year 2024-25' (A4) and '[z] = not applicable, indicates the rate was "
    "not available in that year or the data is not available' (A5)"
)


def build_3(grid: dict) -> dict[Path, str]:
    require_quotes(
        grid,
        {
            T3: [
                "The first table presents the variables by amounts in £ millions, the "
                "second table by the number of companies rounded to the nearest 5",
                "[i] = incomplete, insufficient time has passed to carry back losses "
                "to financial year 2024-25",
                "[z] = not applicable, indicates the rate was not available in that "
                "year or the data is not available",
            ]
        },
    )
    expect(
        grid,
        T3,
        {(r, "A"): text for r, text in SECTION_HEADS_3.items()}
        | {(r, "A"): text for r, (text, _, _) in LINES_3A.items()}
        | {(r, "A"): text for r, (text, _) in LINES_3B.items()}
        | {
            (6, "A"): "Table 3A: Profits, losses, deductions and tax liabilities",
            (27, "A"): "Corporation Tax payable",
            (31, "A"): "Table 3B: Profits, losses, deductions and tax liabilities by "
            "number of companies",
            (48, "A"): "Corporation Tax payable",
            (52, "A"): "End of worksheet",
        },
    )
    a_years = years(grid, T3, 6, "2019-20", "2024-25")
    if years(grid, T3, 31, "2019-20", "2024-25") != a_years:
        raise SystemExit(f"{T3}: 3B years differ from 3A's")
    guards_a = sheet_guards(
        grid,
        T3,
        {1: "sheet title", 3: "units", 4: "[i] key", 5: "[z] key", 6: "table title"},
    )
    guards_b = sheet_guards(grid, T3, {3: "units", 31: "table title"})
    record_sets: list[dict] = []
    for column, label in a_years:
        # 'Corporation Tax payable' repeats Table 9A's Total and Table 9B's
        # 'Companies with > £0 tax payable' row, which wave 1 reads.
        same(grid, (T3, 27, column), (CT9, 19, column))
        same(grid, (T3, 48, column), (CT9, 35, column))
        period = fiscal_year(label, LIABILITY_PERIOD_NOTE)
        for row_number, (text, line_id, concept) in LINES_3A.items():
            sets, _ = split_by_markers(
                f"{PREFIX}.table3a.{line_id}.{fy_slug(label)}",
                grid,
                T3,
                [row(line_id, LINE_LABELS[line_id], row_number, text, ordinal=0)],
                [
                    money(
                        "amount",
                        f"{LINE_LABELS[line_id]}, {label}",
                        column,
                        6,
                        label,
                        concept=concept,
                        notes=(
                            f"Table 3A (sheet '{T3}'), row {row_number} '{text}', "
                            f"column {column}, £ millions (A3). A cell printed [i] or "
                            "[z] is no fact."
                        ),
                    )
                ],
                T3_MARKERS,
                guards_a,
                sheet_name=T3,
                groupby_dimension="hmrc_ct_return_line",
                **period,
                **CT_COMMON,
            )
            record_sets += sets
        rows_b = [
            row(
                line_id,
                VALUE_LABELS["hmrc_ct_return_line"][line_id],
                row_number,
                text,
                ordinal=offset,
                filters={"hmrc_ct_return_line": line_id},
            )
            for offset, (row_number, (text, line_id)) in enumerate(LINES_3B.items())
        ]
        sets, _ = split_by_markers(
            f"{PREFIX}.table3b.{fy_slug(label)}",
            grid,
            T3,
            rows_b,
            [
                count(
                    "companies",
                    f"Number of companies, {label}",
                    column,
                    31,
                    label,
                    notes=(
                        f"Table 3B (sheet '{T3}'), column {column}: the number of "
                        f"companies recording each line, {COMPANIES_NOTE}. A cell "
                        "printed [i] is no fact."
                    ),
                )
            ],
            T3_MARKERS,
            guards_b,
            sheet_name=T3,
            groupby_dimension="hmrc_ct_return_line",
            **period,
            **CT_COMMON,
        )
        record_sets += sets
    facts = fact_count(record_sets)
    text = package(
        package_id="hmrc-corporation-tax-profits-losses-2026",
        label=(
            "HMRC Corporation Tax statistics 2026, Tables 3A and 3B: profits, losses, "
            "deductions and tax liabilities, and companies recording each, 2019-20 to "
            "2024-25"
        ),
        header=f"""
            {EDITION}, sheet '{T3}': Table 3A, profits, losses, deductions and tax
            liabilities (£ million), and Table 3B, the number of companies recording
            each, financial years 2019-20 to 2024-25, for {ISSUE}. Written by
            {SCRIPT} from the workbook wave 1 pinned. These are the aggregates of
            companies' CT600 computations, a breakdown of the tax base; none is an
            estimate of what a relief costs.

            Table 3A: one record set per line and financial year, each line its own
            concept (hmrc.ct_trading_profits, hmrc.ct_group_relief, ...), grouped by
            hmrc_ct_return_line, as HMRC's other line tables are. Table 3B: one record
            set per financial year, concept hmrc.ct_companies, each row carrying
            hmrc_ct_return_line for the line the companies record; 3B prints its own
            list ('Other reliefs, tax outstanding or overpaid' where 3A prints 'Other
            charges and reliefs', and no rate rows). HMRC labels the columns by
            financial year (1 April to 31 March); the sheet's key speaks of carrying
            back losses 'to financial year 2024-25'. Amounts are in £ millions and
            companies are rounded to the nearest 5 (A3). Markers carry no fact:
            {T3_MARKER_TEXT}. {facts} facts ({period_counts(record_sets)}).

            The 'Corporation Tax payable' rows are not read: in every year 3A's equals
            Table 9A's Total and 3B's equals Table 9B's 'Companies with > £0 tax
            payable', which hmrc-corporation-tax-liability-bands-2026 carries (the
            generator checks both).
        """,
        block=block(
            sheet=T3,
            title="Tables 3A and 3B: profits, losses, deductions and tax liabilities",
        ),
        record_sets=record_sets,
    )
    return {
        PACKAGES / "hmrc/corporation_tax_profits_losses_2026/source_package.yaml": text
    }


# ------------------------------------------------------------------ Tables 5A and 5B

SECTION_COLUMNS = "BCDEFGHIJKLMNOPQRSTUV"
# 5A row -> (printed label, line id, concept, Table 3A row its Total column repeats).
LINES_5A = {
    8: ("Trading profits", "trading_profits", "hmrc.ct_trading_profits", 8),
    9: (
        "Gross chargeable gains",
        "gross_chargeable_gains",
        "hmrc.ct_gross_chargeable_gains",
        9,
    ),
    10: (
        "Other taxable income",
        "other_taxable_income",
        "hmrc.ct_other_taxable_income",
        10,
    ),
    11: (
        "Total taxable income",
        "total_taxable_income",
        "hmrc.ct_total_taxable_income",
        11,
    ),
    13: (
        "In-year and brought forward losses claimed against profits",
        "in_year_and_brought_forward_losses",
        "hmrc.ct_in_year_and_brought_forward_losses_claimed",
        13,
    ),
    14: (
        "Carried back losses claimed against profits",
        "carried_back_losses",
        "hmrc.ct_carried_back_losses_claimed",
        14,
    ),
    15: (
        "Group relief including carried forward group relief",
        "group_relief",
        "hmrc.ct_group_relief",
        15,
    ),
    16: ("Other deductions", "other_deductions", "hmrc.ct_other_deductions", 16),
    17: (
        "Total deductions and reliefs",
        "total_deductions_and_reliefs",
        "hmrc.ct_total_deductions_and_reliefs",
        17,
    ),
    19: (
        "Profits chargeable to Corporation Tax",
        "profits_chargeable",
        "hmrc.ct_profits_chargeable",
        19,
    ),
    20: ("Corporation Tax chargeable", "ct_chargeable", "hmrc.ct_chargeable", 24),
    23: (
        "Capital allowances included in profits and losses",
        "capital_allowances",
        "hmrc.ct_capital_allowances",
        None,
    ),
    25: (
        "Trading losses arising in-year",
        "trading_losses_arising_in_year",
        "hmrc.ct_trading_losses_arising_in_year",
        29,
    ),
    26: (
        "Non-trade deficits on loan relationships and derivative contracts",
        "non_trade_deficits",
        "hmrc.ct_non_trade_deficits",
        30,
    ),
}
RATE_ROWS_5B = {
    28: ("Companies with £0 profits", "zero_profits"),
    29: (
        "Companies with CT chargeable at small profits rate (19%)",
        "small_profits_rate",
    ),
    30: (
        "Companies with CT chargeable at taper rate (between 19% and 25%)",
        "taper_rate",
    ),
    31: ("Companies with CT chargeable at the main rate (25%)", "main_rate"),
    32: ("Companies with CT chargeable at other rates", "other_rates"),
}
VALUE_LABELS["hmrc_ct_rate_category"] = {
    "zero_profits": "Companies with £0 profits",
    "small_profits_rate": "CT chargeable at the small profits rate (19%)",
    "taper_rate": "CT chargeable at the taper rate (between 19% and 25%)",
    "main_rate": "CT chargeable at the main rate (25%)",
    "other_rates": "CT chargeable at other rates",
}
T5_MARKERS = {"[X]", "[i]"}


def build_5(grid: dict) -> dict[Path, str]:
    require_quotes(
        grid,
        {
            T5: [
                "Profits, losses, deductions and tax liabilities, by Standard "
                "Industrial Classification (SIC) section, 2024-25",
                "The first table presents the variables by amounts in £ millions, the "
                "second table by the number of companies rounded to the nearest 5",
                "[X] = confidential, and indicates information can't be revealed in "
                "order to protect taxpayer confidentiality",
                "[i] = incomplete, insufficient time has passed to carry back losses "
                "to financial year 2024-25",
            ]
        },
    )
    expect(
        grid,
        T5,
        {(r, "A"): text for r, (text, *_) in LINES_5A.items()}
        | {(r, "A"): text for r, (text, _) in RATE_ROWS_5B.items()}
        | {
            (6, "A"): "Table 5A: Profits, losses, deductions and tax liabilities",
            (7, "A"): "Income",
            (12, "A"): "Deductions and reliefs",
            (18, "A"): "Tax calculation",
            (21, "A"): "Corporation Tax payable",
            (22, "A"): "Capital allowances",
            (24, "A"): "Losses",
            (27, "A"): "Table 5B: number of companies submitting returns, split by "
            "rates of CT chargeable, split by sector",
            (33, "A"): "Total companies submitting CT return",
            (34, "A"): "End of worksheet",
            (6, "W"): "Total",
            (27, "W"): "Total",
        },
    )
    # The section columns are Table 6A's rows, in the same order and words.
    sections = []
    for offset, column in enumerate(SECTION_COLUMNS):
        text = grid[(T5, 6, column)]
        if grid[(T5, 27, column)] != text or grid[(CT6, 6 + offset, "A")] != text:
            raise SystemExit(f"{T5}!{column}6: section {text!r} differs from 6A's")
        sections.append((column, text, *wave1b.ct_section(text)))
    if grid[(CT6, 5, "G")] != "2024-25":
        raise SystemExit(f"{CT6}!G5: not 2024-25")
    # Repeats: the Total column is Table 3A's 2024-25 column (and Table 12A's total
    # capital allowances); 'Corporation Tax payable' is Table 6A's 2024-25 column and
    # Table 9A's Total; 5B's all-companies Total is Table 9B's.
    if grid[(T3, 6, "G")] != "2024-25" or grid[(T12, 6, "G")] != "2024-25":
        raise SystemExit("Tables 3A or 12A: column G is not 2024-25")
    for row_number, (*_, row_3a) in LINES_5A.items():
        if row_3a is not None:
            same(grid, (T5, row_number, "W"), (T3, row_3a, "G"))
    same(grid, (T5, 23, "W"), (T12, 14, "G"))
    same(grid, (T5, 21, "W"), (CT9, 19, "G"))
    for offset, column in enumerate(SECTION_COLUMNS):
        same(grid, (T5, 21, column), (CT6, 6 + offset, "G"))
    same(grid, (T5, 33, "W"), (CT9, 36, "G"))

    period = fiscal_year(
        "2024-25",
        "The whole sheet is financial year 2024-25 (1 April to 31 March), as its title "
        "'Profits, losses, deductions and tax liabilities, by Standard Industrial "
        "Classification (SIC) section, 2024-25' (A1) states; all tables of the 2026 "
        "edition were updated in September 2026 (Cover sheet).",
    )
    guards_a = sheet_guards(
        grid,
        T5,
        {1: "sheet title", 3: "units", 4: "[X] key", 5: "[i] key", 6: "table title"},
    )
    record_sets: list[dict] = []
    for row_number, (text, line_id, concept, _) in LINES_5A.items():
        measures = [
            money(
                value_id,
                f"{LINE_LABELS[line_id]}, {section_label}",
                column,
                6,
                header,
                concept=concept,
                notes=(
                    f"Table 5A (sheet '{T5}'), row {row_number} '{text}', column "
                    f"{column} '{header}', 2024-25, £ millions (A3)."
                    + (
                        " The Total column of this row equals Table 12A's 'Total "
                        "capital allowances' for 2024-25, so the concept is Table "
                        "12A's."
                        if line_id == "capital_allowances"
                        else ""
                    )
                ),
                filters=filters,
                ordinal=offset,
            )
            for offset, (column, header, filters, value_id, section_label) in enumerate(
                sections
            )
        ]
        sets, _ = split_by_markers(
            f"{PREFIX}.table5a.{line_id}",
            grid,
            T5,
            [row(line_id, LINE_LABELS[line_id], row_number, text, ordinal=0)],
            measures,
            T5_MARKERS,
            guards_a,
            sheet_name=T5,
            groupby_dimension="hmrc_ct_return_line",
            **period,
            **CT_COMMON,
        )
        record_sets += sets
    rate_rows = [
        row(
            value_id,
            VALUE_LABELS["hmrc_ct_rate_category"][value_id],
            row_number,
            text,
            ordinal=offset,
            filters={"hmrc_ct_rate_category": value_id},
        )
        for offset, (row_number, (text, value_id)) in enumerate(RATE_ROWS_5B.items())
    ]
    guards_b = sheet_guards(grid, T5, {3: "units", 4: "[X] key", 27: "table title"})
    note_b = (
        f"Table 5B (sheet '{T5}'), 2024-25: companies submitting returns by the rate "
        f"of CT chargeable, {COMPANIES_NOTE}."
    )
    sets, _ = split_by_markers(
        f"{PREFIX}.table5b",
        grid,
        T5,
        rate_rows
        + [
            row(
                "all_rates",
                "Total companies submitting CT return",
                33,
                "Total companies submitting CT return",
                ordinal=len(rate_rows),
            )
        ],
        [
            count(
                value_id,
                f"Number of companies, {section_label}",
                column,
                27,
                header,
                notes=note_b + f" Column {column} '{header}'.",
                filters=filters,
                ordinal=offset,
            )
            for offset, (column, header, filters, value_id, section_label) in enumerate(
                sections
            )
        ],
        T5_MARKERS,
        guards_b,
        per_measure=False,
        sheet_name=T5,
        groupby_dimension="hmrc_ct_rate_category",
        **period,
        **CT_COMMON,
    )
    record_sets += sets
    sets, _ = split_by_markers(
        f"{PREFIX}.table5b.total_column",
        grid,
        T5,
        rate_rows,
        [
            count(
                "companies",
                "Number of companies, all sections",
                "W",
                27,
                "Total",
                notes=note_b + " Column W 'Total'.",
            )
        ],
        T5_MARKERS,
        guards_b,
        sheet_name=T5,
        groupby_dimension="hmrc_ct_rate_category",
        **period,
        **CT_COMMON,
    )
    record_sets += sets
    facts = fact_count(record_sets)
    text = package(
        package_id="hmrc-corporation-tax-profits-losses-by-sic-section-2026",
        label=(
            "HMRC Corporation Tax statistics 2026, Tables 5A and 5B: profits, losses, "
            "deductions, capital allowances and companies by rate of CT chargeable, by "
            "SIC section, 2024-25"
        ),
        header=f"""
            {EDITION}, sheet '{T5}': Table 5A, profits, losses, deductions, tax
            liabilities and capital allowances by SIC section (£ million), and Table
            5B, the number of companies submitting returns by the rate of Corporation
            Tax chargeable and SIC section, financial year 2024-25, for {ISSUE}.
            Written by {SCRIPT} from the workbook wave 1 pinned. Aggregates of
            companies' CT600 computations, a breakdown of the tax base; none is an
            estimate of what a relief costs.

            Table 5A: one record set per line, each line the concept Table 3A's
            package gives it (hmrc-corporation-tax-profits-losses-2026), the section
            columns its measures. The section columns are Table 6A's rows, in its words
            and order: A to T carry sic2007_section, and 'U. Overseas; Unclassified,
            Dormant and Non-trading' carries hmrc_ct_sector, as in
            hmrc-corporation-tax-sic-sections-2026. 'Capital allowances included in
            profits and losses' takes Table 12A's concept hmrc.ct_capital_allowances:
            its Total equals Table 12A's 2024-25 'Total capital allowances'. Table 5B:
            concept hmrc.ct_companies; the rate rows carry hmrc_ct_rate_category and
            'Total companies submitting CT return' is the total-kind row. Companies are
            rounded to the nearest 5 (A3). Markers carry no fact: '[X] = confidential,
            and indicates information can't be revealed in order to protect taxpayer
            confidentiality' (A4) and '[i] = incomplete, insufficient time has passed
            to carry back losses to financial year 2024-25' (A5); the carried-back
            losses row is [i] throughout and the 'other rates' row of 5B is [X] in
            every section. {facts} facts ({period_counts(record_sets)}).

            Not read, as repeats of cells registered elsewhere (the generator checks
            each): 5A's Total column, which is Table 3A's 2024-25 column row by row
            (and, for capital allowances, Table 12A's 2024-25 total); 5A's
            'Corporation Tax payable' row, which is Table 6A's 2024-25 column section
            by section and Table 9A's 2024-25 Total; and 5B's Total of all companies,
            which is Table 9B's 'All companies who submitted a tax return'. 5B's Total
            column is read for the rate rows, which no other table prints.
        """,
        block=block(
            sheet=T5,
            title="Tables 5A and 5B: profits, losses, deductions and tax liabilities "
            "by SIC section",
        ),
        record_sets=record_sets,
    )
    return {
        PACKAGES
        / "hmrc/corporation_tax_profits_losses_by_sic_section_2026/source_package.yaml": (
            text
        )
    }


# ------------------------------------------------------------------ Tables 10A and 10B


def turnover_band(text: object) -> str:
    if text == 0:
        return "zero"
    if text == "Unknown":
        return "unknown"
    return wave1b.ct_band(str(text))


BAND_SUFFIX = {"": 1, "k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def band_bounds(text: str) -> tuple[float, float]:
    """(lower, upper) in £ of a Table 10 band such as '>1m-10m' or '>1b'."""

    def amount(part: str) -> float:
        part = part.replace(",", "").lower()
        suffix = part[-1] if part[-1] in BAND_SUFFIX else ""
        return float(part.removesuffix(suffix) or 0) * BAND_SUFFIX[suffix]

    lower, _, upper = text.lstrip(">").partition("-")
    return amount(lower), amount(upper) if upper else float("inf")


def check_turnover_unit(grid: dict, bands: list, a_years: list) -> None:
    """Table 10A's A5 calls its figures tax liability; its title says turnover.

    Each band's 10A figure in £ million over its 10B count must fall inside the band
    in every year, which only trading turnover in £ million can do.
    """
    for column, label in a_years:
        for offset, (row_number, text) in enumerate(bands):
            if text == 0:
                continue
            total, count = (
                grid[(T10, row_number, column)],
                grid[(T10, 21 + offset, column)],
            )
            if not all(isinstance(v, int | float) for v in (total, count)) or not count:
                raise SystemExit(f"{T10}!{column}{row_number}: no band mean to check")
            lower, upper = band_bounds(str(text))
            if not lower < total * 1_000_000 / count <= upper:
                raise SystemExit(
                    f"{T10}!{column}{row_number} ({label}, band {text}): mean "
                    f"{total * 1_000_000 / count:,.0f} is outside the band"
                )


def build_10(grid: dict) -> dict[Path, str]:
    wrong_unit = (
        "Table 10A presents the total tax liability per turnover band in £ millions"
    )
    require_quotes(grid, {T10: ["Values of the bands are in £", wrong_unit]})
    expect(
        grid,
        T10,
        {
            (6, "A"): "Table 10A: Total trading turnover by turnover band",
            (7, "A"): 0,
            (19, "A"): "Total",
            (20, "A"): "Table 10B: Number of companies per turnover band",
            (21, "A"): 0,
            (33, "A"): "Unknown",
            (34, "A"): "Total",
            (35, "A"): "End of worksheet",
        },
    )
    bands = [(r, grid[(T10, r, "A")]) for r in range(7, 19)]
    for offset, (_, text) in enumerate(bands):
        if grid[(T10, 21 + offset, "A")] != text:
            raise SystemExit(f"{T10}!A{21 + offset}: band {text!r} moved")
    VALUE_LABELS["hmrc_ct_turnover_band"] = {
        turnover_band(text): f"Turnover band {text} (£)" for _, text in bands
    } | {"unknown": "Turnover unknown"}
    a_years = years(grid, T10, 6, "2019-20", "2024-25")
    if years(grid, T10, 20, "2019-20", "2024-25") != a_years:
        raise SystemExit(f"{T10}: 10B years differ from 10A's")
    check_turnover_unit(grid, bands, a_years)
    guards_a = sheet_guards(
        grid,
        T10,
        {
            1: "sheet title",
            3: "sheet description",
            4: "band units",
            5: "Table 10A note",
            6: "table title",
        },
    )
    guards_b = sheet_guards(grid, T10, {3: "sheet description", 20: "table title"})
    record_sets: list[dict] = []
    for column, label in a_years:
        same(grid, (T10, 34, column), (CT9, 36, column))
        period = fiscal_year(label, LIABILITY_PERIOD_NOTE)
        rows_a = [
            row(
                turnover_band(text),
                VALUE_LABELS["hmrc_ct_turnover_band"][turnover_band(text)],
                row_number,
                text,
                ordinal=offset,
                filters={"hmrc_ct_turnover_band": turnover_band(text)},
            )
            for offset, (row_number, text) in enumerate(bands)
        ]
        rows_a.append(row("total", "All companies", 19, "Total", ordinal=len(bands)))
        sets, _ = split_by_markers(
            f"{PREFIX}.table10a.{fy_slug(label)}",
            grid,
            T10,
            rows_a,
            [
                money(
                    "turnover",
                    f"Total trading turnover, {label}",
                    column,
                    6,
                    label,
                    concept="hmrc.ct_trading_turnover",
                    notes=(
                        f"Table 10A (sheet '{T10}'), column {column}: total trading "
                        "turnover by turnover band, £ millions (A5). The band 0 row "
                        "prints '-', which the sheet gives no key for, and is no fact."
                    ),
                )
            ],
            {"-"},
            guards_a,
            sheet_name=T10,
            groupby_dimension="hmrc_ct_turnover_band",
            **period,
            **CT_COMMON,
        )
        record_sets += sets
        rows_b = [
            row(
                turnover_band(text),
                VALUE_LABELS["hmrc_ct_turnover_band"][turnover_band(text)],
                21 + offset,
                text,
                ordinal=offset,
                filters={"hmrc_ct_turnover_band": turnover_band(text)},
            )
            for offset, (_, text) in enumerate(bands)
        ]
        rows_b.append(
            row(
                "unknown",
                "Turnover unknown",
                33,
                "Unknown",
                ordinal=len(rows_b),
                filters={"hmrc_ct_turnover_band": "unknown"},
            )
        )
        sets, _ = split_by_markers(
            f"{PREFIX}.table10b.{fy_slug(label)}",
            grid,
            T10,
            rows_b,
            [
                count(
                    "companies",
                    f"Number of companies, {label}",
                    column,
                    20,
                    label,
                    notes=(
                        f"Table 10B (sheet '{T10}'), column {column}: companies per "
                        f"turnover band, {COMPANIES_NOTE}."
                    ),
                )
            ],
            set(),
            guards_b,
            sheet_name=T10,
            groupby_dimension="hmrc_ct_turnover_band",
            **period,
            **CT_COMMON,
        )
        record_sets += sets
    facts = fact_count(record_sets)
    text = package(
        package_id="hmrc-corporation-tax-turnover-bands-2026",
        label=(
            "HMRC Corporation Tax statistics 2026, Tables 10A and 10B: trading turnover "
            "and number of companies by turnover band, 2019-20 to 2024-25"
        ),
        header=f"""
            {EDITION}, sheet '{T10}': Table 10A, total trading turnover by turnover
            band, and Table 10B, the number of companies per turnover band, financial
            years 2019-20 to 2024-25, for {ISSUE}. Written by {SCRIPT} from the
            workbook wave 1 pinned.

            One record set per table and financial year; each row is a turnover band
            as printed ('Values of the bands are in £', A4) and carries
            hmrc_ct_turnover_band; 10B also prints 'Unknown'. Table 10A's Total is
            its total-kind row. Concept hmrc.ct_trading_turnover, GBP million: the
            only unit statement is A5, '{wrong_unit}', which names the wrong measure
            (the table title and A3 say trading turnover) but gives the unit. The
            generator checks the reading: in every year each band's figure in £ million
            over its Table 10B count falls inside the band. Table
            10A's band 0 row prints '-' in every year; the sheet gives no key for it,
            so it is no fact. Companies are rounded to the nearest 5 (A3). HMRC labels
            the columns by financial year (1 April to 31 March). {facts} facts
            ({period_counts(record_sets)}).

            Table 10B's Total is not read: it equals Table 9B's 'All companies who
            submitted a tax return' in every year (the generator checks this), which
            hmrc-corporation-tax-liability-bands-2026 carries.
        """,
        block=block(
            sheet=T10,
            title="Tables 10A and 10B: trading turnover and companies by turnover band",
        ),
        record_sets=record_sets,
    )
    return {
        PACKAGES / "hmrc/corporation_tax_turnover_bands_2026/source_package.yaml": text
    }


# ------------------------------------------------------------------ Tables 11A and 11B

SIZES = {
    "Micro": "micro",
    "Small": "small",
    "Medium": "medium",
    "Total SME": "sme",
    "Large": "large",
    "Unknown": "unknown",
}
VALUE_LABELS["hmrc_ct_company_size"] = {
    "micro": "Micro",
    "small": "Small",
    "medium": "Medium",
    "sme": "Total SME (micro, small and medium, as HMRC prints the row)",
    "large": "Large",
    "unknown": "Unknown size",
}


def build_11(grid: dict) -> dict[Path, str]:
    require_quotes(
        grid,
        {
            T11: [
                "The first table presents the tax liability by company size in £ "
                "millions, the second table by number of companies per size category "
                "rounded to the nearest 5"
            ]
        },
    )
    expect(
        grid,
        T11,
        {(5 + offset, "A"): text for offset, text in enumerate(SIZES)}
        | {(13 + offset, "A"): text for offset, text in enumerate(SIZES)}
        | {
            (4, "A"): "Table 11A: Total tax liability by company size",
            (11, "A"): "All",
            (12, "A"): "Table 11B: Number of companies by size category",
            (19, "A"): "All",
            (20, "A"): "End of worksheet",
        },
    )
    a_years = years(grid, T11, 4, "2019-20", "2024-25")
    if years(grid, T11, 12, "2019-20", "2024-25") != a_years:
        raise SystemExit(f"{T11}: 11B years differ from 11A's")
    record_sets: list[dict] = []
    for column, label in a_years:
        same(grid, (T11, 11, column), (CT9, 19, column))
        same(grid, (T11, 19, column), (CT9, 35, column))
        period = fiscal_year(label, LIABILITY_PERIOD_NOTE)
        for table, first, header_row, kind in (
            ("11a", 5, 4, "liability"),
            ("11b", 13, 12, "companies"),
        ):
            rows = [
                row(
                    value_id,
                    VALUE_LABELS["hmrc_ct_company_size"][value_id],
                    first + offset,
                    text,
                    ordinal=offset,
                    filters={"hmrc_ct_company_size": value_id},
                    # Micro, small and medium sum to it.
                    kind="subtotal" if value_id == "sme" else None,
                )
                for offset, (text, value_id) in enumerate(SIZES.items())
            ]
            if kind == "liability":
                spec = money(
                    "liability",
                    f"Corporation Tax liability, {label}",
                    column,
                    header_row,
                    label,
                    concept="hmrc.ct_liability",
                    notes=(
                        f"Table 11A (sheet '{T11}'), column {column}: tax liability "
                        "by estimated company size, £ millions (A3); its 'All' row "
                        "equals Table 9A's Total, so the concept is wave 1's."
                    ),
                )
                shared = None
            else:
                spec = count(
                    "companies",
                    f"Number of companies, {label}",
                    column,
                    header_row,
                    label,
                    notes=(
                        f"Table 11B (sheet '{T11}'), column {column}: companies by "
                        f"estimated size, {COMPANIES_NOTE}; its 'All' row equals "
                        "Table 9B's 'Companies with > £0 tax payable'."
                    ),
                )
                shared = {"hmrc_ct_liability_status": "positive"}
            sets, _ = split_by_markers(
                f"{PREFIX}.table{table}.{fy_slug(label)}",
                grid,
                T11,
                rows,
                [spec],
                set(),
                sheet_guards(
                    grid,
                    T11,
                    {1: "sheet title", 3: "sheet description", header_row: "title"},
                ),
                sheet_name=T11,
                groupby_dimension="hmrc_ct_company_size",
                shared_filters=shared,
                **period,
                **CT_COMMON,
            )
            record_sets += sets
    facts = fact_count(record_sets)
    text = package(
        package_id="hmrc-corporation-tax-company-size-2026",
        label=(
            "HMRC Corporation Tax statistics 2026, Tables 11A and 11B: tax liability "
            "and companies with liability by estimated company size, 2019-20 to "
            "2024-25"
        ),
        header=f"""
            {EDITION}, sheet '{T11}': Table 11A, total Corporation Tax liability by
            estimated company size (£ million), and Table 11B, the number of companies
            by size category, financial years 2019-20 to 2024-25, for {ISSUE}.
            Written by {SCRIPT} from the workbook wave 1 pinned.

            One record set per table and financial year; each row is a size category
            as printed (Micro, Small, Medium, 'Total SME', Large, Unknown) and carries
            hmrc_ct_company_size. 'Total SME' is micro, small and medium together, so
            never sum across hmrc_ct_company_size. The sheet does not define the
            categories beyond
            calling them 'estimated company size' (A1). Table 11A takes wave 1's
            concept hmrc.ct_liability, as its 'All' row equals Table 9A's Total in
            every year. Table 11B's 'All' row equals Table 9B's 'Companies with > £0
            tax payable' in every year, so its facts carry hmrc_ct_liability_status:
            positive, as Table 6B's do; the sheet's own words are only 'Number of
            companies by size category'. Companies are rounded to the nearest 5 (A3).
            HMRC labels the columns by financial year (1 April to 31 March). {facts}
            facts ({period_counts(record_sets)}).

            The 'All' rows are not read: they repeat Table 9A's Total and Table 9B's
            'Companies with > £0 tax payable' (the generator checks both), which
            hmrc-corporation-tax-liability-bands-2026 carries.
        """,
        block=block(
            sheet=T11,
            title="Tables 11A and 11B: tax liability and companies by estimated "
            "company size",
        ),
        record_sets=record_sets,
    )
    return {
        PACKAGES / "hmrc/corporation_tax_company_size_2026/source_package.yaml": text
    }


# ------------------------------------------------------------------ Tables 12 and 14

ALLOWANCES = {
    "Total machinery and plant (including full expensing)": "machinery_and_plant",
    "Structures and buildings": "structures_and_buildings",
    "Other allowances and charges": "other_allowances_and_charges",
    "Electric charge points": "electric_charge_points",
    "Enterprise zones": "enterprise_zones",
    "Zero emissions goods vehicles": "zero_emissions_goods_vehicles",
    "Zero emissions cars": "zero_emissions_cars",
}
AIA = "of which Annual Investment Allowance"
VALUE_LABELS["hmrc_ct_capital_allowance_type"] = {
    value_id: text for text, value_id in ALLOWANCES.items()
} | {
    "annual_investment_allowance": "of which Annual Investment Allowance (part of "
    "the total)",
    "any": "Any capital allowance or balancing charge (the 'Total capital allowances' "
    "row of Table 12B)",
}
EXPENDITURE = {
    "Machinery and plant on which first year allowance is claimed": (
        "first_year_allowance_machinery_and_plant"
    ),
    "Machinery and plant on long-life assets and integral features": (
        "long_life_assets_and_integral_features"
    ),
    "Structures and buildings": "structures_and_buildings",
    "Other machinery and plant": "other_machinery_and_plant",
}
VALUE_LABELS["hmrc_ct_qualifying_expenditure_type"] = {
    value_id: text for text, value_id in EXPENDITURE.items()
} | {
    "any": "Any qualifying expenditure (the 'Total qualifying expenditure' row of "
    "Table 14B)",
}


def typed_tables(
    grid: dict,
    *,
    sheet: str,
    tables: tuple[str, str],
    types: dict[str, str],
    extra: tuple[str, str] | None,
    total_text: str,
    header_rows: tuple[int, int],
    dimension: str,
    concept: str,
    measure_label: str,
    markers: set,
    guard_rows: dict[int, str],
) -> list[dict]:
    """Record sets for an A (£ million) and B (companies) table pair whose rows are
    the same types, then the total, then an optional 'of which' row."""
    record_sets: list[dict] = []
    a_header, b_header = header_rows
    a_years = years(grid, sheet, a_header, "2019-20", "2024-25")
    if years(grid, sheet, b_header, "2019-20", "2024-25") != a_years:
        raise SystemExit(f"{sheet}: table B years differ from table A's")
    texts = list(types) + [total_text] + ([extra[0]] if extra else [])
    for first in (a_header + 1, b_header + 1):
        expect(grid, sheet, {(first + i, "A"): text for i, text in enumerate(texts)})
    for column, label in a_years:
        period = fiscal_year(label, LIABILITY_PERIOD_NOTE)
        for table, header_row, money_table in (
            (tables[0], a_header, True),
            (tables[1], b_header, False),
        ):
            rows = [
                row(
                    value_id,
                    VALUE_LABELS[dimension][value_id],
                    header_row + 1 + offset,
                    text,
                    ordinal=offset,
                    filters={dimension: value_id},
                )
                for offset, (text, value_id) in enumerate(types.items())
            ]
            total_row = header_row + 1 + len(types)
            if money_table:
                rows.append(
                    row(
                        "total",
                        total_text,
                        total_row,
                        total_text,
                        ordinal=len(rows),
                    )
                )
            else:
                rows.append(
                    row(
                        "any",
                        VALUE_LABELS[dimension]["any"],
                        total_row,
                        total_text,
                        ordinal=len(rows),
                        filters={dimension: "any"},
                        # Table A's total row is total-kind too; the filter keeps
                        # it apart from Table 9B's all companies.
                        kind="total",
                    )
                )
            if extra:
                rows.append(
                    row(
                        extra[1],
                        VALUE_LABELS[dimension][extra[1]],
                        total_row + 1,
                        extra[0],
                        ordinal=len(rows),
                        filters={dimension: extra[1]},
                        # Printed under the total as part of it.
                        kind="subtotal",
                    )
                )
            marker_text = "A cell printed [z] or [X] is no fact."
            if money_table:
                spec = money(
                    "amount",
                    f"{measure_label}, {label}",
                    column,
                    header_row,
                    label,
                    concept=concept,
                    notes=(
                        f"Table {table.upper()} (sheet '{sheet}'), column {column}, "
                        f"£ millions (A3). {marker_text}"
                    ),
                )
            else:
                spec = count(
                    "companies",
                    f"Number of companies, {label}",
                    column,
                    header_row,
                    label,
                    notes=(
                        f"Table {table.upper()} (sheet '{sheet}'), column {column}: "
                        f"companies in each category, {COMPANIES_NOTE}. {marker_text}"
                    ),
                )
            sets, _ = split_by_markers(
                f"{PREFIX}.table{table}.{fy_slug(label)}",
                grid,
                sheet,
                rows,
                [spec],
                markers,
                sheet_guards(grid, sheet, guard_rows | {header_row: "table title"}),
                sheet_name=sheet,
                groupby_dimension=dimension,
                **period,
                **CT_COMMON,
            )
            record_sets += sets
    return record_sets


def build_12(grid: dict) -> dict[Path, str]:
    z_key = (
        "[z] = not applicable, indicates the allowance, or a box on the CT600, was not "
        "available in that year"
    )
    x_key = (
        "[X] = confidential, and indicates information can't be revealed in order to "
        "protect taxpayer confidentiality"
    )
    require_quotes(grid, {T12: [z_key, x_key]})
    expect(
        grid,
        T12,
        {
            (6, "A"): "Table 12A: Capital allowances minus balancing charges",
            (16, "A"): "Table 12B: Number of companies claiming capital allowances, or "
            "recording balancing charges",
            (26, "A"): "End of worksheet",
        },
    )
    record_sets = typed_tables(
        grid,
        sheet=T12,
        tables=("12a", "12b"),
        types=ALLOWANCES,
        extra=(AIA, "annual_investment_allowance"),
        total_text="Total capital allowances",
        header_rows=(6, 16),
        dimension="hmrc_ct_capital_allowance_type",
        concept="hmrc.ct_capital_allowances",
        measure_label="Capital allowances minus balancing charges",
        markers={"[z]", "[X]"},
        guard_rows={
            1: "sheet title",
            3: "sheet description",
            4: "[z] key",
            5: "[X] key",
        },
    )
    facts = fact_count(record_sets)
    text = package(
        package_id="hmrc-corporation-tax-capital-allowances-2026",
        label=(
            "HMRC Corporation Tax statistics 2026, Tables 12A and 12B: capital "
            "allowances minus balancing charges, and companies claiming them, by type, "
            "2019-20 to 2024-25"
        ),
        header=f"""
            {EDITION}, sheet '{T12}': Table 12A, capital allowances minus balancing
            charges by type (£ million), and Table 12B, the number of companies
            claiming capital allowances or recording balancing charges, financial years
            2019-20 to 2024-25, for {ISSUE}. Written by {SCRIPT} from the workbook
            wave 1 pinned. The allowances companies claimed on their CT600 returns, a
            breakdown of the tax base; none is an estimate of what an allowance costs.

            One record set per table and financial year; each row is an allowance type
            as printed and carries hmrc_ct_capital_allowance_type, including 'of which
            Annual Investment Allowance', which the sheet prints under the total as
            part of it, so never sum across hmrc_ct_capital_allowance_type. Concept hmrc.ct_capital_allowances (Table
            12A; its 'Total capital allowances' is the total-kind row) and
            hmrc.ct_companies (Table 12B, where the 'Total capital allowances' row, the
            companies claiming any allowance, carries
            hmrc_ct_capital_allowance_type: any, as it is not all companies). Amounts
            are in £ millions and companies are rounded to the nearest 5 (A3). Markers
            carry no fact: '{z_key}' (A4) and '{x_key}' (A5). HMRC labels the columns
            by financial year (1 April to 31 March). {facts} facts
            ({period_counts(record_sets)}).

            Table 12A's 2024-25 'Total capital allowances' is also Table 5A's Total of
            'Capital allowances included in profits and losses'; it is read here only.
        """,
        block=block(
            sheet=T12,
            title="Tables 12A and 12B: capital allowances by type",
        ),
        record_sets=record_sets,
    )
    return {
        PACKAGES / "hmrc/corporation_tax_capital_allowances_2026/source_package.yaml": (
            text
        )
    }


def build_14(grid: dict) -> dict[Path, str]:
    z_key = (
        "[z] = not applicable, indicates the allowance, or a box on the CT600, was not "
        "available in that year"
    )
    require_quotes(grid, {T14: [z_key]})
    expect(
        grid,
        T14,
        {
            (5, "A"): "Table 14A: Qualifying expenditure for capital allowance claims",
            (11, "A"): "Table 14B: Number of companies recording qualifying "
            "expenditure",
            (17, "A"): "End of worksheet",
        },
    )
    record_sets = typed_tables(
        grid,
        sheet=T14,
        tables=("14a", "14b"),
        types=EXPENDITURE,
        extra=None,
        total_text="Total qualifying expenditure",
        header_rows=(5, 11),
        dimension="hmrc_ct_qualifying_expenditure_type",
        concept="hmrc.ct_capital_allowances_qualifying_expenditure",
        measure_label="Qualifying expenditure for capital allowance claims",
        markers={"[z]"},
        guard_rows={1: "sheet title", 3: "sheet description", 4: "[z] key"},
    )
    facts = fact_count(record_sets)
    text = package(
        package_id="hmrc-corporation-tax-capital-allowances-qualifying-expenditure-2026",
        label=(
            "HMRC Corporation Tax statistics 2026, Tables 14A and 14B: capital "
            "allowances qualifying expenditure, and companies recording it, by type, "
            "2019-20 to 2024-25"
        ),
        header=f"""
            {EDITION}, sheet '{T14}': Table 14A, qualifying expenditure for capital
            allowance claims by type (£ million), and Table 14B, the number of
            companies recording qualifying expenditure, financial years 2019-20 to
            2024-25, for {ISSUE}. Written by {SCRIPT} from the workbook wave 1 pinned.
            The expenditure companies recorded on their CT600 returns, a breakdown of
            the tax base; none is an estimate of what an allowance costs.

            One record set per table and financial year; each row is an expenditure
            type as printed and carries hmrc_ct_qualifying_expenditure_type. Concept
            hmrc.ct_capital_allowances_qualifying_expenditure (Table 14A; its 'Total
            qualifying expenditure' is the total-kind row) and hmrc.ct_companies
            (Table 14B, where the 'Total qualifying expenditure' row, the companies
            recording any, carries hmrc_ct_qualifying_expenditure_type: any). Amounts
            are in £ millions and companies are rounded to the nearest 5 (A3). The
            sheet keys '{z_key}' (A4) but prints no [z] in this edition; a [z] would
            be no fact. HMRC labels the columns by financial year (1 April to 31
            March). {facts} facts ({period_counts(record_sets)}).
        """,
        block=block(
            sheet=T14,
            title="Tables 14A and 14B: capital allowances qualifying expenditure",
        ),
        record_sets=record_sets,
    )
    return {
        PACKAGES
        / "hmrc/corporation_tax_capital_allowances_qualifying_expenditure_2026"
        / "source_package.yaml": text
    }


# ------------------------------------------------------------------ outputs


def outputs() -> dict[Path, str]:
    grid = wave1b.ods_grid(CT)
    require_quotes(grid, {"Cover": ["All tables were updated in September 2026"]})
    files: dict[Path, str] = {}
    for build in (build_1a, build_1b, build_3, build_5, build_10, build_11):
        files.update(build(grid))
    files.update(build_12(grid))
    files.update(build_14(grid))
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
