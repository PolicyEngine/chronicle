# IRS SOI Table 3.4 by highest marginal rate

The IRS Statistics of Income Division groups each return once, by the highest
marginal rate at which it computed tax. For example, the 12 percent row in
column E covers only modified taxable income taxed at 12 percent on returns
whose highest marginal rate was 12 percent. Returns in higher classes may
also have income taxed at 12 percent. This table cannot give that full amount.

Chronicle reads the IRS heading differently for the top rate. No rate is
higher than 37 percent, so column E of the 37 percent row includes all
income taxed at 37 percent except income on Form 8615 returns.

The [package](../../packages/irs_soi/table_3_4/source_package.yaml) reads the
[2022 and 2023 workbooks](../../db/data/irs_soi/table_3_4/manifest.yaml)
from Publication 1304. It selects the All returns block of TBL34, rows 10–25.
It omits the four filing status blocks and the percentages in I and J.

Use the dimension `highest_marginal_tax_rate_class` for the 15 classes.
The constraint `highest_marginal_tax_rate == 37` uses percent units.
Capital gains and Form 8814 have distinct classes even where a number
matches an ordinary rate. Form 8615 has no single rate. All tax rates is
a total. Leave it out when summing classes.

B counts returns and C gives adjusted gross income less deficit. D and E
report IRS modified taxable income, defined in Publication 1304 section 6.
Do not substitute statutory taxable income. F and G report tax generated.
D and F cover all rates on the returns in the class. E and G cover only
their highest marginal rate. H gives total income tax after credits.
K and L give returns and amounts for alternative minimum tax, M and N for
net investment income tax. Chronicle converts thousands of dollars to dollars.

The IRS marks K14, L14, M14, N14, K25 and L25 in 2022 and K14, L14, M14
and N14 in 2023 with a single star. The exported rows omit this mark.
The IRS explains it as follows.

> \* Estimate should be used with caution because of the small number of sample returns on which it is based.

In 2023 the IRS combines rows 24 and 25 in K and L to prevent disclosure.
K24 and L24 give the figures for `37_percent_or_form_8615`, with no rate
constraint. K25 and L25 display only `**` and yield no separate facts.
Ordinary zeros remain. Rounding can affect class sums.

The IRS tabulates Table 3.4 and Historic Table 2 separately, so their
national totals differ slightly. Use one table for each total and never
add the two figures together.

| 2023 total | Table 3.4 | Historic Table 2 |
|---|---:|---:|
| Returns | 160,602,107 | 159,949,000 |
| Adjusted gross income less deficit | $15,286,017,359,000 | $15,234,086,106,000 |
| Returns with net investment income tax | 8,104,840 | 8,100,650 |
| Net investment income tax | $39,330,017,000 | $39,129,479,000 |

The merged bundle builds Table 3.4 for tax year 2023 and includes its
174 facts. A build for 2022 produces 176 facts.
