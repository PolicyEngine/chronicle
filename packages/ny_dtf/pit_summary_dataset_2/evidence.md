# NY DTF Personal Income Tax Filers, Summary Dataset 2: evidence

Package `ny-dtf-pit-summary-dataset-2` reads New York State personal income tax
statistics for tax year 2024. Each fact is one cell of the publisher's CSV.
PolicyEngine/microcosm#1995 asked for it.

## Source

- Publisher: New York State Department of Taxation and Finance (DTF), Office of
  Tax Policy Analysis.
- Dataset: "Personal Income Tax Filers, Summary Dataset 2 - Major Items and
  Income & Deduction Components by Place of Residence and Broad Income Range:
  Beginning Tax Year 2015", Open NY (data.ny.gov) dataset `f3t7-zvbx`,
  <https://data.ny.gov/d/f3t7-zvbx>.
- DTF's page for the four summary datasets, updated 18 September 2026:
  <https://www.tax.ny.gov/research/stats/statistics/pit-filers-summary-datasets-beginning-tax-year-2015.htm>.
- Artifact: the data.ny.gov CSV export
  <https://data.ny.gov/api/views/f3t7-zvbx/rows.csv?accessType=DOWNLOAD>, fetched
  on 2026-12-09 with `chronicle fetch-artifact` and kept unchanged as
  `db/data/ny_dtf/pit_summary_dataset_2/pit_summary_dataset_2_f3t7-zvbx.csv`
  (7,087,075 bytes, sha256
  `bdf50d2c1325b953fb7c188488d51c68cbc9224563781e7fc4572135c61373bc`).
  data.ny.gov gives the rows as last updated on 2026-09-17. The file holds tax
  years 2015 to 2024: 21,439 rows, 2,144 a year (2,143 for 2019), amounts in
  dollars.
- The export is not byte-stable. Four downloads on 2026-12-09 returned the same
  lines in one of two orders (sha256 `1c001d42...87b7` and `bdf50d2c...73bc`).
  The package selects rows by their values, not by line number, so either file
  builds the same facts. A refetch from `source_url` may still fail the
  manifest's SHA-256 check.
- The server marks this export endpoint deprecated. Its `Sunset` response header
  is 22 December 2026. The committed bytes, and the R2 copy once uploaded, keep
  the package buildable after that.
- Definitions come from DTF's data dictionary
  (`DTF_PersonalIncomeTaxFilersSummaryDataset2_DataDictionary.pdf`, dated 8/18)
  and overview (`DTF_PersonalIncomeTaxFilers_Overview.pdf`). Both are attached
  to the dataset page, and DTF's page also links the overview.

## What the package reads

- Tax year 2024 (`Tax Year` = 2024). The manifest registers the file for 2024
  only, and the package selects rows by `Tax Year`. A build at any other year
  stops with "No source artifact for year ...", so no year's rows are labelled
  as another year's.
- `NYS Residency Status` = `Full-Year Resident`. The dictionary says this means
  "a resident of New York State for the entire tax year".
