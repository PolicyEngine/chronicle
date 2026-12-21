"""Generate the Welsh home purchase package for PolicyEngine/chronicle#501.

Run from the repository root:

    uv run python scripts/build_uk_501_packages.py

``--check`` compares the generated YAML with the committed files instead of writing.
Each package is written from a pinned publisher file, read with Chronicle's own
parser, so every row number, column and guard cell below is one the package parser
sees. The publisher's layout, labels and markers are asserted, so a run against
different bytes fails rather than drifting. Nothing is downloaded and no value is
computed.

Item 2 of the issue, for Microcosm's property_purchases stage
(PolicyEngine/microcosm#2225), beside HMRC's Annual Stamp Tax Statistics, which stop
at England and Northern Ireland (item 1 is in scripts/build_uk_1095_port_packages.py):

- wra-residential-ltt-by-transaction-value-2018-19-to-2025-26: the Welsh Revenue
  Authority's residential Land Transaction Tax statistics on StatsWales, by
  transaction value band and transaction type, for each complete financial year.
"""

from __future__ import annotations

import argparse
import hashlib
import textwrap
from dataclasses import dataclass
from pathlib import Path

import yaml
from openpyxl.utils import get_column_letter

from chronicle.sources.cells import SourceArtifactMetadata
from chronicle.sources.rows import (
    source_cells_from_source_rows,
    source_rows_from_delimited_text,
)

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "packages"
DATA = ROOT / "db/data"
EXTRACTED_AT = "2026-12-21"
ISSUE = "PolicyEngine/chronicle#501"
SCRIPT = "scripts/build_uk_501_packages.py"

WALES = {
    "geography_id": "W92000004",
    "geography_level": "country",
    "geography_name": "Wales",
    "geography_vintage": "gss_2023",
}

# ---------------------------------------------------------------- Wales: LTT

WRA_ID = "wra-residential-ltt-by-transaction-value-2018-19-to-2025-26"
WRA_DIR = "wra/residential_ltt_by_transaction_value_2018_19_to_2025_26"
WRA_PAGE = "https://stats.gov.wales/en-GB/87f35981-6ca5-40fc-a312-e47bf638a104"
WRA_TITLE = (
    "Residential Land Transaction Tax statistics, by transaction type, transaction "
    "value, measure and effective date"
)
WRA_HEADER = [
    "Data values",
    "Data description",
    "Period",
    "Transaction value",
    "Transaction type",
    "Notes",
]
# The eight complete financial years. 2026-27 runs to October 2026 in this revision,
# and the CSV labels it '2026-27' without the 'to date' suffix the page describes.
WRA_YEARS = tuple(range(2018, 2026))
WRA_PARTIAL_YEAR = 2026
WRA_REVISION = (
    "revision 16, published 20 November 2026 from the returns received by the close "
    "of Monday 16 November 2026, the third Monday of the publication month; StatsWales "
    "schedules the next update for 23 December 2026"
)
WRA_VINTAGE = "statswales_ltt_residential_revision_16_2026_11_20"

# StatsWales's markers, which the CSV export writes as words in its Notes column.
REVISED = "Revised"  # [r]
SUPPRESSED = {"Confidential, Revised": "[c]", "Low Figure, Revised": "[k]"}

LTT_UNIVERSE = (
    "Residential transactions on the LTT returns the WRA received, by the financial "
    "year of the transaction's effective date (when the tax becomes due, usually "
    "completion). Taxpayers must notify the WRA of land transactions above GBP 40,000, "
    "and the statistics may include transactions that were not notifiable "
    "(glossary). Transactions whose detail StatsWales withholds to protect "
    "confidentiality are left out of every breakdown (dataset summary)."
)


@dataclass(frozen=True)
class LttMeasure:
    printed: str  # the CSV's 'Data description'
    measure_id: str
    concept: str
    label: str
    unit: str
    scale: int
    rounding_unit: float  # in the CSV's own unit
    rounding: str


LTT_MEASURES = (
    LttMeasure(
        "Number of transactions",
        "transactions",
        "wra.ltt.transactions",
        "Transactions",
        "count",
        1,
        10,
        "to the nearest 10 transactions",
    ),
    LttMeasure(
        "Tax due (£ million)",
        "tax_due",
        "wra.ltt.tax_due",
        "Tax due",
        "gbp",
        1_000_000,
        0.1,
        "to the nearest GBP 0.1 million",
    ),
    LttMeasure(
        "Property value taxed (£ million)",
        "property_value_taxed",
        "wra.ltt.property_value_taxed",
        "Property value taxed",
        "gbp",
        1_000_000,
        1,
        "to the nearest GBP 1 million",
    ),
)
MEASURES_BY_ID = {measure.measure_id: measure for measure in LTT_MEASURES}


