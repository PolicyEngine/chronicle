Add `usda-snap-fy2026-monthly-state-caseloads` (chronicle#449), the monthly
SNAP figures of fiscal year 2026 in `FY26.xlsx` of
`snap-zip-fy69tocurrent-11.zip`: households, persons and benefit cost for
October 2025 to August 2026, for the 50 states, DC, Guam and the Virgin Islands
and for the US Summary row (1,782 facts, 162 a month). September 2026 prints
'--' and emits nothing, and the blocks' "Total" rows, which cover the published
months only, emit no facts. Its record sets mirror those of
`usda-snap-fy2025-monthly-state-caseloads` month for month; no cell moved
between the two workbooks. `chronicle.sources.admin_packages` now builds the
monthly package for a given fiscal year.
