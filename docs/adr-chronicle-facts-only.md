# ADR: Chronicle is a facts-only store

Status: accepted 2026-07-02 (supersedes the facts-plus-projections split
originally proposed in issue #71); amended to admit
government-produced records only (drafted 2026-10-21, in effect from the
commit that merges it; see the amendment at the end)

## Decision

Chronicle stores source-published values only. The boundary is **who asserted
the value**, not level versus projection:

1. Anything a publisher asserted in a record Chronicle admits (see the
   2026-10-21 amendment at the end) is a fact — including the publisher's own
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
  PolicyEngine-computed aging; a government's own projections in records
  Chronicle admits, such as CBO baselines, are source-published and therefore
  facts (whether its estimates of the effect of a tax provision or a policy
  change are admitted is an open question in the 2026-10-21 amendment); the
  only consumer of PolicyEngine-computed aged values is Microcosm calibration,
  so that is where the code belongs (PolicyEngine/microcosm#116).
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

Drafted on 2026-10-21; it takes effect from the commit that merges it into
`main`. "Before the amendment took effect" below means before that commit.

Chronicle admits a record only when a government produced it. The publisher
that asserted the value must be part of a national or subnational
government (whether a supranational government counts is an open question
below): a legislature or one of its offices (CBO, JCT), a
ministry or department and its agencies (DWP, HMRC, the IRS), a statistics
office (ONS, Statbel, Stats NZ), or a public body that a government set up to
publish official figures (OBR, the Federal Planning Bureau).

- Records that a trade association, charity, think tank, university, firm
  or non-government aggregator publishes under its own name are not
  admitted as Chronicle facts, however reliable. A government record that
  such a body hosts falls under the third-party-host question below.
- Comparisons of PolicyEngine estimates against outside scores and analyses
  live in the separate scorecard (PolicyEngine/policyengine-scorecard), which
  keeps its own provenance. This amendment removed TPC and JCT scores from
  the source projection examples in the README, AGENTS.md, the governance
  doc and the `AggregateFact` docstring, and from this ADR's consumer-set
  bullet, which called them validation comparators. TPC is not a
  government publisher and Chronicle never held a TPC package, and
  comparisons against scores live in the scorecard. JCT's own packages are
  covered by an open question below.
- `docs/source-publishers.yaml` names the publisher of every source folder and
  classifies it. `tests/test_source_publishers.py` fails when a folder is
  unclassified, when a new folder is marked non-government or edge case, or
  when a grandfathered folder (one registered as non-government or edge case
  before the amendment took effect) changes status or disappears while its
  name is still in the test's grandfathered sets. It reads folder entries and
  trusts the status written for a new folder, so review still checks the
  registry entry and the publisher of each new package.

### Open questions (proposed treatment, awaiting a ruling)

Each row is a proposal, not a rule. Until a ruling, nothing listed here moves.

- The first four rows are registry categories (the `edge_case` value is in
  parentheses). The public-body row leaves out a public body set up to
  publish official figures, which the rule admits. A new folder whose
  publisher falls in one of these rows waits for the ruling. If one is added,
  its status is `edge_case`, even when the publisher is also a department,
  and the guard then fails; review checks that it is marked so.
- The registry's statuses cannot express the last three rows.
- A package or journal entry can fall in more than one table row. Being
  listed under one table row does not settle the question of another that
  also covers it.
- Until a ruling, a new package that falls in a table row, in an existing
  folder of any status or in a new folder marked `government`, follows the
  proposed treatment of every table row that applies to it, and the pull
  request that adds it names those rows, so that the ruling can revisit it.
  A new folder whose publisher falls in one of the first four rows waits for
  the ruling (above). New observations in the Thesis journal, which is
  outside the registry and the guard, follow the same proposed treatments.

| Question | Where | Proposed treatment | Basis |
|---|---|---|---|
| Central banks (`central_bank`) | `nbb`, `federal_reserve`; central-bank rows in the Thesis observation journal (`ledger/official_observations.jsonl` on this repository's `codex/thesis-ledger-facts` branch, as of `affbcb2b`: Bank of England, ECB, Bank of Japan, Reserve Bank of Australia, Bank of Canada, Federal Reserve) | In, for statistics and policy decisions they publish under a public mandate | The Belgian State holds half of the NBB's shares, and the NBB compiles Belgium's national accounts on behalf of the National Accounts Institute; the Federal Reserve Board is a federal agency |
| Regulators (`regulator`) | `ofgem`, `orr`, `gambling_commission` | In | GOV.UK lists Ofgem and ORR as non-ministerial departments and the Gambling Commission as an executive non-departmental public body. Whether a regulator's records are admitted awaits the ruling; one reason for review is that part of a regulator's statistics restates what the firms it regulates report to it, such as the Gambling Commission's industry statistics, which come from operators' regulatory returns |
| Public corporations and other public bodies not set up to publish official figures (`public_body`) | `nithc`, `slc`; also Sigedis, joint publisher of `sfpd/legal_pension_caseload_2025`, whose status has not been checked | In, for records of their own statutory functions | Translink's 2024/25 annual report describes NITHC as a public corporation constituted under the Transport Act (Northern Ireland) 1967 and sponsored by the Department for Infrastructure, its controlling party; GOV.UK lists SLC as an executive non-departmental public body, parent DfE. One package in `slc` (`student_loan_borrower_forecasts_england_2025`) is DfE's own *Student loan forecasts for England*, a plain government record. PensionStat.be, the source of the `sfpd` caseload, is an initiative of Sigedis, the Federal Pensions Service and RSVZ |
| Supranational bodies (`supranational`) | `eurostat`, `jrc`; seven Eurostat rows in the Thesis observation journal (as of `affbcb2b`) | In, as government | Both are directorates-general of the European Commission, the EU's executive. The open question is whether the rule extends to a supranational government such as the EU; if it does, a further question is whether a Eurostat series that another publisher also publishes is taken from Eurostat or from that publisher. An intergovernmental organisation such as the OECD or IMF is a separate question that this row does not cover; Chronicle holds none, and a new folder for one waits for a ruling. The `jrc` folder's one package is also covered by the commissioned-work row below |
| A government's estimates of the effect of a tax provision or a policy change | For example: `jct` (`jct-tax-expenditures-2024`, `jct-tax-expenditures-2025` and its raw-only companion, `jct-obbba-revenue-estimates-2025`); and, in folders marked `government`, OBR policy costings (`obr-efo-policy-october-2026`, `obr-hvcts-costing-april-2026`, `obr-salary-sacrifice-costing-february-2026`) and HMRC relief costs (`hmrc-employer-nics-age-reliefs-january-2026`, `hmrc-pension-contribution-relief-2023-24`, `hmrc-salary-sacrifice-relief-2024-25`, and the `hmrc-tax-relief-statistics-january-2026` registration) | Keep, with the government body that published the estimate as publisher (JCT is an office of Congress) | The row covers estimates of what an existing tax provision costs (tax expenditures, relief costs) as well as estimates of a change's effects, such as revenue estimates and costings. Microcosm compiles the tax expenditures as a US calibration family and holds the OBBBA rows as deferred anchors. The scorecard keeps its own harvest of JCT estimates and does not read these packages |
| Work a government body commissions and publishes under its own name | `gambling_commission/gsgb_annual_report_2025` (official statistics produced for the Commission by the National Centre for Social Research and the University of Glasgow); `jrc/euromod_be_baseline_statistics_2025` (an external study report prepared for the JRC by outside authors) | In, with the publishing body as publisher, when it publishes the work under its own name and answers for the figures, for example as official statistics (work a university or contractor publishes under its own name is already outside the rule) | The rule asks whether a government produced the record. Whether a government body's publication of work that others produced qualifies is open, and the proposal makes it conditional on the publishing body answering for the figures. The JRC report says its contents do not necessarily reflect the European Commission's position and, for data whose source is neither Eurostat nor other Commission services, refers readers to the referenced source for methodology and quality. Separately, the EUROMOD-BE package combines EUROMOD model output, used only for comparison, with figures the report reproduces: administrative series it attributes to RSZ/ONSS, RVA/ONEM, POD MI/SPP IS and, for most amount rows, the NBB (see the central-bank row), and EU-SILC figures; a few reproduced rows name no publisher. Its model output is proposed to move to the scorecard, its only consumer, and each reproduced series to be taken from its named publisher where the report names one |
| Government records on a third-party host | For example: `dwp/pip_daily_living_foi_2025` (a DWP FOI reply on WhatDoTheyKnow); NRS census tables mirrored by the UK Data Service; `welshgov/brma_boundaries_2012` (University of Edinburgh DataShare); `treasury/an24_01_fiscal_totals` (the NZ Treasury Analytics & Insights GitHub organisation); ONS census tables fetched from Nomis, which Durham University runs for ONS; journal rows fetched through ALFRED (run by the Federal Reserve Bank of St. Louis, itself part of a central bank) or the Internet Archive (entries whose producer is in another table row, such as the Federal Reserve's own releases, are in that row too) | In, with the government named as publisher; prefer the producing government's own copy when one exists | The rule asks who produced a record; whether a copy that a host other than its producer holds, government or not, can be its source is open |

### Packages that do not meet the rule

These folders were registered before the amendment took effect (`centax`,
`tpa` and `ucl` while it was in review). Each stays until its migration is
ruled on. The grandfathering does not cover a new package in these folders.

| Folder | Publisher | Related government sources |
|---|---|---|
| `centax` (`centax-childcare-cliff-edge-2026`, raw only) | Centre for the Analysis of Taxation, for its own childcare cliff-edge analysis; the figures are the authors' calculations from HMRC administrative data | No equivalent government publication identified |
| `isc` (`isc-annual-census-2023` to `isc-annual-census-2026`) | Independent Schools Council, the umbrella body for UK independent-school associations | DfE *Schools, pupils and their characteristics*, which counts independent-school pupils in England (all independent schools, not ISC members only) |
| `ici` (`ici-fact-book-table-30`) | Investment Company Institute, the trade association of US regulated funds | IRS SOI Table 1.4 capital gain distributions, already in Chronicle (a narrower concept: distributions reported on Form 1040) |
| `kff` (`kff-marketplace-effectuated-enrollment`) | KFF, a nonprofit; its full-year average table cites CMS releases | CMS effectuated enrollment reports, including `cms_aca/effectuated_enrollment_2022` and `cms_aca/annual_effectuated_enrollment_2025` |
| `tpa` (`tpa-lvt-model-2026`, raw only) | Tax Policy Associates, a UK tax think tank; the configuration and output cells of its land value tax model | The government series the model reads, including HM Land Registry Price Paid Data and the UK HPI (`hmlr`), the VOA council tax stock of properties (`voa/council_tax_stock_by_lad_2025`), Band D council tax by billing authority (`mhclg/council_tax_levels_*`), ONS's postcode directory (`ons/nspl_may_2026`) and local authority boundaries; the model also hard-codes English Housing Survey floor areas |
| `ucl` (`ucl-house-price-per-square-metre-856542`, raw only) | University College London, deposited in UK Data Service ReShare; it joins HM Land Registry Price Paid Data to EPC floor areas | HM Land Registry Price Paid Data (in `hmlr`) and the EPC register's floor areas |

Two smaller items wait on a ruling: `db/pe_source_inventory.py` lists
a Disability Rights UK news page under `source_id: dwp` and the ISC census
page as source artifacts, and the curated Statbel NIS 2025 crosswalk
(`statbel/nis_2025_commune_crosswalk`) cites publisys.eu next to Statbel's
REFNIS file.
