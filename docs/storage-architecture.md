# Chronicle Storage Architecture

This note is the canonical storage plan for Chronicle while the source-package
harness stabilizes. The detailed agent workflow remains in
`docs/agent-source-package-harness.md`; this document only defines where each
class of Chronicle data belongs.

## Decision Summary

Chronicle stores data in two R2 buckets and one relational build artifact.

The raw archive is the immutable source-byte store. It holds exact publisher
artifacts as fetched: workbooks, CSVs, PDFs, ZIPs, HTML snapshots, and similar
government-statistics release files. Raw objects are
content-addressed by checksum and should never be overwritten in place.

The derived archive is the reproducible artifact store. It holds build outputs
that Chronicle can regenerate from raw bytes, package specs, parser code, and build
configuration. Examples include parsed-cell or parsed-row Parquet/JSONL files,
source record outputs, `chronicle.db`, per-table JSONL exports, QA reports, Data
Package metadata, and RO-Crate metadata.

Both bucket names are configuration, not constants. The raw archive is
`$CHRONICLE_R2_RAW_BUCKET` and the derived archive is
`$CHRONICLE_R2_DERIVED_BUCKET`; the shipped defaults are still the ledger-era
`ledger-raw` and `ledger-derived`. [Bucket Cutover](#bucket-cutover) records how
those defaults move to `chronicle-raw` and `chronicle-derived` and why the
ledger-era buckets are preserved read-only rather than retired.

`chronicle.db` is the queryable relational artifact for a build. It holds the rows
that applications, agents, and downstream systems search and join: source
artifacts, source rows/cells, source records, aggregate facts, aggregate
constraints, concept alignments, lineage edges, build metadata, and raw objects'
R2 locations. `build-suite` writes it, `publish-derived` can store it in
the derived archive, and `export-db-tables` writes its tables to JSONL for loading
into other stores.

The deterministic local build remains the authority for source-backed facts.
There is no hosted relational mirror. chronicle#351 retired the Supabase mirror
because its default schema did not exist in the configured project and nothing
read the copy it once loaded, both checked on 2026-10-12; see
`docs/supabase-mirror-retirement.md`.

## Ownership Matrix

| Data class | Git/local package | Raw R2 | Derived R2 | SQLite `chronicle.db` |
|------------|-------------------|--------|------------|-----------------------|
| Source package specs | Authoritative YAML and parser code | No | Optional packaged snapshot | No |
| Raw publisher files | Tiny fixtures only | Authoritative bytes | No | Metadata plus R2 pointer |
| Source manifests | Authoritative checked metadata | No | Optional snapshot | Metadata loaded into tables |
| Parsed source rows/cells | Generated local output | No | Snapshot artifact | Queryable table |
| Source records/facts | Generated local output | No | Snapshot artifact | Queryable table |
| Aggregate constraints | Generated local output | No | Snapshot artifact | Queryable table |
| Build reports and QA | Generated local output | No | Snapshot artifact | Build summary rows |
| Per-table JSONL exports | Generated local output | No | Snapshot artifact | Export source |
| Microcosm active targets | No | No | No | No |

Microcosm active targets are adapter output outside Chronicle core.

## Object Key Conventions

New UK and New Zealand source artifacts use country-organized,
content-addressed keys:

```text
raw/{country}/{source_id}/{package_id}/{year}/{sha256}/{filename}
```

For example, an IRD artifact uses:

```text
raw/nz/ird/ird-working-for-families-statistics-sept-2025/2024/{sha256}/working-for-families-statistics---sept-2025.xlsx
```

The implemented country segments are `nz` and `uk`. US objects deliberately
retain the legacy shape `raw/{source_id}/...`; migrating those keys requires a
separate consumer audit. The fetch and raw-publish commands infer the country
from the package publisher directory for new objects. A manifest-recorded raw
object is preserved as history when its content-addressed checksum and filename
tail identify the local bytes, including legacy routes that predate the country
prefix and publisher-explicit routes such as Statbel's 2023 snapshots.

New UK and New Zealand derived build artifacts use the same country segment
and build-scoped keys so different builds can coexist and be audited:

```text
derived/{country}/{source_id}/{package_id}/{year}/{build_id}/{artifact_name}
```

Examples:

```text
derived/uk/ons/ons-mye-2024-uk/2024/{build_id}/source_cells.jsonl
derived/nz/ird/ird-working-for-families-statistics-sept-2025/2024/{build_id}/chronicle.db
```

Legacy US derived keys likewise remain `derived/{source_id}/...`.

The derived prefix defaults to `derived` and can be configured with
`CHRONICLE_R2_DERIVED_PREFIX`, using the same legacy environment fallback as
the bucket. Publisher and consumer validation must share this route configuration:
facts citing a configured derived bucket or prefix are refused. The archived
`ledger-derived`, `chronicle-derived`, and `derived/` routes remain derived.
An explicit `publish-derived --r2-bucket ... --r2-prefix ...` combination must
use a recognized derived bucket or prefix; configure a custom route through
the environment before publishing it. This keeps custom build locations
identifiable at the publisher-fact boundary.

Derived artifacts are reproducible and may be replaced by a new build, but a
specific `{build_id}` path should be immutable once published.

Raw publisher files tracked in Git must each remain below 100 MiB
(`100 * 1024 * 1024` bytes), GitHub's individual-file ceiling. Exact publisher
artifacts at or above that ceiling belong in `ledger-raw`; their checked
manifests retain the source URL, SHA-256, byte size, and R2 location so builds
can fetch and verify them without committing the bytes.

## Publisher Revisions

A raw key embeds the sha256 of the bytes it holds, so a manifest's recorded
`storage.r2` block is a claim about specific bytes, not a pointer to a file
name. Publishers do not always honor that: on 2026-09-02 the IRS re-published
`22in05ira.xlsx` and `22in06ira.xlsx` under their existing URLs
(PolicyEngine/chronicle#225).

`fetch-artifact` therefore compares the entry's recorded identity with the
bytes it just fetched, before it writes anything. That identity is the recorded
key's `{sha256}/{filename}` tail once the entry has been published, and the
entry's own declared `sha256` before then — an entry that was registered
without an upload, or whose upload failed, still identifies its bytes, and gets
the same protection:

- **Identical** — the recorded block is preserved exactly, whichever bucket is
  configured now. Re-fetching after the bucket rename copies bytes; it does not
  restate where they were first published.
- **Different** — the fetch is refused. Nothing is overwritten: not the cached
  artifact, not the manifest entry, and no object is uploaded. The error names
  the recorded and the fetched `sha256`/`size_bytes`. Per
  `docs/adr-chronicle-fact-identity-v2.md`, the same vintage with new bytes is a
  new release revision, so registering it is a decision an operator makes, not a
  silent rewrite.

`--record-revision` makes that decision explicit. The fetched bytes get their
own content-addressed key under the configured bucket — never the recorded key —
and the superseded block moves to `storage.previous_r2`:

```yaml
files:
  2022:
    filename: 22in05ira.xlsx
    sha256: <sha256 of the revised bytes>
    size_bytes: <size of the revised bytes>
    fetched_at: "2026-09-02T17:04:11+00:00"
    storage:
      r2:
        provider: r2
        bucket: chronicle-raw
        key: raw/irs_soi/soi-table-5/2022/<revised sha256>/22in05ira.xlsx
        uri: r2://chronicle-raw/raw/irs_soi/soi-table-5/2022/<revised sha256>/22in05ira.xlsx
      previous_r2:
        - provider: r2
          bucket: ledger-raw
          key: raw/irs_soi/soi-table-5/2022/<original sha256>/22in05ira.xlsx
          uri: r2://ledger-raw/raw/irs_soi/soi-table-5/2022/<original sha256>/22in05ira.xlsx
          sha256: <original sha256>
          size_bytes: <size of the original bytes>
          fetched_at: "2026-06-11T14:22:05+00:00"
          source_url: https://www.irs.gov/pub/irs-soi/22in05ira.xlsx
          superseded_at: "2026-09-02T17:04:11+00:00"
```

`storage.r2` only ever names the object that holds the entry's current bytes,
and `previous_r2` lists superseded objects oldest first, so the bytes an
archived witness record pinned stay addressable at the URI it pinned. Every
reader — `inventory-artifacts`, `publish-raw`, source-package artifact loading,
and the suite's raw-R2-link acceptance check — reads `storage.r2` alone, so a
revised entry reads exactly like an unrevised one; `publish-raw` preserves the
rest of the `storage` block when it writes back.

`publish-raw` applies the same identity check before treating a recorded block
as history. A local file the recorded object does not hold is reported as
`recorded_r2_identity_mismatch` and nothing is uploaded: registering a revision
is a fetch-time decision, not a publish-time rewrite.

### Which manifest

Most packages keep one `manifest.yaml`. A publisher directory that feeds
several source packages keeps one manifest each —
`db/data/irs_soi/ira_contributions/` holds
`manifest_traditional_source_package.yaml` beside
`manifest_roth_source_package.yaml`. `fetch-artifact --manifest <filename>`
selects the entry whose publisher metadata the fetch updates; defaulting to
`manifest.yaml` there would write a third manifest neither package reads. A
physical artifact can also be owned by several entries in that directory (the
tracked USDA SNAP archive spans two manifests, and SSA extracts have semantic
aliases within one). Chronicle compares every such owner before overwriting the
file. A changed archive is refused by default; `--record-revision` updates every
owner to the new checksum and preserves each owner's own R2 block in
`storage.previous_r2`. The manifest selector must be a filename inside
`--out-dir`, not a path.

### What a recorded block has to say

A `storage.r2` block must explicitly say `provider: r2` and carry an `r2://`
URI. Its `provider`, `bucket`, `key` and `uri` all describe one object, so every
additional field that is present is cross-checked against the URI: the key
against its path, the bucket against its authority, the provider against its
scheme, and the resulting key against the content-addressed
`{sha256}/{filename}` shape. A block whose fields disagree does not answer
"which bytes does this entry claim R2 holds", so it is an error rather than
something to preserve or publish under. Likewise a manifest that parses as
anything other than a mapping is refused rather than treated as absent —
reading it as absent would let the next fetch replace the file with a single
entry.


## Relational Artifact Contract

`chronicle.db` is the lookup surface for Chronicle, not a place where agents invent
source facts. Every row comes from a deterministic build of checked source
packages.

The artifact exposes:

- source artifact identity: source name, table/file, URL, vintage, extraction
  date, extraction method, checksum, size, and raw R2 bucket/key/URI;
- source rows/cells and source records, including exact source-row and
  source-cell lineage;
- source columns and source-row values, so row-oriented artifacts are queryable
  by raw or normalized column names without JSON scans;
- aggregate facts and aggregate constraints with stable keys, dimensions,
  filters, units, aggregation semantics, labels, and source provenance;
- concept alignments, including source concept, canonical concept, relation,
  authority, legal vintage, and evidence;
- build metadata: build ID, schema version, `created_at` (taken from
  `SOURCE_DATE_EPOCH`), and row counts.

Validation results live beside the database. `build-suite` writes one JSON
report per stage under `reports/` in its output directory, and
`reports/build_summary.json` carries the overall `valid` flag with every stage
report. `publish-derived` uploads every file under its `--dir` except
`build_artifacts.jsonl`, so publishing the build directory publishes the
reports too.

`source_artifacts` carries each raw object's R2 bucket, key, and URI when the
package manifest records them. The schema also defines a `build_artifacts`
table with the same columns for derived objects, and no build fills it. A
derived object's R2 location exists only after `publish-derived` uploads it;
`--build-artifacts-out` writes those rows to a JSONL file and leaves the
database's `build_artifacts` table empty.

## Build And Publish Flow

The intended flow is:

1. Register raw source artifacts with `uv run chronicle fetch-artifact`, which
   writes local bytes, records checksums in `manifest.yaml`, and can upload the
   exact bytes to the raw archive. Re-fetching an entry whose bytes the
   publisher has changed is refused unless the revision is registered with
   `--record-revision`; see [Publisher Revisions](#publisher-revisions).
   Existing manifest-declared artifacts can be
   checksum-validated, uploaded, and linked with `uv run chronicle publish-raw`.
   Production package specs may omit raw bytes from Git as long as the manifest
   keeps `source_url` and SHA-256 metadata; builds can fill
   `CHRONICLE_SOURCE_ARTIFACT_CACHE_DIR` by setting
   `CHRONICLE_SOURCE_ARTIFACT_FETCH=1`. Ledger-era spellings of both still work;
   see [Environment Variable Rename Window](#environment-variable-rename-window).
2. Validate and build a source package with `uv run chronicle validate-package` and
   `uv run chronicle build-suite`.
3. Produce local deterministic outputs: parsed rows/cells, source records,
   aggregate facts, `chronicle.db`, QA reports, Data Package metadata, and
   RO-Crate metadata. Builds before this rename wrote `ledger.db`; every reader
   still accepts that name.
4. Optionally export `chronicle.db` tables to JSONL with `uv run chronicle export-db-tables`.
5. Publish derived build outputs to the derived archive:

   ```bash
   uv run chronicle publish-derived \
     --dir /tmp/chronicle-suite \
     --source-id irs_soi \
     --package-id soi-table-1-1 \
     --year 2023 \
     --build-artifacts-out /tmp/chronicle-build-artifacts.jsonl
   ```

There is no hosted load step. Readers can fetch a published `chronicle.db` from
the derived archive or build the consumer-fact export
(`uv run chronicle build-consumer-artifact`).

## Environment Variable Rename Window

Every Chronicle setting is read chronicle-first by one shared helper,
`chronicle/env.py`. For a setting `X`, the lookup order is:

1. `CHRONICLE_X`
2. `POLICYENGINE_LEDGER_X`
3. `LEDGER_X`

The first name that holds a non-empty value wins. When that name is a ledger-era
one, the process emits a single `ChronicleEnvDeprecationWarning` naming the
`CHRONICLE_`-prefixed variable to set instead. The warning fires once per legacy
name per process, and it subclasses `FutureWarning` rather than
`DeprecationWarning` so it actually reaches operators running the CLI.

Two consequences are worth stating outright, because both are the reverse of
a legacy-first lookup:

- The `CHRONICLE_` name wins even when its value reads false. An operator who
  has migrated can set `CHRONICLE_SOURCE_ARTIFACT_FETCH=0` and have the flag
  turn off, without first hunting down a stale `LEDGER_SOURCE_ARTIFACT_FETCH=1`
  somewhere in their profile.
- An empty value counts as unset, so exporting an empty `CHRONICLE_` name does
  not mask a set legacy name.

| Chronicle name | Ledger-era names still accepted | Meaning |
|----------------|--------------------------------|---------|
| `CHRONICLE_SOURCE_ARTIFACT_CACHE_DIR` | `LEDGER_SOURCE_ARTIFACT_CACHE_DIR` | Where fetched raw bytes are cached; defaults to `~/.cache/policyengine-chronicle/source-artifacts` |
| `CHRONICLE_SOURCE_ARTIFACT_FETCH` | `LEDGER_SOURCE_ARTIFACT_FETCH` | Fetch a missing manifest artifact from its `source_url` during a build |
| `CHRONICLE_PE_US_DATA_ROOT` | `LEDGER_PE_US_DATA_ROOT` | Local checkout root for PE US source inventory |
| `CHRONICLE_PE_UK_DATA_ROOT` | `LEDGER_PE_UK_DATA_ROOT` | Local checkout root for PE UK source inventory |
| `CHRONICLE_R2_RAW_BUCKET` | `LEDGER_R2_RAW_BUCKET` | Raw R2 archive bucket; defaults to `ledger-raw` |
| `CHRONICLE_R2_DERIVED_BUCKET` | `LEDGER_R2_DERIVED_BUCKET` | Derived R2 archive bucket; defaults to `ledger-derived` |
| `CHRONICLE_R2_DERIVED_PREFIX` | `LEDGER_R2_DERIVED_PREFIX` | Derived R2 key prefix; defaults to `derived` |

The two R2 rows are new in this window rather than renamed: those buckets were
hardcoded before, so the ledger-era spellings are accepted for consistency, not
because anything ever set them.

Variables outside the three prefixes are read literally.

## Bucket Cutover

Chronicle's operational stores migrate by dual-run
(PolicyEngine/chronicle#143, mechanism 3): stand up the chronicle-named home,
backfill it, repoint writers, retire the old home. The R2 buckets take one
exception to the last step. Archived witness records pin raw R2 URLs by hash, so
`ledger-raw` and `ledger-derived` are preserved read-only forever rather than
deleted, and manifests keep the `storage.r2` URIs they already recorded as
historical truth. A backfill copies bytes into the new bucket; it never rewrites
where those bytes were first published. `publish-raw` and `fetch-artifact`
enforce that: a recorded block that addresses the bytes in hand is preserved
whichever bucket is configured, and `publish-raw` generally reports such an entry as
`skipped` (already published under the recorded bucket) rather than restating
it under a different one, so a sweep over a fully published tree stays green
after the flip. Bytes that the recorded object does not hold are not that
object's history at all; see [Publisher Revisions](#publisher-revisions).

The cutover therefore has one irreversible-looking step that is in fact additive
(creating and filling the new buckets), one cheap reversible step (flipping the
defaults, which is a one-line change in `chronicle/artifacts.py`), and no
deletion step at all.

### 1. Create the new buckets

Bucket creation needs a Cloudflare login carrying R2 permissions, so it is an
operator step rather than something CI can do. `wrangler.toml` already pins the
PolicyEngine account (`account_id = "20d90f557651969925eece96e58e24dc"`), so no
`CLOUDFLARE_ACCOUNT_ID` is needed even for a user who belongs to several
accounts:

```bash
bunx wrangler login
uv run chronicle bootstrap-r2 --raw-bucket chronicle-raw --derived-bucket chronicle-derived
```

`bootstrap-r2` verifies authentication with `wrangler whoami` before creating
anything, and creating a bucket that already exists is not an error.

### 2. Enumerate what has to be copied

Tracked manifests are the authoritative registry of raw objects. Every one of
them points at `ledger-raw` today:

```bash
git ls-files '*manifest*.yaml' '*manifest*.yml' \
  | xargs grep -ho 'r2://ledger-raw/[^"'"'"' ]*' | sort -u > /tmp/chronicle-raw-objects.txt
wc -l < /tmp/chronicle-raw-objects.txt
```

That is 186 distinct objects at `ff3efd3`, spread over 154 manifest files. Recount
rather than trusting the number: source packages land continuously, and each new
package adds objects.

The derived bucket needs no backfill. Derived artifacts are reproducible by
definition and are already keyed by `{build_id}`, so a rebuild republishes them
into whichever bucket is configured.

### 3. Backfill-copy the raw objects

Keys are content-addressed and identical across buckets, so the copy is a
straight get/put per object:

```bash
mkdir -p /tmp/chronicle-r2-backfill
while read -r uri; do
  key=${uri#r2://ledger-raw/}
  dest=/tmp/chronicle-r2-backfill/$key
  mkdir -p "$(dirname "$dest")"
  bunx wrangler r2 object get "ledger-raw/$key" --file "$dest" --remote
  bunx wrangler r2 object put "chronicle-raw/$key" --file "$dest" --remote
done < /tmp/chronicle-raw-objects.txt
```

### 4. Verify the copy against the keys themselves

Every raw key ends `.../{sha256}/{filename}`, so the key is its own checksum
witness and verification needs no manifest lookup:

```bash
while read -r uri; do
  key=${uri#r2://ledger-raw/}
  expected=$(printf '%s\n' "$key" | awk -F/ '{print $(NF-1)}')
  actual=$(shasum -a 256 "/tmp/chronicle-r2-backfill/$key" | cut -d' ' -f1)
  [ "$expected" = "$actual" ] || echo "MISMATCH $key"
done < /tmp/chronicle-raw-objects.txt
```

Silence means every downloaded object hashes to the checksum its key claims.
That covers the read from `ledger-raw`; to cover the write to `chronicle-raw`,
re-download each key from the new bucket into a second directory and rerun the
same loop against it.

### 5. Flip the defaults, in a follow-up PR

Once the new buckets are filled and verified, change `DEFAULT_R2_RAW_BUCKET` and
`DEFAULT_R2_DERIVED_BUCKET` in `chronicle/artifacts.py` to `chronicle-raw` and
`chronicle-derived`. Until then, operators can opt in per-shell:

```bash
export CHRONICLE_R2_RAW_BUCKET=chronicle-raw
export CHRONICLE_R2_DERIVED_BUCKET=chronicle-derived
```

New raw publications land in the new bucket from that point. Manifests written
before the flip keep pointing at `ledger-raw`, which is why the old bucket stays
readable. A `publish-raw --root db/data` sweep after the flip reports every
already-published entry as `skipped` with its recorded `ledger-raw` location
(`skipped_count` in the report) and exits 0; only bytes that no recorded object
holds are uploaded, into `chronicle-raw`.

### 6. Set the ledger-era buckets read-only

`ledger-raw` and `ledger-derived` keep serving archived witness records after the
flip. They should accept no further writes and should never be deleted.

## Non-Goals

A hosted relational mirror, if one is ever reintroduced, should not store raw
binary artifacts. It should point to R2. The conditions for reintroducing one
are in `docs/supabase-mirror-retirement.md`.

Chronicle should not store raw survey or administrative microdata. It reflects
government statistics releases and the provenance needed to audit those
published facts.

R2 should not be the schema authority. It stores bytes and reproducible build
files, while Chronicle code and checked specs define semantics.

Chronicle should not own Microcosm source selection, aging, reconciliation,
activation profiles, or simulator-specific target mappings. Those belong in
Microcosm or thin downstream adapters.
