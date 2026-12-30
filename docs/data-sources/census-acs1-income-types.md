# Household income by type in the 2024 ACS

The U.S. Census Bureau publishes counts of households with and without each of
these seven types of income and the aggregate dollars for each. Each table covers the
United States separately from the 50 states, DC and Puerto Rico. The US total
excludes Puerto Rico. A household can report several types of income. The
figures are totals for households, not for persons or tax returns, and the
Census Bureau says that ACS income isn't directly comparable with statistics
from income tax returns.

| Income | Household counts | Aggregate dollars |
|---|---|---|
| Wage or salary | B19052 | B19062 |
| Self-employment | B19053 | B19063 |
| Interest, dividends, or net rental income | B19054 | B19064 |
| Social Security | B19055 | B19065 |
| Supplemental Security Income | B19056 | B19066 |
| Public assistance | B19057 | B19067 |
| Retirement | B19059 | B19069 |

Interviews took place throughout 2024. Each household reported the preceding
12 months, for its members aged 15 and over. Dollars are in 2024 prices. The
estimates are rounded to hundreds, so the states and DC can miss the US total by
a few hundred dollars. The margins of error aren't rounded. People in group
quarters, such as nursing homes, aren't in these figures.

The Census Bureau's
[2024 definitions](https://www2.census.gov/programs-surveys/acs/tech_docs/subject_definitions/2024_ACSSubjectDefinitions.pdf)
say what each type covers:

- Wage or salary income is before taxes, pension contributions and other
  deductions.
- Self-employment income is net of business expenses, from farm and nonfarm
  work. Losses lower the aggregate dollars.
- Interest, dividends, or net rental income also holds net royalties and
  payments from estates and trusts. Rental losses reduce net rental income.
- Social Security income includes survivor benefits, disability insurance and
  U.S. Railroad Retirement.
- SSI is not federally administered in Puerto Rico, so answers there probably
  do not mean the same as in the United States.
- Public assistance covers cash, from TANF and general assistance, and excludes
  SNAP and SSI.
- Retirement income includes survivor and disability pensions and regular
  payments from IRAs and 401(k)s. It excludes Social Security.
- The Bureau's eighth type, all other income, isn't in these tables. It holds
  unemployment and workers' compensation, veterans' payments, alimony, child
  support and other regular payments. So the seven amounts don't add up to
  household income.

Social Security and SSI reflect household reports and may differ from agency
payment records. The Census Bureau says that people tend to underreport income,
and more so for income that isn't earned, such as public assistance, interest,
dividends and net rental income.

The packages hold 2024 only, so build them with `--year 2024`.

The [source inventory](../../db/data/census/acs1_income_types_2024/SOURCE.md)
records the API requests and checksums. Each estimate and margin of error
has its own source cell. Use the published national margins of error directly.
Run `python -m chronicle.sources.census_acs1_household_type --check` to compare
the packages with the local captures and table labels.
