"""Generate the Welsh and Scottish home purchase packages for PolicyEngine/chronicle#501.

Run from the repository root:

    uv run python scripts/build_uk_501_packages.py

``--check`` compares the generated YAML with the committed files instead of writing.
Each package is written from a pinned publisher file, read with Chronicle's own
parser, so every row number, column and guard cell below is one the package parser
sees. The publisher's layout, labels and markers are asserted, so a run against
different bytes fails rather than drifting. Nothing is downloaded and no value is
computed.

Items 2 and 3 of the issue, for Microcosm's property_purchases stage
(PolicyEngine/microcosm#2225), beside HMRC's Annual Stamp Tax Statistics, which stop
at England and Northern Ireland (item 1 is in scripts/build_uk_1095_port_packages.py):

- wra-residential-ltt-by-transaction-value-2018-19-to-2025-26: the Welsh Revenue
  Authority's residential Land Transaction Tax statistics on StatsWales, by
  transaction value band and transaction type, for each complete financial year.
- revenue-scotland-annual-lbtt-statistics-2024-25: Revenue Scotland's annual Land and
  Buildings Transaction Tax statistics, 2015-16 to 2024-25: tax declared due and
  returns by transaction type, residential returns and tax by LBTT band, the
  Additional Dwelling Supplement and reliefs.
- revenue-scotland-monthly-lbtt-statistics-2026-11: Revenue Scotland's monthly LBTT
  statistics for November 2026, for the months of 2025-26, which no annual edition
  covers yet: residential returns and tax by LBTT band, and the Additional Dwelling
  Supplement.
- revenue-scotland-lbtt-first-time-buyer-relief-2026-09: Revenue Scotland's First Time
  Buyer Relief data for September 2026, for the months of 2024-25 and 2025-26: the
  claims, their estimated cost and the tax declared due on them.
"""

from __future__ import annotations

import argparse
import calendar
import hashlib
import textwrap
from dataclasses import dataclass
from pathlib import Path

import yaml
from openpyxl.utils import get_column_letter

from chronicle.sources.cells import (
    SourceArtifactMetadata,
    source_cells_from_ods,
    source_cells_from_xlsx,
)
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
# ---------------------------------------------------------------- Scotland: LBTT

RS_ID = "revenue-scotland-annual-lbtt-statistics-2024-25"
RS_DIR = "revenue_scotland/annual_lbtt_statistics_2024_25"
RS_PAGE = (
    "https://revenue.scot/news-publications/publications/statistics/"
    "annual-land-buildings-transaction-tax-statistics"
)
RS_RELEASE = (
    "Revenue Scotland, Annual Land and Buildings Transaction Tax (LBTT) Statistics "
    "2024/25, figures and tables (released 25 July 2025; data extracted 31 May 2025)"
)
RS_VINTAGE = "annual_lbtt_statistics_2024_25_2025_07_25"
SCOTLAND = {
    "geography_id": "S92000003",
    "geography_level": "country",
    "geography_name": "Scotland",
    "geography_vintage": "current",
}
RS_FIRST_YEAR = 2015  # 2015/16, LBTT's first year (from 1 April 2015)
RS_LAST_YEAR = 2024  # 2024/25
RS_TIME_BASIS = (
    "Returns Revenue Scotland received in the financial year (by the date the return "
    "was received, not the transaction's effective date) and the tax declared due on "
    "them, as at 31 May 2025, when the data were extracted (Contents notes 1 and 2)."
)
RS_ROUNDING = (
    "Tax to the nearest GBP 0.1 million and returns to the nearest 10 (Contents "
    "notes 3 and 4), so parts need not add to totals."
)


@dataclass(frozen=True)
class LbttColumn:
    column: str
    header: str  # as printed, line breaks and trailing spaces included
    measure_id: str
    concept: str  # under revenue_scotland.lbtt.
    label: str
    unit: str  # count, gbp or share
    filters: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class LbttTable:
    sheet: str
    slug: str
    title: str  # the sheet's own title, cell A2
    header_row: int
    first_row: int  # the row of the table's first year
    first_year: int
    columns: tuple[LbttColumn, ...]
    # Columns printed but not ported: {column: why}.
    skipped: tuple[tuple[str, str], ...]
    notes: tuple[tuple[str, str], ...] = ()  # (cell, text) guarded on the first row
    group_header: tuple[str, str] | None = None  # (cell, text) above the headers


RES = ("lbtt_transaction_type", "residential_conveyance")
NONRES = ("lbtt_transaction_type", "non_residential_conveyance")
EXCL = ("lbtt_tax_component", "lbtt_excluding_ads")
NET_ADS = ("lbtt_tax_component", "net_ads")
ADS_DUE = ("lbtt_ads_declared", "ads_declared_due")
LBTT_BANDS = (
    ("gbp_145k_or_less", "Up to GBP 145,000"),
    ("gbp_145k_to_250k", "GBP 145,001 to GBP 250,000"),
    ("gbp_250k_to_325k", "GBP 250,001 to GBP 325,000"),
    ("gbp_325k_to_750k", "GBP 325,001 to GBP 750,000"),
    ("over_gbp_750k", "Over GBP 750,000"),
)
RELIEF_TYPES = (
    ("Group relief", "group_relief"),
    ("Charities relief", "charities_relief"),
    ("Multiple dwellings relief", "multiple_dwellings_relief"),
    ("ADS relief for six or more dwellings", "ads_relief_six_or_more_dwellings"),
    (
        "Relief for certain acquisitions of residential property",
        "certain_acquisitions_of_residential_property",
    ),
    (
        "Relief for certain acquisitions by local authorities",
        "certain_acquisitions_by_local_authorities",
    ),
    ("First-Time Buyer Relief", "first_time_buyer_relief"),
    ("Other", "other"),
)
PERCENT = "a percentage of printed columns, from unrounded data"


def band_columns(
    headers: tuple[str, ...], concept: str, label: str, extra: tuple = ()
) -> tuple[LbttColumn, ...]:
    """The five band columns B, D, F, H and J of Tables 2.1 and 2.2."""
    return tuple(
        LbttColumn(
            column,
            header,
            f"{concept}_{value_id}",
            concept,
            f"{label}, {band_label}",
            "gbp" if concept == "tax_declared_due" else "count",
            (RES, *extra, ("lbtt_residential_band", value_id)),
        )
        for column, header, (value_id, band_label) in zip(
            "BDFHJ", headers, LBTT_BANDS, strict=True
        )
    )


