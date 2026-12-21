# UK council tax support by billing authority (chronicle#502)

Microcosm's council tax check (PolicyEngine/microcosm#2116, reading 5 on
PolicyEngine/microcosm#2123) needs to separate council tax bills from council tax
reductions, by authority, in England and Wales. This change adds the reductions that the
two governments publish by billing authority. Section 1 is England and section 2 is
Wales. Both sources are aggregates that government bodies publish, and Chronicle already
pins both files, so no raw file is added and none is uploaded. No microdata is read or
stored.

## 1. MHCLG Council Taxbase: council tax support in England

| Package | Facts | File (pinned by) | Publisher, release | sha256 |
|---|---|---|---|---|
| `mhclg-council-taxbase-support-england-2023` | 17,820 | `Council_Taxbase_Local_Authority_Level_Data_2023__revised_.ods` (`mhclg-council-taxbase-england-2023`) | DLUHC, [Council Taxbase 2023 in England](https://www.gov.uk/government/statistics/council-taxbase-2023-in-england), published 8 November 2023, revised 28 February 2024 | `7e30fe39…` |
| `mhclg-council-taxbase-support-england-2024` | 17,820 | `Council_Taxbase_Local_Authority_Level_Data_2024.ods` (`mhclg-council-taxbase-england-2024`) | MHCLG, [Council Taxbase 2024 in England](https://www.gov.uk/government/statistics/council-taxbase-2024-in-england), published 13 November 2024, revised 13 December 2024 and 7 March 2025 | `53cabc3b…` |
| `mhclg-council-taxbase-support-england-2025` | 17,820 | `2025_Local_Authority_Drop_Down.xlsx` (`mhclg-council-taxbase-england-2025`) | MHCLG, [Council Taxbase 2025 in England](https://www.gov.uk/government/statistics/council-taxbase-2025-in-england), published 6 November 2025, revised 21 January 2026 | `9fd74444…` |

- `scripts/build_uk_council_tax_support_packages.py` writes the three packages from the
  pinned workbooks, read with Chronicle's own parsers. It asserts every title, header,
  ONS code, authority name and form text it reads, and that every cell it ports is a
  number, so a run against other bytes fails.
- `tests/test_source_uk_council_tax_support.py` re-reads each worksheet with pandas or
  openpyxl and finds every fact under its table's title and its band's column header.
- The CTB line packages, `mhclg-council-taxbase-england-{2023,2024,2025}`, do not change.

### What is ported

The Council Tax Support Data worksheet: one record set for each table, for the England
row and the 296 billing authorities, keyed by ONS code with the rows of the CTB line
packages. Each table has nine band columns (Band A entitled to disabled relief reduction,
written `A-`, and Bands A to H) and a Total column. The band is the `council_tax_band`
filter, as in the CTB line packages; the Total column carries no band filter.

| Table | Content | Unit | Period | Facts per edition |
|---|---|---|---|---|
| 3.01 | Council tax foregone due to pensioners claiming council tax support | GBP | fiscal year | 2,970 |
| 3.02 | Council tax foregone due to working age people claiming council tax support | GBP | fiscal year | 2,970 |
| 3.03 | Total council tax forgone for Council Tax Support | GBP | fiscal year | 2,970 |
| 3.05 | Reduction in council tax base due to council tax support, pensioners | dwelling equivalents | CTB count month | 2,970 |
| 3.06 | Reduction in council tax base due to council tax support, working age people | dwelling equivalents | CTB count month | 2,970 |
| 3.07 | Total reduction in council tax base due to council tax support | dwelling equivalents | CTB count month | 2,970 |

The concepts are `mhclg.council_tax_support.council_tax_foregone_pensioners`,
`…_working_age_people` and `…council_tax_foregone` for Tables 3.01 to 3.03, and
`mhclg.council_tax_support.council_tax_base_reduction_pensioners`,
`…_working_age_people` and `…council_tax_base_reduction` for Tables 3.05 to 3.07. All
facts are in the `council_tax_reduction` domain. The amounts are for the government as
billing authority; the tax base reductions are counts of chargeable dwellings.

### Why packages of their own

A fact key includes the source table. The source table of each CTB line package names
its Council_Taxbase_Data worksheet. A record set in that package that reads another
worksheet would carry a source table that does not name it, and a new source table for
the package would re-key all of its 38,610 facts. So each edition gets a package of its
own over the same raw file, with a source table that names the Council Tax Support Data
worksheet.

### Periods

The CT Support form prints the amounts as "the amount of council tax expected to be
foregone in 2024-25 as a result of dwellings receiving council tax support" (for the 2024
edition), and billing authorities report them in the Council Taxbase collection of
October of that year. Tables 3.01 to 3.03 are an October estimate of the year's amount,
not outturn, and are stamped with that fiscal year: 2023, 2024 and 2025. The generator
asserts that the form's year is the edition's year.

The form calculates Tables 3.05 to 3.07 in dwelling equivalents and transfers its bottom
line to line 28 of part 2 of the main CTB form. They carry the CTB count month (2023-10,
2024-10, 2025-10), as CTB lines 22 and 24 do in the CTB line packages.

### Checks

- The billing authority rows add up to the England row in every column, and the bands
  add up to the Total column.
- Table 3.03 is Table 3.01 plus Table 3.02.
- Tables 3.05 to 3.07 are Tables 3.01 to 3.03 over Table 3.04's band charge, rounded
  (Table 3.07 to 2 decimal places). So Table 3.07 and Table 3.05 plus Table 3.06 differ by
  up to 0.015 dwelling equivalents in a billing authority's band cell. The worksheet notes
  that totals may not sum exactly due to rounding, and all three tables are carried as
  published. In 2023, Dartford's (E07000107) Band A- cell prints 0 in Table 3.07, where
  the rounded quotient is 0.01.
- Table 3.07 restates CTB line 28, which the main worksheet prints as Table 1.29 (2023),
  Table 1.30 (2024) and Table 1.31 (2025). The two are equal in every cell, except in
  2023: Newark and Sherwood's (E07000175) Band A- cell is 26.5 in line 28 and 26.45 in
  Table 3.07, and the Total and England cells that include it differ by the same 0.05.
  The CTB line packages leave line 28 out, so no fact is carried twice.
- The 21 January 2026 revision of the 2025 edition corrected the council tax support data
  of one authority. The worksheet's Notes column flags the England row and Hertsmere
  (E07000098) `[r]` for Tables 3.01 to 3.03 and 3.05 to 3.07. The package reads the
  revised workbook.

### Not ported

- **Table 3.04**, the area's average Band D council tax including parish precepts, scaled
  to each band. It is a charge, not a reduction, Tables 3.05 to 3.07 are derived from it,
  and its England row prints `[z]` (not applicable).
- **Claimant counts.** The worksheet prints the amounts and the tax base reductions, not
  the number of people who claim council tax support.

## 2. Welsh Government CTRS annual reports: Table 2 by billing authority

| Package | Facts | File | Publisher, release | sha256 |
|---|---|---|---|---|
| `welshgov-ctrs-annual-report-2024-25` | 46, of which 44 are new | `council-tax-reduction-scheme-annual-report-2024-to-2025_0.pdf` | Welsh Government, [Council Tax Reduction Scheme: annual report 2024 to 2025](https://www.gov.wales/council-tax-reduction-scheme-annual-report-2024-2025) | `3f447d65…` |
| `welshgov-ctrs-annual-report-2025-26` | 46, of which 44 are new | `council-tax-reduction-scheme-annual-report-2025-to-2026.pdf` | Welsh Government, [Council Tax Reduction Scheme: annual report 2025 to 2026](https://www.gov.wales/council-tax-reduction-scheme-annual-report-2025-2026) | `6844f76e…` |

Table 2, total value of CTRS awards, prints a line for each of the 22 billing authorities
above the Wales row: the authority, its total for each of the report's two years (GBP
thousand) and the percentage change. Each package already carried the Wales row. The
generator adds a block after the package's own record sets, one record set for each
year, with the 22 authority rows and the measure of the Wales row (GBP, `value_scale`
1000). The header and label of each package now say that the authority rows are ported.

- The rows are keyed by ONS code, with the row ids and names of the billing authority
  rows in the Welsh council tax collection packages (chronicle#408). Each row guards the
  PDF page, the line, the number text and the table title.
- The generator asserts that each line prints the authority's name and its three numbers,
  and that the 22 names are the 22 Welsh billing authorities of the geography register.
- The authority rows add up to the Wales row within the rounding of each row to GBP 1
  thousand: exactly for 2023-24, GBP 1 thousand above it for 2024-25 and GBP 2 thousand
  above it for 2025-26.
- Both reports print 2024-25, and their values are equal for every row. As for the Wales
  row, a consumer that selects 2024-25 pins the source table. The bundle counts 22 more
  duplicate semantic fact keys, one for each authority, by design.
- The percentage change column is not ported: it is arithmetic over the two totals.

## 3. Rows of the 2026-10-21 amendment

The amendment to `docs/adr-chronicle-facts-only.md` has a row for "A government's
estimates of the effect of a tax provision or a policy change". These facts fall in it:

- the council tax foregone through council tax support, Tables 3.01 to 3.03 (8,910 facts
  in each edition), which billing authorities estimate in October for the year;
- Tables 3.05 to 3.07 (8,910 facts in each edition), the same estimate in dwelling
  equivalents;
- the Welsh Government's total value of CTRS awards for the 22 billing authorities (88
  facts), which the report describes as the estimated total value of reductions provided
  through the CTRS.

Each follows the row's proposed treatment: it is kept, with the government body that
published the estimate (MHCLG, or DLUHC for 2023, and the Welsh Government) as publisher.
No other row applies: both publishers publish on their own government sites.

## Follow-ups

- Counts of council tax support claimants by billing authority, if Microcosm needs them.
  The Council Taxbase workbooks do not print them; no other release was searched.
- Table 3.04, if a consumer wants the band charges.
