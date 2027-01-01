# PolicyEngine Chronicle

PolicyEngine Chronicle is the source-backed fact store for PolicyEngine,
Microcosm, and Thesis. New consumers should use the `policyengine_chronicle`
import path and the `chronicle` console command.

Chronicle is PolicyEngine's source-data foundation for social simulation. It
captures source publications, preserves provenance, and represents published
values as structured, queryable facts.

Chronicle may normalize structure: parse files, type values, declare units and
scales, assign geography and period identifiers, preserve lineage back to
source artifacts, and publish source-backed facts. Chronicle does not own
selection or measurement contracts, reconcile inconsistent sources, impute
missing data, store raw survey microdata, or execute simulator-specific calibration.

Microcosm consumes Chronicle facts, owns the contracts that select and bind
them, applies declared period alignment, and runs calibration. Thesis can
consume the same facts as official observations.

## Purpose

This repository provides:

- **Sources**: Source file references, retrieval metadata, manifests, checksums,
  and provenance.
- **Facts**: Source-backed claims represented with typed values, units,
  geography, period, source table, and lineage. Projections in admitted
  records (CBO baselines, BFP outlooks, SSA trustees tables) are facts typed
  `assertion: source_projection`; measured outcomes are the default
  `assertion: observation`. Every fact also carries a required, closed
  `provenance_class` measurement basis; survey aggregates additionally name
  their `survey_instrument`.
- **Normalization**: Low-assumption representation changes such as unit/scale
  conversion and source-published total/share arithmetic.
- **Consumer artifacts**: Versioned, reproducible bundles of consumer-contract
  fact rows plus manifest hashes (`chronicle build-consumer-artifact`).
- **Jurisdiction loaders**: Source-specific ETL that emits the shared Chronicle
  schema.

Chronicle facts are not PolicyEngine's assertion that a source claim is ultimately true.
They are source-backed claims with provenance.

## Boundary

The load-bearing rule:

> Chronicle may re-express a published value, but may not select it for a
> consumer or transform it in ways that change its meaning.

The store is facts-only, and the line is who asserted the value. A value in a
record Chronicle admits is a fact, including a publisher's own projections;
the next paragraph says which records are admitted and which questions are
open.
Everything PolicyEngine computes (aged, uprated, forecast, or reconciled
levels) is a downstream build artifact and never enters the store; Microcosm
owns aging as a named, versioned model over Chronicle growth-factor facts. A
fact's `period` is the period its value refers to. Consumers must enforce any
contract that aligns it to another period (see
[`docs/adr-chronicle-facts-only.md`](docs/adr-chronicle-facts-only.md)).

