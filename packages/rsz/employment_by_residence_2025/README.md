# RSZ/ONSS employed workers by residence, 2025

How many employees live in each Belgian district, by sex and age class, on the
last day of each quarter of 2025. 4 quarters × 1,128 cells = **4,512 facts**.

Source: sheet **T6** of the workbook that
[`rsz-employment-daily-wage-class-2023-2026`](../employment_daily_wage_class_2023_2026/README.md)
already packages. The manifest points to that file; its bytes are not repeated.
That README quotes the publisher's definitions, which apply here too. The licence
is CC BY 4.0, recorded in both manifests.

## What a fact is

- One typed cell of the column “Tewerkgestelde werknemers / Travailleurs occupés”.
  Jobs (“Arbeidsplaatsen”) and FTE are not included.
- People, not posts: someone with several employers counts once.
- A stock on the quarter's last day, not a count over the quarter or the year.
- Geography is Belgium (`BE`), the scope of RSZ registration, as in the
  daily-wage-class package. Where the person lives is a dimension.

## Dimensions

- `rsz.residence_district`: `nis_` plus the NIS/INS code RSZ prints. The label is
  the 2025Q4 name in Dutch and French. Earlier quarters print names in capitals;
  each row's `source_locator` keeps the printed form.
- Four values are not Belgian districts: `not_locatable` (RSZ code 00000),
  `neighbouring_countries` (a single backslash), `other_european_countries` (00008)
  and `outside_europe` (00009). They have no `nis_` prefix.
- `rsz.residence_region`: NUTS1 region, read from the district code. 21000 is `BE1`.
  Codes starting 1, 3, 4 or 7, and 23000 and 24000, are `BE2`. Codes starting 5, 6,
  8 or 9, and 25000 (Nivelles), are `BE3`. The four values above have no region.
  RSZ does not print this column.
- `rsz.age_class` and `rsz.sex`: as in the daily-wage-class package. RSZ types the
  youngest class as the number −20 in Q1 to Q3 and as the text “-20” in Q4; both
  become `-20`.

RSZ uses the municipal codes and districts in force since 1 January 2025.

## How to count residents of Belgium

- Keep only facts that have `rsz.residence_region`. Add them up by quarter, then
  divide by four for the year's average. Adding every fact also counts people who
  live abroad or cannot be located, about 102,000 on average.
- Do not add these facts to the daily-wage-class facts. They count the same people.

## Not included

There are no regional or national totals here, and no averages. A regional figure
is a sum of district facts, which the reader makes. The test file adds up regions
and four-quarter averages to check the cells; those numbers are not facts. The
“Totaal” rows are Excel formulas and are left out.

## Rebuild

`python packages/rsz/employment_by_residence_2025/build_package.py` rewrites the
CSV, manifest and package from the pinned workbook, with no network access. Tests:
`tests/test_source_rsz_employment_by_residence_2025.py`.
