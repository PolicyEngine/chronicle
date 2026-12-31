# Agent Source Package Harness

Chronicle source-population agents should fill constrained source packages and let
the build suite decide whether the package is admissible. Agents should not
hand-edit Chronicle DB artifacts, generated JSONL outputs, or core schema modules.

The older Python ETL loaders that wrote directly into the legacy `targets`
tables were retired (see `docs/us-legacy-etl-cleanup.md`). A source family
becomes agent-ready only after it is expressed as a source package with
full-document parsing, source-row or source-cell lineage, provenance,
constraints, and a passing `build-suite` report.

The first gate for a new package is source-artifact acquisition. Agents should
register raw source files with `uv run chronicle fetch-artifact` before authoring
selectors. This writes the local artifact, captures checksum and retrieval
metadata in `manifest.yaml`, and can upload the exact bytes to the private
`ledger-raw` R2 bucket when Wrangler is authenticated. Agents can audit the local
artifact registry with `uv run chronicle inventory-artifacts --root db/data`.
For already-downloaded manifest artifacts, agents should run
`uv run chronicle publish-raw --root db/data` to upload checksum-verified bytes to
R2 and write `storage.r2` metadata back into each manifest entry. A file above the
300 MiB that `wrangler r2 object put` accepts goes through R2's S3-compatible API
instead, as a multipart upload in 100 MiB parts
([chronicle#409](https://github.com/PolicyEngine/chronicle/issues/409)). That path
signs with `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY` when both are set, and
otherwise with the S3 key pair Cloudflare derives from `CLOUDFLARE_API_TOKEN`. It
takes the account from `CLOUDFLARE_ACCOUNT_ID` or `wrangler.toml`. A manifest
entry marked `storage.local: false` keeps its bytes in R2 only and never in Git:
both commands accept it without a local copy, so its absence is not an error to
fix by downloading, and `uv run chronicle verify-raw` checks the R2 object.

All three commands scan for `manifest.yaml` by default. Their JSON reports
list unmatched `manifest*.yaml` and `manifest*.yml` files in `skipped_manifests`,
sorted by path relative to `--root`, with the total in
`counts.skipped_manifest_count`. A custom `--manifest` glob changes which files
are read. Skips leave inventory and publish exit codes unchanged.

By default, `verify-raw` fails while manifests with other names remain.
Use the quoted `manifest*.yaml` glob to read all current manifests in one pass.
If skips alone cause the failure, look in `skipped_manifests`. The report
shows `errors: []` and `failed_count: 0`.
For an intentional partial audit, `--allow-skipped-manifests` keeps the list
and count and still fails on verification errors.

```bash
uv run chronicle verify-raw --root db/data --manifest 'manifest*.yaml'
```

Builds do not require production raw bytes to be committed to Git. Source
packages first read packaged fixture bytes, then
`LEDGER_SOURCE_ARTIFACT_CACHE_DIR` (defaulting to
`~/.cache/policyengine-chronicle/source-artifacts`). If a manifest artifact is
missing locally, set `LEDGER_SOURCE_ARTIFACT_FETCH=1` to fetch it from the
manifest `source_url`, verify the declared SHA-256, and write it to that cache.
The old `CHRONICLE_`-prefixed environment variables remain accepted only as
migration fallbacks.

A fact package may keep its artifact in R2 only when the bytes are too large to
commit (DESNZ's 50-56 MB LSOA energy workbooks, chronicle#356), or when the publisher
states no licence that lets Chronicle redistribute them (the Gambling Commission's GSGB
2025 data tables, whose manifest records the evidence under `license_evidence`): its manifest entry
carries `storage.local: false`, the file is git-ignored, and CI sets
`LEDGER_SOURCE_ARTIFACT_FETCH=1` and caches the fetched bytes between runs.
`publish-raw` refuses an R2-only entry that has no R2 location yet, so upload the
bytes first and add the marker after.

In IRS SOI workbook number formats, `*` warns of a small sample, so keep
the published estimate unchanged. A `**` means the IRS combined classes
to prevent disclosure. Declare each such group in the record set's
`combined_agi_rows` with its year, measure IDs and inclusive first and last
row numbers, and publish one fact with the full bounds and no inferred split.
For a categorical group, also give the joint class a `value_id` and `label`.
Table 3.4 combines rows 24–25 for K and L in 2023 under one class constraint
without assigning a rate to Form 8615 returns.

Two parsers suit large or nested publisher files:

- `xlsx_read_only_used_range` streams only the worksheets `sheets:` names, in
  openpyxl's read-only mode, instead of loading the whole workbook twice. It emits
  the same cells for the LSOA workbooks it was added for, in seconds rather than
  minutes, but read-only mode differs from the full load on a few existing
  workbooks (used ranges, whitespace-only cells), so it is opt-in.
- `zip_ods_used_range` parses an ODS member of a ZIP (`archive_member:`), as
  `zip_xlsx_used_range` does for XLSX; DWP's HBAI confidence intervals are only
  in the release's data-table ZIP.

Some publishers store figures as text. `ods_numeric_text_used_range` and
`xlsx_numeric_text_used_range` read a text cell that holds only a number, such as
"977" or "1,234", as that number, and leave every other cell as the plain parse
reads it. ONS's capital stocks tables need the XLSX one (chronicle#438).

`ons_census_observations_json_rows` unpivots an ONS Census 2021 API
`census-observations` response into one source row per published cell: the
population type the response's request URL names, a label and a `_code` column
per dimension (named after its dimension id), and `observation`.

DESNZ's gas year has its own period type, `gas_year`, under the publisher's year
label (since 2018 mid-May to mid-May); PeriodCoverage carries exact dates only
where DESNZ publishes them (Northern Ireland).

For broad PE source migration, generate the agent queue from the manifest before
assigning work:

```bash
uv run chronicle plan-pe-sources \
  --manifest docs/pe-us-source-manifest.csv \
  --out docs/pe-us-source-agent-plan.json \
  --markdown docs/pe-us-source-agent-plan.md
```

The generated plan separates existing source packages, primary-source lookup
tasks, fetch/register tasks, source-cell scaffolds, and repair items. It is not
semantic acceptance; agents still need `validate-package` and `build-suite`
before a package can move past `semantic_candidate`. Aggregators such as FRED
are migration clues, not canonical Chronicle source artifacts; agents should find
and register the publisher-owned artifact before source cells or target facts
become canonical.

## Source Package Contract

A source package should eventually contain the source artifact manifest, parser
or retrieval code, cell selector specs, source-record specs, and focused tests
for one source family or table. The current in-repo pilot is
`soi-table-1-1`, with `soi-table-1-4` as a second SOI wage pilot, backed by
`chronicle.jurisdictions.us.soi` while the package contract stabilizes.

Agents should prefer declarative package directories over Python edits. A
minimal package has a `source_package.yaml` file that identifies the source
artifact manifest and declares compact record sets. The SOI pilots live at
`packages/irs_soi/table_1_1/source_package.yaml`,
`packages/irs_soi/table_1_4/source_package.yaml`, and
`packages/irs_soi/historic_table_2/source_package.yaml`.
For rectangular state tables, row-level geography overrides let one record set
represent repeated state rows without duplicating the measures. The first
ZIP-backed PE migration example is
`packages/cms_aca/oep_state_level/source_package.yaml`, which parses the CMS
OEP ZIP's CSV member into full source rows and emits state-level facts.

## Whole-Table Packages

Some publisher tables carry hundreds of geographies. Enumerating one record set
per geography is what makes a package unreadable — the two largest packages in
the repo are ~200k lines for under 8k facts. The cheaper shape, confirmed on the
650-constituency UK packages, is:

- **One record set per publisher category** (age band, tenure class, benefit
  band), not per geography.
- **`rows:` carries geometry only** — `row_number`, an `expected_row_header`
  guard on the code column, the per-row `geography_id` / `geography_level` /
  `geography_name` / `geography_vintage` overrides, `table_record_kind`, and a
  guard cell proving the row belongs to the category the record set claims.
- **The category's semantics go in `shared_filters` and `shared_constraints`**,
  declared once per record set rather than repeated on every geography row.
  Both merge into every fact, so each fact still carries its filters and
  constraints first-class.

That is roughly 11 to 16 YAML lines per fact against roughly 26 for the
per-geography orientation. `packages/ons/pcon24_population_by_age_2024` is the
worked example.

Long-format artifacts (one row per cell — the default for the Nomis, NISRA
PxStat and Stat-Xplore APIs) fit this shape directly. For a publisher-fixed
wide layout, where categories are columns, the orientation flips to one record
set per column with rows as geographies —
`packages/nrs/pcon24_population_by_age_2024` is that case, and it also shows
the trap that digit column headers (`0`, `1`, …) cannot be expressed as
`expected_column_header`, because the guard contract int-coerces digit
expectations while comparing raw. Guard the non-digit endpoints instead.

Two rules bite at this scale, both enforced by agent acceptance rather than
`validate-package`:

- **Row-backed filters and constraints must be evidenced by the parsed row's own
  columns.** The filter key has to normalize to a real column name and the value
  has to equal that column's value, so a prettier slug will not verify. Numeric
  bounds are the exception: `_source_row_age_range` accepts a source-coded age
  band as evidence for interpreted bounds, so a band row can carry both its
  publisher label and `age >= 0` / `age < 5`.
- **Geography-only rows are `table_record_kind: total`.** Detail rows in a
  grouped set need first-class constraints.

Multi-geography publisher workbooks often carry sheets a package never selects
from, and every cell of them costs a source-cell record on each build. Declare
`sheets:` on the artifact to restrict an `xlsx_used_range` parse to the
worksheets the package actually reads; the NRS workbook above is 963k cells of
which the constituency sheet is 5%.

## Selector Guards

Selectors should not rely on coordinates alone once a package is ready for
semantic review. Agents should add guards that prove the selected coordinates
still mean what the source package claims they mean.

Use `guard_cells` for exact row-relative checks such as a start row label, end
row label, neighboring header, or absolute sentinel. A row guard uses an Excel
column, an expected value, and one of `row: start`, `row: end`, or a positive
integer row number. Columns must be Excel letters, and expected values must not
depend on presentation-only formatting.

```yaml
rows:
  - value_id: female_0_14
    label: Female age 0 to 14
    row_number: 2
    row_end_number: 16
    expected_row_header_column: A
    expected_row_header: Females
    guard_cells:
      - column: B
        row: start
        expected_value: 0
        label: start age
      - column: A
        row: end
        expected_value: Females
        label: end sex
      - column: B
        row: end
        expected_value: 14
        label: end age
```

Package YAML renders a digit-only string such as `'2024'` to the integer 2024,
while a delimited file's header row keeps the text `2024`. A guard that expects
an integer therefore also matches a cell holding exactly that integer's digits,
so a year-selecting package can check a CSV year header with
`expected_column_header_by_year`. `02024`, `2024.0` and booleans still fail.

Use `range_label_guards` when a fact sums a dense row range and interior labels
are part of the fact definition. Endpoint guards catch off-by-one boundaries,
but they do not catch an inserted, duplicated, or shifted interior label. Range
label guards require `row_end_number` and validate every expected label in the
guard column from `row_number` through `row_end_number`.

```yaml
range_label_guards:
  - column: B
    expected_values:
      integer_range:
        start: 0
        end: 14
    label: age sequence
```

For ranges with tail labels, use `final_value` to replace the last integer and
`extra_values` to append labels after the integer range:

```yaml
range_label_guards:
  - column: B
    expected_values:
      integer_range:
        start: 0
        end: 105
        final_value: 105 - 109
        extra_values:
          - 110 and over
    label: age sequence
```

For concatenated sequences, use `parts`. A compact mapping must use exactly one
form: either `integer_range` or `parts`, not both. `null` entries are rejected
because they would otherwise behave like unguarded labels.

```yaml
range_label_guards:
  - column: B
    expected_values:
      parts:
        - integer_range:
            start: 0
            end: 105
            final_value: 105 - 109
            extra_values:
              - 110 and over
        - integer_range:
            start: 0
            end: 105
            final_value: 105 - 109
            extra_values:
              - 110 and over
    label: age sequence
```

Default rule: every selected record should have at least endpoint guards before
review. Add full range label guards for dense dimensions such as age, year,
geography, benefit band, income band, or education stage when a selected range
is interpreted as a sum over that dimension. Sparse sentinels are acceptable for
early drafts, but packages should not leave `semantic_candidate` with
coordinate-only selectors for dense summed ranges.

Guard cells and range label cells become source-cell lineage. This is useful for
auditability, but it can add hundreds of lineage cells for very dense ranges.
Use full label sequences where the interior labels are material to the aggregate
meaning; otherwise prefer endpoint guards plus a small number of sentinels.

The build suite is the review surface. Build into your own run directory, made
with `mktemp -d`, never a fixed shared path such as `/tmp/chronicle-suite`.
`--replace` deletes the output directory before it writes, so agents that share
an output path delete each other's output. Inside your own run directory,
`--replace` clears only your earlier build:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle validate-package packages/irs_soi/table_1_1 --year 2023
uv run chronicle build-suite soi-table-1-1 --year 2023 --out "$RUN_DIR/chronicle-suite" --replace
uv run chronicle build-suite packages/irs_soi/table_1_1 --year 2023 --out "$RUN_DIR/chronicle-suite" --replace
```

Each block below that starts with `RUN_DIR="$(mktemp -d)"` starts a new run.
Steps that read a build's output (the DB export and the derived publish)
reuse that build's `$RUN_DIR`. If your shell does
not keep variables between commands, set `RUN_DIR` again to the parent of the
`output_dir` that `build-suite` printed.

For the row-oriented IRS SOI Historic Table 2 package, the 2022 national first
slice can be checked with:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle validate-package soi-historic-table-2 --year 2022
uv run chronicle build-suite soi-historic-table-2 \
  --year 2022 \
  --out "$RUN_DIR/chronicle-soi-historic-table-2-2022" \
  --replace
```

For the CMS Marketplace OEP state-level ZIP package, the 2024 first slice can
be checked with:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle validate-package cms-aca-oep-state-level --year 2024
uv run chronicle build-suite cms-aca-oep-state-level \
  --year 2024 \
  --out "$RUN_DIR/chronicle-cms-aca-oep-2024" \
  --replace
```

For the next US publisher-source packages, the 2024 slices can be checked with:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle validate-package cms-nhe-historical-service-source --year 2024
uv run chronicle build-suite cms-nhe-historical-service-source \
  --year 2024 \
  --out "$RUN_DIR/chronicle-cms-nhe-historical-service-source-2024" \
  --replace

uv run chronicle validate-package census-stc-individual-income-tax --year 2024
uv run chronicle build-suite census-stc-individual-income-tax \
  --year 2024 \
  --out "$RUN_DIR/chronicle-census-stc-individual-income-tax-2024" \
  --replace

uv run chronicle validate-package census-pep-2024-national-age-sex --year 2024
uv run chronicle build-suite census-pep-2024-national-age-sex \
  --year 2024 \
  --out "$RUN_DIR/chronicle-census-pep-2024-national-age-sex-2024" \
  --replace

uv run chronicle validate-package hhs-acf-tanf-financial-2024 --year 2024
uv run chronicle build-suite hhs-acf-tanf-financial-2024 \
  --year 2024 \
  --out "$RUN_DIR/chronicle-hhs-acf-tanf-financial-2024" \
  --replace

uv run chronicle validate-package soi-ira-traditional-contributions-2022 --year 2022
uv run chronicle build-suite soi-ira-traditional-contributions-2022 \
  --year 2022 \
  --out "$RUN_DIR/chronicle-soi-ira-traditional-contributions-2022" \
  --replace
uv run chronicle validate-package soi-ira-roth-contributions-2022 --year 2022
uv run chronicle build-suite soi-ira-roth-contributions-2022 \
  --year 2022 \
  --out "$RUN_DIR/chronicle-soi-ira-roth-contributions-2022" \
  --replace
uv run chronicle validate-package soi-w2-statistics-2020 --year 2020
uv run chronicle build-suite soi-w2-statistics-2020 \
  --year 2020 \
  --out "$RUN_DIR/chronicle-soi-w2-statistics-2020" \
  --replace
```

For the first UK packages, OBR March 2026 EFO receipts and expenditure can be
checked with:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle validate-package obr-efo-receipts-march-2026 --year 2025
uv run chronicle build-suite obr-efo-receipts-march-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-obr-efo-receipts-2025" \
  --replace
uv run chronicle validate-package obr-efo-expenditure-march-2026 --year 2025
uv run chronicle build-suite obr-efo-expenditure-march-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-obr-efo-expenditure-2025" \
  --replace
uv run chronicle validate-package slc-student-support-england-2025 --year 2025
uv run chronicle build-suite slc-student-support-england-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-slc-student-support-england-2025" \
  --replace
uv run chronicle validate-package dwp-uc-two-child-limit-2025 --year 2026
uv run chronicle build-suite dwp-uc-two-child-limit-2025 \
  --year 2026 \
  --out "$RUN_DIR/chronicle-dwp-uc-two-child-limit-2026" \
  --replace
uv run chronicle validate-package dwp-benefit-cap-november-2025 --year 2025
uv run chronicle build-suite dwp-benefit-cap-november-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-benefit-cap-2025" \
  --replace
uv run chronicle validate-package dwp-benefit-statistics-february-2026 --year 2025
uv run chronicle build-suite dwp-benefit-statistics-february-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-benefit-statistics-2025" \
  --replace
uv run chronicle validate-package dwp-pip-daily-living-foi-2025 --year 2025
uv run chronicle build-suite dwp-pip-daily-living-foi-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-pip-daily-living-foi-2025" \
  --replace

uv run chronicle validate-package dwp-uc-payment-distribution-april-december-2025 --year 2025
uv run chronicle build-suite dwp-uc-payment-distribution-april-december-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-payment-distribution-april-december-2025" \
  --replace

uv run chronicle validate-package dwp-uc-childcare-element-march-2021-may-2026 --year 2025
uv run chronicle build-suite dwp-uc-childcare-element-march-2021-may-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-childcare-element-2021-2026" \
  --replace

uv run chronicle validate-package dwp-uc-households-children-april-december-2025 --year 2025
uv run chronicle build-suite dwp-uc-households-children-april-december-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-households-children-april-december-2025" \
  --replace

uv run chronicle validate-package dwp-uc-households-family-type-april-december-2025 --year 2025
uv run chronicle build-suite dwp-uc-households-family-type-april-december-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-households-family-type-april-december-2025" \
  --replace

uv run chronicle validate-package dwp-uc-scotland-youngest-child-april-december-2025 --year 2025
uv run chronicle build-suite dwp-uc-scotland-youngest-child-april-december-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-scotland-youngest-child-april-december-2025" \
  --replace

uv run chronicle validate-package dwp-uc-households-family-type-child-entitlement-april-december-2025 --year 2025
uv run chronicle build-suite dwp-uc-households-family-type-child-entitlement-april-december-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-family-type-child-entitlement-2025" \
  --replace

uv run chronicle validate-package dwp-uc-households-children-child-entitlement-april-december-2025 --year 2025
uv run chronicle build-suite dwp-uc-households-children-child-entitlement-april-december-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-children-child-entitlement-2025" \
  --replace

uv run chronicle validate-package dwp-uc-households-family-type-payment-indicator-april-december-2025 --year 2025
uv run chronicle build-suite dwp-uc-households-family-type-payment-indicator-april-december-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-family-type-payment-indicator-2025" \
  --replace

uv run chronicle validate-package dwp-uc-households-family-type-payment-indicator-child-entitlement-april-2023-may-2026 --year 2025
uv run chronicle build-suite dwp-uc-households-family-type-payment-indicator-child-entitlement-april-2023-may-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-family-type-payment-indicator-child-entitlement-2023-2026" \
  --replace

uv run chronicle validate-package dwp-uc-households-children-payment-indicator-child-entitlement-april-2023-may-2026 --year 2025
uv run chronicle build-suite dwp-uc-households-children-payment-indicator-child-entitlement-april-2023-may-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-children-payment-indicator-child-entitlement-2023-2026" \
  --replace

uv run chronicle validate-package dwp-uc-households-housing-tenure-payment-indicator-january-2023-may-2026 --year 2025
uv run chronicle build-suite dwp-uc-households-housing-tenure-payment-indicator-january-2023-may-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-housing-tenure-payment-indicator-2023-2026" \
  --replace

uv run chronicle validate-package dwp-uc-households-housing-entitlement-payment-indicator-january-2023-may-2026 --year 2025
uv run chronicle build-suite dwp-uc-households-housing-entitlement-payment-indicator-january-2023-may-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-housing-entitlement-payment-indicator-2023-2026" \
  --replace

uv run chronicle validate-package dwp-uc-households-lcw-entitlement-payment-indicator-january-2023-may-2026 --year 2025
uv run chronicle build-suite dwp-uc-households-lcw-entitlement-payment-indicator-january-2023-may-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-lcw-entitlement-payment-indicator-2023-2026" \
  --replace

uv run chronicle validate-package dwp-uc-households-lcw-entitlement-group-payment-indicator-january-2023-may-2026 --year 2025
uv run chronicle build-suite dwp-uc-households-lcw-entitlement-group-payment-indicator-january-2023-may-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-lcw-entitlement-group-payment-indicator-2023-2026" \
  --replace

uv run chronicle validate-package dwp-uc-households-carer-entitlement-payment-indicator-january-2023-may-2026 --year 2025
uv run chronicle build-suite dwp-uc-households-carer-entitlement-payment-indicator-january-2023-may-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-carer-entitlement-payment-indicator-2023-2026" \
  --replace

uv run chronicle validate-package dwp-uc-people-employment-indicator-january-2023-may-2026 --year 2025
uv run chronicle build-suite dwp-uc-people-employment-indicator-january-2023-may-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-uc-people-employment-indicator-2023-2026" \
  --replace

uv run chronicle validate-package dwp-hb-claimants-client-type-tenure-january-2023-february-2026 --year 2025
uv run chronicle build-suite dwp-hb-claimants-client-type-tenure-january-2023-february-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-hb-claimants-client-type-tenure-2023-2026" \
  --replace

uv run chronicle validate-package dwp-hb-claimants-client-type-tenure-accommodation-type-september-2025-february-2026 --year 2025
uv run chronicle build-suite dwp-hb-claimants-client-type-tenure-accommodation-type-september-2025-february-2026 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-dwp-hb-claimants-accommodation-type-2025-2026" \
  --replace

uv run chronicle validate-package hmrc-child-benefit-august-2025 --year 2025
uv run chronicle build-suite hmrc-child-benefit-august-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-hmrc-child-benefit-august-2025" \
  --replace

uv run chronicle validate-package ons-census2021-ts003-household-composition-country --year 2021
uv run chronicle build-suite ons-census2021-ts003-household-composition-country \
  --year 2021 \
  --out "$RUN_DIR/chronicle-ons-census2021-ts003-household-composition-country" \
  --replace

uv run chronicle validate-package nrs-census2022-uv113-household-composition-country --year 2022
uv run chronicle build-suite nrs-census2022-uv113-household-composition-country \
  --year 2022 \
  --out "$RUN_DIR/chronicle-nrs-census2022-uv113-household-composition-country" \
  --replace

uv run chronicle validate-package nisra-census2021-household-composition-country --year 2021
uv run chronicle build-suite nisra-census2021-household-composition-country \
  --year 2021 \
  --out "$RUN_DIR/chronicle-nisra-census2021-household-composition-country" \
  --replace

uv run chronicle validate-package hmrc-salary-sacrifice-relief-2024-25 --year 2024
uv run chronicle build-suite hmrc-salary-sacrifice-relief-2024-25 \
  --year 2024 \
  --out "$RUN_DIR/chronicle-hmrc-salary-sacrifice-relief-2024-25" \
  --replace

uv run chronicle validate-package hmrc-spi-income-bands-2023-24 --year 2023
uv run chronicle build-suite hmrc-spi-income-bands-2023-24 \
  --year 2023 \
  --out "$RUN_DIR/chronicle-hmrc-spi-income-bands-2023-24" \
  --replace

uv run chronicle validate-package ons-savings-interest-income --year 2023
uv run chronicle build-suite ons-savings-interest-income \
  --year 2023 \
  --out "$RUN_DIR/chronicle-ons-savings-interest-income-2023" \
  --replace

uv run chronicle validate-package ons-subnational-dwellings-by-tenure-2024 --year 2024
uv run chronicle build-suite ons-subnational-dwellings-by-tenure-2024 \
  --year 2024 \
  --out "$RUN_DIR/chronicle-ons-subnational-dwellings-by-tenure-2024" \
  --replace

uv run chronicle validate-package hmrc-salary-sacrifice-reform-2029-headcounts --year 2025
uv run chronicle build-suite hmrc-salary-sacrifice-reform-2029-headcounts \
  --year 2025 \
  --out "$RUN_DIR/chronicle-hmrc-ss-headcounts" \
  --replace

uv run chronicle validate-package isc-annual-census-2023 --year 2023
uv run chronicle build-suite isc-annual-census-2023 \
  --year 2023 \
  --out "$RUN_DIR/chronicle-isc-2023" \
  --replace
uv run chronicle validate-package isc-annual-census-2024 --year 2024
uv run chronicle build-suite isc-annual-census-2024 \
  --year 2024 \
  --out "$RUN_DIR/chronicle-isc-2024" \
  --replace

uv run chronicle validate-package ons-national-balance-sheet-land-2025 --year 2024
uv run chronicle build-suite ons-national-balance-sheet-land-2025 \
  --year 2024 \
  --out "$RUN_DIR/chronicle-ons-national-balance-sheet-land-2025" \
  --replace

uv run chronicle validate-package voa-council-tax-bands-2025 --year 2025
uv run chronicle build-suite voa-council-tax-bands-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-voa-council-tax-bands-2025" \
  --replace

uv run chronicle validate-package scotgov-council-tax-bands-2025 --year 2025
uv run chronicle build-suite scotgov-council-tax-bands-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-scotgov-council-tax-bands-2025" \
  --replace

uv run chronicle validate-package scotgov-scottish-budget-social-security-assistance-2026 --year 2026
uv run chronicle build-suite scotgov-scottish-budget-social-security-assistance-2026 \
  --year 2026 \
  --out "$RUN_DIR/chronicle-scotgov-scottish-budget-social-security-assistance-2026" \
  --replace

uv run chronicle validate-package scotgov-council-tax-collection-2025-26 --year 2026
uv run chronicle build-suite scotgov-council-tax-collection-2025-26 \
  --year 2026 \
  --out "$RUN_DIR/chronicle-scotgov-council-tax-collection-2025-26" \
  --replace
uv run chronicle validate-package scotgov-council-tax-collection-2024-25 --year 2025
uv run chronicle build-suite scotgov-council-tax-collection-2024-25 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-scotgov-council-tax-collection-2024-25" \
  --replace
uv run chronicle validate-package scotgov-slgfs-council-tax-2024-25 --year 2026
uv run chronicle build-suite scotgov-slgfs-council-tax-2024-25 \
  --year 2026 \
  --out "$RUN_DIR/chronicle-scotgov-slgfs-council-tax-2024-25" \
  --replace
uv run chronicle validate-package welshgov-council-tax-collection-2025-26 --year 2026
uv run chronicle build-suite welshgov-council-tax-collection-2025-26 \
  --year 2026 \
  --out "$RUN_DIR/chronicle-welshgov-council-tax-collection-2025-26" \
  --replace
uv run chronicle validate-package welshgov-council-tax-collection-2024-25 --year 2025
uv run chronicle build-suite welshgov-council-tax-collection-2024-25 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-welshgov-council-tax-collection-2024-25" \
  --replace
uv run chronicle validate-package welshgov-ctrs-annual-report-2025-26 --year 2026
uv run chronicle build-suite welshgov-ctrs-annual-report-2025-26 \
  --year 2026 \
  --out "$RUN_DIR/chronicle-welshgov-ctrs-annual-report-2025-26" \
  --replace
uv run chronicle validate-package welshgov-ctrs-annual-report-2024-25 --year 2025
uv run chronicle build-suite welshgov-ctrs-annual-report-2024-25 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-welshgov-ctrs-annual-report-2024-25" \
  --replace
uv run chronicle validate-package mhclg-council-tax-levels-england-summary-2025-26 --year 2026
uv run chronicle build-suite mhclg-council-tax-levels-england-summary-2025-26 \
  --year 2026 \
  --out "$RUN_DIR/chronicle-mhclg-council-tax-levels-england-summary-2025-26" \
  --replace
uv run chronicle validate-package mhclg-council-tax-collection-england-2025-26 --year 2026
uv run chronicle build-suite mhclg-council-tax-collection-england-2025-26 \
  --year 2026 \
  --out "$RUN_DIR/chronicle-mhclg-council-tax-collection-england-2025-26" \
  --replace

uv run chronicle validate-package dft-nts-vehicle-ownership-2024 --year 2024
uv run chronicle build-suite dft-nts-vehicle-ownership-2024 \
  --year 2024 \
  --out "$RUN_DIR/chronicle-dft-nts-2024" \
  --replace

uv run chronicle validate-package ons-public-sector-employment-2026 --year 2026
uv run chronicle build-suite ons-public-sector-employment-2026 \
  --year 2026 \
  --out "$RUN_DIR/chronicle-ons-pse-2026" \
  --replace

uv run chronicle validate-package slc-student-loan-borrower-forecasts-england-2025 --year 2025
uv run chronicle build-suite slc-student-loan-borrower-forecasts-england-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-slc-student-loan-borrower-forecasts-england-2025" \
  --replace

uv run chronicle validate-package slc-student-loan-repayments-england-2025 --year 2025
uv run chronicle build-suite slc-student-loan-repayments-england-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-slc-student-loan-repayments-england-2025" \
  --replace
uv run chronicle validate-package slc-student-loan-repayments-scotland-2025 --year 2025
uv run chronicle build-suite slc-student-loan-repayments-scotland-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-slc-student-loan-repayments-scotland-2025" \
  --replace
uv run chronicle validate-package slc-student-loan-repayments-wales-2025 --year 2025
uv run chronicle build-suite slc-student-loan-repayments-wales-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-slc-student-loan-repayments-wales-2025" \
  --replace
uv run chronicle validate-package slc-student-loan-repayments-northern-ireland-2025 --year 2025
uv run chronicle build-suite slc-student-loan-repayments-northern-ireland-2025 \
  --year 2025 \
  --out "$RUN_DIR/chronicle-slc-student-loan-repayments-northern-ireland-2025" \
  --replace
```

Use [`pe-uk-source-checklist.md`](pe-uk-source-checklist.md) as the ordered
queue for UK source-package migration against PolicyEngine UK's current target
sources.

Each `build-suite` run writes source rows/cells, source-region specs, aggregate
facts and a relational SQLite DB artifact directly under `<output-dir>`, the
`output_dir` that run's JSON report prints. The JSON reports for each stage, the
selector reports among them, are under `<output-dir>/reports`. It also writes
`datapackage.json` and `ro-crate-metadata.json` sidecars so the generated
artifacts can be described with common data-package conventions while Chronicle
keeps its native schema strict.
For downstream integration, agents should use the merged year bundle after
individual source packages pass. Build each bundle in its own fresh directory:
concurrent agents that share an `--out` path delete each other's output.

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-bundle --year 2023 --out "$RUN_DIR/ledger-us-2023" --slim
```

The bundle emits a root `consumer_facts.jsonl`, `source_packages.json`,
`coverage.json`, and `reports/build_bundle.json`, while preserving each
source-package suite under `sources/<source-package>/`. `--slim` deletes each
suite's `source_rows.jsonl`, `source_cells.jsonl`, `facts.jsonl` and
`ledger.db` once that suite finishes and lists them in
`reports/pruned_intermediates.json`; without it the 2023 default bundle keeps
tens of GB of these files. Slim changes no file the bundle keeps: consumer
facts, coverage, `source_packages.json` and every report match a full build's
byte for byte. To inspect one package's intermediates, run `build-suite` on that
package.

For the UK source-package feed, use the curated UK suite and build a facts-only
consumer artifact:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-bundle --suite uk --out "$RUN_DIR/chronicle-uk" --slim
uv run chronicle build-consumer-artifact --facts "$RUN_DIR/chronicle-uk" --out "$RUN_DIR/chronicle-uk-artifact"
```

`--year` is inert for `--suite uk` because the UK packages are year-pinned.
The US off-year bundle behavior is unchanged and out of scope here.

`--suite nz` builds the curated New Zealand suite (every package under
`packages/ird`, `packages/mbie`, `packages/msd`, `packages/stats_nz` and
`packages/treasury`) the same way, and
`--year` is inert for it as well: each NZ package pins its `artifact_year` and
uses year-independent declarations.

`--suite be` builds the curated Belgian suite: every package under
`packages/bfp`, `fpb`, `fps_social_security`, `inasti`, `nbb`, `onem_rva`,
`onss`, `opgroeien`, `ostbelgien`,
`rsz`, `sfpd`, `spf_finances` and `statbel`, plus each Eurostat package whose
rows report for Belgium or a Belgian NUTS region, or which reads a euro
exchange-rate series (`ert_bil_eur_*`). `packages/eurostat/` can hold
packages that cover only other member states, and those stay out of the suite
and its drift guard. A new package under those directories, or a new Eurostat
package for Belgium, fails the guard until someone adds it to
`BE_BUNDLE_SOURCES`. `tests/test_source_package_alias_drift.py` also sweeps
every package for a Belgian country or NUTS geography or the commune level, so
a package under another publisher directory that reports for Belgium, a
Belgian region or a commune fails it unless the test names that package out
with a reason. The sweep cannot see a package scoped only by a
`statistical_scope` id, as Ostbelgien's is. `--year` is inert here too.

The first agent-facing gate is now each build's
`<output-dir>/reports/agent_acceptance.json`; it summarizes whether raw
artifacts have R2 pointers, the full source document was parsed, facts have
provenance and source-cell/source-row lineage, expected constraints are
first-class, row-backed facts are consistent with their parsed source rows,
concept alignments have evidence, and all stage reports are valid. It also
reports whether canonical concepts were checked
against Axiom metadata. If Axiom checking is omitted, otherwise valid packages
warn with `concept_alignment_validation_skipped`; stricter agent runs can make
that warning fatal:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-suite packages/irs_soi/table_1_1 \
  --year 2023 \
  --out "$RUN_DIR/chronicle-suite" \
  --replace \
  --axiom-cli axiom \
  --axiom-root ../rules-us \
  --require-axiom-validation
```

The SQLite `ledger.db` is the build's relational artifact. To load its tables
into another store, export the DB artifact to per-table JSONL rather than
inserting cells row by row. This step and the derived publish read the
`build-suite` output above, so they reuse that run's `$RUN_DIR`:

```bash
uv run chronicle export-db-tables --db "$RUN_DIR/chronicle-suite/ledger.db" --out "$RUN_DIR/chronicle-mirror" --replace
```

Accepted build-suite outputs can be published to the private `ledger-derived` R2
bucket after validation:

```bash
uv run chronicle publish-derived \
  --dir "$RUN_DIR/chronicle-suite" \
  --source-id irs_soi \
  --package-id soi-table-1-1 \
  --year 2023 \
  --build-artifacts-out "$RUN_DIR/chronicle-build-artifacts.jsonl"
```

The relational schema is defined in `chronicle/database.py`. Spreadsheet
publications are stored as immutable artifact metadata and one parsed-cell row
per workbook cell. Agents should not try to normalize irregular government
worksheets into tidy sheet tables before selector specs interpret them.

There is no hosted mirror to load. The Supabase mirror was retired; see
`docs/supabase-mirror-retirement.md`.

## Declarative Authoring Contract

Each `source_package.yaml` should declare one source artifact and one or more
record sets. The artifact block points at a checked manifest with publisher
filenames, source URLs, and checksums by year. PE migration URLs from
aggregators can remain in the agent queue as clues, but they should not back
canonical source cells or target facts. Each record set declares sheet name, period,
geography, entity, domain, groupby dimension, row definitions, measure columns,
units, aggregation methods, filters, and first-class constraints. The harness
compiles those rows and measures into atomic source records, validates selectors
against parsed cells, then emits target facts and the relational Chronicle DB.

Every record set must declare a `provenance_class`; there is no default. The
closed vocabulary describes the publisher's measurement basis:

- `administrative` for program, tax, collection, caseload, or payment records;
- `census` for full-enumeration or census-controlled counts;
- `survey_aggregate` for published sample-survey tabulations; and
- `model_output` for model-based estimates, outlooks, baselines, and other
  evaluation/oracle outputs.

A `survey_aggregate` record set must also name its source survey in a non-empty
`survey_instrument` string. `survey_instrument` is forbidden for every other
class. Missing, unknown, wrongly typed, and misplaced values fail package load
and build validation.

Orthogonal to `provenance_class`, every fact carries an `assertion`:
`observation` (a realized value, the default) or `source_projection` (the
publisher's forward statement — OBR forecast years, NPP projection years,
budget-allocation years). `provenance_class` says how the publisher measured;
`assertion` says whether the period had happened. The two cross freely: a
national-balance-sheet estimate is `model_output` + `observation`, an NPP
projection year is `model_output` + `source_projection`.

Microcosm's consumer-owned contracts resolve this axis explicitly rather than
by convention. A contract can declare an `assertion_policy` such as
`observed_only` (the default — projections are invisible and a
projection-only family fails loudly with `only_projection_facts`),
`prefer_observed` (per series — one geography/entity/dimension tuple: a
series with any observed fact resolves only from observations, and a series
with none may fall back to projections, so no single series ever mixes
bases across periods and a projection-only series is never starved by a
neighbouring series' observation), or
`allow_source_projection` (both compete under the period policy; an
observation and a projection colliding within one series at the chosen
period resolve to the observation with an `ambiguous_assertion_at_period`
warning naming the series rather than double-counting it). Those selector and
resolution rules are validated in Microcosm. Chronicle's responsibility is to
emit the typed `assertion` and reject unknown values so consumers never infer
the estimate/projection boundary from convention.

```yaml
record_sets:
  - record_set_id: census_acs.acs1_{year}.s0101.national_age
    provenance_class: survey_aggregate
    survey_instrument: ACS 1-year
    record_set_spec_id: census_acs.s0101.national_age.v1
```

Every fact also carries a label for each dimension it has (its filters and its
record set's `groupby_dimension`) and for each of their values
(chronicle#261): Microcosm's calibration hierarchy displays them and takes them
only from Chronicle. Most labels come from the source itself: a Stat-Xplore
field label, the publisher's text in a full-row table, the row label of the
record set's groupby axis, a number or date, or the label on the `==`
constraint that pairs with a filter (unless it only repeats the identifier).
Declare the rest at the top of the package, quoting every id so YAML cannot
load `No` or `Yes` as a boolean:

```yaml
dimension_labels:
  dwp.carer_entitlement: 'Carer Entitlement'
dimension_value_labels:
  payment_indicator:
    'all': Total
```

A groupby axis whose rows cross several fields takes the label of its leading field, the one its id names; the crossed fields carry their own labels as dimensions of the same fact. A declaration wins over every recovered label. `build-bundle` reports an error
for any package fact with an unlabelled or doubly labelled dimension or value,
and for a dimension id two packages label differently (chronicle#265 — the rule
covers every country, since a consumer reads one artifact). `build_facts`
refuses a declaration no fact uses.

One dimension value carries one label (chronicle#376). Microcosm copies labels
into every target and merges packages built for different years into one feed,
so a value must not depend on which packages one build compares. Chronicle's
register, `chronicle/dimension_values/canonical_labels.json`, gives one label to
every value that two or more packages emit, and to every value its packages word
more than one way. When a package is built, at any year, each value the
register lists takes the register's label in `dimension_value_labels` and, for
the groupby value, `layout.groupby_value_label`; the package's own wording (the
row's `label:`, else its declaration, else its source-row text) is kept in
`package_dimension_value_labels` where it differs. That field holds the
package's wording, not necessarily the publisher's, and nothing checks it
against the publisher's file. The guards compare a row's `expected_row_header`
and `expected_column_header`, which are fields separate from its `label:`, with
the source cells (a row's `label:` is compared with the row-header cell only
when the row sets no `expected_row_header`). So a row's `label:` is the
publisher's text only where it equals the text a guard compares: the IRS
filing-season week-47 table heads its below-$1 column "No adjusted gross income
and deficit", the rows' `label:` and `expected_column_header` both say so, and
their facts carry the register's "No adjusted gross income" with the IRS text
beside it. Elsewhere the package's wording is often Chronicle's: a parser's
constant (Census B01001's "Female 20 years"), a value id in an extract Chronicle
prepared (Statbel's "65_plus"), or a package author's phrase (Eurostat's "First
income decile cut-point", whose guard checks the code `D1`). The publisher's
cells stay reachable through each fact's lineage.

A value the register does not list is one only one package emits, so its
package's label is its one label. A value labelled two ways is an error, with no
list of exceptions:

- inside one package, `validate-package` reports `conflicting_value_label` for
  a groupby value whose rows word it two ways, `build-suite` reports the same
  for any value its facts label two ways, and `build-bundle` reports
  `conflicting_groupby_value_label` or `conflicting_dimension_value_label`;
  declare one label for the value in the package's `dimension_value_labels`;
- across packages, `build-bundle` reports
  `conflicting_value_label_across_packages`; add the value to the register with
  one label.

A package may not declare a label in `dimension_value_labels` for a value the
register lists unless it is the register's label: `validate-package` reports
`declared_value_label_differs_from_register`, so the register is the one source
of those labels.

A new package that emits a value another package already emits should check the
register: the value is either listed, and takes the listed label, or needs an
entry. To choose a register label for a value its packages word differently,
take the wording most packages use, ties going to the national statistics
office's wording, without footnote markers or words that name the measure, and
keep each package's text in its rows. Where every wording names the measure
rather than the value, no package's text can be the label, and the maintainer
gives the value Chronicle's own wording: HMRC's salary sacrifice package words
`salary_sacrifice_threshold_position=all` "Employees using salary sacrifice to
make pension contributions" and "National Insurance contributions forgone
through salary sacrifice for pensions", and the register calls it "All threshold
positions". A register label is display text, not a source value, so such a
label invents no fact; the packages' texts stay in their rows and in
`package_dimension_value_labels`. The register is generated by
`scripts/build_dimension_value_register.py`, which holds the chosen labels;
add a chosen label there, rerun it, and commit both files. Its `--static-check`
mode compares the register with the package files without building them (every
value two packages' files name must be listed, every listed value must be named
by a package file, and no declaration may contradict the register), and
`tests/test_dimension_value_register.py` runs it in CI. The script without
`--static-check` builds every default-bundle package at its build year; with
`--check` it fails if the register differs from what those builds give.

Every fact also carries the publisher's name for its geography (chronicle#266),
taken from the record set's or the row's `geography_name`. `build-bundle`
reports an error for a fact below country level whose geography has no name:
Microcosm labels a sub-national tier from the fact and falls back to its own
catalog only for identifiers it already knows, and an identifier is not a name.
A country-level geography may stay unnamed, and no name is ever invented from
the code. Where two packages name one area differently — the IRS truncates
county names to twenty characters, and ONS writes "Yorkshire and The Humber"
where HMRC writes "the" — Chronicle's UK register gives one name where it
carries the identifier (chronicle#281), and the bundle warns about the areas it
does not carry yet.

### Measures that apply to some years

A measure may list `years`. A build at one of those years includes it; a build
at any other year compiles the record set without it, so that year's record
layout, and its hash, match a package without the measure. Table 1.4 uses this
for its partnership and S corporation legs, which SOI publishes separately from
TY2021 and combined in TY2020. It also uses it for farm net loss from TY2021:
in TY2020, SOI combines that line's classes from $500,000 up to avoid
disclosure.

The list must be non-empty and hold unique integers, and every `*_by_year` map
the measure declares (`column_by_year`, `expected_column_header_by_year`) must
cover exactly those years. A `years` entry with no map entry, or a map entry
outside `years`, refuses the build, so a new year added to the maps alone
cannot drop the measure without an error.

### Pinned artifacts and year labels

`artifact.artifact_year` pins the file. A package with `artifact_year: 2022`
reads the manifest's 2022 file at every `--year`, but each `{year}` and
`{filing_year}` in the package still renders from `--year`. So a pinned package
writes its labels as literals (`period: '2022'`, `record_set_id:
irs_soi.ty2022.…`, `vintage: tax_year_2022`, `legal_vintage: tax_year_2022`)
unless `--year` also changes what it reads, through `column_by_year`,
`sheet_name_by_year` or a `selected_rows` filter on `{year}`. Otherwise a
`--year 2023` build would stamp the 2022 file's facts as 2023 (chronicle#117).
A consumer that wants a value at another period declares that alignment
itself; Chronicle records the publisher's period.

The harness enforces the rule. For a build at year Y other than the artifact
year A, it compares what each record set selects at Y and at A: the artifact's
parser, sheet, archive member and rendered `selected_rows`, and the record
set's sheet, rows, columns, value scaling and guard cells. If a record set
selects the same cells at both years while any other rendered field differs
(period, record ids, `vintage`, `source_table`, `legal_vintage`, filters,
constraints or notes), then:

- the build refuses with `ArtifactYearRestampError`;
- `validate-package` reports `artifact_year_restamp`;
- a default `build-bundle` skips the package for that year and gives the reason
  under `skipped_sources`;
- an explicit `build-bundle --source` fails the bundle.

The check compiles record-set specs only and never parses the artifact.
Year-selecting pinned packages still build at other years and read that
year's column, sheet or rows. A year the file does not cover fails with its
own error, such as `No source artifact for year 2027` or a selected-row
mismatch.

That check compares one build with another, so it cannot see a literal label
that is simply the wrong year. `tests/test_chronicle_source_table_year.py`
covers that case for every pinned package whose `artifact.source_table` names
exactly one tax year ("…, Tax Year 2020"). The package must build at least
one fact at its artifact year, and every fact's `source_table` must name that
same year. Each tax-year fact must have that year as its period. Any
`tax_year_<year>` in its source vintage or legal vintage must name that year,
and it must be the only `ty<year>` token in the fact's record id and record
set id (both tokens are matched in lowercase). A title that names a range or
abbreviates a year ("tax year 2023-24") is not read as one tax year and is
not checked. State the table title as the publisher printed it, with its
year, so the test has something to check.

Agents may add new package directories and YAML specs. They should not modify
`chronicle.core`, `chronicle.database`, or `chronicle.suite` unless the package cannot be
expressed in the current contract and the failure is documented in the build
report or PR notes.

Agents can scaffold a new package before filling the table-specific fields:

```bash
uv run chronicle scaffold-package --source-id irs_soi --package-id soi-table-1-2 \
  --out packages/irs_soi/table_1_2 \
  --source-table "Publication 1304 Table 1.2" \
  --resource-directory data/irs_soi/table_1_2
```

`validate-package` is the first gate. It checks required YAML fields, artifact
manifest and year availability, duplicate row and measure identifiers, malformed
Excel columns, malformed guard specs, missing row constraints, and missing
evidence for exact concept alignments. `build-suite` remains the full gate
because it parses cells, resolves selectors, builds facts, and emits the SQLite
DB artifact.
For delimited full-row sources, selected-row criteria must match exactly one
parsed source row, and row-backed filters and constraints must be evidenced by
columns in that parsed row.

## Status Levels

Agents should move source packages through explicit statuses rather than claim
production readiness immediately:

| Status | Meaning |
|--------|---------|
| `inventory` | Source artifact is identified with publisher, URL/path, vintage, checksum, local path, optional R2 key, and notes. |
| `parsed` | The artifact is preserved as parsed source rows or source cells with provenance. |
| `selected` | `validate-package` passes, source regions cover parsed cells, and cell selectors resolve with endpoint guards. |
| `semantic_candidate` | Source-record specs interpret selected cells as aggregate facts. |
| `validated` | Facts, constraints, lineage, provenance, dense-range guards, and concept checks pass. |
| `production` | A human reviewed the source family and accepted the semantics. |

## Required Gates

Before a source package can leave `semantic_candidate`, the build summary should
show zero validation errors for source cells, source records, targets, DB build,
and concept alignments. It should also report complete lineage coverage unless
the package has an explicit documented exception.

Exact source-to-canonical concept alignments require evidence notes or an
evidence URL. When the canonical concept is an Axiom ID, the package should run
the suite with `--axiom-cli` and `--axiom-root` once the corresponding Axiom
concept exists. For agent-populated packages that are ready for review, run the
same command with `--require-axiom-validation` so unresolved or unchecked
canonical concepts fail `agent_acceptance.json`.

## Review Checklist

Reviewers should inspect `reports/build_summary.json` first, then only drill
into the stage report that failed. A valid source package should make it easy to
answer these questions:

- Which source artifact was parsed, and what exact vintage/checksum backed it?
- How many rows/cells were preserved, and were any source-row or source-cell
  keys duplicated?
- Which rectangular source regions were selected, and how many cells did they cover?
- Did every source-record selector resolve to the expected cell, endpoint guard,
  and dense range label guard where applicable?
- Did every aggregate fact have provenance, dimensions, unit, aggregation, and
  source-cell or source-row lineage?
- Are constraints first-class, queryable, and simulator-neutral?
- Are exact concept alignments evidence-bearing and externally validated where
  possible?
