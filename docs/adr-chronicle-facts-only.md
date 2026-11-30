# ADR: Chronicle is a facts-only store

Status: accepted 2026-07-02 (supersedes the facts-plus-projections split
originally proposed in issue #71); amended 2026-10-21 to admit
government-produced records only (see the amendment at the end)

## Decision

Chronicle stores source-published values only. The boundary is **who asserted
the value**, not level versus projection:

1. Anything a publisher asserted is a fact — including the publisher's own
   projections. "CBO's January 2026 baseline projects individual income tax
   receipts of $X in 2027" is a source-backed claim with lineage, exactly
   like an SOI observation. These facts carry
   `assertion: source_projection`; measured or administered outcomes carry
   the default `assertion: observation`.
2. Anything PolicyEngine computed — an aged, uprated, forecast, or
   reconciled level — is never a Chronicle object. Such values are regenerable
   build artifacts and live in the consumer (Microcosm calibration owns
   aging), implemented as named, versioned models that consume growth-factor
   facts from Chronicle and emit their own lineage.

Instead of projection objects, Chronicle contributes two guarantees:

- **Reference-period semantics.** `PeriodDimension` identifies the period a
  value refers to; `PeriodCoverage` records non-identity provenance (start
  and end dates, basis, the publisher's period label, accounting basis) for
  cases like BE-SILC incomes that reference the year before the survey
  label.
- **Facts-only consumer artifacts.** Chronicle publishes schema-validated fact
  rows with manifest hashes. Consumers own the selection, measurement,
  period-alignment, and model-binding contracts that interpret those rows. The
  facts-only artifact is `policyengine_ledger.consumer_artifact.v2`; the version
  bump makes the removal of v1's embedded profiles and resolution surface an
  explicit incompatible transition.

## Why not facts plus projections in one schema

- **Thesis stays clean.** Thesis resolves forecasts against Chronicle facts as
  official observations. If the store held PolicyEngine-computed
  projections, a forecast could be scored against partly-model output —
  circular. A facts-only store is a model-free resolution substrate.
- **Append-only stays meaningful.** Facts never churn. PolicyEngine-computed
  projections would churn on every CBO update and every aging-model version
  bump, turning an auditable chronicle into a store of volatile derivations.
- **The consumer set does not need it.** Thesis does not want
  PolicyEngine-computed aging; a government's own estimates are
  source-published and therefore facts; the only consumer of
  PolicyEngine-computed aged values is Microcosm calibration, so that is
  where the code belongs (PolicyEngine/microcosm#116).
- **The microcosm#212 lesson is a contract lesson.** The failure was not
  where aging lived; it was that un-aged consumption was silent — SOI
  TY2022/23 dollar levels calibrated exactly at 2024 while simulated 2025
  aggregates ran ~6–10% under current-year projections. The fix is making
  silent period mismatch impossible, which is a consumption-contract
  property, not a projection-object property.

## Consequences

- The `assertion` field enters canonical key payloads only when it is not
  the default, so every pre-existing observation fact keeps byte-identical
  v1 and v2 keys and byte-identical JSONL serialization.
- Source packages declare `assertion` and `period_coverage` per record set;
  values other than `observation` and `source_projection` fail validation
  with an error explaining that PolicyEngine-computed values are not facts.
- Consumer-contract rows always carry `assertion` explicitly, and the
  consumer artifact (`chronicle build-consumer-artifact`) contains only fact
  rows and the manifest hashes needed to verify them. Microcosm packages its
  own selection contracts and builds its target registry without Chronicle
  profiles (issues #166 and #172).
- The retired `policyengine_ledger.target_profile.v1` and
  `policyengine_ledger.resolved_target.v1` schema IDs have no v2 successor in
  issue #143. The Chronicle-side Belgian profile plan in issue #70 is
  superseded; Belgian contracts also live consumer-side.
- Geography vintage translation (microcosm#205) follows the same pattern: a
  declared consumer-side transform over facts, never an edit to them.

## Amendment 2026-10-21: government-produced records only

Chronicle admits a record only when a government produced it. The publisher
that asserted the value must be part of a national, subnational, or
supranational government: a legislature or one of its offices (CBO, JCT), a
ministry or department and its agencies (DWP, HMRC, the IRS), a statistics
office (ONS, Statbel, Stats NZ), or a public body that a government set up to
publish official figures (OBR, the Federal Planning Bureau). Government
estimates of a policy change, such as JCT revenue estimates, are government
records like any other.

- Records from trade associations, charities, think tanks, universities,
  firms, and secondary aggregators are not Chronicle facts, however reliable.
  When an aggregator republishes a government series, Chronicle takes the
  series from the government publisher.
- For government-funded work, identify the body that produced and published
  the figures. Apply the same publisher rule.
- Comparisons of PolicyEngine estimates against outside scores and analyses
  live in the separate scorecard (PolicyEngine/policyengine-scorecard), which
  keeps its own provenance. This amendment removed TPC from the source
  projection examples in this ADR, the README, AGENTS.md, the governance doc,
  and the `AggregateFact` docstring: TPC is not a government publisher, and
  Chronicle never held a TPC package.
- A government record served by a third-party host keeps the government body
  as its publisher. Prefer the government-hosted copy when one exists.
- `docs/source-publishers.yaml` names the publisher of every source folder and
  classifies it. `tests/test_source_publishers.py` fails when a folder is
  unclassified, when a new folder is marked non-government or edge case, or
  when an existing exception's status changes. It reads folder entries, so
  review still verifies the registry and the publisher of each new package.

### Edge cases (proposed treatment, awaiting a ruling)

Until a ruling, existing folders in these categories stay as they are, and a
new folder in one of them waits for the ruling. The registry's `edge_case`
value is given in parentheses.

| Category | Where | Proposed treatment | Basis |
|---|---|---|---|
| Central banks (`central_bank`) | `nbb`, `federal_reserve`; central-bank rows in the Thesis observation journal (`codex/thesis-ledger-facts`: Bank of England, ECB, Bank of Japan, Reserve Bank of Australia, Bank of Canada, Federal Reserve) | In, for statistics and policy decisions they publish under a public mandate | The Belgian State holds half of the NBB's shares, and the NBB compiles Belgium's national accounts on behalf of the National Accounts Institute; the Federal Reserve Board is a federal agency |
| Regulators (`regulator`) | `ofgem`, `orr`, `gambling_commission` | In | GOV.UK lists Ofgem and ORR as non-ministerial departments, which the rule already admits, and the Gambling Commission as an executive non-departmental public body. They are listed because part of a regulator's statistics restates what the firms it regulates report to it, such as the Gambling Commission's industry statistics, which come from operators' regulatory returns |
| Public corporations and other public bodies (`public_body`) | `nithc`, `slc` | In, for records of their own statutory functions | NITHC (Translink) is a public corporation set up under the Transport Act (Northern Ireland) 1967 and wholly owned by government; GOV.UK lists SLC as an executive non-departmental public body, parent DfE. One package in `slc` (`student_loan_borrower_forecasts_england_2025`) is DfE's own *Student loan forecasts for England*, a plain government record |
| Supranational bodies (`supranational`) | `eurostat`, `jrc` | In, as government | Both are directorates-general of the European Commission, the EU's executive, so the rule's "supranational government" already covers them; they are listed because the question was raised. An intergovernmental organisation such as the OECD or IMF is a separate question, and Chronicle holds none |

Examples of third-party hosting include DWP's `pip_daily_living_foi_2025` on
WhatDoTheyKnow, NRS census tables mirrored by the UK Data Service, Welsh
Government `brma_boundaries_2012` on University of Edinburgh DataShare, NZ
Treasury `an24_01_fiscal_totals` on GitHub, ONS census tables on Nomis (run by
Durham University for ONS), and journal sources served by ALFRED (run by the
Federal Reserve Bank of St. Louis) or the Internet Archive. The publisher's
classification still applies to each of these records.

### Packages that do not meet the rule

These folders were registered before adoption of the amendment, including
`centax`, `tpa`, and `ucl` while it was in review. The existing registrations
stay pending a ruling. The exception covers those registrations only.

| Folder | Publisher | Related government sources |
|---|---|---|
| `centax` (`centax-childcare-cliff-edge-2026`, raw only) | Centre for the Analysis of Taxation, for its own childcare cliff-edge analysis | No equivalent government publication identified |
| `isc` (`isc-annual-census-2023` to `isc-annual-census-2026`) | Independent Schools Council, the umbrella body for UK independent-school associations | DfE *Schools, pupils and their characteristics*, which counts independent-school pupils in England (all independent schools, not ISC members only) |
| `ici` (`ici-fact-book-table-30`) | Investment Company Institute, the trade association of US regulated funds | IRS SOI Table 1.4 capital gain distributions, already in Chronicle (a narrower concept: distributions reported on Form 1040) |
| `kff` (`kff-marketplace-effectuated-enrollment`) | KFF, a nonprofit; its full-year average table cites CMS releases | CMS effectuated enrollment reports, including `cms_aca/effectuated_enrollment_2022` and `cms_aca/annual_effectuated_enrollment_2025` |
| `tpa` (`tpa-lvt-model-2026`, raw only) | Tax Policy Associates, a UK tax think tank; the configuration and output cells of its land value tax model | The government series the model reads: HM Land Registry Price Paid Data and the UK HPI (both in `hmlr`), the VOA council tax stock of properties, and Band D council tax by billing authority. Comparisons against the model's results belong in the scorecard |
| `ucl` (`ucl-house-price-per-square-metre-856542`, raw only) | University College London, deposited in UK Data Service ReShare; it joins HM Land Registry Price Paid Data to EPC floor areas | HM Land Registry Price Paid Data (in `hmlr`) and the EPC register's floor areas |

Two smaller items fall under the same rule: `db/pe_source_inventory.py` lists
a Disability Rights UK news page under `source_id: dwp` and the ISC census
page as source artifacts, and the curated Statbel NIS 2025 crosswalk
(`statbel/nis_2025_commune_crosswalk`) cites publisys.eu next to Statbel's
REFNIS file.
