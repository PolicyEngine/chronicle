# Catalog curation backlog

## Entity-drift families: folded 2026-10-12

Seven series each held two observed lineages because their hand-recorded
May 2026 rows carry a bespoke entity while every resolver print carries
`economy/aggregate`, the default entity the Thesis resolver writes. The
catalog builder scopes concept and alias inheritance to one geography and
entity slice, so curating an alias could not join them: on 2026-08-07 a
disposable-copy experiment deleted the unpinned row and aliased its concept
on the docket-pinned row, and regeneration restored both rows byte for
byte. The same experiment was repeated on 2026-09-22 with the same result.

Max ruled on 2026-09-27 (d353) that the `economy/aggregate` lineage
survives for all seven. The builder gained curated entity folds
(`ledger/seeds/entity_folds.json`, described in the
`build_series_catalog.py` module docstring): before identities are grouped,
a fold reads the absorbed entity's current rows as carrying the survivor
entity, without changing the observation file. Regenerating with the seven
folds retired seven bindings and kept every survivor's UUID; the catalog
went from 228 to 221 series and the observed `observation_count` still sums
to the 233 current rows.

| Concept | Survivor (`economy/aggregate`) | Retired |
| --- | --- | --- |
| `bls.cpi.u.headline_mom` | `70ca2ecf-4323-4453-b42f-23350cb95f22` | `household/cpi_u_all_items`, `3e796803-a194-4c83-9dc9-27cc870ff08e` |
| `bls.cpi.u.core_mom` | `e5e402d5-1a65-4c5d-a67a-07e3cf03cbf8` | `household/cpi_u_less_food_energy`, `d85c3c7f-874b-4caa-bfad-1ec7a473c293` |
| `bls.cps.unemployment_rate` | `db2f3857-e0fa-48f8-9ab1-6c8989307fd2` | `person/civilian_labor_force`, `8dbbd54f-4bfd-4735-ad0d-5b55b8bb4ec5` |
| `fed.g17.industrial_production.total_index_mom` | `dbfd5050-e5df-40af-8922-dc8927d6363a` | `institutional_sector/total_industrial_production`, `d5634fc4-dbe0-4203-a5b7-728708b85a14` (its folded `us.frb` spelling joins too) |
| `fed.g17.capacity_utilization.total_industry` | `9668ecdb-5f61-422d-a653-8e8956257ade` | `institutional_sector/total_industry_capacity`, `978252a9-c452-41eb-aece-323340e796fc` |
| `census.housing_starts.saar` | `8c999902-84e2-4e90-b49c-325cd535062a` | `dwelling/housing_start`, `d0212a1e-b360-460a-80a8-1cf4ad5ce427` (its folded `us.census` spelling joins too) |
| `bls.import_price_index.all_imports_mom` | `1d271205-0e71-4a74-9d5f-47e77577e2b2` | `household/all_imports`, `e8e6e43e-2c46-4620-a070-91d2da004b1c` |

Three of these were docket-pinned to the retired lineage
(`bls.cps.unemployment_rate`, `bls.cpi.u.headline_mom`,
`bls.cpi.u.core_mom`); Thesis re-stamps those pins in the same rollout.

Two more concepts still hold sibling lineages and were not folded:
`bls.ces.total_nonfarm_payroll_change` (`person/nonfarm_payroll_employee`
from May beside `economy/aggregate` from June; the Thesis docket observes a
third concept, `bls.ces.nonfarm_payrolls.change`) and
`statcan.employment_insurance.regular_beneficiaries.canada` (two
hand-chosen person roles, April and May). Fold them with a seed entry and
a reviewed regeneration if a consumer ever needs one lineage.

Any edit to the seed is curation: adding, retargeting or undoing a fold
moves observations between lineages, so the builder refuses it without
`--allow-remint --remint-note`, even when no registry event is planned. The
comparison is with the committed catalog's `entity_folds_sha256`, which,
like every generated artifact, is trusted not to be hand-edited. Never
delete the seed file while the committed catalog declares that digest; the
builder refuses that too.

Each fold declares `absorbed_names`: the absorbed row's concept and
aliases, which the builder checks for equality against that row while it is
still committed. Folding matches only those spellings, so a spelling that
only the survivor holds never pulls a row of the absorbed entity across.

To undo a fold, mark its entry `"undone": true` and regenerate with the
ceremony; deleting the entry is refused while git HEAD still holds it, and
in a tree without git history it must not be done at all, because the entry
is the record the builder uses to hand names back. The absorbed identity
revives with its original UUID, rows it had absorbed by earlier
same-dimension merges (the `us.frb` and `us.census` spellings above) rejoin
it, and its `absorbed_names` move back off the survivor, curated aliases no
row spells included. Only an undone fold's absorbed identity can be
rejoined this way, so an ordinary append never revives a retired identity
through a name held in another slice. Marking all seven folds undone on the
committed artifacts reproduces the pre-fold catalog exactly, apart from the
seed and registry digests (seven `revived` lines, no other event).

