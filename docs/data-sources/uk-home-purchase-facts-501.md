# UK home purchase facts for chronicle#501

[chronicle#501](https://github.com/PolicyEngine/chronicle/issues/501) asks for the home
purchase statistics of the three UK tax areas, for Microcosm's `property_purchases` stage
(PolicyEngine/microcosm#2225): the purchase rate and the first purchase share of owner
households, and a check of expected SDLT, LBTT and LTT after the solve. Sections 1 to 5
are one package each. The statistics are aggregates that government bodies publish under
the Open Government Licence v3.0; no microdata is read or stored.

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
return, and the tax declared due on them, as at 31 May 2025. The WRA counts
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

On 21 December 2026 Revenue Scotland had no annual edition for 2025/26. Three releases
hold 2025-26 figures. Sections 4 and 5 port the months of 2025/26 from the first and
the third:

- The monthly LBTT statistics (November 2026), section 4.
- 'LBTT Forecasting Data – July 2026' (the SFC 2025-26 Q4 tables). Table 7(i) gives
  submissions by £5,000 band, 7(ii) first-time buyer claimants, Table 11 the financial year
  of the effective date, Table 5 ADS by quarter and Table 9 first-time buyer relief by
  month. Not ported.
- The LBTT First Time Buyer Relief data (September 2026), section 5.

## 4. Revenue Scotland: LBTT monthly statistics, November 2026

| Package | Facts | File | Publisher, release | sha256 |
|---|---|---|---|---|
| `revenue-scotland-monthly-lbtt-statistics-2026-11` | 204 | `monthly_lbtt_statistics_november_2026.ods` (published as 'Monthly LBTT Statistics - November 2026.ods') | Revenue Scotland, [LBTT monthly statistics: November 2026](https://revenue.scot/news-publications/publications/statistics/land-buildings-transaction-tax-statistics/monthly-land-buildings-transaction-tax-lbtt/land-buildings-transaction-tax-lbtt-monthly-4) (official statistics, published in December 2026; the file was saved on 9 December 2026) | `d1ab2322…` |

- The generator asserts every title, note, header and month label it reads, the P on
  each ported month and the parity rules below.
- `tests/test_source_uk_501_scotland_monthly.py` re-reads the file with pandas' ODF
  reader. Each fact must be the cell in its month's row and under its header.
- Licence: the Contents sheet says 'Crown Copyright. Released under the Open Government
  Licence.' The revenue.scot footer names the Open Government Licence v3.0.

### What is ported

Each month of 2025/26, April 2025 to March 2026:

| Table | Content | Facts |
|---|---|---|
| 2 | Residential conveyance returns received and LBTT excluding ADS, by residential LBTT band and for all bands (without leases) | 144 |
| 3 | ADS: returns with ADS declared due, gross ADS, returns with a claim for repayment, the repayment claimed and net ADS | 60 |

- **Record sets:** `revenue_scotland.lbtt_monthly_2026_11.table_{2,3}.m{year}_{month}`,
  one for each table and month.
- **Periods:** `month` ('2025-04'). The source period label is the printed month
  without its status ('Apr-25'). Each row's header guard keeps the printed 'Apr-25 P'.
- **Concepts, bands and dimensions:** those of the annual package. Table 3's facts have
  no type of transaction, because Table 3 covers ADS on all returns (below).
- **Not ported:** Table 3's column G, the percentage of residential returns with ADS
  declared due; Table 1, all notifiable transactions; Tables 4 and 5, non-residential
  transactions and leases; the months before April 2025, which the annual workbook gives
  by year, and from April 2026; and the rates and bands.

### Time basis and revisions

Returns received in the month, by the date Revenue Scotland received each return, and
the tax declared due on them, the same basis as the annual workbook. The release marks
each month from December 2024 P: provisional for two years and revised every month
(note 7). ADS repayments are counted in the month the ADS was due, not the month of the
claim (note 10), so the repayment claimed in 2025/26 can grow as claims arrive, and net
ADS can fall. The release for December 2026 is due on 8 January 2027.

### Coverage of Table 3

In each ported month, Table 3's net ADS equals Table 1's net ADS liabilities,
residential and non-residential, and note 4 says a small amount of ADS falls on
non-residential returns. So Table 3 covers ADS on all returns. The annual workbook's
Table 3.1 covers residential conveyances only.

### Parity

In each month, the five bands add to Table 2's totals, for returns and for tax (24
checks); gross ADS is the repayment claimed plus net ADS, and Table 1's residential and
non-residential ADS add to Table 3's net ADS (24 checks); and Table 3's net ADS equals
Table 1's (12 checks). April 2025: 8,080 residential returns; £38.5 million LBTT
excluding ADS; gross ADS of £23.6 million on 1,610 returns; net ADS of £15.0 million.

## 5. Revenue Scotland: LBTT First Time Buyer Relief data, September 2026

| Package | Facts | File | Publisher, release | sha256 |
|---|---|---|---|---|
| `revenue-scotland-lbtt-first-time-buyer-relief-2026-09` | 72 | `lbtt_first_time_buyer_relief_data_september_2026.xlsx` (published as 'First Time Buyer Relief data - September 2026.xlsx') | Revenue Scotland, [LBTT statistics page](https://revenue.scot/news-publications/publications/statistics/land-buildings-transaction-tax-statistics-0), under 'Data requests' (published on 19 October 2026 at the Scottish Government's request; data extracted on 7 October 2026) | `2eeb929d…` |

- The annual workbook gives the relief's cost but no count of claims. This file counts
  the claims month by month. It is ported for 2024/25 and 2025/26, the two years
  Microcosm reads.
- The generator asserts the title, headers, notes and month labels it reads.
  `tests/test_source_uk_501_scotland_monthly.py` re-reads the file with openpyxl.
- Licence: the file states none. The revenue.scot footer names the Open Government
  Licence v3.0.

### What is ported

Each month from April 2024 to March 2026 (24 record sets,
`revenue_scotland.lbtt_ftb_relief_2026_09.m{year}_{month}`):

- the claims for First-Time Buyer Relief: `revenue_scotland.lbtt.returns` for
  residential conveyances with `lbtt_relief_type: first_time_buyer_relief`;
- their estimated cost: `revenue_scotland.lbtt.relief_revenue_forgone`, the concept of
  the annual Table 6.3, with the same relief type;
- the LBTT excluding ADS declared due on them: `revenue_scotland.lbtt.tax_declared_due`.

Not ported: July 2018 to March 2024, and April to September 2026. The file has no data
for August 2020 to March 2021 (note 5).

### Time basis and the estimate

Claims in the returns submitted in the month, residential conveyances only, as at 7
October 2026. The cost is an estimate: the gross LBTT due on the total consideration
less the net LBTT declared due, set to £0 when below £0 and to £600 when above (note 1).
Claims whose cost is £0 are left out (note 2). Claims are rounded to the nearest 10 and
money to the nearest £1,000.

The cost in the months of 2024/25 adds to £9.837 million. Table 6.3 of the annual
workbook, as at 31 May 2025, prints £9.9 million. The gap is larger than the
rounding of the two files, so no test compares them.

## 6. A table by the buyer's age

Neither devolved publisher has one. None of the 15 LTT datasets on StatsWales is by age,
and none of Revenue Scotland's three files has an age table. Microcosm keeps the age
pattern of HMRC's Table 7.

## 7. Routing

`wra` and `revenue_scotland` are in `UK_BUNDLE_SOURCE_PREFIXES` (`chronicle/bundle.py`)
and in `R2_COUNTRY_PUBLISHERS["uk"]` (`chronicle/artifacts.py`). Their raw files go to R2
under `raw/uk/wra/…` and `raw/uk/revenue_scotland/…`.

## 8. Rows of the 2026-10-21 amendment

The amendment to `docs/adr-chronicle-facts-only.md` has a row for "A government's
estimates of the effect of a tax provision or a policy change", which covers relief
costs. These facts fall in it:

- HMRC's amounts relieved by First Time Buyers' Relief, which HMRC estimates: Table 2e by
  quarter (31 facts) and Table 9a, with the average amount (48) (section 1);
- Revenue Scotland's estimated revenue forgone to reliefs, Tables 6.1 to 6.3 of the
  annual workbook (130 facts; section 3);
- the estimated cost of First-Time Buyer Relief (24 facts; section 5).

Each follows the row's proposed treatment: it is kept, with the government body that
published the estimate (HMRC or Revenue Scotland) as publisher. The counts of claims and
returns beside them are records, not estimates. HMRC's property values are estimates of a
value, not of what a provision costs. No other row applies: StatsWales is the Welsh
Government's own site, and Revenue Scotland publishes its three files on its own site.

## Follow-ups

- The WRA's LTT by local authority
  ([01f31768](https://stats.gov.wales/en-GB/01f31768-1255-47be-8233-0f0e31c3d1c8)) and
  Revenue Scotland's local authority Tables 7.1 to 7.8, if Microcosm wants local checks.
- Revenue Scotland's annual LBTT statistics for 2025/26, when published: they give the
  year that sections 4 and 5 give by month, with the reliefs.
- A later monthly release, to re-pin the provisional months of 2025/26.