@dataclass(frozen=True)
class LttType:
    printed: str  # the CSV's 'Transaction type'
    slug: str
    label: str
    filters: tuple[tuple[str, str], ...]
    measure_ids: tuple[str, ...]


ALL_MEASURES = tuple(measure.measure_id for measure in LTT_MEASURES)
HIGHER = ("ltt_transaction_type", "higher_rates_residential")
LTT_TYPES = (
    LttType("Residential", "residential", "residential LTT", (), ALL_MEASURES),
    LttType(
        "Main rate residential",
        "main_rate_residential",
        "main rate residential LTT",
        (("ltt_transaction_type", "main_rate_residential"),),
        ALL_MEASURES,
    ),
    LttType(
        "Higher rates residential",
        "higher_rates_residential",
        "higher rates residential LTT",
        (HIGHER,),
        ALL_MEASURES,
    ),
    LttType(
        "Revenue from main rate",
        "higher_rates_revenue_from_main_rate",
        "higher rates residential LTT, revenue from main rate",
        (HIGHER, ("ltt_higher_rates_tax_part", "revenue_from_main_rate")),
        ("tax_due",),
    ),
    LttType(
        "Revenue from higher rate",
        "higher_rates_revenue_from_higher_rate",
        "higher rates residential LTT, revenue from higher rate",
        (HIGHER, ("ltt_higher_rates_tax_part", "revenue_from_higher_rate")),
        ("tax_due",),
    ),
)
TYPES_BY_PRINTED = {ltt_type.printed: ltt_type for ltt_type in LTT_TYPES}

TOTAL = "Residential total"
# (printed 'Transaction value', value id, label). StatsWales prints the fourth band
# without a pound sign before 400,000.
LTT_BANDS = (
    (
        "Residential up to and including £180,000",
        "gbp_180k_or_less",
        "GBP 180,000 or less",
    ),
    (
        "Residential £180,001 to £225,000",
        "gbp_180k_to_225k",
        "GBP 180,001 to GBP 225,000",
    ),
    (
        "Residential £225,001 to £250,000",
        "gbp_225k_to_250k",
        "GBP 225,001 to GBP 250,000",
    ),
    (
        "Residential £250,001 to 400,000",
        "gbp_250k_to_400k",
        "GBP 250,001 to GBP 400,000",
    ),
    (
        "Residential £400,001 to £750,000",
        "gbp_400k_to_750k",
        "GBP 400,001 to GBP 750,000",
    ),
    (
        "Residential £750,001 to £1.5m",
        "gbp_750k_to_1_5m",
        "GBP 750,001 to GBP 1,500,000",
    ),
    ("Residential over £1.5m", "over_gbp_1_5m", "More than GBP 1,500,000"),
)

LTT_DIMENSION_LABELS = {
    "ltt_property_type": "LTT property type",
    "ltt_transaction_type": "LTT transaction type",
    "ltt_higher_rates_tax_part": "Part of the higher rates tax due",
    "ltt_transaction_value_band": "LTT transaction value band",
}
LTT_DIMENSION_VALUE_LABELS = {
    "ltt_property_type": {"residential": "Residential"},
    "ltt_transaction_type": {
        "main_rate_residential": "Main rate residential",
        "higher_rates_residential": "Higher rates residential",
    },
    "ltt_higher_rates_tax_part": {
        "revenue_from_main_rate": "Revenue from main rate",
        "revenue_from_higher_rate": "Revenue from higher rate",
    },
    "ltt_transaction_value_band": {value_id: label for _, value_id, label in LTT_BANDS},
}
CONSTRAINT_LABELS = {
    "ltt_property_type": "LTT property type",
    "ltt_transaction_type": "LTT transaction type",
    "ltt_higher_rates_tax_part": "Part of the higher rates tax due",
    "ltt_transaction_value_band": "LTT transaction value band",
}


# ---------------------------------------------------------------- YAML


class Flow(dict):
    """A small mapping written on one line, as the occupation packages write guards."""


class PackageDumper(yaml.SafeDumper):
    """Plain YAML with no anchors, so every record set reads on its own."""

    def ignore_aliases(self, data: object) -> bool:
        return True