Chronicle admits only government-produced records. A fact's publisher must be
part of a national or subnational government (whether a supranational one
counts is an open question): a legislature or one of its offices, a ministry
or department and its agencies, a statistics office, or a public body set up
to publish official figures. Records that trade associations, charities,
think tanks, universities, firms, and non-government aggregators publish
under their own name are not admitted as Chronicle facts; a government
record that such a body hosts is an open question.
Comparisons of PolicyEngine estimates against outside scores live in the
separate [scorecard](https://github.com/PolicyEngine/policyengine-scorecard).
[`docs/source-publishers.yaml`](docs/source-publishers.yaml) names the
publisher of every source folder. The ADR's 2026-10-21 amendment lists the
questions awaiting a ruling, with their proposed treatment: edge-case
publishers, a government's estimates of the effect of a tax provision or a
policy change, commissioned work, and government records on third-party
hosts. Six existing non-government folders (`centax`, `ici`,
`isc`, `kff`, `tpa`, `ucl`) stay until their migration is ruled on.

| Layer | Owns | Examples |
|-------|------|----------|
| Chronicle Sources | Source artifacts and provenance | URLs, checksums, source files, parsed tables/cells |
| Chronicle Facts | Structured source claims | SOI cells, ACS estimates, CPI values, CBO-published projections |
| Chronicle Normalization | Representation changes | Unit scales, typed values, geography/date identifiers |
| Microcosm Target Contracts | Selection, measurement bindings, and active subset | Period alignment, support-aware activation, solver inputs, diagnostics |

The storage split is documented in
[`docs/storage-architecture.md`](docs/storage-architecture.md): `ledger-raw`
stores immutable source bytes, `ledger-derived` stores reproducible build
artifacts, and each build's SQLite `ledger.db` is the queryable relational
artifact. There is no hosted relational mirror
([`docs/supabase-mirror-retirement.md`](docs/supabase-mirror-retirement.md)).

## Repository Model

Chronicle is global at the schema, validation, database, and build-harness layer.
Jurisdiction packages are modular source packages that emit the same Chronicle
objects.

```text
Planned GitHub repositories after the rename:
  PolicyEngine/chronicle # Core schema, validation, harness, DB schema
  PolicyEngine/ledger-us   # US source parsers/specs; emits Chronicle records
  PolicyEngine/chronicle-uk   # UK source parsers/specs; emits Chronicle records

Python distributions:
  policyengine-chronicle
  policyengine-ledger-us
  policyengine-chronicle-uk

Python imports:
  policyengine_chronicle # New public API
  policyengine_chronicle_us
  policyengine_chronicle_uk
```

The current in-repo US package is a prototype while the core schema is still
moving. Until the GitHub repository rename lands, clone this repository into a
local `chronicle` directory. Once the Chronicle contract stabilizes, US and UK source
packages should move to `ledger-us` and `chronicle-uk`. They must not fork
`AggregateConstraint`, source-row/source-cell lineage, stable keys, validation,
or the relational DB schema.

## Structure

```text
chronicle/
├── policyengine_chronicle/       # Public Chronicle namespace
│   ├── sources/             # Source lineage helpers
│   ├── facts/               # Source-backed facts
│   ├── normalization/       # Low-assumption representation helpers
│   ├── targets/             # Target source coverage (US poverty/nonfiler)
│   ├── jurisdictions/       # Temporary in-repo jurisdiction source prototypes
├── db/                      # Source-artifact store and packaged source files
│   ├── schema.py            # SQLModel: SourceArtifact, SourceTable, SourceRow
│   └── data/                # Publisher files that source packages read
├── data/                    # Cached data files
└── docs/                    # Architecture and source documentation
```

New code should prefer `policyengine_chronicle` for source-backed fact
consumers. Existing in-repo implementation code may continue using
legacy implementation modules while the namespace migration is completed.
Solver execution and calibrated dataset construction belong in Microcosm.

## Quick Start

### 1. Install

Chronicle is not published on PyPI. Clone this repository into a
Chronicle-named directory and install it with its development extras:

```bash
git clone <current repository URL> chronicle
cd chronicle
uv sync --all-extras
```

### 2. Validate Fixture Facts

The standalone Chronicle fact harness validates JSONL aggregate facts and emits a
JSON report with fact counts, QA counts, warnings, and validation errors:

```bash
uv run chronicle validate-facts --fixture
```

The examples below write into a run directory made with `mktemp -d`, never a
fixed shared path such as `/tmp/chronicle-suite`. `--replace` deletes the
output directory before it writes, so runs that share an output path delete
each other's output. Inside your own run directory, `--replace` clears only
your earlier output. A block that starts with `RUN_DIR="$(mktemp -d)"` starts a
new run. A block that reads an earlier step's output reuses that step's
`$RUN_DIR`, so run it in the same shell or set `RUN_DIR` to that directory
again.

To build a tiny source-backed fixture from the packaged IRS SOI Table 1.1
workbook and validate it:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-fixture-facts soi-table-1-1 --year 2023 --output "$RUN_DIR/chronicle-soi-facts.jsonl"
uv run chronicle validate-facts --input "$RUN_DIR/chronicle-soi-facts.jsonl"
```

To preserve the whole used range of that workbook as source-cell records before
semantic fact construction:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-source-cells soi-table-1-1 --year 2023 --output "$RUN_DIR/chronicle-soi-cells.jsonl"
uv run chronicle validate-source-cells --input "$RUN_DIR/chronicle-soi-cells.jsonl"
```

Delimited source packages should preserve the whole file as row records before
selecting facts. For example, the BEA NIPA flat file pilot parses all source
rows, then emits two selected pension contribution facts:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-source-rows bea-nipa-pension-contributions --year 2022 --output "$RUN_DIR/chronicle-bea-rows.jsonl"
uv run chronicle validate-source-rows --input "$RUN_DIR/chronicle-bea-rows.jsonl"
```

ZIP archives with rectangular publisher files use the same row-first contract.
The CMS Marketplace OEP state-level package preserves the raw CMS ZIP, parses
its CSV member into source rows/cells, and emits state-level enrollment and
APTC facts:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle validate-package cms-aca-oep-state-level --year 2024
uv run chronicle build-suite cms-aca-oep-state-level --year 2024 --out "$RUN_DIR/chronicle-cms-aca-oep-2024" --replace
```

To build a relational Chronicle DB artifact with aggregate facts, first-class
constraints, source-cell lineage, and source-row lineage when available:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-db --fixture --db "$RUN_DIR/ledger-fixture.db" --replace
```

This writes queryable Chronicle-owned tables such as `source_rows`,
`source_columns`, `source_row_values`, `source_cells`, `aggregate_facts`,
`aggregate_constraints`, `concept_alignments`, `fact_source_cells`, and
`fact_source_rows`. The DB is a deterministic build artifact from source
manifests, parsers, and checked-in specs; a hosted copy, if one is ever
reintroduced, should mirror this schema rather than become the unreproducible
origin of source-backed facts.

With the same Chronicle version and Python and SQLite builds, identical inputs
write a byte-identical `ledger.db`. You can then compare a rebuilt suite's
`ledger.db`, `datapackage.json` and `ro-crate-metadata.json` with the published
files by sha256.
Another version of Chronicle can write the rows in `ledger.db` in a different
order, so the same inputs can give a different sha256. (The SQLite file header
records the library version that wrote it.) Writing
`ledger.db` never reads the clock:
`ledger_builds.created_at` is taken from
[`SOURCE_DATE_EPOCH`](https://reproducible-builds.org/specs/source-date-epoch/)
(Unix seconds) when it is set and is the Unix epoch otherwise, and a malformed
value fails the build before any output is touched. To reproduce a build
stamped with another time, set `SOURCE_DATE_EPOCH` to its `created_at` in Unix
seconds. Reports record absolute output paths, so compare rebuilds made at the
same `--out` path.

To run the source-package build suite agents should target, build the source
rows/cells, source-region spec, selector report, aggregate facts, DB artifact,
and JSON reports into one output directory:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-suite soi-table-1-1 --year 2023 --out "$RUN_DIR/chronicle-suite" --replace
```

The same command accepts a declarative package directory. This is the preferred
agent authoring surface:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-suite packages/irs_soi/table_1_1 --year 2023 --out "$RUN_DIR/chronicle-suite" --replace
```

The same build-suite path also supports the SOI Table 1.4 wage pilot:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-suite soi-table-1-4 --year 2023 --out "$RUN_DIR/chronicle-suite-1-4" --replace
uv run chronicle build-suite packages/irs_soi/table_1_4 --year 2023 --out "$RUN_DIR/chronicle-suite-1-4" --replace
```

[IRS SOI Table 3.4](docs/data-sources/irs-soi-table-3-4.md) groups returns
by their highest marginal rate. Tax years 2023 and 2022 are available:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-suite soi-table-3-4 --year 2023 --out "$RUN_DIR/chronicle-suite-3-4" --replace
```

The first UK source packages use the OBR March 2026 EFO receipts and
expenditure workbooks and emit 2025-26 fiscal-year aggregate facts:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle validate-package obr-efo-receipts-march-2026 --year 2025
uv run chronicle build-suite obr-efo-receipts-march-2026 --year 2025 --out "$RUN_DIR/chronicle-obr-efo-receipts-2025" --replace
uv run chronicle validate-package obr-efo-expenditure-march-2026 --year 2025
uv run chronicle build-suite obr-efo-expenditure-march-2026 --year 2025 --out "$RUN_DIR/chronicle-obr-efo-expenditure-2025" --replace
uv run chronicle validate-package slc-student-support-england-2025 --year 2025
uv run chronicle build-suite slc-student-support-england-2025 --year 2025 --out "$RUN_DIR/chronicle-slc-student-support-england-2025" --replace
```

The first ZIP-backed PE migration package is the CMS Marketplace OEP
state-level public-use release:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle validate-package cms-aca-oep-state-level --year 2024
uv run chronicle build-suite cms-aca-oep-state-level --year 2024 --out "$RUN_DIR/chronicle-cms-aca-oep-2024" --replace
```

This writes:

```text
<output-dir>/
  datapackage.json
  ro-crate-metadata.json
  source_rows.jsonl
  source_cells.jsonl
  source_regions.jsonl
  facts.jsonl
  consumer_facts.jsonl
  ledger.db
  reports/
    source_rows.json
    source_cells.json
    source_regions.json
    selectors.json
    source_records.json
    facts.json
    consumer_facts.json
    concept_alignments.json
    database.json
    agent_acceptance.json
    build_summary.json
```

Agent-authored source packages should be judged by these reports. They should
add or update source manifests, parsers, selector specs, and source-record
specs; they should not hand-edit DB artifacts or core schemas.
The quick gate is `reports/agent_acceptance.json`, which checks raw R2 links,
full-document parsing, fact provenance, source-cell/source-row lineage,
expected first-class constraints, row-backed filter/constraint evidence,
concept alignment evidence, Axiom concept validation status, and stage-report
validity.

To build the downstream integration artifact Microcosm can inspect, merge
available source-package suites for a year into one bundle. Give each run its
own output directory: `--replace` deletes the directory first, so runs that
share an `--out` path delete each other's output.

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-bundle --year 2023 --out "$RUN_DIR/ledger-us-2023" --slim
```

This writes a root `consumer_facts.jsonl`, `source_packages.json`,
`coverage.json`, and `reports/build_bundle.json`. Source-specific suite outputs
remain nested under `sources/<source-package>/`. `--slim` deletes each suite's
`source_rows.jsonl`, `source_cells.jsonl`, `facts.jsonl` and `ledger.db` as soon
as that suite finishes and lists them in `reports/pruned_intermediates.json`.
Slim changes no file the bundle keeps: the merged and per-suite
`consumer_facts.jsonl`, `coverage.json`, `source_packages.json` and every
report match a full build's byte for byte, so `source_packages.json` and each
suite's `datapackage.json` still name the deleted files. Without `--slim`, the 2023 default bundle keeps tens of GB of
them: each BEA NIPA suite writes a 496 MB `source_rows.jsonl` and a 1 GB
`ledger.db` for under 100 KB of consumer facts. Leave `--slim` off only to
inspect those files, or build the one package with `build-suite`. The bundle coverage report
includes counts by source, geography, entity, period, observed measure, and
concept plus duplicate `aggregate_fact_key` and `semantic_fact_key` diagnostics.
The row-level downstream contract is `consumer_facts.jsonl`; the other bundle
files are diagnostic reports for gating and review. Consumer-contract rows must
carry canonical constraints explicitly in `universe_constraints`; source-layout
`dimensions` are metadata and are not target constraints. Rows also carry
Chronicle-owned labels for every dimension and dimension value
(`dimension_labels`, `dimension_value_labels`, `layout.groupby_dimension_label`;
chronicle#261), which Microcosm's calibration hierarchy displays. Every package
must label all of them, and `build-bundle` reports a gap as an error
(chronicle#265). One dimension value carries one label (chronicle#376): a value
two or more packages emit takes the label in
`chronicle/dimension_values/canonical_labels.json` at every build year, and the
package's own wording, where it differs, rides in
`package_dimension_value_labels` (the package's text, which is not checked
against the publisher's file and is often Chronicle's). A value labelled two ways is an error, never
a warning: `validate-package` and `build-suite` refuse one a package's rows label
two ways, and `build-bundle` also refuses one two packages label differently.
See `docs/agent-source-package-harness.md` for where labels come from.

For the UK source-package feed, build the curated UK suite and then a facts-only
consumer artifact:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-bundle --suite uk --out "$RUN_DIR/chronicle-uk" --slim
uv run chronicle build-consumer-artifact --facts "$RUN_DIR/chronicle-uk" --out "$RUN_DIR/chronicle-uk-artifact"
```

The command writes a `policyengine_ledger.consumer_artifact.v2` artifact containing
only `consumer_facts.jsonl` and `manifest.json`. Version 2 is incompatible with the
retired v1 profile-bearing contract: loaders reject v1 manifests so downstreams must
adopt the facts-only surface explicitly.

`--year` is inert for `--suite uk` because the UK packages are year-pinned.
The US off-year bundle behavior is unchanged and out of scope here.

The New Zealand feed builds the same way from the curated NZ suite:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-bundle --suite nz --out "$RUN_DIR/chronicle-nz" --slim
uv run chronicle build-consumer-artifact --facts "$RUN_DIR/chronicle-nz" --out "$RUN_DIR/chronicle-nz-artifact"
```

`NZ_BUNDLE_SOURCES` in `chronicle/bundle.py` lists every package under
`packages/ird`, `packages/mbie`, `packages/msd`, `packages/stats_nz` and
`packages/treasury`, including the national, regional-council and
area-outside-region (`rc_99`) Census 2023 place-summary packages; a test
fails if an alias under those directories is added or dropped without
updating it. `--year` is inert for
`--suite nz` too: every NZ package pins its `artifact_year` and uses
year-independent declarations, so one build at any `--year` emits its facts with
the publisher's own calendar, tax, fiscal-year or monthly period. `--suite`
cannot be combined with `--source`.

The Belgian feed builds from the curated BE suite:

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-bundle --suite be --out "$RUN_DIR/chronicle-be" --slim
uv run chronicle build-consumer-artifact --facts "$RUN_DIR/chronicle-be" --out "$RUN_DIR/chronicle-be-artifact"
```

`BE_BUNDLE_SOURCES` in `chronicle/bundle.py` lists every package under the
Belgian publisher directories (`packages/bfp`, `fpb`, `nbb`, `onem_rva`, `onss`,
`opgroeien`, `ostbelgien`, `rsz`, `sfpd`, `spf_finances` and `statbel`) and the
Eurostat packages that cover Belgium. Eurostat publishes for every member
state, so a Eurostat package joins only when one of its rows reports for
Belgium or a Belgian NUTS region, or it reads a euro exchange-rate series
(`ert_bil_eur_*`). The drift guard fails when someone adds or drops an alias
under those directories, or a Eurostat package that covers Belgium, without
updating the suite. A test also sweeps every package for a Belgian country or
NUTS geography or the commune level, so a package under a new publisher
directory that reports for Belgium, a Belgian region or a commune fails it
unless the test names that package out. The sweep cannot see a package scoped
only by a `statistical_scope` id, as Ostbelgien's is. The test names out one
package, the JRC EUROMOD-BE comparison statistics, while decision d1822 is
open. Four multi-country Eurostat members also carry German and French rows,
which consumers select out. `--year` is inert for `--suite be`: every member
pins its `artifact_year` and uses year-independent declarations.

Builds without an Axiom CLI still pass when the source package is otherwise
valid, but `agent_acceptance.json` warns with
`concept_alignment_validation_skipped`. For strict agent review, require every
canonical concept to resolve through Axiom. Set `--axiom-root` to the absolute
path of your `rulespec-us` checkout.

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-suite packages/irs_soi/table_1_1 \
  --year 2023 \
  --out "$RUN_DIR/chronicle-suite" \
  --replace \
  --axiom-cli axiom \
  --axiom-root /path/to/rulespec-us \
  --require-axiom-validation
```

For the faster authoring loop before running the full build suite, validate a
package directory directly:

```bash
uv run chronicle validate-package packages/irs_soi/table_1_1 --year 2023
```

To start a new package from the constrained YAML template:

```bash
uv run chronicle scaffold-package --source-id irs_soi --package-id soi-table-1-2 \
  --out packages/irs_soi/table_1_2 \
  --source-table "Publication 1304 Table 1.2" \
  --resource-directory data/irs_soi/table_1_2
```

Raw source artifacts should be content-addressed and checksum-locked before a
package spec depends on them. Tiny fixtures can stay in Git, but production raw
files should live in private Cloudflare R2 buckets, with `manifest.yaml` and
each build's `ledger.db` carrying the queryable provenance.

The buckets live on the PolicyEngine Cloudflare account, which `wrangler.toml`
pins via `account_id`, so a plain `wrangler login` as any account member is the
only authentication step — no `CLOUDFLARE_ACCOUNT_ID` environment variable
needed, even when your Cloudflare user belongs to several accounts:

```bash
# One-time per machine (opens a browser consent page):
bunx wrangler login

# One-time per account (already done for the PolicyEngine account):
uv run chronicle bootstrap-r2 --raw-bucket ledger-raw --derived-bucket ledger-derived

# Fetch/register a source artifact, write db/data/.../manifest.yaml, and upload
# the exact bytes to R2 when Wrangler is authenticated:
uv run chronicle fetch-artifact \
  --url https://www.irs.gov/pub/irs-soi/23in12ms.xls \
  --source-id irs_soi \
  --package-id soi-table-1-2 \
  --year 2023 \
  --out-dir db/data/irs_soi/table_1_2 \
  --source-page https://www.irs.gov/statistics/soi-tax-stats-individual-income-tax-returns-complete-report-publication-1304-basic-tables-part-1 \
  --table "Publication 1304 Table 1.2" \
  --upload-r2
```

If the publisher changes the bytes or you change the year's filename,
`fetch-artifact` stops before replacing or uploading the file. Review the
checksums and use `--new-version` to replace that year's entry intentionally.
If another entry in the folder needs the old bytes, choose a different
`--filename` too.

```bash
# Audit local manifests and checksums:
uv run chronicle inventory-artifacts --root db/data

# Upload local artifacts declared in matching manifests to ledger-raw and write
# storage.r2 metadata back into the manifests:
uv run chronicle publish-raw --root db/data
# Entries marked `storage.local: false` keep their bytes in R2 only (never
# committed). Both commands above accept them without a local copy, check them
# when one is present, and leave the R2 object to verify-raw.

# Read back declared R2 objects and verify canonical keys, SHA-256 and size:
uv run chronicle verify-raw --root db/data --manifest 'manifest*.yaml'
```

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

`verify-raw` streams each declared object with
`wrangler r2 object get <bucket>/<key> --remote --pipe`. It leaves manifests,
local artifacts, and remote objects unchanged. Canonical keys use the same
country-aware routing as `publish-raw` and the manifest's pinned SHA-256;
available local files are also checked against the remote bytes. The JSON
report records expected, remote, and optional local digests and byte lengths.

Each entry reports `verified`, `key_mismatch`, `digest_mismatch`,
`size_mismatch`, `missing_remote`, `no_r2_location`, `fetch_error`, or
`invalid_manifest`. Wrong keys are rejected before fetching; size mismatches
take precedence over digest mismatches, so truncation reports `size_mismatch`.
Explicit missing-object diagnostics report `missing_remote`; other command
failures report `fetch_error`. Missing or malformed required metadata reports
`invalid_manifest`.

The command exits 0 only when every entry is `verified` and there are no
manifest-level errors or unacknowledged skips. Entries without an R2 location
are counted separately as `no_r2_location_count` and fail the audit. An empty
directory succeeds with zero counts.

It accepts `--manifest`, `--source-id`, `--package-id`, `--r2-prefix`, and
`--wrangler-command` like `publish-raw`. `--r2-bucket` defaults to `ledger-raw`
and supplies a fallback for locations without a bucket; an explicitly declared
bucket is read as recorded.

To coordinate broad PE source migration without jumping straight to semantic
target construction, generate an agent batch plan from the PE manifest:

```bash
uv run chronicle plan-pe-sources \
  --manifest docs/pe-us-source-manifest.csv \
  --out docs/pe-us-source-agent-plan.json \
  --markdown docs/pe-us-source-agent-plan.md
```

The plan marks existing source packages, primary-source lookup work,
fetch/register work, source-cell scaffolds, and repair items. Fetch hints
include `--upload-r2`; semantic target work still requires a package to pass
`build-suite`. Aggregators such as FRED stay in the migration plan only as
publisher-source lookup clues; they should not become canonical Chronicle source
artifacts or target provenance.

R2 owns the immutable bytes. Chronicle manifests and the `ledger.db` artifact own
metadata such as source URL, checksum, size, vintage, extraction date, and R2
key. Source-package parsers still read deterministic local/package resources,
so builds remain reproducible without making hosted storage the source of
schema truth.

To load the deterministic SQLite artifact into another store, export each
relational table to JSONL plus a checksummed manifest. This step and the next
read the SOI Table 1.1 `build-suite` output, so they reuse that run's
`$RUN_DIR`:

```bash
uv run chronicle export-db-tables --db "$RUN_DIR/chronicle-suite/ledger.db" --out "$RUN_DIR/chronicle-mirror" --replace
```

To publish the deterministic build outputs to the `ledger-derived` R2 bucket:

```bash
uv run chronicle publish-derived \
  --dir "$RUN_DIR/chronicle-suite" \
  --source-id irs_soi \
  --package-id soi-table-1-1 \
  --year 2023 \
  --build-artifacts-out "$RUN_DIR/chronicle-build-artifacts.jsonl"
```

Raw government spreadsheets are stored as artifact metadata plus one row per
parsed cell, not one tidy table per sheet. Chronicle does not host raw survey
microdata tables. There is no hosted load step: the Supabase mirror loader was
retired (see `docs/supabase-mirror-retirement.md`).

Chronicle facts keep source concepts and canonical concepts separately. For example,
the SOI Table 1.1 adjusted gross income column is preserved as
`irs_soi.adjusted_gross_income`, while the canonical concept is
`us:statutes/26/62#adjusted_gross_income` with an `exact` alignment assertion.
The SOI Table 1.4 wage amount column is preserved as `irs_soi.total_wages`,
while the canonical concept is `us:statutes/26/62#input.wages` with a
`broad_match` assertion because Axiom currently treats wages as an inferred
input under IRC section 62 rather than an exact statutory term.
This lets Chronicle share vocabulary with Axiom legal terms without importing Axiom
runtime code.

To validate source-to-canonical concept alignments outside the full suite,
use the [Axiom Rules Engine CLI](docs/schemas/concept-alignment-report.md#axiom-rules-engine-cli).
Pass the absolute path to the real `rulespec-us` directory as `--axiom-root`.

```bash
RUN_DIR="$(mktemp -d)"
uv run chronicle build-fixture-facts soi-table-1-1 --year 2023 --output "$RUN_DIR/chronicle-soi-facts.jsonl"
uv run chronicle validate-concept-alignments --input "$RUN_DIR/chronicle-soi-facts.jsonl" \
  --axiom-cli axiom \
  --axiom-root /path/to/rulespec-us
```

The command emits JSON with the alignments checked, validation errors, and
warnings. If the Axiom CLI is omitted, Chronicle still reports alignment metadata and
warns that external concept validation was skipped. `build-suite` accepts the
same `--axiom-cli` and `--axiom-root` flags, plus
`--require-axiom-validation` when skipped concept checks should fail agent
acceptance.

## Retired legacy target tables

Chronicle used to load hand-written ETLs into a local SQLite `targets` /
`strata` / `stratum_constraints` schema (`chronicle load`, `chronicle stats`,
`chronicle query`) and to read a Supabase copy through
`policyengine_chronicle.targets.query_targets`. No live consumer read those
tables, and most of their values did not trace to publisher bytes, so they were
retired.
Source-backed facts reach consumers through source packages, the bundle and
the consumer-fact export. Microcosm owns the contracts that select them, the
active support-aware subset, and calibrated solver execution. See
[`docs/us-legacy-etl-cleanup.md`](docs/us-legacy-etl-cleanup.md) for what each
retired loader held and which package publishes it now.

## Identifier Epochs

Fact identity migrates by epoch, never in place. `chronicle/epoch.py` is the
single registry of frozen Ledger-era hash domains and schema ids
(`ledger.aggregate_fact.v2`, `ledger.consumer_fact.v1`, ...) and their
Chronicle-era successors (`chronicle.aggregate_fact.v3`,
`chronicle.consumer_fact.v2`, ...). A successor key hashes the same canonical
payload as its Ledger key; only the prefix differs.

- **Readers accept both epochs.** Every validator, key verifier, bundle loader,
  and relational reader accepts either form on each identifier independently,
  so mixed-epoch inputs load. Anything outside both forms is rejected with an
  error naming both.
- **Emitters stay Ledger-named.** `EMIT_EPOCH` is the one default a later,
  consumer-gated cutover flips. Package scaffolds, relational builds, and
  consumer artifacts emit Ledger identifiers today.
- **The row contract moves on its own.** Each contract in
  `CONSUMER_FACT_ROW_CONTRACTS` adds to the one before it, so a row restamped
  with a later id stays valid: `chronicle.consumer_fact.v2` (chronicle#261) is
  the frozen v1 row plus optional dimension and value labels,
  `chronicle.consumer_fact.v3` (chronicle#266) is v2 plus the publisher's name
  for the fact's geography, `chronicle.consumer_fact.v4` (chronicle#281) is v3
  with one name per UK geography identifier and the publisher's text in an
  optional `geography.publisher_name`, and `chronicle.consumer_fact.v5`
  (chronicle#376) is v4 with one label per dimension value and the package's
  own wording in an optional `package_dimension_value_labels`. Rows are
  emitted as v5 with Ledger-named keys, and each row validates against the
  schema of the contract it names. Only v1 and v2 name a naming epoch: the
  epoch table renames identifiers, it does not version the row.
- **Artifacts canonicalize on emit.** The consumer artifact pins the sha256 of
  the v5 consumer-fact schema, so `build_consumer_artifact` rewrites every row
  it read to Ledger-named keys and the v5 contract before writing it; an
  artifact built from mixed-epoch rows is byte-identical to one built from the
  same rows written Ledger-named. Loads accept an artifact pinned to any
  packaged schema whose rows use that contract. Asking an artifact boundary to
  emit Chronicle-named keys is refused until the consumer-gated key cutover,
  and the refusal happens before any existing output is touched.

## Chronicle Facts And Microcosm Targets

Source facts should be structurally normalized before Microcosm considers them
as calibration target candidates.
Normalization is about representation, not modeling: units, scales, typed
values, geography IDs, period IDs, and same-source arithmetic where the source
publishes the total/share relationship.

Inflation, cross-source reconciliation, and support-aware activation belong in
Microcosm unless the source itself publishes the adjusted or projected series.
Microcosm contracts declare which source-backed rows and measurement bindings a
build may activate.

```python
from policyengine_chronicle.facts import SourceFact
from policyengine_chronicle.normalization import convert_units

fact = SourceFact(
    name="snap_households",
    value=22_323,
    period=2023,
    unit="thousands",
    source="usda_snap",
    jurisdiction="us",
)

normalized_fact = convert_units(fact, 1000, "count")
```

## Current Coverage

### Aggregate facts

| Source | Coverage | Description |
|--------|----------|-------------|
| IRS SOI | National, state, AGI brackets | Tax return aggregates |
| Census | Demographics, poverty, districts, [income by source](docs/data-sources/census-pinc08.md) | Population statistics |
| [Census ACS household income by type](docs/data-sources/census-acs1-income-types.md) | US and states, 2024 | Household counts and aggregate dollars for seven income types |
| [Census ACS owner costs](docs/data-sources/census-acs1-owner-costs.md) | US and states, 2024 | Tenure, loans, property taxes, insurance and association fees |
| [Census ACS utilities and heating](docs/data-sources/census-acs1-utilities-heating.md) | US and states, 2024 | Main heating fuel by tenure and utility charges by cost band |
| BLS | Labor market and price data | Employment and index series |
| CBO | Federal projections | Budget and economic projections |
| SSA/SSI | National and state programs | Social Security data |
| SNAP | State-level | Food assistance |
| CMS | Medicaid and ACA enrollment | Health coverage |
| HMRC/ONS/OBR | UK tax, population, projections | UK official statistics |

## Boundaries

- **Chronicle** owns government-statistics release artifacts, provenance, source
  facts, and aggregate facts.
- **Microcosm** owns selection and measurement contracts, support-aware target
  activation, period alignment, raw microdata access, simulation interfaces,
  entity modeling, weights, diagnostics, and calibration execution.
- **Jurisdiction source packages** such as `ledger-us` and `chronicle-uk` own
  source-specific parsers and specs that emit shared Chronicle records.
- **Jurisdiction simulation packages** own simulation-specific variable
  mappings and target recipes.
- **PolicyEngine** owns policy-facing tools and analysis workflows.

## Related Repositories

- [microcosm](https://github.com/PolicyEngine/microcosm) - Simulation data builds,
  target selection, and calibration execution.
- [thesis](https://github.com/PolicyEngine/thesis) - Public-facing official
  observations and analysis surfaces backed by Chronicle facts.

## Bitcoin checkpoints for the witnessed journal

The `codex/thesis-ledger-facts` branch's witnessed release manifests are
additionally anchored through OpenTimestamps. Trusted automation pushes
proof-only commits to `main`, where the mutable `ots/<stem>.json.ots` proofs
live, while the immutable manifests and journal remain on the journal
branch. Each proof binds a manifest's exact bytes into Bitcoin, giving the
journal state it commits to an external anteriority bound. See
[`ots/README.md`](ots/README.md) for the limits, cross-branch verification
command, and publication design.

## License

Code in this repository is released under the [MIT License](LICENSE). Original text and figures are released under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) with attribution to PolicyEngine. Third-party data and materials keep their own terms.
