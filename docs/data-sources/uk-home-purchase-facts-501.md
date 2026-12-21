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
