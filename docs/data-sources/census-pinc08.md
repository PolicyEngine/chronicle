# Census PINC-08 income by source

The U.S. Census Bureau publishes PINC-08 from the Current Population Survey
Annual Social and Economic Supplement (CPS ASEC). The 2025 survey reports
2024 income and the 2026 survey reports 2025 income. Age is measured in March
of the following year. The [workbook inventory](../../db/data/census/pinc08_source_of_income/SOURCE.md)
gives the original URLs, sizes and checksums.

Each package pins one workbook so every fact points to one artifact and
one income year. For example, `census-pinc08-2024-1-1-1` covers both sexes
aged 15 and over in the 2025 survey. All five populations cover all races.

| Package suffix | Population | 2024 facts | 2025 facts |
| --- | --- | ---: | ---: |
| 1-1-1 | Both sexes, 15 and over | 254 | 260 |
| 2-1-1 | Male, 15 and over | 248 | 248 |
| 3-1-1 | Female, 15 and over | 254 | 260 |
| 1-3-1 | Both sexes, 25 to 64 | 254 | 254 |
| 1-8-1 | Both sexes, 65 and over | 236 | 242 |

The 38 rows (12–49) give the total and 37 kinds and groups of income.
Column B counts people in thousands.
Chronicle retains the printed cell and multiplies it by 1,000 for the count.
AR–AW give the median and mean in dollars and the Gini ratio, each followed
by its standard error. The mean is per person with that income. The Bureau
calculates standard errors using replicate weights. Each package lists cells
marked `(B)` under `unavailable_cells`. The Bureau marks a cell (B) where the
number of people is too small for it to publish a figure. These 150 cells
contribute no facts. The income bands in C–AQ are excluded.

Use each published statistic directly. The table gives no dollar totals.
People can receive several kinds of income. Never sum rows or overlapping
populations. The overall total and the four group rows carry
`table_record_kind: total`. Dotted parts include the parent in their
`income_source` value and label. Retirement and pension income overlap.

The Bureau notes that Social Security can include railroad retirement.
Retirement income includes payments reported as survivor, disability or
retirement benefits. Medians use $2,500 intervals and the Bureau assigns
$250,000 to medians in the open upper interval. The Gini uses micro-sorted
data. Each package preserves both workbook notes in full.

To check one package, run
`uv run chronicle validate-package census-pinc08-2024-1-1-1 --year 2024`.
To check generation, run
`uv run python -m chronicle.sources.admin_packages --check --package census-pinc08-2024-1-1-1`.
