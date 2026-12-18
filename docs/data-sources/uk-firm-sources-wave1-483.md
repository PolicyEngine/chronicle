# UK firm source packages, wave 1, for chronicle#483

[chronicle#483](https://github.com/PolicyEngine/chronicle/issues/483) asks for the published
sources that Microcosm's UK firm build already reads. This wave registers 18 packages with
16,970 facts, all under the Open Government Licence v3.0:

- six ONS packages (5,416 facts) from four sources whose files were already on the build
  machine;
- twelve packages (11,554 facts) from six files downloaded on 14 December 2026: DBT's business
  population estimates 2025, HMRC's Corporation Tax statistics 2026, R&D tax credit statistics
  2026 and Employment Allowance take-up 2024 to 2025, ONS ASHE Table 4 (2025 revised) and the
  VOA's non-domestic rating stock of properties 2026.

- **Generators:** `scripts/build_uk_firm_wave1_packages.py` writes the first six packages and
  three manifests; `scripts/build_uk_firm_wave1b_packages.py` writes the other twelve and six
  manifests. Both read the pinned files with Chronicle's own XLSX, XLS, ODS, zip and CSV parsers.
  `--check` compares each one's output with the committed files.
- **Tests:** `tests/test_source_uk_firm_wave1_483.py` and
  `tests/test_source_uk_firm_wave1b_483.py`.
- **No derived files.** Each package reads the pinned workbook with guard cells; there is no
  processed CSV.
- **Nothing computed.** Sums, shares, input ratios and any mapping of these rows onto the firm
  model's categories stay in Microcosm.

## Files

| Data directory | File | Publisher | sha256 | Bytes |
|---|---|---|---|---|
| `ons/uk_business_2025` | `ukbusinessworkbook2025new.xlsx` | ONS, [UK business: activity, size and location 2025](https://www.ons.gov.uk/businessindustryandtrade/business/activitysizeandlocation/datasets/ukbusinessactivitysizeandlocation), 24 September 2025 | `5e51666e…` | 1,050,564 |
| `ons/supply_use_tables_bb26` | `supublicationtablesbb26.xlsx` | ONS, [Input-output supply and use tables](https://www.ons.gov.uk/economy/nationalaccounts/supplyandusetables/datasets/inputoutputsupplyandusetables), Blue Book 2026 | `716c9e02…` | 3,160,155 |
| `ons/ashe_pay_by_employer_size_2003_2015` | `earningsbyemployersizeband20032015_tcm77-425890.xls` | ONS, ad hoc 004960, ASHE 2003 to 2015 weekly gross earnings by employer size band | `45f2b05e…` | 78,336 |
| `ons/public_sector_employment_june_2026` (existing) | `datasets3.xlsx` | ONS, public sector employment reference table, June 2026 | `99c92dd1…` | 228,246 |
| `dbt/business_population_estimates_2025` | `BPE_2025_detailed_tables.xlsx` | DBT, [Business population estimates 2025](https://www.gov.uk/government/statistics/business-population-estimates-2025), 2 October 2025 | `223790df…` | 634,622 |
| `hmrc/corporation_tax_statistics_2026` | `corporation_tax_data_tables_2026.ods` | HMRC, [Corporation Tax statistics 2026](https://www.gov.uk/government/statistics/corporation-tax-statistics-2026), 24 September 2026 | `d1a1ea0e…` | 71,415 |
| `hmrc/rd_tax_credits_2026` | `rd_tax_credits_main_tables_2026.ods` | HMRC, [Corporate tax: research and development tax credit](https://www.gov.uk/government/statistics/corporate-tax-research-and-development-tax-credit), updated 29 September 2026 | `efc22386…` | 24,793 |
| `hmrc/employment_allowance_take_up_2024_25` | `Employment_Allowance_2024-2025.ods` | HMRC, [Employment Allowance take-up: 2024 to 2025 tax year estimate](https://www.gov.uk/government/statistics/employment-allowance-take-up-2024-to-2025-tax-year-estimate), 25 June 2025 | `3848abed…` | 32,709 |
| `ons/ashe_table4_2025_revised` | `ashetable42025revised.zip` | ONS, [ASHE Table 4, industry (2-digit SIC)](https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/datasets/industry2digitsicashetable4), 2025 revised | `df87c313…` | 2,961,773 |
| `voa/ndr_stock_of_properties_2026` | `ndr_stock_of_properties_2026.zip` | VOA, [Non-domestic rating: stock of properties, March 2026](https://www.gov.uk/government/statistics/non-domestic-rating-stock-of-properties-march-2026), 14 May 2026 | `722d59ae…` | 1,076,301 |

None of the first three new files was fetched for this registration. Each is a local copy whose
sha256 matches the pin in Microcosm's UK firm fixtures; each manifest's `provenance_notes`
names where the copy came from. The UK Business workbook's `source_url` is the dataset page:
the file's own link is not recorded. The SUT copy was saved as `sut_bb26.xlsx` and is
committed under the publisher's file name.

The other six files were downloaded from the URLs in the list below on 14 December 2026, each
into its own empty directory; their sha256 and size match Microcosm's fixture pins, and each
manifest's `source_url` is the file's own link.

**R2.** A maintainer published the nine new files with `chronicle publish-raw` on 17 December
2026, and `chronicle verify-raw` found each object with its manifest's sha256 and size; the
manifests carry the `storage.r2` blocks it wrote. `dbt` is now in `R2_COUNTRY_PUBLISHERS["uk"]`,
so the BPE workbook's key is `raw/uk/dbt/...`, where it was uploaded. After a future
`publish-raw`, rerun both generators: `publish-raw` re-wraps the YAML, and `--check` fails until
they write it again. The public sector employment package reads a file that was already
published.

## Packages

| Package | Facts | What it carries |
|---|---|---|
| `ons-uk-business-legal-status-industry-employment-2025` | 1,152 | Table 12: enterprises by legal status (7 and Total) × broad industry group (17 and Total) × employment size band (7 and Total) |
| `ons-uk-business-legal-status-industry-turnover-2025` | 1,584 | Table 13: the same by turnover size band (10 and Total) |
| `ons-uk-business-legal-status-region-turnover-2025` | 1,408 | Table 15: legal status × UK, GB, England and Wales, England, the nine English regions, Wales, Scotland and Northern Ireland × turnover size band |
| `ons-supply-use-industry-accounts-margins-2024` | 728 | 2024: Table 2's account rows (intermediate consumption, taxes less subsidies on production, compensation of employees, gross operating surplus and mixed income, gross value added, output) for each of 103 industries and all industries, and Table 1's distributors' trading margins for each of 103 products and the Total row |
| `ons-public-sector-employment-by-industry-june-2026` | 32 | June 2026 edition, Table 2: headcount by industry, eight series at each quarter end of 2025 |
| `ons-ashe-pay-by-employer-size-2003-2015` | 512 | Median and mean gross weekly pay by employer size band, full-time and all employees, UK, 2003 to 2015 |
| `dbt-bpe-2025-table-1` | 75 | BPE Table 1: private sector businesses, employment, employees, working proprietors and turnover by size band, start 2025 |
| `dbt-bpe-2025-table-2` | 148 | Table 2: the whole economy, central and local government and non-profit organisations by size band, and the private sector's 'Zero or 1 employee' row |
| `dbt-bpe-2025-table-3` | 119 | Table 3: private sector companies, ordinary partnerships and sole proprietorships by size band |
| `dbt-bpe-2025-table-5` | 661 | Table 5: private sector businesses by SIC 2007 section (and the combined B, D and E) and size band |
| `hmrc-corporation-tax-liability-bands-2026` | 180 | Tables 9A and 9B: CT liability and companies by liability band, 2019-20 to 2024-25 |
| `hmrc-corporation-tax-sic-sections-2026` | 252 | Tables 6A and 6B: CT liability and companies with tax payable by SIC 2007 section, 2019-20 to 2024-25 |
| `hmrc-rd-tax-credits-2026` | 342 | RD1: claims, company tax returns with claims and claimant companies by scheme; RD4: expenditure claimed by scheme; 2016-17 to 2024-25. RD6: claims and cost by scheme, and total expenditure, by SIC 2007 section, 2024-25 |
| `hmrc-employment-allowance-take-up-2024-25` | 99 | Employers benefitting by sector, region and size, 2022-23 to 2024-25 |
| `ons-ashe-table4-annual-pay-gross-2025-revised` | 9,108 | Table 4.7a: jobs and gross annual pay (median, mean, percentiles) by SIC 2007 section and division, all nine sex and working-pattern sheets, tax year to 5 April 2025 |
| `voa-ndr-rv-bands-sector-england-wales-2026` | 190 | SOP2.1: rateable properties and total rateable value by sector and rateable value band, England and Wales, 31 March 2026 |
| `voa-ndr-rv-bands-sector-england-2026` | 190 | SOP2.2: the same for England |
| `voa-ndr-rv-bands-sector-wales-2026` | 190 | SOP2.3: the same for Wales |

Notes on each:
- **UK Business.** Enterprises are counted with `ons.idbr_enterprise_count`, a different concept
  from the `uk.firm.count` of `ons-uk-business-firm-targets-2025` and
  `ons-uk-business-firm-sector-targets-2025`. The band filters reuse
  those packages' ids and labels (`uk.firm.employment_band`, `uk.firm.turnover_band`), and add
  five turnover bands above GBP 1 million that Tables 13 and 15 print.
- **SUT.** The SUT is a modelled national-accounts balance, so its provenance class is
  `model_output`. Values are GBP million at current prices (the sheets' "£ million" cells,
  guarded), scaled to pounds. The trade products' margins are negative, and the Total row prints
  zero. Facts carry `entity: firm` for every industry column, including owner-occupiers' housing
  (L68A, "Owner-Occupiers' Housing") and households as employers of domestic personnel (T97). Product uses, household final consumption and the
  product-to-SIC map are not in this wave.
- **Public sector employment.** A sibling of `ons-public-sector-employment-june-2026`, which
  ports Table 1 of the same workbook. Table 2's total column, G7AU, is Table 1's series, so it
  stays in that package. The row dimension is labelled "Reference date", as in that package.
  Footnote 3 dates the HM Forces series from June 2008 at 1 April, 1 July, 1 October and 1
  January, so its "Dec 2025" figure is at 1 January 2026. Its period stays the quarter end the
  row prints, and each HM Forces note gives the footnote's date.
- **ASHE.** These figures are weekly pay, not annual pay. The workbook prints two columns for
  2004 (with and without supplementary information), 2006 (on 2007's methodology, `2006*`) and
  2011 (SOC 2000 and SOC 2010). Each column keeps its own `ashe_series_column` filter, its
  printed label with a `cy` prefix (`cy2004`, `cy2004_exc`, `cy2006_star`, `cy2011_soc00`), so
  every id is a string. 2011's SOC 2000 column and 2015's are flagged `provisional`, as the
  Notes sheet describes them. The "% annual change" rows and the
  jobs-share column are not ported.

- **BPE.** DBT models the unregistered businesses, so the provenance class is `model_output`.
  Tables 2, 3 and 5 reprint Table 1's private sector cells; those repeats are left to Table 1,
  and the generator checks they are equal. Every Table 1, 3 and 5 fact carries
  `dbt_bpe_sector: private_sector`. The percentage columns are not ported. Cells marked `[c]` or
  `[x]` carry no fact (30 cells).
- **Corporation Tax.** The firm build reads two sheets, not one: `ct_liability_bands.csv` comes
  from Tables 9A and 9B, and `ct_sic_sections.csv` from Tables 6A and 6B (the fixture's
  provenance files). Issue #483 names only 9A/9B. Both are registered, one package per sheet,
  for all six years printed. The Tables 6A/6B Total rows equal 9A's Total and 9B's '> £0' row
  in every year, so they are read once, from 9A/9B. The tables' liability is onshore and
  offshore Corporation Tax: 9A's Total and 9B's '> £0' row equal Table 2A/2B's 'Total onshore
  and offshore Corporation Tax' rows, which the generator also checks. HMRC's row U ("Overseas; unclassified,
  dormant and non-trading") is not SIC section U, so it gets `hmrc_ct_sector`.
- **R&D.** 2022-23 to 2024-25 are `provisional`, as RD1 and RD4 print them. RD6 2024-25 is
  `provisional` too: its own sheet says only that 2024-25 is uplifted and revisions are
  expected, so its status is taken from RD1 and RD4's 2024-25 rows. RD6's costs are
  estimates of the effect of a tax provision. Cells marked '<10' or 'N/A' (92) and blank cells
  (46) carry no fact.
- **Employment Allowance.** A newer edition exists: 'Employment Allowance take-up: 2025 to 2026
  tax year estimate', published 30 June 2026
  (https://assets.publishing.service.gov.uk/media/6a3957dfc6e94f095f3efc21/Employment_Allowance_2025-2026.ods).
  It was not downloaded. This package registers the 2024 to 2025 edition the firm build pins, as
  an exception to keeping each period from its newest release. The 250+ size row prints '<500'
  and carries no fact. The totals are read once, from the sector sheet.
- **ASHE Table 4.** It matches the Table 2 and Table 6 packages: every sheet, sections and
  divisions, jobs, median, mean and percentiles; no percentage changes. 'ALL EMPLOYEES' equals
  Table 2's All employees row and 'All Manufacturing' equals section C; both are left out, and
  the generator checks them. 'All Industries and Services' prints 7 thousand fewer jobs than
  all employees, so it is `sic2007_summary_category: all_classified`, not `all`. Reading the gap
  as the jobs ONS could not classify is Chronicle's inference: the NOT CLASSIFIED row prints
  'x' for jobs. Cells marked
  'x' or ':' and blank cells carry no fact (4,113 cells).
- **VOA.** These count rateable properties (hereditaments), not firms. Chronicle has no
  property entity, so the facts carry `entity: firm` with `entity_role:
  non_domestic_rateable_property`. The CSVs state no unit. Total rateable value is in
  £ thousand: the VOA's variable names file for the release (`ndr_sop_variable_names.csv`,
  not in the zip) says so, and the release commentary's £70.9 billion matches SOP2.1's Total,
  which the generator checks, as it checks that Total against SOP1.2's 'All Properties'.
  Table SOP1.1 lists the central rating list's rateable value separately.

## The sector targets, re-extracted

`ons-uk-business-firm-sector-targets-2025` came from #67, which read a curated CSV of the firm
paper's processed 2024-25 sector matrices rather than the ONS workbook. 549 of its 1,232 values
differed from the published workbook this wave pins: 298 of Table 8's 616 cells (SIC division
by turnover band) and 251 of Table 3's 616 (by employment band), by up to 30 enterprises. For
example, Table 8 prints 41,615 enterprises in division 01 with turnover under £50,000; the
package held 41,610.

The package now reads Tables 8 and 3 of `db/data/ons/uk_business_2025`, the United Kingdom
block, and the generator writes it. Its record sets, row value ids, measure, filters,
constraints and semantic keys are unchanged, so a consumer selecting by record set and
dimension gets the same 1,232 facts with the published values. The curated CSV and its manifest
(`db/data/ons/uk_business_firm_sector_targets_2025`) are removed, as nothing reads them.

## Overlaps Chronicle keeps

Tables 12, 13 and 15 print some of the same counts:
- Table 13's block Total column counts the same enterprises as Table 12's (136 keys).
- Table 15's United Kingdom row counts the same as Table 13's Total row (80 keys).
- The 8 legal-status grand totals appear in all three tables.

The counts are control rounded to base 5 (each table's Units line), and the workbook's note 7
says "Totals across tables may differ by minor amounts due to the disclosure control methods
used". 24 of the 144 Table 12/13 pairs differ, by at most 5, and 19 of
the 88 Table 13/15 pairs, by at most 10.

Chronicle keeps every printed cell and does not reconcile them. That makes these 224 semantic
keys duplicates in the bundle, which is a warning. A consumer chooses one table for each use:
the record set ids (`ons.uk_business_2025.table12…`, `…table13…`, `…table15…`) and the source
tables name the table each fact came from. The generator fails if a shared pair differs by more
than 10, or by an amount that is not a multiple of 5.

## Not in this wave

**Public sector employment, March 2025 edition.** It is not registered. Its 14 figures for March
2025 are all reprinted, revised, by the June 2026 edition, and registering both editions would
put two values on the same 14 keys. This PR keeps the newest release, as
`docs/pe-uk-source-checklist.md` describes for superseded editions elsewhere. The firm build's pinned first estimates (central
government 4,020 thousand, public sector 6,151 thousand) are therefore not in Chronicle. It holds
the June 2026 edition's 4,024 and 6,156 thousand.

**Downloaded files.** These six files were downloaded on 14 December 2026, and their sha256
matches the pin:

| Source | URL | sha256 pin |
|---|---|---|
| DBT Business population estimates 2025, detailed tables | https://assets.publishing.service.gov.uk/media/68dbccc9c487360cc70c9f4e/BPE_2025_detailed_tables.xlsx | `223790df…f478d7` |
| HMRC Corporation Tax statistics 2026 | https://assets.publishing.service.gov.uk/media/6aabc7c52f29b38884818639/corporation_tax_data_tables_2026.ods | `d1a1ea0e…aa21` |
| HMRC R&D tax credit statistics 2026, main tables | https://assets.publishing.service.gov.uk/media/6ab52b118cb3c0580e501188/rd_tax_credits_main_tables_2026.ods | `efc22386…c004324` |
| HMRC Employment Allowance take-up 2024-25 | https://assets.publishing.service.gov.uk/media/684bf34372e2ed81c079700c/Employment_Allowance_2024-2025.ods | `3848abed…aaf0` |
| ONS ASHE Table 4 (two-digit SIC), 2025 revised | https://www.ons.gov.uk/file?uri=/employmentandlabourmarket/peopleinwork/earningsandworkinghours/datasets/industry2digitsicashetable4/2025revised/ashetable42025revised.zip | `df87c313…614bc3` |
| VOA non-domestic rating stock of properties 2026 | https://assets.publishing.service.gov.uk/media/69f9bdf9a96f4d06cda76fbf/ndr_stock_of_properties_2026.zip | `722d59ae…643961` |

**Left for wave 2.** These parts of the downloaded files, and these newer editions, are not
registered:
- VOA Tables SOP1.2 and SOP3.1 and SOP3.2, which the firm build also reads (SOP2.1's Total
  equals SOP1.2's 'All Properties' and SOP3.1's 2026 column), and the zip's other tables
  (SOP1.1, SOP2.4, SOP4 to SOP8 and the revaluation tables).
- ASHE Table 4.7b (the coefficients of variation) and the zip's other Table 4 workbooks
  (weekly pay, hours, hourly pay and the other annual pay tables).
- BPE Tables 4 and 6 to 31.
- Corporation Tax Tables 1A to 5B, 7, 8 and 10A to 14B.
- R&D Tables RD2, RD5, RD7, RD8 and RD6 for 2021-22 to 2023-24.
- Employment Allowance sheets 1 (overview) and 4 (constituencies), and the 2025 to 2026
  edition above.

**Already in Chronicle.** These are reused as they are: public sector employment June 2026
(Table 1) and 2026; ASHE Tables 2 and 6; ASHE pension contribution bands and membership by
business size and by industry; PAYE RTI by age; HMRC's benefits in kind, employer NICs age
reliefs, stamp taxes and hydrocarbon oils; tax relief statistics January 2026; ONS vehicle duty
paid by businesses; OBR fuel duty; and the curated `ons-uk-business-firm-targets-2025` and
`hmrc-vat-firm(-sector)-targets-2024-25`.