LBTT_TABLES = (
    LbttTable(
        "Table 1.1",
        "table_1_1",
        "Table 1.1: LBTT declared due by type of transaction and year",
        5,
        6,
        2015,
        (
            LbttColumn(
                "B",
                "Residential LBTT excluding ADS (conveyances)\n(a)",
                "residential_excluding_ads",
                "tax_declared_due",
                "Residential LBTT excluding ADS (conveyances)",
                "gbp",
                (RES, EXCL),
            ),
            LbttColumn(
                "C",
                "Net Residential ADS\n(b)",
                "residential_net_ads",
                "tax_declared_due",
                "Net residential ADS",
                "gbp",
                (RES, NET_ADS),
            ),
            LbttColumn(
                "D",
                "Total Residential LBTT\n(a+b)",
                "residential",
                "tax_declared_due",
                "Total residential LBTT",
                "gbp",
                (RES,),
            ),
            LbttColumn(
                "E",
                "Non-Residential LBTT excluding ADS (conveyances)\n(c) ",
                "non_residential_excluding_ads",
                "tax_declared_due",
                "Non-residential LBTT excluding ADS (conveyances)",
                "gbp",
                (NONRES, EXCL),
            ),
            LbttColumn(
                "F",
                "Non-Residential Net ADS\n(d)",
                "non_residential_net_ads",
                "tax_declared_due",
                "Non-residential net ADS",
                "gbp",
                (NONRES, NET_ADS),
            ),
            LbttColumn(
                "G",
                "Total Non-Residential LBTT (conveyances)\n(c+d)",
                "non_residential",
                "tax_declared_due",
                "Total non-residential LBTT (conveyances)",
                "gbp",
                (NONRES,),
            ),
            LbttColumn(
                "H",
                "Total Lease LBTT\n(e) ",
                "lease",
                "tax_declared_due",
                "Total lease LBTT",
                "gbp",
                (("lbtt_transaction_type", "lease"),),
            ),
            LbttColumn(
                "I",
                "Total Lease Review LBTT\n(f)",
                "lease_review",
                "tax_declared_due",
                "Total lease review LBTT",
                "gbp",
                (("lbtt_transaction_type", "lease_review"),),
            ),
            LbttColumn(
                "J",
                "Total Net ADS\n(b+d)",
                "net_ads",
                "tax_declared_due",
                "Total net ADS",
                "gbp",
                (NET_ADS,),
            ),
            LbttColumn(
                "K",
                "Total LBTT\n(a+b+c+d+e+f)",
                "all",
                "tax_declared_due",
                "Total LBTT",
                "gbp",
            ),
        ),
        (),
        (
            (
                "A3",
                "Figures in this table are in £Millions, rounded to the nearest £0.1 Million",
            ),
        ),
    ),
    LbttTable(
        "Table 1.2",
        "table_1_2",
        "Table 1.2: Number of LBTT returns received by type of transaction and year",
        4,
        5,
        2015,
        (
            LbttColumn(
                "B",
                "Residential conveyance",
                "residential",
                "returns",
                "LBTT returns received, residential conveyance",
                "count",
                (RES,),
            ),
            LbttColumn(
                "C",
                "Non-residential conveyance",
                "non_residential",
                "returns",
                "LBTT returns received, non-residential conveyance",
                "count",
                (NONRES,),
            ),
            LbttColumn(
                "D",
                "Lease",
                "lease",
                "returns",
                "LBTT returns received, lease",
                "count",
                (("lbtt_transaction_type", "lease"),),
            ),
            LbttColumn(
                "E",
                "Review of \na lease",
                "lease_review",
                "returns",
                "LBTT returns received, review of a lease",
                "count",
                (("lbtt_transaction_type", "lease_review"),),
            ),
            LbttColumn(
                "F", "All", "all", "returns", "LBTT returns received, all", "count"
            ),
        ),
        (),
    ),
    LbttTable(
        "Table 2.1",
        "table_2_1",
        "Table 2.1: Distribution of LBTT excluding ADS by residential LBTT band and year "
        "for residential conveyances",
        4,
        5,
        2015,
        band_columns(
            (
                "Up to £145,000 ",
                "£145,001 to \n£250,000 \n",
                "£250,001 to £325,000 ",
                "£325,001 to \n£750,000 \n",
                "Over £750,000 ",
            ),
            "tax_declared_due",
            "Residential LBTT excluding ADS",
            (EXCL,),
        ),
        (
            *((column, PERCENT) for column in "CEGIK"),
            ("L", "the total, which restates Table 1.1 column B"),
        ),
    ),
    LbttTable(
        "Table 2.2",
        "table_2_2",
        "Table 2.2: Distribution of residential conveyance returns received by "
        "residential LBTT band and year",
        5,
        6,
        2015,
        band_columns(
            (
                "Up to £145,000 (Returns)",
                "£145,001 to \n£250,000 \n(Returns)",
                "£250,001 to £325,000 (Returns)",
                "£325,001 to \n£750,000 \n(Returns)",
                "Over £750,000 (Returns)",
            ),
            "returns",
            "Residential conveyance returns received",
        ),
        (
            *((column, PERCENT) for column in "CEGIK"),
            ("L", "the total, which restates Table 1.2 column B"),
        ),
    ),
    LbttTable(
        "Table 3.1",
        "table_3_1",
        "Table 3.1: Gross ADS declared due, number of LBTT returns received with ADS "
        "declared due and value and number of repayments claimed by year for residential "
        "conveyances",
        5,
        6,
        2016,
        (
            LbttColumn(
                "B",
                "Gross ADS declared due (£Millions)",
                "ads_gross_declared_due",
                "ads_gross_declared_due",
                "Gross ADS declared due",
                "gbp",
                (RES,),
            ),
            LbttColumn(
                "C",
                "ADS Reclaimed (£Millions)",
                "ads_reclaimed",
                "ads_reclaimed",
                "ADS reclaimed",
                "gbp",
                (RES,),
            ),
            LbttColumn(
                "F",
                "Repayments claimed",
                "ads_repayment_claims",
                "ads_repayment_claims",
                "ADS repayments claimed",
                "count",
                (RES,),
            ),
        ),
        (
            ("D", PERCENT),
            ("E", "returns with ADS declared due, which restates Table 3.2 column B"),
            ("G", PERCENT),
        ),
        (
            (
                "A3",
                "The data reflects claims for repayment of ADS received up to and "
                "including 31 May 2025 and will be revised over time as more claims for "
                "repayment of ADS are received. This is primarily for returns received "
                "in 2023/24 and 2024/25",
            ),
        ),
    ),
    LbttTable(
        "Table 3.2",
        "table_3_2",
        "Table 3.2: Number of residential conveyance returns received, by whether ADS "
        "was declared due",
        4,
        5,
        2016,
        (
            LbttColumn(
                "B",
                "Residential conveyance returns received with ADS declared due",
                "ads_declared_due",
                "returns",
                "Residential conveyance returns received with ADS declared due",
                "count",
                (RES, ADS_DUE),
            ),
            LbttColumn(
                "D",
                "Residential conveyance returns received with no ADS declared due",
                "no_ads_declared_due",
                "returns",
                "Residential conveyance returns received with no ADS declared due",
                "count",
                (RES, ("lbtt_ads_declared", "no_ads_declared_due")),
            ),
        ),
        (
            ("C", PERCENT),
            ("E", PERCENT),
            ("F", "the total, which restates Table 1.2 column B"),
        ),
    ),
    LbttTable(
        "Table 3.3",
        "table_3_3",
        "Table 3.3: Number of residential LBTT returns received with ADS declared due "
        "and the proportion with a subsequent claim for repayment, by year and the "
        "taxpayer's stated intention to reclaim ADS",
        6,
        7,
        2016,
        (
            LbttColumn(
                "B",
                "Yes, intend to reclaim ADS",
                "intend_to_reclaim",
                "returns",
                "Returns with ADS declared due, taxpayer intends to reclaim ADS",
                "count",
                (RES, ADS_DUE, ("lbtt_ads_reclaim_intention", "intend_to_reclaim")),
            ),
            LbttColumn(
                "D",
                "No intention to reclaim ADS",
                "no_intention_to_reclaim",
                "returns",
                "Returns with ADS declared due, no intention to reclaim ADS",
                "count",
                (
                    RES,
                    ADS_DUE,
                    ("lbtt_ads_reclaim_intention", "no_intention_to_reclaim"),
                ),
            ),
            LbttColumn(
                "E",
                "No intention to reclaim ADS (percentage)",
                "no_intention_to_reclaim_share",
                "share_of_ads_returns",
                "Share of the returns with ADS declared due with no intention to "
                "reclaim ADS",
                "share",
                (
                    RES,
                    ADS_DUE,
                    ("lbtt_ads_reclaim_intention", "no_intention_to_reclaim"),
                ),
            ),
        ),
        (
            ("C", PERCENT),
            ("F", "the total, which restates Table 3.2 column B"),
            *(
                (column, "a proportion with a subsequent claim for repayment")
                for column in "GHI"
            ),
        ),
        (
            (
                "A3",
                "The data reflects claims for repayment of ADS received up to and "
                "including 31 May 2024 and will be revised over time as more claims for "
                "repayment of ADS are received, primarily for returns received in 2023/24 "
                "and 2024/25.  \n",
            ),
        ),
        ("B5", "LBTT returns received with ADS declared due"),
    ),
    LbttTable(
        "Table 6.1",
        "table_6_1",
        "Table 6.1: Estimated LBTT revenue forgone to reliefs and number of LBTT returns "
        "received in which LBTT revenue has been forgone to reliefs by type of property "
        "and year",
        5,
        6,
        2015,
        (
            LbttColumn(
                "B",
                "Residential LBTT revenue forgone (£millions)",
                "residential",
                "relief_revenue_forgone",
                "LBTT revenue forgone to reliefs, residential",
                "gbp",
                (("lbtt_property_type", "residential"),),
            ),
            LbttColumn(
                "C",
                "Non-residential LBTT revenue forgone (£millions)",
                "non_residential",
                "relief_revenue_forgone",
                "LBTT revenue forgone to reliefs, non-residential",
                "gbp",
                (("lbtt_property_type", "non_residential"),),
            ),
            LbttColumn(
                "D",
                "All LBTT revenue forgone (£millions)",
                "all",
                "relief_revenue_forgone",
                "LBTT revenue forgone to reliefs, all",
                "gbp",
            ),
            LbttColumn(
                "E",
                "Residential Returns received in which some LBTT revenue \nhas "
                "been forgone to reliefs",
                "residential_returns",
                "relief_returns",
                "Returns with LBTT revenue forgone to reliefs, residential",
                "count",
                (("lbtt_property_type", "residential"),),
            ),
            LbttColumn(
                "F",
                "Non-residential Returns received in which some LBTT revenue "
                "\nhas been forgone to reliefs",
                "non_residential_returns",
                "relief_returns",
                "Returns with LBTT revenue forgone to reliefs, non-residential",
                "count",
                (("lbtt_property_type", "non_residential"),),
            ),
            LbttColumn(
                "G",
                "All Returns received in which some LBTT revenue \nhas been "
                "forgone to reliefs",
                "all_returns",
                "relief_returns",
                "Returns with LBTT revenue forgone to reliefs, all",
                "count",
            ),
        ),
        (),
        (
            (
                "A3",
                "LBTT revenue foregone to reliefs including LBTT excluding ADS, plus ADS "
                "foregone to reliefs",
            ),
        ),
    ),
    LbttTable(
        "Table 6.2",
        "table_6_2",
        "Table 6.2: Estimated ADS revenue forgone to reliefs and the number of LBTT "
        "returns received in which some ADS revenue has been forgone to reliefs by year",
        6,
        7,
        2015,
        (
            LbttColumn(
                "B",
                "LBTT revenue excluding ADS forgone (£Millions)",
                "excluding_ads",
                "relief_revenue_forgone",
                "LBTT excluding ADS forgone to reliefs",
                "gbp",
                (EXCL,),
            ),
            LbttColumn(
                "C",
                "ADS revenue forgone (£Millions)",
                "ads",
                "relief_revenue_forgone",
                "ADS forgone to reliefs",
                "gbp",
                (("lbtt_tax_component", "ads"),),
            ),
            LbttColumn(
                "E",
                "Returns in which some LBTT excluding ADS was forgone to relief",
                "excluding_ads_returns",
                "relief_returns",
                "Returns with LBTT excluding ADS forgone to reliefs",
                "count",
                (EXCL,),
            ),
            LbttColumn(
                "F",
                "Returns in which some ADS revenue was forgone to relief",
                "ads_returns",
                "relief_returns",
                "Returns with ADS forgone to reliefs",
                "count",
                (("lbtt_tax_component", "ads"),),
            ),
        ),
        (
            ("D", "all revenue forgone, which restates Table 6.1 column D"),
            ("G", "all returns, which restates Table 6.1 column G"),
        ),
        (
            (
                "A3",
                "ADS revenue forgone to reliefs is distinct from claims for repayment of "
                "ADS following the sale of the taxpayer's previous main residence.",
            ),
        ),
    ),
)
# Table 6.3 prints the years as columns and the reliefs as rows.
RELIEF_TABLE = LbttTable(
    "Table 6.3",
    "table_6_3",
    "Table 6.3: Estimated LBTT revenue forgone to reliefs by type of relief and year",
    6,
    7,
    2015,
    (),
    (),
    (
        (
            "A3",
            "LBTT revenue foregone to reliefs including LBTT excluding ADS, plus ADS "
            "foregone to reliefs",
        ),
        ("A4", "Figures are in £Millions"),
    ),
)
# Workbook cells that an asserted rule does not hold for, each a publisher quirk.
RS_QUIRKS = {
    # Table 2.2 prints 103,390 for 2017/18's total, where its bands add to 103,920 and
    # Tables 1.2 and 3.2 print 103,930: two digits swapped. Column L is not ported.
    ("Table 2.2", "L8"): 103390,
}