PackageDumper.add_representer(
    Flow,
    lambda dumper, data: dumper.represent_mapping(
        "tag:yaml.org,2002:map", data, flow_style=True
    ),
)


def render(header: str, payload: dict) -> str:
    """The header's paragraphs, rewrapped as comment lines, then the package."""
    lines: list[str] = []
    for paragraph in textwrap.dedent(header).strip().split("\n\n"):
        if lines:
            lines.append("")
        lines += textwrap.wrap(
            " ".join(paragraph.split()),
            width=88,
            break_long_words=False,
            break_on_hyphens=False,
        )
    comment = "".join(f"# {line}".rstrip() + "\n" for line in lines)
    return comment + yaml.dump(
        payload, Dumper=PackageDumper, sort_keys=False, allow_unicode=True, width=100
    )


def write(directory: str, text: str) -> None:
    path = PACKAGES / directory / "source_package.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def guard(column: str, row: int, value: object, label: str) -> Flow:
    return Flow(column=column, row=row, expected_value=value, label=label)


def constraint(variable: str, value: str) -> dict:
    return {
        "variable": variable,
        "operator": "==",
        "value": value,
        "label": CONSTRAINT_LABELS[variable],
    }


# ---------------------------------------------------------------- reading


def metadata(filename: str) -> SourceArtifactMetadata:
    return SourceArtifactMetadata(
        source_name="",
        source_table="",
        source_file=filename,
        url=None,
        vintage="",
        sha256="",
        size_bytes=0,
        extracted_at="",
        extraction_method="",
    )


def pinned(directory: str) -> tuple[dict, bytes]:
    """The manifest's one file entry and its bytes, checked against the pinned digest."""
    manifest = yaml.safe_load((DATA / directory / "manifest.yaml").read_text())
    (entry,) = manifest["files"].values()
    content = (DATA / directory / entry["filename"]).read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"], directory
    assert len(content) == entry["size_bytes"], directory
    return entry, content


def is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def year_label(opening: int) -> str:
    return f"{opening}-{(opening + 1) % 100:02d}"


# ---------------------------------------------------------------- the LTT package


def ltt_cells(rows: list) -> dict[tuple[int, str, str, str], tuple[object, str]]:
    """{(opening year, transaction type, transaction value, measure): (value, note)}.

    Every financial year the CSV prints, with each cell exactly once.
    """
    cells: dict[tuple[int, str, str, str], tuple[object, str]] = {}
    for row in rows:
        values = row.values
        period = values["Period"]
        if not (isinstance(period, str) and len(period) == 7 and period[4] == "-"):
            continue  # months and quarters
        opening = int(period[:4])
        assert period == year_label(opening), period
        key = (
            opening,
            values["Transaction type"],
            values["Transaction value"],
            values["Data description"],
        )
        assert key not in cells, key
        cells[key] = (values["Data values"], values["Notes"])
    return cells


def check_ltt_shape(cells: dict) -> None:
    """Every year, type, band and measure is printed once; markers are the known ones."""
    years = sorted({key[0] for key in cells})
    assert years == [*WRA_YEARS, WRA_PARTIAL_YEAR], years
    bands = [TOTAL, *(printed for printed, _, _ in LTT_BANDS)]
    expected = {
        (year, ltt_type.printed, band, MEASURES_BY_ID[measure_id].printed)
        for year in years
        for ltt_type in LTT_TYPES
        for band in bands
        for measure_id in ltt_type.measure_ids
    }
    assert set(cells) == expected, sorted(set(cells) ^ expected)[:5]
    for key, (value, note) in cells.items():
        if note == REVISED:
            assert is_number(value), (key, value)
        else:
            assert note in SUPPRESSED and value is None, (key, value, note)


