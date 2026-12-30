# Homeowners’ costs in the 2024 ACS

The U.S. Census Bureau publishes these estimates and 90% margins of error
in the American Community Survey 1-year detailed tables.
[The capture log](../../db/data/census/acs1_owner_costs_2024/SOURCE.md) records
the requests and checksums. The [table shells](../../db/data/census/acs1_owner_costs_2024/table_labels.txt)
supply the line labels, universes and indentation.

| Table | What the estimate measures |
| --- | --- |
| B25003 | Occupied housing units by tenure, including rentals |
| B25081 | Owner-occupied housing units by mortgage status and type of debt |
| B25090 | Aggregate real estate taxes paid by owners in dollars, by mortgage status |
| B25102 | Owner-occupied housing units by annual real estate tax and mortgage status |
| B25141 | Owner-occupied housing units by annual homeowners insurance cost and mortgage status |
| B25142 | Owner-occupied housing units by monthly homeowners association or condominium fee |

Each table has a national package and a state package covering the 50 states,
DC and Puerto Rico. The published US row excludes Puerto Rico. B25090 rounds
dollar amounts, so its parts can differ from its total. Chronicle keeps both
as published. The 73 lines give 146 national and 7,592 state-level facts.

Use `acs_line_kind` to distinguish totals, subtotals and details. Adding a
subtotal to its children counts them twice. Never sum margins of error.
The shared `mortgage_status` uses B25081’s “Housing units with a mortgage,
contract to purchase, or similar debt” and “Housing units without a mortgage”.
The first includes home equity loans without a primary mortgage. B25090 says
“units with a mortgage” and “units without a mortgage”. B25102 and B25141 say
“With a mortgage” and “Not mortgaged”. Each measure keeps its own label path.
B25081, B25102 and B25141 publish the same counts for both groups.

Dollar bounds include the lower limit and exclude the upper limit, with one
exception. In B25102 “No real estate taxes paid” is a line of its own. Chronicle
infers from it that this line’s amount is zero and that “Less than $800” starts
above zero, with zero left out. The Bureau prints the $800 but neither zero.
“Housing units with no fee required” is separate from “Less than $25”.
For insurance “Less than $100” includes homes paying nothing.
Use the category filters with the bounds to preserve these distinctions.

Run `python -m chronicle.sources.census_acs1_household_type --check` to check
the generated package files against the local API captures and label extract.
The packages hold 2024 only, so build them with `--year 2024`.
The twelve files are stored in R2 and were read back on 2026-12-29.
