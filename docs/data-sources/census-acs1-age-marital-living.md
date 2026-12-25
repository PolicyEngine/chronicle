# Age, marital status and living arrangements in the 2024 ACS

The U.S. Census Bureau publishes these American Community Survey 1-year
estimates for the US and separately for each of the 50 states, DC and
Puerto Rico. The US excludes Puerto Rico. Each package keeps the published
US or state cells, including zeroes.

| Table | Universe | Lines | National facts | State facts |
| --- | --- | ---: | ---: | ---: |
| [B11007](https://api.census.gov/data/2024/acs/acs1/groups/B11007.html) | Households | 11 | 22 | 1,144 |
| [B12002](https://api.census.gov/data/2024/acs/acs1/groups/B12002.html) | Population 15 years and over | 187 | 374 | 19,448 |
| [B09021](https://api.census.gov/data/2024/acs/acs1/groups/B09021.html) | Population 18 years and over in households | 28 | 56 | 2,912 |

B12002 counts people in nursing homes, dormitories and other group quarters.
B09021 counts only adults in households. At 65 and over that's 61,245,283
people against 59,418,120.

## Reading the facts

Each line has an estimate and a 90% margin of error. Select one
`statistic`. The package convention `aggregation: sum` selects a single
cell with unit scale. Never add margins across lines or geographies.

The row describes a geography and has `table_record_kind: total`.
The column carries the table's `acs_universe` and `acs_line_kind`
(total, subtotal or detail). Select a single partition before adding
estimates. In particular, B09021 gives living arrangements for all adults
and repeats them within each age group. The six lines for all adults are
marked `subtotal`, so the detail lines of each table add up to its total once.

B12002 keeps `marital_status=now_married` on both branches of
`spouse_presence`. Only the absent branch splits by `spouse_absence_type`
into separated and other. Age and household size have inclusive lower
and exclusive upper bounds. Ages 65 to 74 mean 65 through 74 inclusive.
Ages 85 and over have no upper bound. B11007 records the presence of
someone aged 65 or over in a household, regardless of the householder's age.

## Reproduce the packages

The [capture inventory](../../db/data/census/acs1_age_marital_living_2024/SOURCE.md)
records the requests and digests. The generator reads the adjacent
`table_labels.txt` and the six manifest-backed copies of the API responses.
The requests used a key. The recorded addresses omit it. The six files
were stored in `ledger-raw` on 2026-12-25 and read back. Their addresses name
the bytes by digest.

```sh
uv run python -m chronicle.sources.census_acs1_household_type --table B11007 --table B12002 --table B09021 --check
uv run pytest -q tests/test_chronicle_census_acs1_age_marital_living.py
```

Remove `--check` to regenerate the six package specifications. Pass
`--year 2024` to `validate-package` and `build-suite` with a package such
as `census-acs1-b12002-state-2024`. The default 2023 bundle skips all six.

The largest absolute difference was zero for the within-table partitions
and for all 226 US estimates compared with the states plus DC. The
15,784,869 adults aged 65 and over living alone in B09021 also equal
B11007's published count of one-person households with someone that age.
These comparisons run only in tests.
