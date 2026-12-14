# UK firm source packages, wave 1, for chronicle#483

[chronicle#483](https://github.com/PolicyEngine/chronicle/issues/483) asks for the published
sources that Microcosm's UK firm build already reads. This first wave registers the four of
them whose files were already on the build machine: six packages that add 5,416 ONS facts,
all under the Open Government Licence v3.0.

- **Generator:** `scripts/build_uk_firm_wave1_packages.py` writes every package and the three
  new manifests from the pinned files, read with Chronicle's own XLSX and XLS parsers.
  `--check` compares its output with the committed files.
- **Tests:** `tests/test_source_uk_firm_wave1_483.py`.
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

None of the three new files was fetched for this registration. Each is a local copy whose
sha256 matches the pin in Microcosm's UK firm fixtures; each manifest's `provenance_notes`
names where the copy came from. The UK Business workbook's `source_url` is the dataset page:
the file's own link is not recorded. The SUT copy was saved as `sut_bb26.xlsx` and is
committed under the publisher's file name.

**R2.** The three new files are not in R2 yet, so their manifests have no `storage` block, and
the consumer contract reports `missing_contract_provenance` on `source.raw_r2_uri` for five
packages. A maintainer needs to run `chronicle publish-raw` for them. Until then the bundle
build refuses them. The public sector employment package reads a file that is already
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

Notes on each:
- **UK Business.** Enterprises are counted with `ons.idbr_enterprise_count`, a different concept
  from the curated packages' `uk.firm.count`, which are left unchanged. The band filters reuse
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
- **ASHE.** These figures are weekly pay, not annual pay. The workbook prints two columns for
  2004 (with and without supplementary information), 2006 (on 2007's methodology, `2006*`) and
  2011 (SOC 2000 and SOC 2010). Each column keeps its own `ashe_series_column` filter, its
  printed label with a `cy` prefix (`cy2004`, `cy2004_exc`, `cy2006_star`, `cy2011_soc00`), so
  every id is a string. 2011's SOC 2000 column and 2015's are flagged `provisional`, as the
  Notes sheet describes them. The "% annual change" rows and the
  jobs-share column are not ported.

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

**Files that were not on the machine.** These need downloading, with their sha256 checked
against the pin:

| Source | URL | sha256 pin |
|---|---|---|
| DBT Business population estimates 2025, detailed tables (Tables 1, 2, 3 and 5) | https://assets.publishing.service.gov.uk/media/68dbccc9c487360cc70c9f4e/BPE_2025_detailed_tables.xlsx | `223790df…f478d7` |
| HMRC Corporation Tax statistics 2026 (Microcosm's fixture reads `Tables_6A,B`; the issue says 9A/9B) | https://assets.publishing.service.gov.uk/media/6aabc7c52f29b38884818639/corporation_tax_data_tables_2026.ods | `d1a1ea0e…aa21` |
| HMRC R&D tax credit statistics 2026, main tables (RD1, RD4, RD6) | https://assets.publishing.service.gov.uk/media/6ab52b118cb3c0580e501188/rd_tax_credits_main_tables_2026.ods | `efc22386…c004324` |
| HMRC Employment Allowance take-up 2024-25 | https://assets.publishing.service.gov.uk/media/684bf34372e2ed81c079700c/Employment_Allowance_2024-2025.ods | `3848abed…aaf0` |
| ONS ASHE Table 4 (two-digit SIC), 2025 revised | https://www.ons.gov.uk/file?uri=/employmentandlabourmarket/peopleinwork/earningsandworkinghours/datasets/industry2digitsicashetable4/2025revised/ashetable42025revised.zip | `df87c313…614bc3` |
| VOA non-domestic rating stock of properties 2026 (2023 list rateable value bands) | https://assets.publishing.service.gov.uk/media/69f9bdf9a96f4d06cda76fbf/ndr_stock_of_properties_2026.zip | `722d59ae…643961` |

**Already in Chronicle.** These are reused as they are: public sector employment June 2026
(Table 1) and 2026; ASHE Tables 2 and 6; ASHE pension contribution bands and membership by
business size and by industry; PAYE RTI by age; HMRC's benefits in kind, employer NICs age
reliefs, stamp taxes and hydrocarbon oils; tax relief statistics January 2026; ONS vehicle duty
paid by businesses; OBR fuel duty; and the curated `ons-uk-business-firm-targets-2025`,
`ons-uk-business-firm-sector-targets-2025` and `hmrc-vat-firm(-sector)-targets-2024-25`.