A correction may supersede a row written before assertion versioning (every
row of the immutable prefix, including the seven hand-recorded May 2026
rows) by naming its content address, as the append gate allows. The builder
reads such a row's id the same way (PolicyEngine/chronicle#306), so a
correction of a versioned or a pre-versioning absorbed row regenerates
cleanly.

## Initial claims cadence metadata

The `us.dol.initial_claims.sa` rows are one weekly series, not a legitimate
weekly/monthly aggregate split. The two observations declared as monthly
carry week-ending identifiers (`2026-06-06` and `2026-06-13`) and values in
weekly thousands, immediately preceding the weekly observations beginning
`2026-06-20`. After folding their two concept spellings, they remain on
`person/ui_initial_claimant` with monthly cadence under UUID
`830e68bb-9ed6-493c-a8a4-440ba8e53f76`; the docket-pinned weekly rows remain
on `person/ui_claimant` under UUID
`1ad67747-d9d8-4ff9-9ebc-58206e658518`. Correct the two upstream rows'
period and entity metadata before folding these lineages; an alias cannot
bridge either mismatch safely.

The same metadata explains two entries in the catalog's `stripped_segments`
that look like a naming bug: `week_2026-06-13` and `week_2026_06_13`. Both
come from the one 2026-06-13 row (ledger line 44), whose `source_record_id`
spells the week with ISO hyphens and whose `measure.concept` spells it with
underscores. The builder strips period tokens from both identifier fields
and records each distinct spelling, so the audit is right to list both. They
strip as `overlap`, not `derived`, because the row declares a month. Both
are recorded as reviewed overlap strips, each in its own field and shape, in
`tests/fixtures/series_catalog/reviewed_stripped_segments.json`. A
supersede correction that re-spells that row's identifiers (or retracts it)
makes the audit report the old strips as gone. One that only re-periods it
to its week, keeping the identifiers, leaves both strips in place but turns
them `derived`, which the audit reports as gained kinds. Either way the
same change updates the fixture.

## Reviewing period strips (2026-09-30, scoped by shape 2026-10-12)

`test_committed_catalog_is_current_and_valid` used to pin the exact list of
stripped period spellings, so every resolver append that recorded the next
weekly claims print failed the required "Arch checks" status, and the
resolver's admin merge went past it. The test now audits every strip against
the reviewed map in
`tests/fixtures/series_catalog/reviewed_stripped_segments.json`
(`build_series_catalog.stripped_segment_review_problems`).

A reviewed decision covers one canonical concept, one identifier field
(`measure.concept` or `source_record_id`) and one strip shape
(`build_series_catalog.strip_shape`). The shape is the field's family
pattern with each `{P}` written `{P:<template>}`, for example
`abs.cpi.all_groups.yoy.{P:9999_99}.first_print`. It fixes every kept
segment, where each stripped segment sits, and how it is spelled up to the
digits and month words `period_spelling_template` normalizes (full and
abbreviated month names count as one spelling, and so do digits inside an
`after_<qualifier>_` slot). A strip passes without review only when its
concept already has a reviewed strip in the same field and the same shape
(in practice the next week or month, written the same way, in the same
place) and every current observation behind it spells its own declared
period directly (kind `derived`). The audit reports:

- a strip in a shape its concept has never stripped in, in that field: a new
  series, a new spelling template, a period spelled in a new field or
  position, a new kept segment (`.revised` beside `.first_print`), or a
  statute, cohort, or edition label that happens to spell its row's period;
- an unreviewed `overlap` strip, or a reviewed strip that gains the
  `overlap` kind;
- a reviewed strip that disappears from its field and shape.

The first version (2026-09-30) keyed decisions on concept and spelling
template only. The review of chronicle#309 showed why that was too loose: a
copy of the 2026-08 ABS CPI print moved to 2026-09 with the period also
spelled inside `measure.concept` (`abs.cpi.2026_09.all_groups.yoy`) folds
into the reviewed `abs.cpi.all_groups.yoy` identity under a new family
pattern, `abs.cpi.{P}.all_groups.yoy`. Its strip borrowed the approval of
the `source_record_id` period suffix. An unreviewed cohort or edition slot
must not inherit a decision about a different slot, so each decision now
names its field and shape.

To clear a report, decide whether the segment is the row's period. Then add
the strip to the fixture under the concept, field and shape the report
names, with its kinds, and add a note when the reason is not obvious. A
concept-spelling duplicate shows up here first: a docket placeholder such as
`abs.labour.unemployment_rate` taking its first print beside an
already-observed `abs.labour.unemployment_rate.australia` is a new concept
stripping for the first time.

