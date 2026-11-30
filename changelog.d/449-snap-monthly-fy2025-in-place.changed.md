`usda-snap-fy2025-monthly-state-caseloads` reads `FY25.xlsx` of
`snap-zip-fy69tocurrent-11.zip` (sheets dated 11/13/2026) in place of the same
member of the `-6` zip (06/13/2025), and now covers all twelve months of fiscal
year 2025, October 2024 to September 2025 (vintage
`fiscal_year_2025_through_2025_09`; chronicle#449). It also emits each month's
benefit cost (column D, concept `usda_snap.monthly_benefits`, USD) beside the
households and persons, and the US Summary row of each month for all three
(record set specs `usda_snap.monthly_national_{households,persons,benefits}.v1`,
dimension `usda_snap.summary_scope`). It goes from 636 facts to 1,944. The
layout is the same, but USDA revised every month from October 2024 to March
2025: 55 of the 636 earlier facts change value, in 9 geographies. All 636
earlier facts keep their source record ids and semantic fact keys. All 636 get
new source release, aggregate and legacy fact keys, which change with the
file, including the 581 whose values did not change.
The 53 geographies of each month add up exactly to the US Summary row in each
of the three columns.