def check_ltt_parity(cells: dict) -> dict[str, object]:
    """Parts add to their totals within rounding, in every complete year.

    Each part and each total is rounded to the measure's unit, so n parts and their
    total can differ by up to (n + 1) half units. Where a part is suppressed, the
    printed parts must not exceed the total by more than that.
    """
    counts = {"bands": 0, "types": 0, "revenue": 0, "partial": 0}
    largest = {measure.measure_id: 0.0 for measure in LTT_MEASURES}

    def check(total_key, part_keys, measure, kind) -> None:
        total, _ = cells[total_key]
        parts = [cells[key][0] for key in part_keys]
        printed = [part for part in parts if part is not None]
        bound = (len(parts) + 1) * measure.rounding_unit / 2 + 1e-9
        gap = sum(printed) - total
        if len(printed) == len(parts):
            assert abs(gap) <= bound, (total_key, kind, gap)
            counts[kind] += 1
            largest[measure.measure_id] = max(largest[measure.measure_id], abs(gap))
        else:
            assert gap <= bound, (total_key, kind, gap)
            counts["partial"] += 1

    bands = [TOTAL, *(printed for printed, _, _ in LTT_BANDS)]
    for year in WRA_YEARS:
        for ltt_type in LTT_TYPES:
            for measure_id in ltt_type.measure_ids:
                measure = MEASURES_BY_ID[measure_id]
                check(
                    (year, ltt_type.printed, TOTAL, measure.printed),
                    [
                        (year, ltt_type.printed, printed, measure.printed)
                        for printed, _, _ in LTT_BANDS
                    ],
                    measure,
                    "bands",
                )
        for band in bands:
            for measure in LTT_MEASURES:
                check(
                    (year, "Residential", band, measure.printed),
                    [
                        (year, "Main rate residential", band, measure.printed),
                        (year, "Higher rates residential", band, measure.printed),
                    ],
                    measure,
                    "types",
                )
            tax = MEASURES_BY_ID["tax_due"]
            check(
                (year, "Higher rates residential", band, tax.printed),
                [
                    (year, "Revenue from main rate", band, tax.printed),
                    (year, "Revenue from higher rate", band, tax.printed),
                ],
                tax,
                "revenue",
            )
    return {"counts": counts, "largest": largest}


def ltt_plan(cells: dict) -> list[tuple[int, LttType, LttMeasure, list]]:
    """Each record set's (year, type, measure, [(virtual row, band)]), in package order.

    A band whose cell is suppressed has no row, so it emits no fact.
    """
    plan = []
    row_number = 2
    bands = [(TOTAL, None, "All transaction values"), *LTT_BANDS]
    for year in WRA_YEARS:
        for ltt_type in LTT_TYPES:
            for measure_id in ltt_type.measure_ids:
                measure = MEASURES_BY_ID[measure_id]
                placed = []
                for band in bands:
                    _, note = cells[(year, ltt_type.printed, band[0], measure.printed)]
                    if note == REVISED:
                        placed.append((row_number, band))
                        row_number += 1
                plan.append((year, ltt_type, measure, placed))
    return plan


def ltt_measure(year: int, ltt_type: LttType, measure: LttMeasure) -> dict:
    label = year_label(year)
    if ltt_type.printed.startswith("Revenue from"):
        what = (
            f"StatsWales splits the tax due on higher rates residential transactions "
            f"into 'Revenue from main rate' and 'Revenue from higher rate'; this is "
            f"'{ltt_type.printed}', which with the other part adds to the higher rates "
            "tax due within rounding in every cell ported (generator check)."
        )
    elif ltt_type.printed == "Residential":
        what = (
            "All residential transactions: main rate and higher rates residential "
            "add to these within rounding in every cell ported (generator check)."
        )
    else:
        what = (
            f"'{ltt_type.printed}' transactions. Main rates usually apply where the "
            "buyer owns no other dwelling or replaces a main residence; higher rates "
            "usually where the buyer already owns other dwellings or is not an "
            "individual (glossary). A higher rates refund turns a transaction into a "
            "main rate one when claimed, up to three years after the purchase."
        )
    notes = (
        f"StatsWales, '{WRA_TITLE}' ({WRA_REVISION}), '{measure.printed}', "
        f"'{ltt_type.printed}', {label}. {what} Rounded as published, "
        f"{measure.rounding}, so the bands need not add to the 'Residential total'. "
        f"{LTT_UNIVERSE} Every cell ported carries StatsWales's 'Revised' marker "
        "([r]); cells marked 'Confidential' ([c]) or 'Low Figure' ([k]) print no "
        "value and emit no fact."
    )
    spec = {
        "measure_id": measure.measure_id,
        "label": f"{measure.label}, {ltt_type.label}, {label}",
        "ordinal": 0,
        "column": "A",
        "source_column_id": "Data values",
        "expected_column_header_row": 1,
        "expected_column_header": "Data values",
        "concept": measure.concept,
        "source_concept": measure.concept,
        "concept_relation": "source_label",
        "concept_authority": "wra",
        "concept_evidence_url": WRA_PAGE,
        "concept_evidence_notes": notes,
        "unit": measure.unit,
        "aggregation": "sum",
        "expected_cell_type": "number",
    }
    if measure.scale != 1:
        spec["value_scale"] = measure.scale
    return spec


