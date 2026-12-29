# IRS SOI Table 3.4 by highest marginal rate

The IRS Statistics of Income Division groups each return once, by the highest
marginal rate at which it computed tax. For example, the 12 percent row in
column E covers only modified taxable income taxed at 12 percent on returns
whose highest marginal rate was 12 percent. Returns in higher classes may
also have income taxed at 12 percent. This table cannot give that full amount.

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

The measure evidence notes preserve `*` for small samples and `**` for combined
data. In 2023 K24 and L24 include Form 8615 returns. K25 and L25 display
only `**` and yield no facts. Ordinary zeros remain. The package produces
176 facts for 2022 and 174 for 2023. Rounding can affect class sums.