## Builder polish

The two LOW residuals accepted in the chronicle#145 merge disposition
were closed on 2026-08-09 by chronicle#153:

- `_plan_enrichment` now verifies the live binding owns the catalog
  row's UUID (`registry.binding(prior_own_key) == row_uuid`) instead of
  inferring ownership from the historical first-owner map plus key
  liveness. A stale catalog row carrying a UUID its key superseded away
  from fails at plan time with the UUID-reuse ceremony diagnostic;
  previously the invalid retire + succeeds plan was only rejected later,
  by staging replay. Builder output for valid states is byte-unchanged.
- The previously untested state — a stale catalog UUID after the same
  placeholder key was superseded — is pinned by two regressions: staging
  replay rejects the hand-forged plan before any write reaches disk, and
  the builder end-to-end refuses the stale catalog, leaving both
  artifacts untouched.
- 2026-10-16: #153 added the live-binding check but kept the first-owner
  conjunct (`uuid_owner[row_uuid] == prior_own_key`) alongside it. Because
  the first owner never moves, that conjunct refused every second
  enrichment hop. A placeholder that had already been enriched once (a
  geography-free placeholder enriched to geography-only when its docket
  entry learned a country) could not take its first print.
  `usaspending.dod.prime_award_obligations` (a2649fd9) hit this in Thesis
  run 38962977031. The conjunct is gone (#360). The contract is now the
  live binding plus the grammar's hand-over rules: the placeholder's key
  is live and bound to the row's UUID, it is the same concept as the
  identity it hands over to, and it has not handed over before. A key that
  handed over and later returned as the successor of another hop is live
  again but stays consumed. When the binding holds but either hand-over
  rule fails, the builder refuses at plan time and names the cause. The
  cross-concept refusal names its remedy (call the docket entry by the
  placeholder's concept). The consumed refusal prescribes none, because
  the right curation depends on the lineage. Deleting the placeholder's
  catalog row and rerunning with --allow-remint resolves the simple case,
  but it loses curated aliases held only on that row, and an observed
  identity that is itself consumed reclaims a fresh UUID instead of
  reviving. Tests pin the chain, the stale-row refusals, both hand-over
  refusals, the cross-concept remedy and the simple consumed curation. A
  property test checks that the builder plans an enrichment exactly when
  the registry grammar admits the retire + succeeds pair.
- 2026-10-18: when a catalog row's UUID differed from its key's binding,
  `resolve_uuid` planned the curator remint (revive the key if retired,
  then supersede it to the row's UUID) even when the key was retired and
  had handed its lineage over. The grammar refuses to revive a handed-over
  key, so staging rejected the plan before any write. A docket entry that
  gains a country reaches this: it re-keys a geography-free placeholder
  row onto the country key (finding L2 of #360's second review). The
  builder tries eligible enrichment first, then reclaims the key on the
  row's UUID if it is new to the registry. The reclaim itself needs no
  ceremony. A different, registered UUID that cannot be handed over is
  refused at plan time. A row carrying the UUID that the key held when
  it was handed over still takes the existing fresh-UUID path. One
  carrying an earlier, superseded UUID of the key is refused. An alias
  promoted to the docket row's canonical concept is removed from its
  alias list so the row can still be found and enriched on the first
  observation. The enrichment differential now has a docket call-site
  arm as well.

## Country geography on Colorado-scoped concepts, and one raw series id (2026-09-04)

Three concepts minted by the 2026-08-23 first-print wave (c2aa68d, manifest
0015-fdcfd0e570214f6b) name Colorado in the concept string while their rows
carry country-level geography copied from the observation payload
(`{"level": "country", "id": "0100000US", "vintage": "current"}`):
`bls.laus.colorado.labor_force` (d496bea3), `ssa.ssi.recipients.colorado`
(5e368043) and `ssa.ssi.recipients.colorado.aged_65_plus` (2cb31293). The
ledger already records state geography elsewhere (for example the SNAP payment
error rate observation for Colorado, `0400000US08`), so the scope belongs in
the geography, not the name. The same wave minted `bls.cps.LNU02374597`
(34af6867) under the raw BLS series id, recorded deliberately by the adapter
(`concept_relation: source_label`) where the other 227 rows use lowercase
slugs; the catalog flags it as a suspect segment and the test pins it as the
one expected suspect.

Neither is wrong data, and neither changes what the derived pins must be.
The correction path for either is an appended observation with
`assertionVersion.supersedes`, never an in-place edit of a released row: all
four rows sit under signed, timestamped manifests 0015 to 0020.
