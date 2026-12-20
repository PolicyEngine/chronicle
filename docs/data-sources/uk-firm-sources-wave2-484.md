# UK firm source packages, wave 2, for chronicle#484

[chronicle#484](https://github.com/PolicyEngine/chronicle/issues/484) continues
[chronicle#483](https://github.com/PolicyEngine/chronicle/issues/483): it moves more of the
published sources that Microcosm's UK firm build reads into Chronicle. This wave registers 13
packages with 12,936 facts, all under the Open Government Licence v3.0:

- ONS ASHE Table 4.7b, 2025 revised: the coefficients of variation for wave 1's Table 4.7a.
- The VOA's non-domestic rating stock of properties, March 2026: Table SOP1.2 by property
  type, and Tables SOP3.1 and SOP3.2 by administrative area at 31 March 2024, 2025 and 2026.
- HMRC's Corporation Tax statistics 2026: Tables 1A, 1B, 3A/B, 5A/B, 10A/B, 11A/B, 12A/B and
  14A/B, the other tables issue #484 lists. Vahid approved including them.
- HMRC's Employment Allowance take-up, 2025 to 2026: its new tax year.

All but the last read files wave 1 already pinned. Employment Allowance 2025 to 2026 adds one
raw file, downloaded on 17 December 2026 at Vahid's approval:

| Data directory | File | sha256 | Bytes |
|---|---|---|---|
| `hmrc/employment_allowance_take_up_2025_26` | [`Employment_Allowance_2025-2026.ods`](https://assets.publishing.service.gov.uk/media/6a3957dfc6e94f095f3efc21/Employment_Allowance_2025-2026.ods) | `dd73d60e…01dde9f` | 36,615 |

A maintainer published it to R2 with `chronicle publish-raw`, and its manifest carries the
`storage.r2` block that wrote, as do the files wave 1 pinned.

The VOA release's metadata zip
([`ndr_stock_metadata_2026.zip`](https://assets.publishing.service.gov.uk/media/69f9be98097169e6a7a76fb8/ndr_stock_metadata_2026.zip),
134,689 bytes, sha256 `2580175a…a446f`) was also downloaded that day, at Vahid's approval. It
holds no figures, only variable names and lookups, so it is cited in the VOA package headers,
not registered.

Details:
- **Generators:** these three each reuse the helpers of
  `scripts/build_uk_firm_wave1b_packages.py`, and `--check` compares their output with the
  committed files:
  - `scripts/build_uk_firm_wave2_packages.py` (ASHE and VOA);
  - `scripts/build_uk_firm_wave2_ct_packages.py` (Corporation Tax);
  - `scripts/build_uk_firm_wave2_ea_packages.py` (Employment Allowance).
- **Tests:** `tests/test_source_uk_firm_wave2_484.py`, `tests/test_source_uk_firm_wave2_ct_484.py`
  and `tests/test_source_uk_firm_wave2_ea_484.py`.
- **Nothing computed.** Sums, shares and any mapping of these rows onto the firm model's
  categories stay in Microcosm.

## Packages

| Package | Facts | What it holds |
|---|---|---|
| `ons-ashe-table4-annual-pay-gross-cv-2025-revised` | 9,108 | Table 4.7b: the CV (per cent) of each jobs, median, mean and percentile estimate in Table 4.7a, by SIC 2007 section and division, all nine sex and working-pattern sheets, tax year to 5 April 2025 |
| `voa-ndr-property-types-2026` | 542 | SOP1.2: rateable properties, total rateable value, and mean and median rateable value by property type (6 broad, 35 detailed, 4 shop types), England and Wales together, England, and Wales, 31 March 2026 |
| `voa-ndr-stock-count-by-area-2026` | 1,074 | SOP3.1: rateable properties by country, region, county and current local authority, 31 March 2024 to 2026 |
| `voa-ndr-stock-rv-by-area-2026` | 1,074 | SOP3.2: total rateable value, with the same areas and years |
| `hmrc-corporation-tax-receipts-by-type-2026` | 47 | Table 1A: Corporation Tax (onshore, offshore), Bank Levy, Bank Surcharge, RPDT, Energy Profits Levy and Electricity Generator Levy receipts, 2020-21 to 2025-26 |
| `hmrc-corporation-tax-receipts-by-sic-section-2026` | 120 | Table 1B: onshore and offshore receipts by SIC section, 2020-21 to 2025-26 |
| `hmrc-corporation-tax-profits-losses-2026` | 186 | Tables 3A/3B: profits, losses, deductions and liabilities, amounts and numbers of companies, 2019-20 to 2024-25 |
| `hmrc-corporation-tax-profits-losses-by-sic-section-2026` | 377 | Tables 5A/5B: the same by SIC section, 2024-25 |
| `hmrc-corporation-tax-turnover-bands-2026` | 150 | Tables 10A/10B: trading turnover and companies by turnover band, 2019-20 to 2024-25 |
| `hmrc-corporation-tax-company-size-2026` | 72 | Tables 11A/11B: tax liability and companies by company size, 2019-20 to 2024-25 |
| `hmrc-corporation-tax-capital-allowances-2026` | 92 | Tables 12A/12B: capital allowances by type, amounts and claimants, 2019-20 to 2024-25 |
| `hmrc-corporation-tax-capital-allowances-qualifying-expenditure-2026` | 60 | Tables 14A/14B: qualifying expenditure by type, 2019-20 to 2024-25 |
| `hmrc-employment-allowance-take-up-2025-26` | 34 | Employers taking up the allowance by sector, region and employer size, 2025 to 2026 |

## Choices

Fable 5.2 ruled on the ASHE, VOA and Employment Allowance choices before the packages were
built, because Vahid was away. The Corporation Tax choices follow wave 1's Tables 6 and 9, and
an independent check of the whole wave reviewed them.

- **ASHE Table 4.7b follows the Table 2 CV packages.**
  - Each CV takes its estimate's concept with the suffix `_coefficient_of_variation`, unit per
    cent and no scale. This includes the jobs CV: it is a percentage, not thousands of jobs.
  - The CVs use the same rows and filters as the 4.7a package. A CV is a fact exactly where
    its estimate is one (checked).
  - ALL EMPLOYEES repeats Table 2.7b and is read there. All Manufacturing repeats section C.
- **SOP1.2 has a dimension per level, separate from wave 1's `voa_ndr_sector`.**
  - The release says property types come from primary descriptions, a classification separate
    from the SCat codes behind `voa_ndr_sector`.
  - So the rows use `voa_ndr_property_type_group` (6 broad), `voa_ndr_property_type` (35) and
    `voa_ndr_shop_type` (4), each row carrying only its own level's filter.
  - A type's parent is the row above it at the next level up: Docks, Electricity companies,
    Bus stations and Other utilities sit under U, Utilities.
  - Microcosm's "sector" level for this table is `voa_ndr_property_type_group`.
- **SOP1.2 units.** The release's metadata gives mean and median rateable value in "GBP
  thousands", and the table agrees: each country's mean equals total rateable value over count,
  and the 30 hypermarkets print a mean of 1320.2 and a median of 1510. The metadata has no
  entry for SOP3.2's year columns. Its total rateable value is in £ thousand because each
  country's 2026 cell equals the SOP2 Total row (checked).
- **SOP3 years.** Only 2024 to 2026 are ported: the years on the 2023 rating list, which the
  firm build reads. The release puts 2011 to 2017 on the 2010 list and 2018 to 2023 on the 2017
  list, at a different level of rateable value. The `_reval` tables are not ported either.
- **SOP3 areas.** These are the areas the council tax stock packages type, so the bundle gains
  no geography key:
  - countries, regions, county rows and the 318 current local authorities;
  - Inner and Outer London are regions beside London.

  The local authorities and the nine regions each sum to their country, within the rounding
  (checked).
- **Abolished authorities are left out.** The 36 rows with an abolished year (2019, 2021 or
  2023) keep printing through 2026 beside the unitary authorities that replaced them. For
  example, Corby, East Northamptonshire, Kettering and Wellingborough sum to North
  Northamptonshire. The metadata, which lists the column for the revaluation tables, defines
  the abolished year as the year "abolished areas were replaced with new areas", so these rows
  would double count their successors.
- **Repeats are read once.** All Properties' count and total rateable value (SOP1.2), and the
  countries' 2026 cells (SOP3), equal the SOP2.1 to SOP2.3 Total rows that wave 1 reads
  (checked).
- **Cells the VOA prints '[c]' carry no fact.** These are Wales's hypermarkets, all four
  columns. They are not derived from the other cells either.
- **Corporation Tax tables.** Each sheet is a package, built the way wave 1 built Tables 6
  and 9:
  - Each line of Tables 3A and 5A is a concept of its own; the count tables use
    `hmrc.ct_companies` with a filter.
  - Cells that repeat a registered table are checked equal and read there: 1B's total (1A),
    3A/3B's tax payable (9A/9B), 5A's totals (3A, 6A, 9A, 12A), 5B's total (9B), 10B's total
    (9B) and 11A/11B's All rows (9A/9B).
  - Cells marked `[X]` (confidential), `[z]` (not applicable) or `[i]` (incomplete), empty cells
    (a tax not in operation that year) and Table 10A's '-' cells carry no fact.
  - Table 11B's counts carry `hmrc_ct_liability_status: positive`. The sheet says only "Number
    of companies by size category", but its All row equals Table 9B's "> £0" row in every year.
  - Table 10A's A5 says it "presents the total tax liability per turnover band in £ millions",
    while its title and A3 say trading turnover. The header quotes both and reads the figures as
    turnover in £ million. The generator checks that reading: in every year, each band's
    figure over its Table 10B count falls inside the band.
  - Some rows overlap others in the same dimension: Table 1A's onshore and offshore total,
    Table 11's "Total SME", and Table 12's "of which Annual Investment Allowance". They are
    `table_record_kind: subtotal`, so a consumer summing the dimension's detail rows does not
    count them twice, and the headers say never to sum across it.
  - The Total rows of the count tables 12B and 14B are `total`, as the amount tables' are.
    They keep their `any` filter, so they stay apart from Table 9B's count of all companies.
  - Tables 1A and 1B carry HMRC's stored values, which the sheets display as whole £ millions:
    1A's B6 stores 49,988.381475620568 and displays 49,988. Every numeric cell in these two
    sheets has a fractional part; no other Corporation Tax sheet has any, so their stored and
    displayed values agree. Chronicle reads the stored cell and does not round it.
  - The OBR's October 2026 EFO prints 2025-26 outturn for eight of Table 1A's lines, in £ billion
    to three decimals and under OBR concepts. The generator checks they equal HMRC's cells to
    the nearest £1 million. Both are kept, under different concepts. HMRC produces the receipts
    figures, so its cells are the primary facts; the OBR's are a reprint at lower precision.
- **Employment Allowance 2025 to 2026 supplies only its new tax year.** Microcosm pins the 2024
  to 2025 edition, so that package stays. The new edition's three ported sheets reprint 2023-24
  and 2024-25, and its overview reprints totals from 2014-15. All 147 cells it reprints for
  the earlier package's years (2022-23 to 2024-25) equal the 2024 to 2025 edition's (checked),
  so there is no revision. The 250-or-more-employees row prints a value for the first time: 4,000,
  where earlier years printed '<500'. HMRC's commentary notes that from April 2025 the allowance
  rose from £5,000 to £10,500 and became available to employers with an employer NICs liability
  above £100,000.

## Not in this wave

- **The issue's other sources.** These include the Annual Business Survey, the firm-level
  datasets, business demography, BPE 2026, PAYE RTI by industry, GFCF, Scottish and Welsh
  rates, Patent Box, BERD and others. They were out of this wave's scope.
- **BPE and R&D tables.** The firm build reads no tables beyond those wave 1 registered: BPE
  Tables 1 to 3 (and 5), and R&D RD1, RD4 and RD6 2024-25.
- **The rest of the Corporation Tax file.** Tables 2A/B, 4A–D, 7, 8 and 13A/B are not in
  issue #484's list and are not registered.
- **Employment Allowance sheets 1 and 4.** These are the overview and the constituencies
  (2024-25 and 2025-26, rounded to the nearest 100). They are left out, as in the 2024 to 2025
  package. The overview's 2025-26 total equals the Total row read here; its 2014-15 to
  2021-22 totals are outside the firm build's scope.
