# UK home purchase facts for chronicle#501

[chronicle#501](https://github.com/PolicyEngine/chronicle/issues/501) asks for the home
purchase statistics of the three UK tax areas, for Microcosm's `property_purchases` stage
(PolicyEngine/microcosm#2225): the purchase rate and the first purchase share of owner
households, and a check of expected SDLT, LBTT and LTT after the solve. Each section below
is one package. The statistics are official aggregates under the Open Government Licence
v3.0; no microdata is read or stored.

## 1. HMRC Annual Stamp Tax Statistics 2025 to 2026

| Package | Facts | File | Publisher, release | sha256 |
|---|---|---|---|---|
| `hmrc-stamp-tax-statistics-2025-26` | 1,496 | `Annual_Stamps_2025_26.ods` | HM Revenue & Customs, [UK Stamp Tax Statistics 2025 to 2026 - Tables](https://www.gov.uk/government/statistics/uk-stamp-tax-statistics) (GOV.UK page updated 11 December 2026) | `184ea68c…` |

- `scripts/build_uk_1095_port_packages.py` writes the package from the pinned file with the
  code that writes the 2024-25 package. Each way the two editions differ is a field of a
  `StampEdition`. The generator asserts every title, note and header it reads, so a run
  against other bytes fails.
- `tests/test_source_uk_501_stamp.py` re-reads the workbook with pandas and checks every
  fact against its cell.
- `hmrc-stamp-tax-statistics-2024-25` does not change.

### What is ported

The tables of the 2024-25 package, in its layout, under the prefix
`hmrc.stamp_taxes_2025_26`, for both years the edition prints: 2025-26 (`fy2025`) and
2024-25 (`fy2024`).

| Table | Content | 2025-26 | 2024-25 |
|---|---|---|---|
| 3a | Transactions, property value and receipts by country and region | 102 | 102 |
| 5a | Residential transactions, value and receipts by price band, by country and region | 209 | 207 |
| 6b | Higher rates on additional dwellings (HRAD), by price band | 44 | 44 |
| 7 | Individuals' residential purchases by price band and the first-listed purchaser's age | 98 | 99 |
| 8a | Residential, for individuals and other buyers, by price band | 69 | 69 |
| 8b | Non-residential, for individuals and other buyers, by price band | 63 | 63 |
| 9a | First Time Buyers' Relief (FTBR) by country and region | 60 | 60 |
| 9d | FTBR claims by the first-listed purchaser's age | 43 | 40 |
| 2e | FTBR by quarter, 2017 Q4 to 2026 Q1: 31 quarters, four measures | 124 | |

A cell printed `[X]` gives no fact. Percentages, and the columns that restate another
table (Table 7's and 9d's 'All ages', Table 5a's 'All price bands'), are not ported, as in
the 2024-25 package. Table 2e has no rows for 2020 Q4 to 2021 Q2, the SDLT holiday.

### How the edition differs from 2024 to 2025

The table numbers are the same: the Contents lists Tables 1a to 9d and Table 10 for each
year, as in 2024 to 2025. The generator asserts these differences:

- **Table 7** rounds both years to the nearest 100. The 2024 to 2025 edition printed
  2024-25 unrounded.
- **Table 3a's** notes now say that transactions are rounded to the nearest 100.
- **Table 5a's** 2024-25 title gives its own year. In the 2024 to 2025 edition it said
  2023-24.
- **Table 6b's** title says 'Higher Rate', where it said 'Higher Rates'. Its notes are
  those of the 2024 to 2025 edition: receipts and the surcharge element are before HRAD
  refunds.
- **Table 2e** runs to 2026 Q1, with its header on row 13 (row 11 before) and its notes
  rewritten. It rounds every quarter to the nearest 100: the 2024 to 2025 edition printed
  fractional claims for 2024 Q2 to 2025 Q1. HMRC marks 2023 Q2 to 2025 Q1 `[revised]`.
  The period's source label keeps the marker, and a note says so. The quarter's label
  (`hmrc.sdlt_quarter`) leaves it out, so that both packages label each quarter the same
  way.
- **First Time Buyers' Relief** thresholds: from 1 April 2025 the zero rate threshold is
  £300,000 and the maximum price £500,000 (£425,000 and £625,000 from 23 September 2022 to
  31 March 2025). The notes of Tables 9a, 9d and 2e give the thresholds of each period.

### Parity

HMRC's commentary, for 2025-26:

- residential receipts £11,585 million on 1,007,300 transactions (Table 8a; Table 3a's
  'All countries' prints the same);
- non-residential receipts £3,575 million on 114,300 transactions (Table 8b);
- in all, £15,160 million on 1,121,600 transactions (Table 3a);
- 181,200 HRAD transactions and £3,250 million from the surcharge (Table 6b);
- 277,600 FTBR claims (Table 9a): 79% more than the 155,400 of 2024-25, and 28% of
  residential transactions, as Table 9a prints; £804 million relieved, £2,900 on average.

Between tables:

- Table 2e's four quarters of 2025-26 sum to 277,700 claims and £804 million.
- Table 7's age bands sum to 879,600 in 2025-26, Table 8a's individuals. In 2024-25 they
  sum to 925,200, against 925,100.

### Both editions print 2024-25

The 2024-25 facts of the two packages share 792 semantic keys, and the bundle reports them
as duplicate keys. 690 have the same value. The 102 that differ are Table 7's 98 and Table
2e's 2024 Q2 to 2025 Q1 (four), which the new edition rounds: each differs by less than 50.
Six Table 7 cells round below 50 in the new edition and are `[X]`, so they give no fact.
Chronicle keeps each edition as printed. Microcosm's compile selects the latest vintage of
each target shape (chronicle#449).

## 2. Welsh Revenue Authority: residential Land Transaction Tax on StatsWales

| Package | Facts | File | Publisher, release | sha256 |
|---|---|---|---|---|
| `wra-residential-ltt-by-transaction-value-2018-19-to-2025-26` | 691 | `statswales_ltt_residential_by_transaction_value.csv` | Welsh Revenue Authority, [Residential Land Transaction Tax statistics, by transaction type, transaction value, measure and effective date](https://stats.gov.wales/en-GB/87f35981-6ca5-40fc-a312-e47bf638a104) (StatsWales, revision 16, published 20 November 2026) | `ae473a57…` |

- The file is the whole dataset as the StatsWales API exports it to CSV. The API makes
  the export again for each request, so the manifest pins the bytes of one download.
- `scripts/build_uk_501_packages.py` writes the package. It asserts the header, that each
  year, band, type and measure has one row, the markers, and the parity rules below.
- `tests/test_source_uk_501_wales.py` re-reads the CSV and finds each fact's row from the
  fact's own measure, year, band and type, not from the package's coordinates.
- Licence: Open Government Licence v3.0. The dataset page links to the GOV.WALES copyright
  statement, which releases its content under that licence.
- The WRA is a non-ministerial department of the Welsh Government, so
  `docs/source-publishers.yaml` lists `wra` as `government`.

### What is ported

- **Years:** the eight complete financial years, 2018-19 to 2025-26 (`fy2018` to
  `fy2025`). 2026-27 (April to October 2026 in revision 16) and the quarters and months are
  not ported. The CSV labels 2026-27 without the 'to date' suffix the page describes.
- **Transaction value:** the seven bands and the 'Residential total'
  (`ltt_transaction_value_band`; the total has no band filter).
- **Transaction type:** residential (no filter), main rate residential and higher rates
  residential (`ltt_transaction_type`). For tax due only, StatsWales splits the higher
  rates tax into the revenue from the main rate and from the higher rate
  (`ltt_higher_rates_tax_part`).
- **Measures:** transactions (`wra.ltt.transactions`, rounded to 10), tax due
  (`wra.ltt.tax_due`, GBP, rounded to £0.1 million) and property value taxed
  (`wra.ltt.property_value_taxed`, GBP, rounded to £1 million).
- **Record sets:** `wra.ltt_residential.fy{year}.{type}.{measure}`, one for each year,
  type and measure (88), each with the eight value rows.

### Markers

The CSV does not print `[c]`, `[k]` and `[r]`. It writes the markers as words in a Notes
column. Every financial-year cell of 2018-19 to 2025-26 is 'Revised' (`[r]`). Each row of
the package guards its Notes cell, and each measure's evidence notes state the marker.

Thirteen of these cells print no value: four 'Confidential, Revised' (`[c]`) and nine 'Low
Figure, Revised' (`[k]`). They give no fact. Ten are the main rate tax due, or the revenue
from the main rate, in the two bands up to £225,000. Three are the main rate transactions,
tax and value over £1.5 million in 2020-21.

### Time basis

The financial year of the transaction's effective date (when the tax becomes due, usually
completion). Revision 16 holds the returns received by the close of Monday 16 November
2026. StatsWales revises earlier periods every month and schedules the next update for 23
December 2026.

### Parity

For each year, measure and type, the seven bands add to the 'Residential total', within
rounding (n rounded parts may miss their total by n + 1 half units): 77 checks. Main rate
and higher rates add to residential (182 checks), and the two parts of the higher rates
tax add to it (61 checks). In 24 more checks a part is withheld, and the printed parts
fall short of the total.

StatsWales's figures for 2024-25: 50,260 transactions and £249.3 million tax due (£153.0
million main rate, £96.4 million higher rates, of which £24.0 million is revenue from the
main rate and £72.4 million from the higher rate). For 2025-26: 53,580 transactions and
£291.9 million.

### Agent acceptance of financial-year labels

The CSV's Period column prints the financial year as '2024-25'. Agent acceptance matched a
row's period only to the fact's period value or to an exact snapshot date, so it rejected
these rows. `chronicle/suite.py` now also accepts a label 'YYYY-YY' for a fiscal-year fact
when the year opens in YYYY, the closing year follows it, and the fact records that label
as its source period label. `tests/test_source_uk_501_wales.py` tests the rule.

## 3. Revenue Scotland: Annual LBTT Statistics 2024/25

| Package | Facts | File | Publisher, release | sha256 |
|---|---|---|---|---|
| `revenue-scotland-annual-lbtt-statistics-2024-25` | 498 | `annual_lbtt_statistics_2024_25_figures_and_tables.xlsx` (published as 'Annual LBTT Statistics 2024-25 - Figures and Tables.xlsx') | Revenue Scotland, [Annual Land and Buildings Transaction Tax statistics 2024-25](https://revenue.scot/news-publications/publications/statistics/annual-land-buildings-transaction-tax-statistics) (released 25 July 2025; data extracted 31 May 2025) | `e7ded03b…` |

- `scripts/build_uk_501_packages.py` writes the package. It asserts every title, header,
  note and year it reads, the parity rules below and the four blank cells.
- `tests/test_source_uk_501_scotland.py` re-reads the workbook with openpyxl. Each fact's
  cell must sit in the row of the fact's own year (or type of relief) and under its
  header.
- Licence: the Contents sheet says 'Crown Copyright. Released under the Open Government
  Licence.' The revenue.scot footer names the Open Government Licence v3.0.
- Revenue Scotland is a non-ministerial office of the Scottish Administration, like
  Registers of Scotland, so `docs/source-publishers.yaml` lists `revenue_scotland` as
  `government`.

### What is ported

Every year the tables print: 2015/16 to 2024/25, and from 2016/17 for the Additional
Dwelling Supplement (ADS), which began on 1 April 2016.

| Table | Content | Facts |
|---|---|---|
| 1.1 | LBTT declared due by type of transaction: residential and non-residential conveyances (LBTT excluding ADS, net ADS and total), leases, lease reviews, total net ADS, total LBTT | 96 |
| 1.2 | Returns received by type of transaction | 50 |
| 2.1 | Residential LBTT excluding ADS by residential LBTT band | 50 |
| 2.2 | Residential conveyance returns by residential LBTT band | 50 |
| 3.1 | Gross ADS declared due, ADS reclaimed, repayment claims | 27 |
| 3.2 | Residential conveyance returns with and without ADS declared due | 18 |
| 3.3 | Returns with ADS declared due, by the taxpayer's stated intention to reclaim ADS, and the share with no intention | 27 |
| 6.1 | Revenue forgone to reliefs, and the returns that claim them, by type of property | 60 |
| 6.2 | LBTT excluding ADS and ADS forgone to reliefs, and the returns | 40 |
| 6.3 | Revenue forgone by type of relief (eight types, First-Time Buyer Relief among them) | 80 |

- **Bands** (`lbtt_residential_band`): up to £145,000 (the nil band), £145,001 to
  £250,000, £250,001 to £325,000, £325,001 to £750,000 and over £750,000.
- **Record sets:** `revenue_scotland.lbtt_2024_25.table_{x_y}.fy{year}`, one for each
  table and year, with the year's row and the table's columns as measures. Table 6.3
  prints the years across, so its record set for a year has a row for each type of
  relief.
- **Concepts:** `revenue_scotland.lbtt.` `tax_declared_due`, `returns`,
  `ads_gross_declared_due`, `ads_reclaimed`, `ads_repayment_claims`,
  `share_of_ads_returns` (stored as a fraction), `relief_revenue_forgone` and
  `relief_returns`.
- **Dimensions:** `lbtt_transaction_type`, `lbtt_tax_component` (LBTT excluding ADS, net
  ADS, ADS), `lbtt_residential_band`, `lbtt_ads_declared`, `lbtt_ads_reclaim_intention`,
  `lbtt_property_type` and `lbtt_relief_type`.
- **Not ported:** the percentage columns, except Table 3.3's share with no intention to
  reclaim, which the issue asks for; the columns that restate another table (2.1 L, 2.2 L,
  3.1 E, 3.2 F, 3.3 F, 6.2 D and 6.2 G); Table 3.3's proportions with a later claim; Table
  3.4, by the year the repayment claim was received; the non-residential and lease tables
  (4.1 to 5.4); the local authority tables (7.1 to 7.8); and the charts.

### Time basis

Returns received in the financial year, by the date Revenue Scotland received each
return, and the tax declared due on them, as at 31 May 2025. HMRC and the WRA count
transactions by their effective date. The ADS reclaimed and the repayment claims count
claims received up to 31 May 2025. Later claims revise them, mainly for 2023/24 and
2024/25.

### Workbook quirks

The generator asserts each of these:

- Table 2.2 prints 103,390 for the total returns of 2017/18. Its bands add to 103,920, and
  Tables 1.2 and 3.2 print 103,930. Column L is not ported.
- The Contents sheet swaps the titles of Tables 2.1 and 2.2. The package guards the
  sheets' own titles, which are correct.
- Table 3.3's note dates the repayment claims to 31 May 2024, where Table 3.1's says 31 May
  2025.
- Two cells keep Excel's binary noise: Table 1.1's total LBTT for 2015/16
  (415.90000000000003) and total net ADS for 2016/17 (77.30000000000001). The money
  measures round to the pound (`round_to: 1`).
- Table 1.1 is blank for lease review LBTT in 2015/16 to 2017/18 and for total net ADS in
  2015/16. These cells give no fact.

### Parity

The issue's 2024-25 figures are all in the workbook: 102,100 residential conveyance
returns, 34,470 of them up to £145,000; £484.6 million LBTT excluding ADS; gross ADS of
£251.5 million on 21,170 returns; net ADS of £204.3 million; total LBTT of £924.1 million.
The £204.3 million is Table 1.1's total net ADS, residential and non-residential.
Residential net ADS is £198.9 million: the gross £251.5 million less £52.6 million
reclaimed. First-Time Buyer Relief cost £9.9 million in 2024/25 (Table 6.3). The annual
workbook gives no count of first-time buyer claims.

In every year, the bands add to the residential totals of Tables 1.1 and 1.2 (20 checks);
parts add to their totals (116 checks); and each restating column equals the column it
restates (66 checks), except the 2017/18 total of Table 2.2.

### 2025-26

On 21 December 2026 Revenue Scotland had no annual edition for 2025/26. These releases
hold 2025-26 figures. None is ported yet:

- The monthly LBTT statistics (November 2026). Table 2 gives residential returns and LBTT
  excluding ADS by the five bands, month by month from April 2015, with 2025-26
  provisional. Table 3 gives ADS by month. It has no reliefs and no annual totals. The next
  release is on 8 January 2027.
- 'LBTT Forecasting Data – July 2026' (the SFC 2025-26 Q4 tables). Table 7(i) gives
  submissions by £5,000 band, 7(ii) first-time buyer claimants, Table 11 the financial year
  of the effective date, Table 5 ADS by quarter and Table 9 first-time buyer relief by
  month.
- The LBTT First Time Buyer Relief data (September 2026): claims and relief by month, in
  £ thousand.

## 4. A table by the buyer's age

Neither devolved publisher has one. None of the 15 LTT datasets on StatsWales is by age,
and Revenue Scotland's annual workbook has no age table. Microcosm keeps the age pattern of
HMRC's Table 7.

## 5. Routing

`wra` and `revenue_scotland` are in `UK_BUNDLE_SOURCE_PREFIXES` (`chronicle/bundle.py`)
and in `R2_COUNTRY_PUBLISHERS["uk"]` (`chronicle/artifacts.py`). Their raw files go to R2
under `raw/uk/wra/…` and `raw/uk/revenue_scotland/…`.

## Follow-ups

- The WRA's LTT by local authority
  ([01f31768](https://stats.gov.wales/en-GB/01f31768-1255-47be-8233-0f0e31c3d1c8)) and
  Revenue Scotland's local authority Tables 7.1 to 7.8, if Microcosm wants local checks.
- A 2025-26 source for Scotland, from one of the releases above or the annual edition when
  Revenue Scotland publishes it.