LBTT_DIMENSION_LABELS = {
    "revenue_scotland.lbtt_year": "Year",
    "lbtt_transaction_type": "LBTT type of transaction",
    "lbtt_tax_component": "LBTT or ADS",
    "lbtt_residential_band": "Residential LBTT band",
    "lbtt_ads_declared": "Whether ADS was declared due",
    "lbtt_ads_reclaim_intention": "Taxpayer's stated intention to reclaim ADS",
    "lbtt_property_type": "Type of property",
    "lbtt_relief_type": "Type of relief",
}
LBTT_DIMENSION_VALUE_LABELS = {
    "revenue_scotland.lbtt_year": {
        f"{year}_{(year + 1) % 100:02d}": f"{year}/{(year + 1) % 100:02d}"
        for year in range(RS_FIRST_YEAR, RS_LAST_YEAR + 1)
    },
    "lbtt_transaction_type": {
        "residential_conveyance": "Residential conveyance",
        "non_residential_conveyance": "Non-residential conveyance",
        "lease": "Lease",
        "lease_review": "Review of a lease",
    },
    "lbtt_tax_component": {
        "lbtt_excluding_ads": "LBTT excluding ADS",
        "net_ads": "Net ADS",
        "ads": "ADS",
    },
    "lbtt_residential_band": dict(LBTT_BANDS),
    "lbtt_ads_declared": {
        "ads_declared_due": "ADS declared due",
        "no_ads_declared_due": "No ADS declared due",
    },
    "lbtt_ads_reclaim_intention": {
        "intend_to_reclaim": "Yes, intend to reclaim ADS",
        "no_intention_to_reclaim": "No intention to reclaim ADS",
    },
    "lbtt_property_type": {
        "residential": "Residential",
        "non_residential": "Non-residential",
    },
    "lbtt_relief_type": {value_id: printed for printed, value_id in RELIEF_TYPES},
}