def ltt_record_set(
    year: int, ltt_type: LttType, measure: LttMeasure, placed: list, filename: str
) -> dict:
    label = year_label(year)
    record_set_id = f"wra.ltt_residential.fy{year}.{ltt_type.slug}.{measure.measure_id}"
    shared = {"ltt_property_type": "residential", **dict(ltt_type.filters)}
    rows = []
    for ordinal, (row_number, (printed, value_id, band_label)) in enumerate(placed):
        row = {
            "value_id": value_id or "all_transaction_values",
            "label": band_label,
            "ordinal": ordinal,
            "row_number": row_number,
            "expected_row_header_column": "D",
            "expected_row_header": printed,
            "table_record_kind": "detail" if value_id else "total",
        }
        dimensions = dict(shared)
        if value_id:
            row["filters"] = {"ltt_transaction_value_band": value_id}
            row["constraints"] = [constraint("ltt_transaction_value_band", value_id)]
            dimensions["ltt_transaction_value_band"] = value_id
        row["source_row_dimensions"] = dimensions
        row["guard_cells"] = [
            guard("B", row_number, measure.printed, "StatsWales measure"),
            guard("C", row_number, label, "financial year of the effective date"),
            guard("E", row_number, ltt_type.printed, "StatsWales transaction type"),
            guard("F", row_number, REVISED, "StatsWales marker [r]"),
        ]
        rows.append(row)
    return {
        "record_set_id": record_set_id,
        "provenance_class": "administrative",
        "assertion": "observation",
        "record_set_spec_id": f"wra.ltt_residential.{ltt_type.slug}.{measure.measure_id}.v1",
        "source_record_id_prefix": record_set_id,
        "sheet_name": filename,
        "period_type": "fiscal_year",
        "period": year,
        "period_coverage": {
            "start_date": f"{year}-04-01",
            "end_date": f"{year + 1}-03-31",
            "basis": "fiscal",
            "source_period_label": label,
            "notes": (
                "Transactions by the financial year of their effective date, from the "
                "returns the WRA received by the close of Monday 16 November 2026; "
                "StatsWales revises earlier periods each month. period.value stores "
                "the opening year."
            ),
        },
        **WALES,
        "entity": "return",
        "entity_role": "ltt_land_transaction",
        "domain": "land_transaction_tax",
        "groupby_dimension": "ltt_transaction_value_band",
        "shared_filters": shared,
        "shared_constraints": [constraint(key, value) for key, value in shared.items()],
        "measures": [ltt_measure(year, ltt_type, measure)],
        "rows": rows,
    }