- 63 places: `All Places` (New York State, `0400000US36`, named "New York" from
  the row's `State` cell) and the 62 counties. The five New York City boroughs
  are counties:

  | DTF `Place of Residence` | DTF `County` | Geography |
  |---|---|---|
  | New York City - Bronx | Bronx | `0500000US36005` |
  | New York City - Kings | Kings | `0500000US36047` |
  | New York City - Manhattan | Manhattan | `0500000US36061` |
  | New York City - Queens | Queens | `0500000US36081` |
  | New York City - Richmond | Richmond | `0500000US36085` |

  The other 57 counties have the same text in both columns. Each county takes
  its Census FIPS code and is named with the row's `County` cell, so 36061 is
  "Manhattan", as DTF calls it.
- All 16 values of `NY Adjusted Gross Income Range (Fed.Col)`, `Under $1` to
  `$1,000,000 and Over`, plus `All Income Ranges`.
- Four measures:

  | Measure | Column | CSV header |
  |---|---|---|
  | `return_count` | I | Number of Returns |
  | `federal_amount_of_ny_adjusted_gross_income` | J | Federal Amount of NY Adjusted Gross Income |
  | `taxable_income` | Q | Taxable Income |
  | `federal_adjusted_gross_income` | AG | Federal Adjusted Gross Income |

That is 63 x 16 = 1,008 place and range rows. Four are suppressed (see below),
which leaves 1,004 rows and 4,016 facts.

The package does not read these rows, because none of them is a county or a
state:

- DTF's aggregate places `All New York City`, `All Counties Outside of New York
  City` and `Other Places- NYS Resident`. The dictionary says the last is
  "Full-Yr. Resident returns that could not be classified by county".
- The `Full-Year Nonresident`, `Part-Year Resident` and `All Filers` rows.

## The NY AGI range ("Fed.Col")

The dictionary defines `NY Adjusted Gross Income Range (Fed.Col)` as "The New
York Adjusted Gross Income (NYAGI) ranges, based on the Federal-source NYAGI
(see the definition of 'Federal Amount of NY Adjusted Gross Income')". It adds:
"Each dataset has distinct income ranges."

It defines `Federal Amount of NY Adjusted Gross Income` as "Amount of
federal-source NYAGI (New York Adjusted Gross Income). May be negative." For
nonresident and part-year resident returns this is "the amount computed in
column one on the form IT-203, page 2". DTF does not spell out "Fed.Col". This
package reads it as that federal column. For full-year residents, "the Federal
and NYS Amounts of New York Adjusted Gross Income are equal", so the range is
the return's NY AGI.

The ranges are the package's dimension `ny_adjusted_gross_income_range_fed_col`
(DTF's own field name on data.ny.gov). They do not reuse IRS SOI band ids.
Values are DTF's labels as the CSV prints them, including the padding, for
example `$  500,000 - 999,999` and `$        1 - 4,999`. The parsed row's own
column evidences each filter and `==` constraint. Chronicle states no numeric
bounds for the ranges: the labels do not say how DTF treats a boundary, and
interpreting them is left to consumers. The residency status is the dimension
`nys_residency_status`, with the same evidence.

## Measures

The dictionary defines the four columns as follows:

- Number of Returns: "The number of returns filed. Note: Married filing joint
  returns count as one."
- Federal Adjusted Gross Income: "Amount of NY-source income earned or received
  during the income year after certain federal exclusions and adjustments".
- Federal Amount of NY Adjusted Gross Income: quoted above.
- Taxable Income: "Amount of income that is taxable. Specifically, the Federal
  amount of NY Adjusted Gross Income after reduced by deductions used and
  exemptions used."

Each measure carries a `source_label` concept (`ny_dtf.<field>`) with the CSV
header as its source concept. Nothing is aligned to an IRS or statutory
concept. The overview says the data are returns "filed between January 1 and
December 31 of the year after the start of the liability period", and do "not
reflect final values for all returns for any tax year".

## Suppression

The dictionary's `Notes` field says: "'d/' - Tax Law secrecy provisions
prohibit the disclosure of the data; it means that the specific data
blanked-out in the following columns of that record have a value but could not
be reported. The 'Number of Returns' field determines whether or not the
dollar-amount of data can be disclosed in that row."

In the rows this package reads, each suppressed row has a blank
`Number of Returns`, every amount blank, and `d/` in `Notes`. A blank is not a
value, so the row emits no fact. It is not read as zero. It stays in the
parsed source rows. For tax year 2024 the four rows are:

- Hamilton, `$  200,000 - 249,999`
- Hamilton, `$1,000,000 and Over`
- Schuyler, `$  200,000 - 249,999`
- Schuyler, `$1,000,000 and Over`

No New York City, borough or state row is blank. Across the whole file DTF
blanks 264 rows, 17 of them in tax year 2024. The other 13 are nonresident
rows (`d/, 2/`). Published zeros, such as taxable income in the `Under $1`
range, are DTF's values and are emitted as zeros.

## Checks on the publisher's file

The tests read the CSV with Python's `csv` module and check these identities.
They are checks only; the package emits none of these sums.

- For each of the 16 ranges and each of the four measures, the five borough
  rows add up to DTF's `All New York City` row. For `$1,000,000 and Over` that
  row has 41,322 returns, $181,251,653,047 of federal AGI, $189,661,071,619 of
  NY AGI (federal amount) and $185,940,603,836 of taxable income.
- For each measure, the state's 15 ranges add up to its `All Income Ranges`
  row.

## Other years

The file covers 2015 to 2024 with the same 16 range labels and 66 places every
year. DTF blanks different rows each year, though: 18 county rows in 2015, 4
in 2022, 6 in 2023 and 4 in 2024, and not always the same counties or ranges.
A package's rows are fixed, so each further year needs its own row list, and
so its own package or edition.