CONSTRAINT_LABELS = {
    "ltt_property_type": "LTT property type",
    "ltt_transaction_type": "LTT transaction type",
    "ltt_higher_rates_tax_part": "Part of the higher rates tax due",
    "ltt_transaction_value_band": "LTT transaction value band",
    **{
        key: label
        for key, label in LBTT_DIMENSION_LABELS.items()
        if key != "revenue_scotland.lbtt_year"
    },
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


# ---------------------------------------------------------------- the LBTT package

CONCEPT_NOTES = {
    "tax_declared_due": (
        "LBTT declared due on the returns received. Net ADS is the gross Additional "
        "Dwelling Supplement declared due less the ADS reclaimed (Table 3.1), and the "
        "totals include it."
    ),
    "returns": "LBTT returns received.",
    "ads_gross_declared_due": (
        "The Additional Dwelling Supplement declared due on residential conveyance "
        "returns received, before repayments."
    ),
    "ads_reclaimed": (
        "The value of claims for repayment of ADS on the returns received in the year, "
        "as received up to and including 31 May 2025 (sheet note); later claims revise "
        "it, mainly for 2023/24 and 2024/25."
    ),
    "ads_repayment_claims": (
        "Claims for repayment of ADS on the returns received in the year, as received "
        "up to and including 31 May 2025 (sheet note)."
    ),
    "share_of_ads_returns": (
        "The share of the residential returns with ADS declared due whose taxpayer "
        "stated no intention to reclaim ADS, which Revenue Scotland calculates from "
        "unrounded data (Contents note 5) and prints as a percentage; stored as a "
        "fraction."
    ),
    "relief_revenue_forgone": (
        "Estimated LBTT revenue forgone to reliefs, LBTT excluding ADS plus ADS "
        "forgone to reliefs (sheet notes). ADS forgone to reliefs is distinct from "
        "claims for repayment of ADS after the sale of a previous main residence."
    ),
    "relief_returns": (
        "Returns received in which some revenue was forgone to reliefs. A return can "
        "forgo both LBTT excluding ADS and ADS, so those two counts need not add to "
        "the count of all returns (Table 6.2 note)."
    ),
}


def rs_label(year: int) -> str:
    return f"{year}/{(year + 1) % 100:02d}"


def rs_years(table: LbttTable) -> range:
    return range(table.first_year, RS_LAST_YEAR + 1)


def rs_row(table: LbttTable, year: int) -> int:
    return table.first_row + year - table.first_year


def one_line(text: str) -> str:
    return " ".join(text.split())


def check_lbtt_shape(cells: dict) -> list[str]:
    """Titles, headers, notes and years are where the package reads them.

    Returns the ported cells left blank, each a year before the column's series
    starts.
    """
    blanks = []
    for table in (*LBTT_TABLES, RELIEF_TABLE):
        sheet = table.sheet
        assert cells.get((sheet, "A2")) == table.title, sheet
        for address, text in table.notes:
            assert cells.get((sheet, address)) == text, (sheet, address)
        if table.group_header:
            assert cells.get((sheet, table.group_header[0])) == table.group_header[1]
    for table in LBTT_TABLES:
        sheet = table.sheet
        years = rs_years(table)
        for year in years:
            assert cells.get((sheet, f"A{rs_row(table, year)}")) == rs_label(year)
        assert cells.get((sheet, f"A{rs_row(table, years[-1]) + 1}")) is None, sheet
        for column in table.columns:
            header = cells.get((sheet, f"{column.column}{table.header_row}"))
            assert header == column.header, (sheet, column.column, header)
            for year in years:
                address = f"{column.column}{rs_row(table, year)}"
                value = cells.get((sheet, address))
                if value is None:
                    blanks.append(f"{sheet} {address}")
                else:
                    assert is_number(value), (sheet, address, value)
        for column, _ in table.skipped:
            assert cells.get((sheet, f"{column}{table.header_row}")), (sheet, column)
    relief = RELIEF_TABLE
    for offset, year in enumerate(rs_years(relief)):
        column = get_column_letter(2 + offset)
        assert cells.get((relief.sheet, f"{column}{relief.header_row}")) == rs_label(
            year
        )
        for index, (printed, _) in enumerate(RELIEF_TYPES):
            row = relief.first_row + index
            assert cells.get((relief.sheet, f"A{row}")) == printed
            assert is_number(cells.get((relief.sheet, f"{column}{row}")))
    assert cells.get((relief.sheet, f"A{relief.first_row + len(RELIEF_TYPES)}")) is None
    return blanks


def check_lbtt_parity(cells: dict) -> dict[str, int]:
    """Parts add to totals, and restated columns equal what they restate.

    Each printed value is rounded to GBP 0.1 million or to 10 returns, so n parts and
    their total can differ by up to (n + 1) half units.
    """
    counts = {"bands": 0, "parts": 0, "restated": 0}
    tables = {table.sheet: table for table in LBTT_TABLES}

    def address(sheet: str, column: str, year: int) -> str:
        return f"{column}{rs_row(tables[sheet], year)}"

    def value(sheet: str, column: str, year: int) -> float | None:
        return cells.get((sheet, address(sheet, column, year)))

    def close(kind: str, total: float, parts: list, unit: float) -> None:
        printed = [part for part in parts if part is not None]
        bound = (len(printed) + 1) * unit / 2 + 1e-9
        assert abs(sum(printed) - total) <= bound, (kind, total, parts)
        counts[kind] += 1

    def same(sheet: str, column: str, year: int, original: float) -> None:
        key = (sheet, address(sheet, column, year))
        restated = cells.get(key)
        if key in RS_QUIRKS:
            assert restated == RS_QUIRKS[key] != original, key
            return
        assert abs(restated - original) < 1e-6, (key, restated, original)
        counts["restated"] += 1

    money, returns = 0.1, 10
    for year in range(RS_FIRST_YEAR, RS_LAST_YEAR + 1):
        t11 = {c: value("Table 1.1", c, year) for c in "BCDEFGHIJK"}
        t12 = {c: value("Table 1.2", c, year) for c in "BCDEF"}
        t21 = {c: value("Table 2.1", c, year) for c in "BDFHJL"}
        t22 = {c: value("Table 2.2", c, year) for c in "BDFHJL"}
        t61 = {c: value("Table 6.1", c, year) for c in "BCDEFG"}
        t62 = {c: value("Table 6.2", c, year) for c in "BCDEFG"}
        close("bands", t11["B"], [t21[c] for c in "BDFHJ"], money)
        close("bands", t12["B"], [t22[c] for c in "BDFHJ"], returns)
        close("parts", t11["D"], [t11["B"], t11["C"]], money)
        close("parts", t11["G"], [t11["E"], t11["F"]], money)
        if t11["J"] is not None:
            close("parts", t11["J"], [t11["C"], t11["F"]], money)
        close("parts", t11["K"], [t11["D"], t11["G"], t11["H"], t11["I"]], money)
        close("parts", t12["F"], [t12[c] for c in "BCDE"], returns)
        close("parts", t61["D"], [t61["B"], t61["C"]], money)
        close("parts", t61["G"], [t61["E"], t61["F"]], returns)
        close("parts", t61["D"], [t62["B"], t62["C"]], money)
        # A return can forgo both, so the two counts add to at least the total.
        assert t62["E"] + t62["F"] >= t61["G"] - returns, year
        relief_column = get_column_letter(2 + year - RELIEF_TABLE.first_year)
        reliefs = [
            cells[(RELIEF_TABLE.sheet, f"{relief_column}{RELIEF_TABLE.first_row + i}")]
            for i in range(len(RELIEF_TYPES))
        ]
        close("parts", t61["D"], reliefs, money)
        same("Table 2.1", "L", year, t11["B"])
        same("Table 2.2", "L", year, t12["B"])
        same("Table 6.2", "D", year, t61["D"])
        same("Table 6.2", "G", year, t61["G"])
        if year < 2016:
            continue
        t31 = {c: value("Table 3.1", c, year) for c in "BC"}
        t32 = {c: value("Table 3.2", c, year) for c in "BD"}
        t33 = {c: value("Table 3.3", c, year) for c in "BD"}
        close("parts", t12["B"], [t32["B"], t32["D"]], returns)
        close("parts", t32["B"], [t33["B"], t33["D"]], returns)
        # Net residential ADS is gross ADS less the ADS reclaimed.
        close("parts", t31["B"], [t11["C"], t31["C"]], money)
        same("Table 3.1", "E", year, t32["B"])
        same("Table 3.2", "F", year, t12["B"])
        same("Table 3.3", "F", year, t32["B"])
    return counts


def lbtt_measure(table: LbttTable, column: LbttColumn, year: int, ordinal: int) -> dict:
    label = rs_label(year)
    notes = (
        f"{RS_RELEASE}, {table.sheet}, column {column.column} "
        f"('{one_line(column.header)}'), {label}. {CONCEPT_NOTES[column.concept]} "
        f"{RS_TIME_BASIS} {RS_ROUNDING}"
    )
    return measure_spec(
        column, label, ordinal, table.header_row, RS_PAGE, notes, 1_000_000
    )


def measure_spec(
    column: LbttColumn,
    label: str,
    ordinal: int,
    header_row: int,
    evidence_url: str,
    notes: str,
    money_scale: int,
) -> dict:
    """One Revenue Scotland column as a measure; money printed in units of money_scale."""
    filters = dict(column.filters)
    concept = f"revenue_scotland.lbtt.{column.concept}"
    spec = {
        "measure_id": column.measure_id,
        "label": f"{column.label}, {label}",
        "ordinal": ordinal,
        "column": column.column,
        "source_column_id": column.measure_id,
    }
    if filters:
        spec["source_column_dimensions"] = filters
    spec.update(
        {
            "expected_column_header_row": header_row,
            "expected_column_header": column.header,
            "concept": concept,
            "source_concept": concept,
            "concept_relation": "source_label",
            "concept_authority": "revenue_scotland",
            "concept_evidence_url": evidence_url,
            "concept_evidence_notes": notes,
            "unit": column.unit,
            "aggregation": "share" if column.unit == "share" else "sum",
        }
    )
    if filters:
        spec["filters"] = filters
        spec["constraints"] = [constraint(key, value) for key, value in filters.items()]
    spec["expected_cell_type"] = "number"
    if column.unit == "gbp":
        # Excel keeps binary noise in two cells of the annual workbook (Table 1.1's
        # 2015/16 total is 415.90000000000003), and GBP 0.1 million times a million
        # is not exact; rounding to the pound restores the printed value.
        spec["value_scale"] = money_scale
        spec["round_to"] = 1
    return spec


def lbtt_guards(table: LbttTable, row_number: int) -> list[Flow]:
    guards = [guard("A", 2, table.title, "table title")]
    for address, text in table.notes:
        guards.append(guard(address[0], int(address[1:]), text, "sheet note"))
    if table.group_header:
        address, text = table.group_header
        guards.append(guard(address[0], int(address[1:]), text, "column group"))
    return guards


def lbtt_record_set_base(table: LbttTable, year: int) -> dict:
    label = rs_label(year)
    record_set_id = f"revenue_scotland.lbtt_2024_25.{table.slug}.fy{year}"
    return {
        "record_set_id": record_set_id,
        "provenance_class": "administrative",
        "assertion": "observation",
        "record_set_spec_id": f"{record_set_id}.v1",
        "source_record_id_prefix": record_set_id,
        "sheet_name": table.sheet,
        "period_type": "fiscal_year",
        "period": year,
        "period_coverage": {
            "start_date": f"{year}-04-01",
            "end_date": f"{year + 1}-03-31",
            "basis": "fiscal",
            "source_period_label": label,
            "notes": (
                "Returns received in the financial year, by the date Revenue Scotland "
                "received each return, as at 31 May 2025; period.value stores the "
                "opening year."
            ),
        },
        **SCOTLAND,
        "entity": "return",
        "entity_role": "lbtt_return",
        "domain": "land_and_buildings_transaction_tax",
    }


def lbtt_year_record_set(table: LbttTable, year: int, cells: dict) -> dict | None:
    """One record set per table and year: the year's row, with each printed column."""
    row_number = rs_row(table, year)
    printed = [
        column
        for column in table.columns
        if cells.get((table.sheet, f"{column.column}{row_number}")) is not None
    ]
    if not printed:
        return None
    label = rs_label(year)
    return {
        **lbtt_record_set_base(table, year),
        "groupby_dimension": "revenue_scotland.lbtt_year",
        "measures": [
            lbtt_measure(table, column, year, ordinal)
            for ordinal, column in enumerate(printed)
        ],
        "rows": [
            {
                "value_id": label.replace("/", "_"),
                "label": label,
                "ordinal": 0,
                "row_number": row_number,
                "expected_row_header_column": "A",
                "expected_row_header": label,
                "table_record_kind": "total",
                "guard_cells": lbtt_guards(table, row_number),
            }
        ],
    }


def lbtt_relief_record_set(year: int) -> dict:
    """Table 6.3 for one year: the year's column, a row per type of relief."""
    table = RELIEF_TABLE
    label = rs_label(year)
    column = get_column_letter(2 + year - table.first_year)
    rows = []
    for ordinal, (printed, value_id) in enumerate(RELIEF_TYPES):
        row_number = table.first_row + ordinal
        row = {
            "value_id": value_id,
            "label": printed,
            "ordinal": ordinal,
            "row_number": row_number,
            "expected_row_header_column": "A",
            "expected_row_header": printed,
            "table_record_kind": "detail",
            "filters": {"lbtt_relief_type": value_id},
            "constraints": [constraint("lbtt_relief_type", value_id)],
        }
        if ordinal == 0:
            row["guard_cells"] = lbtt_guards(table, row_number)
        rows.append(row)
    concept = "revenue_scotland.lbtt.relief_revenue_forgone"
    notes = (
        f"{RS_RELEASE}, {table.sheet}, column {column} ('{label}'), by type of relief. "
        f"{CONCEPT_NOTES['relief_revenue_forgone']} The eight types add to Table 6.1's "
        f"all LBTT revenue forgone within rounding (generator check). {RS_TIME_BASIS} "
        f"{RS_ROUNDING}"
    )
    return {
        **lbtt_record_set_base(table, year),
        "groupby_dimension": "lbtt_relief_type",
        "measures": [
            {
                "measure_id": "relief_revenue_forgone",
                "label": f"LBTT revenue forgone to reliefs by type of relief, {label}",
                "ordinal": 0,
                "column": column,
                "source_column_id": "relief_revenue_forgone",
                "expected_column_header_row": table.header_row,
                "expected_column_header": label,
                "concept": concept,
                "source_concept": concept,
                "concept_relation": "source_label",
                "concept_authority": "revenue_scotland",
                "concept_evidence_url": RS_PAGE,
                "concept_evidence_notes": notes,
                "unit": "gbp",
                "aggregation": "sum",
                "expected_cell_type": "number",
                "value_scale": 1_000_000,
                "round_to": 1,
            }
        ],
        "rows": rows,
    }


def build_lbtt() -> str:
    entry, content = pinned(RS_DIR)
    filename = entry["filename"]
    sheets = [table.sheet for table in (*LBTT_TABLES, RELIEF_TABLE)]
    parsed = source_cells_from_xlsx(content, metadata(filename), sheets=sheets)
    cells = {(cell.sheet_name, cell.address): cell.raw_value for cell in parsed}
    blanks = check_lbtt_shape(cells)
    assert blanks == [
        "Table 1.1 I6",
        "Table 1.1 I7",
        "Table 1.1 I8",
        "Table 1.1 J6",
    ], blanks
    parity = check_lbtt_parity(cells)
    record_sets = []
    for table in LBTT_TABLES:
        for year in rs_years(table):
            record_set = lbtt_year_record_set(table, year, cells)
            if record_set:
                record_sets.append(record_set)
    record_sets += [lbtt_relief_record_set(year) for year in rs_years(RELIEF_TABLE)]
    facts = sum(len(rs["rows"]) * len(rs["measures"]) for rs in record_sets)
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": RS_ID,
        "label": (
            "Revenue Scotland Annual LBTT Statistics 2024/25: LBTT declared due and "
            "returns received by type of transaction, residential returns and LBTT "
            "excluding ADS by residential LBTT band, the Additional Dwelling Supplement "
            "and reliefs, 2015/16 to 2024/25"
        ),
        "dimension_labels": LBTT_DIMENSION_LABELS,
        "dimension_value_labels": LBTT_DIMENSION_VALUE_LABELS,
        "artifact": {
            "source_name": "revenue_scotland",
            "source_table": (
                "Annual LBTT Statistics 2024/25, figures and tables: Tables 1.1, 1.2, "
                "2.1, 2.2, 3.1, 3.2, 3.3, 6.1, 6.2 and 6.3"
            ),
            "resource_package": "db",
            "resource_directory": f"data/{RS_DIR}",
            "manifest": "manifest.yaml",
            "vintage": RS_VINTAGE,
            "extracted_at": EXTRACTED_AT,
            "extraction_method": (
                f"xlsx used-range cell parse ({entry['publisher_filename']})"
            ),
            "parser": "xlsx_used_range",
            "sheets": sheets,
            "sheet_name": sheets[0],
            "artifact_year": 2025,
        },
        "record_sets": record_sets,
    }
    skipped = "; ".join(
        f"{table.sheet} {', '.join(column for column, _ in table.skipped)}"
        for table in LBTT_TABLES
        if table.skipped
    )

    def cell(sheet: str, address: str) -> float:
        return cells[(sheet, address)]

    header = f"""
    {RS_RELEASE} ({RS_PAGE}; official statistics), for {ISSUE} item 3 (Microcosm's
    property_purchases stage, PolicyEngine/microcosm#2225). Written by {SCRIPT}.

    Ported, for every year the workbook prints (2015/16 to 2024/25; the ADS tables from
    2016/17, when ADS began): Table 1.1, LBTT declared due by type of transaction, with
    net ADS; Table 1.2, returns received by type of transaction; Tables 2.1 and 2.2,
    residential LBTT excluding ADS and residential returns by residential LBTT band;
    Table 3.1, gross ADS declared due, ADS reclaimed and repayment claims; Table 3.2,
    residential returns with and without ADS declared due; Table 3.3, returns with ADS
    declared due by the taxpayer's stated intention to reclaim ADS, and the share with
    no intention; Tables 6.1 to 6.3, revenue forgone to reliefs and the returns
    claiming them, by type of property, by LBTT or ADS and by type of relief (First-Time
    Buyer Relief among them). Not ported: percentage columns and columns that restate
    another table ({skipped}); Table 3.4, by the year a repayment claim was received;
    the non-residential and lease tables (4.1 to 5.4); the local authority tables (7.1
    to 7.8); and the charts. No table gives the buyer's age.

    Time basis: {RS_TIME_BASIS} The WRA's statistics count transactions by their
    effective date instead. Each year is stored by its opening year (2024/25 is
    fiscal_year 2024).

    Quirks: Table 2.2 prints 103,390 for 2017/18's total returns, where its bands add to
    103,920 and Tables 1.2 and 3.2 print 103,930 (column L is not ported); the Contents
    sheet swaps the titles of Tables 2.1 and 2.2 (the sheets' own titles are guarded);
    Table 3.3's note dates the repayment claims to 31 May 2024, where Table 3.1's says
    31 May 2025; and Excel keeps binary noise in two cells (Table 1.1's 2015/16 total
    and 2016/17 total net ADS), so money measures round to the pound.

    Parity, asserted by the generator and the tests, in every year: the five bands add
    to the residential total of Tables 1.1 and 1.2 ({parity["bands"]} checks); parts
    add to their totals ({parity["parts"]} checks: the columns of Tables 1.1, 1.2 and
    6.1; ADS and no ADS to all residential returns; the two intentions to the ADS
    returns; LBTT and ADS forgone, and the eight reliefs, to all revenue forgone; and
    gross ADS less ADS reclaimed to net residential ADS); and each restating column
    equals what it restates ({parity["restated"]} checks). 2024/25: {
        cell("Table 1.2", "B14"):,} residential returns, {
        cell("Table 2.2", "B15"):,} of them up to GBP 145,000;
    GBP {cell("Table 1.1", "B15")} million LBTT excluding ADS; gross ADS GBP
    {cell("Table 3.1", "B14")} million on {cell("Table 3.2", "B13"):,} returns; net ADS
    GBP {cell("Table 1.1", "C15")} million residential and GBP {
        cell("Table 1.1", "J15")
    }
    million in all; total LBTT GBP {cell("Table 1.1", "K15")} million. {facts:,} facts.
    """
    return render(header, payload)


