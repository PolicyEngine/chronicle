# Household income by type in the 2024 ACS

The U.S. Census Bureau publishes counts of households with and without each
income type and the aggregate dollars for that type. Each table covers the
United States separately from the 50 states, DC and Puerto Rico. The US total
excludes Puerto Rico. A household can report several types of income.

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
12 months. Dollars are in 2024 prices. Rental losses reduce net rental income
in the combined investment income group. Public assistance covers cash and
excludes SNAP. Social Security and SSI reflect household reports and may differ
from agency payment records.

The [source inventory](../../db/data/census/acs1_income_types_2024/SOURCE.md)
records the API requests and checksums. Each estimate and margin of error
has its own source cell. Use the published national margins of error directly.
Run `python -m chronicle.sources.census_acs1_household_type --check` to compare
the packages with the local captures and table labels.
