Add four all-returns lines to IRS SOI Publication 1304 Table 1.4
(`soi-table-1-4`): taxable interest, ordinary dividends, qualified dividends and
taxable income, returns and amount (`taxable_interest_*`, `ordinary_dividends_*`,
`qualified_dividends_*`, `taxable_income_*`), at the table's 20 all-returns rows
(the total and 19 AGI classes) for TY2020 to TY2023. That is 160 facts a year:
the package now has 45 measures, and 900 facts a year for TY2021 to TY2023 (740
for TY2020, which has no partnership and S corporation legs). The measures use
the ids, concepts and labels that Historic Table 2's packages declare for the
same lines (`N00300`/`A00300`, `N00600`/`A00600`, `N00650`/`A00650`,
`N04800`/`A04800`). Their columns move between the TY2021 and TY2022 files, and
each measure guards the column number that row 8 prints over it.

The package's existing facts keep their values, keys and cells for every year.
Only `layout.record_set_spec_hash` moves, TY2020's included, because the new
measures apply to every year. The year-scoped partnership and S corporation legs
still leave TY2020's layout as it would be without them.

Table 1.1 gives no all-returns taxable income: its "Taxable income" columns sit
under its "Taxable returns" heading. Table 1.4's taxable income totals equal
Table 1.2's all-returns totals (columns H and I) for TY2021 to TY2023.

Table 1.4's totals of these lines are 0.4% below to 1.7% above Historic Table
2's US row for the same tax year. For TY2022 and TY2023, the years that a
Historic Table 2 national package builds, the two facts of a line share a
semantic key where a Table 1.4 row has the bounds of a Historic Table 2 AGI
class (the total and six classes), as Table 1.4's other lines already do
(chronicle#295). Chronicle keeps both values. The default bundle (year 2023)
gains 160 TY2023 facts and 55 semantic duplicate keys, and no new geography,
period or entity key. No congressional district fact changes: the district
files' United States totals of these lines already shared a semantic key with
Historic Table 2's US row, so chronicle#449's counts do not move.
