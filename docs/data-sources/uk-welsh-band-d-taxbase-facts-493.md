# Welsh band D and council tax base by authority for chronicle#493

[chronicle#493](https://github.com/PolicyEngine/chronicle/issues/493) asks for four sets of UK
facts for PolicyEngine's land value tax work (PolicyEngine/microcosm#1521). This page covers
item 1: the average band D council tax and its elements, and the council tax base, for Wales
and its 22 billing authorities. PolicyEngine/microcosm#2116 compares the build's council tax
by authority with published totals, and moves a published total to a later year by each
authority's change in band D and tax base. Items 2 to 4 ask only for sources to be found and
confirmed.

Two packages add 3,154 facts and pin no new file. Both read StatsWales CSV exports that
Chronicle already pins: chronicle#412 registered the band D composition raw-only, and
chronicle#262 pinned the CT1 export. `scripts/build_uk_493_packages.py` writes both packages
from the pinned bytes and asserts the checks under "Parity"; `--check` compares its output
with the committed YAML. `tests/test_source_uk_welsh_band_d_taxbase_493.py` re-reads the
pinned CSVs. The statistics are official aggregates under the Open Government Licence v3.0;
no microdata is read or stored.

## Sources

| Package | Facts | File | Publisher, release | sha256 |
|---|---|---|---|---|
| `welshgov-band-d-council-tax-composition-1993-94-to-2026-27` | 2,970 | `statswales_band_d_council_tax_composition_by_billing_authority.csv` | Welsh Government, StatsWales [Composition of average band D council tax by billing authority](https://stats.gov.wales/en-GB/3ca971eb-7d9b-4b79-89fa-6d7f77431aad), revision 2, 24 March 2026 | `b6ea9848…` |
| `welshgov-council-tax-base-2023-24-to-2026-27` | 184 | `statswales_council_tax_dwellings_by_authority_and_band.csv` | Welsh Government, StatsWales [Council tax dwellings by authority and band](https://stats.gov.wales/en-GB/062488e2-3fd6-4755-9b0b-a64547fc570f), revision 4, 26 January 2026 | `fbef9c20…` |

- The councils' budget requirement (BR1) returns give the band D composition. Their council
  tax dwellings (CT1) returns give the tax base.
- The composition manifest changes from `raw_only` to `source_facts`. Its pin does not change.
- The tax base package reads the manifest of `welshgov-council-tax-dwellings-2023-24-to-2026-27`,
  as `ons-national-balance-sheet-dwellings-2025` reads the land package's workbook. That
  package leaves out the band D equivalent and tax base rows, and this change does not touch
  it.
- The StatsWales API regenerates each export. On 16 December 2026 it returned the same bytes
  as both pins.

## What is ported

### Average band D and its elements

Pounds per band D dwelling, as StatsWales stores them: to the penny in some cells, unrounded
in others. Each element is its own concept, with unit `gbp` and aggregation `mean`.

| Concept | StatsWales row | Years | Facts |
|---|---|---|---|
| `welshgov.council_tax.average_band_d` | Total CT for billing authority area | 1993-94 to 2026-27 | 716 |
| `welshgov.council_tax.county_council_element` | County council CT (exc. community councils) | 1996-97 to 2026-27 | 713 |
| `welshgov.council_tax.community_council_element` | Community council CT | 1996-97 to 2026-27 | 713 |
| `welshgov.council_tax.police_authority_element` | Police council tax within county area | 1996-97 to 2026-27 | 713 |
| `welshgov.council_tax.reorganisation_reduction_scheme_element` | CT Reduction scheme | 1996-97 to 2000-01 | 115 |

- From 1996-97, each year has Wales ('Total Unitary Authorities') and its 22 billing
  authorities. For 1993-94 to 1995-96, StatsWales publishes only Wales's average band D:
  the 22 unitary authorities took over on 1 April 1996.
- The first four concepts are the concepts of Table 1 in `welshgov-council-tax-levels-2026-27`.
  So the 88 facts for the 22 authorities in 2026-27 share semantic keys with that package,
  and the bundle reports them as duplicate keys. The two packages agree on every shared value.
- The reduction scheme row is the band D reduction under the Local Government Reorganisation
  (Wales) (Council Tax Reduction Scheme) Regulations, for example SI 1996/309 for 1996-97 and
  SI 1997/261 for 1997-98. It is zero or negative. It is not the council tax reduction scheme
  for low-income households that began in April 2013.

Wales, in pounds per band D dwelling (rounded here to the penny; the facts carry StatsWales's
values):

| Year | Average band D | County council | Community councils | Police | Reduction scheme |
|---|---|---|---|---|---|
| 1996-97 | 462.39 | 447.42 | 14.27 | 46.44 | −45.73 |
| 2024-25 | 2,024.31 | 1,630.83 | 45.94 | 347.55 | none |
| 2025-26 | 2,169.71 | 1,746.58 | 49.58 | 373.55 | none |
| 2026-27 | 2,283.08 | 1,830.62 | 52.47 | 399.99 | none |

### Council tax base

Two CT1 lines, in band D equivalent dwellings, for Wales and its 22 billing authorities from
2023-24 to 2026-27 (unit `count`, aggregation `sum`):

| Concept | CT1 line | Facts |
|---|---|---|
| `welshgov.council_tax.council_tax_base` | E5 - Tax setting taxbase | 92 |
| `welshgov.council_tax.band_d_equivalents_after_discounts` | E1 - Total band D equivalent dwellings | 92 |

- `welshgov.council_tax.council_tax_base` is the Welsh counterpart of England's
  `mhclg.council_tax.council_tax_base`.
- StatsWales defines E5 as the council tax base for tax-setting purposes, E3 + E4. E3 is E1
  times the authority's collection rate (E2). E4 is the authority's estimate of what the
  Secretary of State for Defence is likely to pay for class O dwellings (armed forces
  accommodation).
- So E1 is the tax base before the collection rate and the class O contribution: the band D
  equivalent dwellings after discounts, disability reductions and premiums. E1 counts the
  dwellings before collection losses; E5 counts what the council expects to collect on.
- E1 equals line C4 in every ported cell. So E1 and E5 include the long-term empty property
  and second homes adjustment, for discounts and premiums, that line C8 leaves out.
- The four years are the years of the CT1 package. chronicle#493 asks for 2024-25 to 2026-27.

Wales, in band D equivalents (E2 is not ported):

| Year | E1: before the collection rate | E2: collection rate | E5: tax base |
|---|---|---|---|
| 2023-24 | 1,290,846.25 | 97.75% | 1,262,523.44 |
| 2024-25 | 1,308,044.28 | 97.87% | 1,280,944.06 |
| 2025-26 | 1,320,624.59 | 97.87% | 1,293,238.74 |
| 2026-27 | 1,329,256.46 | 97.92% | 1,302,383.24 |

## Read them this way

- **Periods.** Each year is its financial year, stored by its opening year: 2026-27 is
  `fiscal_year` 2026. CT1 surveys the councils from October to December and reports in early
  January. So the tax base is the councils' figure for setting the year's council tax, made
  about three months before the year starts. It is not an outturn.
- **Codes.** StatsWales names its authorities and carries no code. The W06 codes come from
  `welshgov-council-tax-levels-2026-27`, which authors them from the TS041 package. Every
  year carries today's codes (`lad_2023`), as `scotgov-band-d-council-tax-rates-2026-27`
  does. Wales is `W92000004`.
- **Averages.** Community council precepts differ within an authority, so its band D is an
  average over its community areas. Wales's band D and each of its elements equal the means
  of the 22 authorities' values weighted by their tax base, within £0.01 in 2023-24 to
  2026-27.
- **Council tax reduction scheme.** The tax base is before reductions under the council
  tax reduction scheme (CTRS). No CT1 line deducts them: from the chargeable dwellings to
  E5, the lines close with dwellings, disability reductions, discounts, premiums, the
  collection rate and class O only (see "Parity"). The net collectable debit in
  `welshgov-council-tax-collection-2024-25` and `welshgov-council-tax-collection-2025-26` is
  net of CTRS: their publisher note 3 says the amounts are net of all deductions on bills,
  such as CTRS.
- **Council tax income and the police element.** In 2026-27, an authority's tax base times
  its county council element with community councils gives the council tax income of Table 3
  in the 2026-27 release. The police element is not in that income. The average band D
  covers the whole bill: the county council, community council and police elements. The
  collection rates release says that billing authorities collect council tax on behalf of the
  other charging authorities, so its debit includes the police element.
- **E6 and its definition.** StatsWales defines E6, the tax base for revenue support grant,
  as E1 + E4. From 2017-18 its cells leave out the long-term empty and second homes
  adjustment: they equal C6 + E4 in 2017-18 to 2019-20 and C8 + E4 from 2020-21. E6 is not
  ported.

## Parity

The generator or the tests assert each check below, from the pinned files.

- In every year and area from 1996-97, the county, community council and police elements,
  with the reduction scheme row in 1996-97 to 2000-01, add to the average band D within £0.01
  (713 checks). Without the reduction scheme row, Gwynedd's 1996-97 elements exceed its
  average band D by more than £40.
- The county element plus the community element equals 'County council CT (inc. community
  councils)' within £0.01 in every cell.
- The 2026-27 cells equal Table 1 of the 2026-27 release workbook
  (`welshgov-council-tax-levels-2026-27`) within £0.000001, for the 22 authorities and the
  Wales average (92 checks). chronicle#412 checked that Table 1 of the 2024-25 release (a PDF)
  prints the 2024-25 cells rounded to the pound.
- E5 = E3 + E4 and E1 = C4 within 0.011 in every ported cell (92 checks each), and so does
  E6 = C8 + E4. E3 = E1 × E2 within the rounding of E2, which StatsWales prints to two
  decimals (92 checks).
- C4 is C2 in band D equivalents, with the band ratios 5/9 (band A with the disability
  reduction) to 21/9 (band I), within 0.03 (92 checks). In every band, C2 = B4 − 0.25 × B2a −
  0.5 × B2b − B5 − B6 + B7 (920 checks), and B4 equals A3, the chargeable dwellings after
  disability reductions. B2a and B2b count the dwellings with a 25% and a 50% discount; B5 is
  the variable discounts, B6 the long-term empty and second homes discount adjustment, and B7
  the premium adjustment.
- The 22 authorities' E5 and E1 each add to the Wales row within 0.12 in each year.
- In 2026-27, each authority's tax base times its county council element with community
  councils gives its council tax income in Table 3 of the 2026-27 release within a relative
  3.8e-6 (22 checks). For 2024-25, the same product gives Table 3 of the 2024-25 release
  within £0.05m; the PDF prints income to £0.1m.

## Not ported

- The 'Percentage change' rows, StatsWales's change on the previous year. 40 of their 3,384
  cells differ by more than 0.01 points from the change between the published levels, by up
  to 0.24 points (police, 2012-13).
- 'County council CT (inc. community councils)', which is the county element plus the
  community element.
- CT1 lines E2 to E4 and E6, and lines E1 and E5 before 2023-24.
- The 2024-25 and 2025-26 release tables. The 2024-25 release stays a raw-only registration,
  which the tests read for its Table 3.
