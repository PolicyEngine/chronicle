# UK firm source packages, wave 2, for chronicle#484

[chronicle#484](https://github.com/PolicyEngine/chronicle/issues/484) continues
[chronicle#483](https://github.com/PolicyEngine/chronicle/issues/483): it moves more of the
published sources that Microcosm's UK firm build reads into Chronicle. This wave registers 4
packages with 11,798 facts, all under the Open Government Licence v3.0. Each reads a file that
wave 1 already pinned, so it adds no raw file or manifest:

- ONS ASHE Table 4.7b, 2025 revised: the coefficients of variation for wave 1's Table 4.7a.
- The VOA's non-domestic rating stock of properties, March 2026: Table SOP1.2 by property
  type, and Tables SOP3.1 and SOP3.2 by administrative area at 31 March 2024, 2025 and 2026.

Details:
- **Generator:** `scripts/build_uk_firm_wave2_packages.py`. It reuses the helpers of
  `scripts/build_uk_firm_wave1b_packages.py`, and `--check` compares its output with the
  committed files.
- **Tests:** `tests/test_source_uk_firm_wave2_484.py`.
- **Nothing computed.** Sums, shares and any mapping of these rows onto the firm model's
  categories stay in Microcosm.

## Packages

| Package | Facts | What it holds |
|---|---|---|
| `ons-ashe-table4-annual-pay-gross-cv-2025-revised` | 9,108 | Table 4.7b: the CV (per cent) of each jobs, median, mean and percentile estimate in Table 4.7a, by SIC 2007 section and division, all nine sex and working-pattern sheets, tax year to 5 April 2025 |
| `voa-ndr-property-types-2026` | 542 | SOP1.2: rateable properties, total rateable value, and mean and median rateable value by property type (6 broad, 35 detailed, 4 shop types), England and Wales together, England, and Wales, 31 March 2026 |
| `voa-ndr-stock-count-by-area-2026` | 1,074 | SOP3.1: rateable properties by country, region, county and current local authority, 31 March 2024 to 2026 |
| `voa-ndr-stock-rv-by-area-2026` | 1,074 | SOP3.2: total rateable value, with the same areas and years |

## Choices

Fable 5.2 ruled on each of these before the packages were built, because Vahid was away.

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
- **SOP1.2 units.** Mean and median rateable value are taken as £ thousand on the table's own
  evidence:
  - each country's mean equals total rateable value over count;
  - the 30 hypermarkets print a mean of 1320.2 and a median of 1510, which only thousands of
    pounds can be.

  The VOA's metadata file, which would state the unit, is not on disk.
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
  Northamptonshire. The files on disk don't say what such a row counts after abolition.
- **Repeats are read once.** All Properties' count and total rateable value (SOP1.2), and the
  countries' 2026 cells (SOP3), equal the SOP2.1 to SOP2.3 Total rows that wave 1 reads
  (checked).
- **Cells the VOA prints '[c]' carry no fact.** These are Wales's hypermarkets, all four
  columns. They are not derived from the other cells either.

## Not in this wave

- **Employment Allowance take-up, 2025 to 2026** (HMRC, 30 June 2026). Its file
  (`Employment_Allowance_2025-2026.ods`, 35.8 KB) has not been downloaded yet; the download
  waits for Vahid's approval. Fable ruled how it will be registered:
  - its new periods go in a package of their own;
  - cells it reprints from the 2024-25 edition are checked equal and not ported;
  - any revision is listed and goes to Vahid.

  The 2024-25 package stays as it is, since Microcosm pins that edition.
- **BPE, Corporation Tax and R&D tables.** The firm build reads no tables beyond those wave 1
  registered: BPE Tables 1 to 3 (and 5), CT Tables 6A/6B and 9A/9B, and R&D RD1, RD4 and
  RD6 2024-25.
  - Issue #484 lists more CT tables (1A, 1B, 3, 5/5B, 10A/B, 11, 12A/B and 14A/B).
  - They are in the CT file wave 1 pinned, but they are left for a later change, since the build
    doesn't read them.
- **The issue's other sources.** These include the Annual Business Survey, the firm-level
  datasets, business demography, BPE 2026, PAYE RTI by industry, GFCF, Scottish and Welsh
  rates, Patent Box, BERD and others. They were out of this wave's scope.
- **VOA metadata.** The release's metadata zip (`ndr_stock_metadata_2026.zip`, 132 KB) would let
  the packages cite the unit directly. It is optional and not downloaded.