# ---------------------------------------------------------------- Scotland: 2025/26

# On 21 December 2026 Revenue Scotland had published no annual LBTT statistics for
# 2025/26 (issue item 3b). The months of 2025/26 come from the monthly release. The
# First-Time Buyer Relief claims, which the annual workbook does not count, come from
# the relief data file, for 2024/25 and 2025/26.

MONTH_NAME = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
MONTH_ABBR = tuple(name[:3] for name in MONTH_NAME)  # the monthly release's


def month_range(
    first: tuple[int, int], last: tuple[int, int]
) -> tuple[tuple[int, int], ...]:
    """Each (year, month) from first to last, both included."""
    start, stop = first[0] * 12 + first[1] - 1, last[0] * 12 + last[1] - 1
    return tuple((index // 12, index % 12 + 1) for index in range(start, stop + 1))


@dataclass(frozen=True)
class MonthlyRelease:
    package_id: str
    directory: str
    record_prefix: str
    page: str
    release: str
    vintage: str
    months: tuple[tuple[int, int], ...]
    money_scale: int  # money is printed in GBP million or GBP thousand
    concept_notes: dict[str, str]
    time_basis: str
    rounding: str
    period_notes: str


@dataclass(frozen=True)
class MonthlyTable:
    sheet: str
    slug: str
    title: str  # cell A1
    applies: str  # cell A2: the notes that apply to the table
    first_month: tuple[int, int]  # the month in the first row
    columns: tuple[LbttColumn, ...]
    # Columns printed but not ported: {column: why}.
    skipped: tuple[tuple[str, str], ...] = ()
    coverage: str = ""  # what the table covers, added to each measure's notes


RSM = MonthlyRelease(
    package_id="revenue-scotland-monthly-lbtt-statistics-2026-11",
    directory="revenue_scotland/monthly_lbtt_statistics_2026_11",
    record_prefix="revenue_scotland.lbtt_monthly_2026_11",
    page=(
        "https://revenue.scot/news-publications/publications/statistics/"
        "land-buildings-transaction-tax-statistics/"
        "monthly-land-buildings-transaction-tax-lbtt/"
        "land-buildings-transaction-tax-lbtt-monthly-4"
    ),
    release=(
        "Revenue Scotland, Land and Buildings Transaction Tax (LBTT) monthly "
        "statistics, November 2026 (official statistics, published in December 2026)"
    ),
    vintage="monthly_lbtt_statistics_2026_11",
    months=month_range((2025, 4), (2026, 3)),  # 2025/26
    money_scale=1_000_000,
    concept_notes={
        "returns": "LBTT returns received in the month, less returns later voided "
        "(note 1).",
        "tax_declared_due": "The total self-reported tax due on the returns received "
        "in the month (note 2).",
        "ads_gross_declared_due": "Gross ADS marked as due in the returns received in "
        "the month (note 9).",
        "ads_reclaimed": "The repayment of ADS claimed, by the month the ADS was "
        "originally due, not the month of the claim (note 10), so later claims "
        "revise it.",
        "ads_repayment_claims": "Returns with a claim for repayment of ADS, by the "
        "month the ADS was originally due, not the month of the claim (note 10), so "
        "later claims revise it.",
    },
    time_basis=(
        "Returns Revenue Scotland received in the month (by the date the return was "
        "received, not the transaction's effective date: notes 1 and 2 and the Dates "
        "note) and the tax declared due on them, as in the November 2026 release. The "
        "release marks each month of 2025/26 P: provisional for two years and revised "
        "monthly (note 7)."
    ),
    rounding=(
        "Returns to the nearest 10 and tax to the nearest GBP 0.1 million (Contents), "
        "so parts need not add to totals."
    ),
    period_notes=(
        "Returns received in the month, by the date Revenue Scotland received each "
        "return, as in the November 2026 release, which marks the month P "
        "(provisional; note 7)."
    ),
)
RSM_HEADER_ROW, RSM_FIRST_ROW = 4, 5
RSM_LAST_MONTH = (2026, 11)
MONTHLY_BANDS = (
    "Up to £145,000",
    "£145,001 to £250,000",
    "£250,001 to £325,000",
    "£325,001 to £750,000",
    "Over £750,000",
)
# Cells of the Contents and Notes sheets that the notes above cite: the start of each.
RSM_CITED = {
    ("Contents", "A1"): "Revenue Scotland - Land and Buildings Transactions Tax "
    "monthly statistics, November 2026",
    ("Contents", "A3"): "All figures are rounded to the nearest 10 transactions or "
    "£0.1 million.",
    ("Contents", "A19"): "Crown Copyright. Released under the Open Government Licence.",
    ("Notes", "B4"): "Number of returns refers to returns received during the stated "
    "month. This excludes returns which were subsequently voided.",
    ("Notes", "B5"): "Tax liability figures are the total self-reported tax due (£ "
    "millions) on returns originally received during the stated month.",
    (
        "Notes",
        "B7",
    ): "Although ADS predominantly applies to Residential transactions, a "
    "small amount of ADS tax liabilities appears under Non-Residential",
    (
        "Notes",
        "B10",
    ): "In all tables, data marked P is provisional for 2 years, subject "
    "to monthly revisions",
    (
        "Notes",
        "B11",
    ): "In table 3, the count of returns received with ADS marked as due "
    "includes a small number where the ADS amount is zero.",
    ("Notes", "B12"): "In table 3, Gross ADS Liabilities refers to gross ADS marked as "
    "due in returns received during the stated month.",
    (
        "Notes",
        "B13",
    ): "In table 3, returns where ADS has been reclaimed are reported by "
    "the month that the ADS was originally due, not the month the reclaim was made.",
    ("Notes", "B19"): "Data in this release are drawn from Revenue Scotland's tax "
    "administration systems and classified by the date on which returns were received.",
}
# Table 1's columns that the parity checks read, not ported.
RSM_TABLE_1 = {
    "D": "Residential ADS Liabilities",
    "H": "Non-Residential ADS Liabilities",
    "L": "Net ADS Liabilities",
}


def monthly_band_columns() -> tuple[LbttColumn, ...]:
    """Table 2's columns B to K: returns, then tax, for each of the five bands."""
    columns: list[LbttColumn] = []
    for index, (printed, (value_id, band_label)) in enumerate(
        zip(MONTHLY_BANDS, LBTT_BANDS, strict=True)
    ):
        band = ("lbtt_residential_band", value_id)
        columns += [
            LbttColumn(
                get_column_letter(2 + 2 * index),
                f"({printed}) Returns Received",
                f"returns_{value_id}",
                "returns",
                f"Residential conveyance returns received, {band_label}",
                "count",
                (RES, band),
            ),
            LbttColumn(
                get_column_letter(3 + 2 * index),
                f"({printed}) Tax Liabilities Excluding ADS",
                f"tax_declared_due_{value_id}",
                "tax_declared_due",
                f"Residential LBTT excluding ADS, {band_label}",
                "gbp",
                (RES, EXCL, band),
            ),
        ]
    return tuple(columns)


MONTHLY_TABLES = (
    MonthlyTable(
        "Table_2",
        "table_2",
        "Table 2: Notifiable Residential Transactions, excluding Leases",
        "[note 1], [note 2], [note 3]and [note 7] in the notes tab apply to this table",
        (2015, 4),
        (
            *monthly_band_columns(),
            LbttColumn(
                "L",
                "Total Returns Received",
                "returns_all_bands",
                "returns",
                "Residential conveyance returns received, all bands",
                "count",
                (RES,),
            ),
            LbttColumn(
                "M",
                "Total Tax Liabilities Excluding ADS",
                "tax_declared_due_all_bands",
                "tax_declared_due",
                "Residential LBTT excluding ADS, all bands",
                "gbp",
                (RES, EXCL),
            ),
        ),
        coverage=" Table 2 counts residential conveyances, without leases.",
    ),
    MonthlyTable(
        "Table_3",
        "table_3",
        "Table 3: Additional Dwelling Supplement",
        "[note 1], [note 2], [note 7], [note 8], [note 9] and [note 10] in the notes "
        "tab apply to this table",
        (2016, 4),
        (
            LbttColumn(
                "B",
                "Returns received where ADS was declared due",
                "ads_declared_due",
                "returns",
                "LBTT returns received with ADS declared due",
                "count",
                (ADS_DUE,),
            ),
            LbttColumn(
                "C",
                "Gross ADS Liabilities",
                "ads_gross_declared_due",
                "ads_gross_declared_due",
                "Gross ADS declared due",
                "gbp",
            ),
            LbttColumn(
                "D",
                "Returns received where repayment of ADS has been claimed",
                "ads_repayment_claims",
                "ads_repayment_claims",
                "Returns received where repayment of ADS has been claimed",
                "count",
            ),
            LbttColumn(
                "E",
                "Repayment claimed of ADS paid",
                "ads_reclaimed",
                "ads_reclaimed",
                "Repayment claimed of ADS paid",
                "gbp",
            ),
            LbttColumn(
                "F",
                "Net ADS Liabilities",
                "net_ads",
                "tax_declared_due",
                "Net ADS",
                "gbp",
                (NET_ADS,),
            ),
        ),
        (
            (
                "G",
                "the percentage of residential returns received with ADS declared due",
            ),
        ),
        coverage=(
            " Table 3 covers ADS on all returns: in each ported month its net ADS equals "
            "Table 1's net ADS liabilities, residential and non-residential (generator "
            "check), and note 4 says a small amount of ADS falls on non-residential "
            "returns. The annual workbook's Table 3.1 covers residential conveyances "
            "only."
        ),
    ),
)

FTB_FILTER = ("lbtt_relief_type", "first_time_buyer_relief")
FTB = MonthlyRelease(
    package_id="revenue-scotland-lbtt-first-time-buyer-relief-2026-09",
    directory="revenue_scotland/lbtt_first_time_buyer_relief_2026_09",
    record_prefix="revenue_scotland.lbtt_ftb_relief_2026_09",
    page=(
        "https://revenue.scot/news-publications/publications/statistics/"
        "land-buildings-transaction-tax-statistics-0"
    ),
    release=(
        "Revenue Scotland, LBTT First Time Buyer Relief data - September 2026 "
        "(published on 19 October 2026 under 'Data requests', at the Scottish "
        "Government's request; data extracted on 7 October 2026)"
    ),
    vintage="lbtt_first_time_buyer_relief_2026_09_2026_10_19",
    months=month_range((2024, 4), (2026, 3)),  # 2024/25 and 2025/26
    money_scale=1_000,
    concept_notes={
        "returns": "Returns submitted in the month that claim First-Time Buyer "
        "Relief, less those whose estimated cost is GBP 0 (note 2).",
        "relief_revenue_forgone": "The relief's estimated cost: the gross LBTT due on "
        "the total consideration less the net LBTT declared due, set to GBP 0 when "
        "below GBP 0 and to GBP 600 when above GBP 600 (note 1).",
        "tax_declared_due": "The LBTT excluding ADS declared due on the returns that "
        "claim the relief.",
    },
    time_basis=(
        "Returns submitted in the month (column A, 'Month of submission'), residential "
        "conveyances only (note 6), as at 7 October 2026, when the data were "
        "extracted (note 7)."
    ),
    rounding="Claims to the nearest 10 (note 3) and GBP to the nearest 1,000 (note 4).",
    period_notes=(
        "Returns submitted in the month, as at 7 October 2026, when the data were "
        "extracted."
    ),
)
FTB_SHEET = "FTB relief - monthly"
FTB_TITLE = "LBTT : Number of claims for first-time buyer relief by total consideration"
FTB_HEADER_ROW = 2
FTB_COLUMNS = (
    LbttColumn(
        "B",
        "Number of claims for\nfirst-time buyer relief2, 3",
        "claims",
        "returns",
        "Residential conveyance returns claiming First-Time Buyer Relief",
        "count",
        (RES, FTB_FILTER),
    ),
    LbttColumn(
        "C",
        "Estimated1, 4 cost\n(£ thousands)",
        "estimated_cost",
        "relief_revenue_forgone",
        "Estimated cost of First-Time Buyer Relief",
        "gbp",
        (FTB_FILTER,),
    ),
    LbttColumn(
        "D",
        "LBTT excluding ADS declared due4 \n(£ thousands)",
        "tax_declared_due",
        "tax_declared_due",
        "LBTT excluding ADS declared due on the returns claiming First-Time Buyer "
        "Relief",
        "gbp",
        (RES, EXCL, FTB_FILTER),
    ),
)
# The relief was not counted for August 2020 to March 2021 (note 5).
FTB_GAP = ("A28", "2020/08 to 2021/035")
# The notes the package cites, by row (column A), each on one line.
FTB_NOTES = {
    97: "1) Estimated as the gross LBTT due based on the total consideration minus the "
    "net LBTT declared due.",
    98: "When this is less than £0 then the cost is set to £0 and when it is greater "
    "than £600 then the cost is set to £600.",
    99: "2) Transactions where the estimated cost equals £0 are excluded.",
    100: "3) Rounded to the nearest ten transactions.",
    101: "4) Rounded to the nearest £1,000.",
    103: "6) Data includes only residential conveyances.",
    104: "7) Data extracted on 7 October 2026.",
}


def monthly_label(year: int, month: int) -> str:
    """The monthly release's label for a month, without its status: 'Apr-25'."""
    return f"{MONTH_ABBR[month - 1]}-{year % 100:02d}"


def ftb_label(year: int, month: int) -> str:
    return f"{year}/{month:02d}"


def month_name(year: int, month: int) -> str:
    """The month dimension's label, one for both packages: 'April 2025'."""
    return f"{MONTH_NAME[month - 1]} {year}"


def rsm_row(table: MonthlyTable, year: int, month: int) -> int:
    first_year, first_month = table.first_month
    return RSM_FIRST_ROW + (year - first_year) * 12 + month - first_month


def month_dimensions(
    columns: tuple[LbttColumn, ...], months: tuple[tuple[int, int], ...]
) -> tuple[dict, dict]:
    """Labels for the month dimension and for each filter value the columns use."""
    used: dict[str, set[str]] = {}
    for column in columns:
        for key, value in column.filters:
            used.setdefault(key, set()).add(value)
    keys = [key for key in LBTT_DIMENSION_LABELS if key in used]
    labels = {"revenue_scotland.lbtt_month": "Month"}
    labels.update({key: LBTT_DIMENSION_LABELS[key] for key in keys})
    values = {
        "revenue_scotland.lbtt_month": {
            f"{year}_{month:02d}": month_name(year, month) for year, month in months
        }
    }
    values.update(
        {
            key: {
                value_id: printed
                for value_id, printed in LBTT_DIMENSION_VALUE_LABELS[key].items()
                if value_id in used[key]
            }
            for key in keys
        }
    )
    return labels, values


def month_record_set(
    release: MonthlyRelease,
    slug: str | None,
    sheet: str,
    month: tuple[int, int],
    printed: str,
    period_label: str,
    row_number: int,
    measures: list[dict],
    guards: list[Flow],
) -> dict:
    """One record set per table and month: the month's row, with each column."""
    year, number = month
    record_set_id = ".".join(
        part for part in (release.record_prefix, slug, f"m{year}_{number:02d}") if part
    )
    last_day = calendar.monthrange(year, number)[1]
    return {
        "record_set_id": record_set_id,
        "provenance_class": "administrative",
        "assertion": "observation",
        "record_set_spec_id": f"{record_set_id}.v1",
        "source_record_id_prefix": record_set_id,
        "sheet_name": sheet,
        "period_type": "month",
        "period": f"{year}-{number:02d}",
        "period_coverage": {
            "start_date": f"{year}-{number:02d}-01",
            "end_date": f"{year}-{number:02d}-{last_day:02d}",
            "basis": "calendar",
            "source_period_label": period_label,
            "notes": release.period_notes,
        },
        **SCOTLAND,
        "entity": "return",
        "entity_role": "lbtt_return",
        "domain": "land_and_buildings_transaction_tax",
        "groupby_dimension": "revenue_scotland.lbtt_month",
        "measures": measures,
        "rows": [
            {
                "value_id": f"{year}_{number:02d}",
                "label": month_name(year, number),
                "ordinal": 0,
                "row_number": row_number,
                "expected_row_header_column": "A",
                "expected_row_header": printed,
                "table_record_kind": "total",
                "guard_cells": guards,
            }
        ],
    }


def month_measure(
    release: MonthlyRelease,
    sheet: str,
    header_row: int,
    column: LbttColumn,
    month: tuple[int, int],
    printed: str,
    ordinal: int,
    coverage: str = "",
) -> dict:
    zero = (
        " The count includes a small number of returns whose ADS is zero (note 8)."
        if ADS_DUE in column.filters
        else ""
    )
    notes = (
        f"{release.release}, {sheet}, column {column.column} "
        f"('{one_line(column.header)}'), row '{printed}'. "
        f"{release.concept_notes[column.concept]}{zero}{coverage} "
        f"{release.time_basis} {release.rounding}"
    )
    return measure_spec(
        column,
        month_name(*month),
        ordinal,
        header_row,
        release.page,
        notes,
        release.money_scale,
    )


def check_monthly_shape(cells: dict) -> None:
    """Titles, notes, headers and months are where the package reads them, every
    ported month is provisional (P), and the tables end in November 2026."""
    for key, text in RSM_CITED.items():
        assert one_line(str(cells.get(key))).startswith(text), key
    for column, header in RSM_TABLE_1.items():
        assert cells.get(("Table_1", f"{column}{RSM_HEADER_ROW}")) == header
    for table in MONTHLY_TABLES:
        sheet = table.sheet
        assert cells.get((sheet, "A1")) == table.title, sheet
        assert cells.get((sheet, "A2")) == table.applies, sheet
        assert cells.get((sheet, f"A{RSM_HEADER_ROW}")) == "Month", sheet
        for column in table.columns:
            header = cells.get((sheet, f"{column.column}{RSM_HEADER_ROW}"))
            assert header == column.header, (sheet, column.column, header)
        for column, _ in table.skipped:
            assert cells.get((sheet, f"{column}{RSM_HEADER_ROW}")), (sheet, column)
        for year, month in RSM.months:
            row = rsm_row(table, year, month)
            printed = f"{monthly_label(year, month)} P"
            assert cells.get((sheet, f"A{row}")) == printed, (sheet, row)
            for column in table.columns:
                value = cells.get((sheet, f"{column.column}{row}"))
                assert is_number(value), (sheet, column.column, row, value)
        last = rsm_row(table, *RSM_LAST_MONTH)
        assert cells.get((sheet, f"A{last}")) == f"{monthly_label(*RSM_LAST_MONTH)} P"
        assert cells.get((sheet, f"A{last + 1}")) is None, sheet


def check_monthly_parity(cells: dict) -> dict[str, int]:
    """In each ported month: the bands add to Table 2's totals; gross ADS less the
    repayment claimed is net ADS; and Table 3's net ADS is Table 1's, residential
    plus non-residential. Each printed value is rounded, so n parts and their total
    can differ by up to (n + 1) half units."""
    counts = {"bands": 0, "parts": 0, "restated": 0}
    table_2, table_3 = MONTHLY_TABLES

    def close(kind: str, total: float, parts: list, unit: float) -> None:
        bound = (len(parts) + 1) * unit / 2 + 1e-9
        assert abs(sum(parts) - total) <= bound, (kind, total, parts)
        counts[kind] += 1

    for year, month in RSM.months:
        row_2, row_3 = rsm_row(table_2, year, month), rsm_row(table_3, year, month)
        t1 = {c: cells[("Table_1", f"{c}{row_2}")] for c in "ADHL"}
        t2 = {c: cells[("Table_2", f"{c}{row_2}")] for c in "BCDEFGHIJKLM"}
        t3 = {c: cells[("Table_3", f"{c}{row_3}")] for c in "BCDEF"}
        assert t1["A"] == f"{monthly_label(year, month)} P"
        close("bands", t2["L"], [t2[c] for c in "BDFHJ"], 10)
        close("bands", t2["M"], [t2[c] for c in "CEGIK"], 0.1)
        close("parts", t3["C"], [t3["E"], t3["F"]], 0.1)
        close("parts", t3["F"], [t1["D"], t1["H"]], 0.1)
        assert abs(t3["F"] - t1["L"]) < 1e-6, (year, month)
        counts["restated"] += 1
    return counts


def build_lbtt_monthly() -> str:
    entry, content = pinned(RSM.directory)
    parsed = source_cells_from_ods(content, metadata(entry["filename"]))
    cells = {(cell.sheet_name, cell.address): cell.raw_value for cell in parsed}
    check_monthly_shape(cells)
    parity = check_monthly_parity(cells)
    record_sets = []
    for table in MONTHLY_TABLES:
        guards = [
            guard("A", 1, table.title, "table title"),
            guard("A", 2, table.applies, "notes that apply"),
        ]
        for year, month in RSM.months:
            label = monthly_label(year, month)
            measures = [
                month_measure(
                    RSM,
                    table.sheet,
                    RSM_HEADER_ROW,
                    column,
                    (year, month),
                    f"{label} P",
                    ordinal,
                    table.coverage,
                )
                for ordinal, column in enumerate(table.columns)
            ]
            record_sets.append(
                month_record_set(
                    RSM,
                    table.slug,
                    table.sheet,
                    (year, month),
                    f"{label} P",
                    label,
                    rsm_row(table, year, month),
                    measures,
                    guards,
                )
            )
    facts = sum(len(rs["rows"]) * len(rs["measures"]) for rs in record_sets)
    columns = tuple(column for table in MONTHLY_TABLES for column in table.columns)
    labels, values = month_dimensions(columns, RSM.months)
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": RSM.package_id,
        "label": (
            "Revenue Scotland LBTT monthly statistics, November 2026: residential "
            "returns received and LBTT excluding ADS by residential LBTT band, and the "
            "Additional Dwelling Supplement, April 2025 to March 2026"
        ),
        "dimension_labels": labels,
        "dimension_value_labels": values,
        "artifact": {
            "source_name": "revenue_scotland",
            "source_table": "LBTT monthly statistics, November 2026: Tables 2 and 3",
            "resource_package": "db",
            "resource_directory": f"data/{RSM.directory}",
            "manifest": "manifest.yaml",
            "vintage": RSM.vintage,
            "extracted_at": EXTRACTED_AT,
            "extraction_method": (
                f"ODS used-range cell parse ({entry['publisher_filename']})"
            ),
            "parser": "ods_used_range",
            "artifact_year": 2026,
        },
        "record_sets": record_sets,
    }
    april = {table.sheet: rsm_row(table, 2025, 4) for table in MONTHLY_TABLES}

    def cell(sheet: str, column: str) -> float:
        return cells[(sheet, f"{column}{april[sheet]}")]

    header = f"""
    {RSM.release} ({RSM.page}), for {ISSUE} item 3 (Microcosm's property_purchases
    stage, PolicyEngine/microcosm#2225). Written by {SCRIPT}. On 21 December 2026
    Revenue Scotland had published no annual LBTT statistics for 2025/26, so this
    release gives the months of 2025/26.

    Ported, for each month of 2025/26 (April 2025 to March 2026): Table 2, residential
    conveyance returns received and LBTT excluding ADS, by residential LBTT band and in
    all; and Table 3, the Additional Dwelling Supplement: returns with ADS declared due,
    gross ADS, returns with a claim for repayment, the repayment claimed and net ADS.
    Not ported: Table 3's column G, {MONTHLY_TABLES[1].skipped[0][1]}; Table 1, all
    notifiable transactions; Tables 4 and 5, non-residential transactions and leases;
    the other months (April 2015 to March 2025, which the annual workbook gives by year,
    and April to November 2026); and the rates and bands. No table gives the buyer's
    age.

    Time basis: {RSM.time_basis} Each month is a month period ('2025-04'); its source
    period label is the printed label without the P ('Apr-25'), which each row's
    header guard keeps.

    Coverage:{MONTHLY_TABLES[1].coverage}

    Parity, asserted by the generator and the tests, in each month: the five bands add
    to Table 2's totals, for returns and for tax ({parity["bands"]} checks); gross ADS
    less the repayment claimed is net ADS, and Table 1's residential and non-residential
    ADS add to it ({parity["parts"]} checks); and Table 3's net ADS equals Table 1's
    ({parity["restated"]} checks). April 2025: {cell("Table_2", "L"):,} residential
    returns, GBP {cell("Table_2", "M"):.1f} million LBTT excluding ADS, gross ADS GBP
    {cell("Table_3", "C"):.1f} million on {cell("Table_3", "B"):,} returns, net ADS GBP
    {cell("Table_3", "F"):.1f} million. {facts:,} facts.
    """
    return render(header, payload)


def check_ftb_shape(cells: dict) -> dict[tuple[int, int], int]:
    """The title, headers and notes are where the package reads them; returns the
    row of each ported month, which run on without a gap."""
    sheet = FTB_SHEET
    assert cells.get((sheet, "A1")) == FTB_TITLE
    assert cells.get((sheet, f"A{FTB_HEADER_ROW}")) == "Month of submission"
    for column in FTB_COLUMNS:
        header = cells.get((sheet, f"{column.column}{FTB_HEADER_ROW}"))
        assert header == column.header, (column.column, header)
    assert cells.get((sheet, FTB_GAP[0])) == FTB_GAP[1]
    for row, text in FTB_NOTES.items():
        assert one_line(str(cells.get((sheet, f"A{row}")))) == text, row
    labels = {
        cells.get((sheet, f"A{row}")): row for row in range(FTB_HEADER_ROW + 1, 96)
    }
    rows = {}
    for year, month in FTB.months:
        row = labels[ftb_label(year, month)]
        for column in FTB_COLUMNS:
            value = cells.get((sheet, f"{column.column}{row}"))
            assert is_number(value), (column.column, row, value)
        rows[(year, month)] = row
    first = rows[FTB.months[0]]
    assert list(rows.values()) == list(range(first, first + len(rows)))
    return rows


def build_ftb() -> str:
    entry, content = pinned(FTB.directory)
    parsed = source_cells_from_xlsx(content, metadata(entry["filename"]))
    cells = {(cell.sheet_name, cell.address): cell.raw_value for cell in parsed}
    rows = check_ftb_shape(cells)
    guards = [
        guard("A", 1, FTB_TITLE, "table title"),
        guard("A", 104, cells[(FTB_SHEET, "A104")], "data extraction note"),
    ]
    record_sets = []
    for year, month in FTB.months:
        label = ftb_label(year, month)
        measures = [
            month_measure(
                FTB, FTB_SHEET, FTB_HEADER_ROW, column, (year, month), label, ordinal
            )
            for ordinal, column in enumerate(FTB_COLUMNS)
        ]
        record_sets.append(
            month_record_set(
                FTB,
                None,
                FTB_SHEET,
                (year, month),
                label,
                label,
                rows[(year, month)],
                measures,
                guards,
            )
        )
    facts = sum(len(rs["rows"]) * len(rs["measures"]) for rs in record_sets)
    labels, values = month_dimensions(FTB_COLUMNS, FTB.months)
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": FTB.package_id,
        "label": (
            "Revenue Scotland LBTT First Time Buyer Relief data, September 2026: claims "
            "for First-Time Buyer Relief, their estimated cost and the LBTT excluding "
            "ADS declared due on them, by month of submission, April 2024 to March 2026"
        ),
        "dimension_labels": labels,
        "dimension_value_labels": values,
        "artifact": {
            "source_name": "revenue_scotland",
            "source_table": "LBTT First Time Buyer Relief data, September 2026",
            "resource_package": "db",
            "resource_directory": f"data/{FTB.directory}",
            "manifest": "manifest.yaml",
            "vintage": FTB.vintage,
            "extracted_at": EXTRACTED_AT,
            "extraction_method": (
                f"xlsx used-range cell parse ({entry['publisher_filename']})"
            ),
            "parser": "xlsx_used_range",
            "sheets": [FTB_SHEET],
            "sheet_name": FTB_SHEET,
            "artifact_year": 2026,
        },
        "record_sets": record_sets,
    }
    april = rows[(2024, 4)]

    def cell(column: str) -> int:
        return cells[(FTB_SHEET, f"{column}{april}")]

    header = f"""
    {FTB.release} ({FTB.page}), for {ISSUE} item 3 (Microcosm's property_purchases
    stage, PolicyEngine/microcosm#2225). Written by {SCRIPT}. Revenue Scotland's annual
    LBTT workbook gives the cost of First-Time Buyer Relief but no count of claims; this
    file counts them, month by month.

    Ported, for each month of 2024/25 and 2025/26 (April 2024 to March 2026): the claims
    for First-Time Buyer Relief, their estimated cost and the LBTT excluding ADS
    declared due on the returns that claim it. Not ported: the months from July 2018 to
    March 2024 (no data for August 2020 to March 2021, note 5) and from April to
    September 2026.

    Time basis: {FTB.time_basis} Revenue Scotland's LBTT statistics count returns by
    the date it received them.

    Estimate: the cost is the gross LBTT due on the total consideration less the net
    LBTT declared due, set to GBP 0 when below GBP 0 and to GBP 600 when above (note 1),
    and claims whose cost is GBP 0 are left out (note 2). The cost is a government's
    estimate of what a tax relief costs. The 2026-10-21 amendment to
    docs/adr-chronicle-facts-only.md lists such estimates in a row ("A government's
    estimates of the effect of a tax provision or a policy change"), whose proposed
    treatment keeps them, with the body that published them (here Revenue Scotland) as
    publisher.

    April 2024: {cell("B"):,} claims, estimated cost GBP {cell("C"):,} thousand, LBTT
    excluding ADS GBP {cell("D"):,} thousand. {facts:,} facts.
    """
    return render(header, payload)


BUILDERS = {
    WRA_DIR: build_ltt,
    RS_DIR: build_lbtt,
    RSM.directory: build_lbtt_monthly,
    FTB.directory: build_ftb,
}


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