def build_ltt() -> str:
    entry, content = pinned(WRA_DIR)
    filename = entry["filename"]
    rows = source_rows_from_delimited_text(
        content, metadata(filename), sheet_name=filename
    )
    assert rows and all(list(row.values) == WRA_HEADER for row in rows), WRA_DIR
    cells = ltt_cells(rows)
    check_ltt_shape(cells)
    parity = check_ltt_parity(cells)
    plan = ltt_plan(cells)
    selections = []
    record_sets = []
    for year, ltt_type, measure, placed in plan:
        for _, (printed, _, _) in placed:
            selections.append(
                Flow(
                    {
                        "Data description": measure.printed,
                        "Period": year_label(year),
                        "Transaction value": printed,
                        "Transaction type": ltt_type.printed,
                    }
                )
            )
        record_sets.append(ltt_record_set(year, ltt_type, measure, placed, filename))
    virtual = source_cells_from_source_rows(
        rows, selected_rows=tuple(dict(selection) for selection in selections)
    )
    grid = {
        (cell.row_number, get_column_letter(cell.column_number)): cell.raw_value
        for cell in virtual
    }
    for year, ltt_type, measure, placed in plan:
        for row_number, (printed, _, _) in placed:
            value, note = cells[(year, ltt_type.printed, printed, measure.printed)]
            assert grid[(row_number, "A")] == value
            assert grid[(row_number, "D")] == printed
            assert grid[(row_number, "F")] == note == REVISED
    facts = sum(len(rs["rows"]) for rs in record_sets)
    assert facts == len(selections)
    suppressed = {
        marker: sum(
            1
            for (year, *_), (_, note) in cells.items()
            if year in WRA_YEARS and SUPPRESSED.get(note) == marker
        )
        for marker in SUPPRESSED.values()
    }
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": WRA_ID,
        "label": (
            "Welsh Revenue Authority residential Land Transaction Tax statistics "
            "(StatsWales): transactions, tax due and property value taxed by "
            "transaction value band, for all, main rate and higher rates residential "
            "transactions, financial years 2018-19 to 2025-26"
        ),
        "dimension_labels": LTT_DIMENSION_LABELS,
        "dimension_value_labels": LTT_DIMENSION_VALUE_LABELS,
        "artifact": {
            "source_name": "wra",
            "source_table": f"StatsWales: {WRA_TITLE}, full-dataset CSV export",
            "resource_package": "db",
            "resource_directory": f"data/{WRA_DIR}",
            "manifest": "manifest.yaml",
            "vintage": WRA_VINTAGE,
            "extracted_at": EXTRACTED_AT,
            "extraction_method": (
                "delimited text full-row parse with the financial-year rows selected "
                "by measure, financial year, transaction value and transaction type"
            ),
            "parser": "delimited_text_full_rows",
            "sheet_name": filename,
            "artifact_year": 2026,
            "selected_rows": selections,
        },
        "record_sets": record_sets,
    }
    counts, largest = parity["counts"], parity["largest"]

    def total(year: int, measure_id: str) -> float:
        return cells[(year, "Residential", TOTAL, MEASURES_BY_ID[measure_id].printed)][
            0
        ]

    header = f"""
    StatsWales, '{WRA_TITLE}' ({WRA_PAGE}; the Welsh Revenue Authority's accredited
    official statistics from LTT returns; {WRA_REVISION}), for {ISSUE} item 2
    (Microcosm's property_purchases stage, PolicyEngine/microcosm#2225). Written by
    {SCRIPT} from the full-dataset CSV export.

    Ported, for each complete financial year from 2018-19 to 2025-26: the number of
    transactions, the tax due and the value of property taxed, for all residential
    transactions, main rate residential transactions and higher rates residential
    transactions, by the seven transaction value bands and the 'Residential total';
    and the tax due on higher rates transactions split into StatsWales's 'Revenue
    from main rate' and 'Revenue from higher rate'. 2026-27 runs to October 2026 in
    this revision and is left out (the CSV labels it '2026-27', without the 'to date'
    suffix the dataset page describes); the months and quarters are not ported.

    Time basis: the financial year of the transaction's effective date, stored by
    its opening year (2025-26 is fiscal_year 2025). StatsWales revises earlier
    periods each month, in particular when a higher rates refund turns a transaction
    into a main rate one, so the download is pinned.

    Markers: the CSV export writes StatsWales's markers as words in a Notes column.
    Every cell ported is 'Revised' ([r]), which each row guards. The
    {sum(suppressed.values())} cells of these years marked 'Confidential'
    ({suppressed["[c]"]}) or 'Low Figure' ({suppressed["[k]"]}) print no value and
    emit no fact.

    Parity, asserted by the generator and the tests, for each year, measure and
    transaction type: the seven bands add to the 'Residential total' within rounding
    ({counts["bands"]} checks; largest gaps {largest["transactions"]:,.0f}
    transactions, GBP {largest["tax_due"]:.1f} million tax due and GBP
    {largest["property_value_taxed"]:,.0f} million property value); main rate and
    higher rates add to all residential ({counts["types"]} checks); and the two
    revenue parts add to the higher rates tax due ({counts["revenue"]} checks). Where
    a part is suppressed ({counts["partial"]} checks), the printed parts do not exceed
    the total. All residential: {total(2024, "transactions"):,} transactions and GBP
    {total(2024, "tax_due"):.1f} million tax due in 2024-25; {
        total(2025, "transactions"):,} and GBP {
        total(2025, "tax_due"):.1f} million in 2025-26.
    {facts:,} facts.
    """
    return render(header, payload)


BUILDERS = {WRA_DIR: build_ltt}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="Compare the generated YAML with the committed files instead of writing.",
    )
    args = parser.parse_args()
    stale = []
    for directory, build_package in BUILDERS.items():
        text = build_package()
        path = PACKAGES / directory / "source_package.yaml"
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(directory)
        else:
            write(directory, text)
    for directory in stale:
        print(f"stale: packages/{directory}/source_package.yaml")
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
