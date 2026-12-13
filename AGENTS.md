# Chronicle Agent Rules

Chronicle is a source-backed fact store. It may parse publisher artifacts, normalize
representation, and preserve provenance. Selection and measurement contracts live
in consumers such as Microcosm.

Every fact value must trace to a publisher. The boundary is who asserted the
value, not level versus projection: a projection in a record Chronicle admits
(CBO baseline, BFP outlook, SSA trustees) is a fact typed
`assertion: source_projection`; whether a government's estimates of the
effect of a tax provision or a policy change are admitted is an open
question (see below). PolicyEngine-computed values — aged, uprated,
forecast, or reconciled levels — are never Chronicle facts.

Chronicle admits only government-produced records. Before adding a source
folder or package, confirm the publisher is part of a national or subnational
government (whether a supranational one counts is an open question; see
below) and add or update its entry in `docs/source-publishers.yaml`.
`tests/test_source_publishers.py` fails on an unclassified folder and on a
new folder marked non-government or edge case. It trusts the status you write
and reads folder entries only, so check the folder's publisher and each
package's publisher yourself. Do not add records that trade associations,
charities, think tanks, universities, firms, or non-government aggregators
publish under their own name; a government record that such a body hosts
follows the third-party-host row (see below).
Comparisons against outside scores belong in
PolicyEngine/policyengine-scorecard, not here. Six existing non-government
folders (`centax`, `ici`, `isc`, `kff`, `tpa`, `ucl`) stay until their
migration is ruled on.

The 2026-10-21 amendment to `docs/adr-chronicle-facts-only.md` lists seven
questions awaiting a ruling, each with a proposed treatment. Until a ruling:

- Do not add a folder for a central bank, a regulator, a supranational body
  such as Eurostat, or a public body other than one set up to publish
  official figures (for example a public corporation, or a body like the
  Student Loans Company). If one is added, its status is `edge_case`, even
  when the publisher is also a department, and the guard then fails. A
  folder for an intergovernmental organisation such as the OECD also waits.
- A new package that falls in a row of the amendment's table, in an existing
  folder of any status or in a new folder marked `government`, follows the
  proposed treatment of every row of that table that applies to it, and its
  pull request names those rows.

Do not put Microcosm work in Chronicle:

- no cross-source reconciliation
- no aging to a build year
- no imputation
- no support-aware target activation
- no solver-ready target construction
- no target profiles or model-measurement bindings
- no PolicyEngine-computed values stored as facts

Chronicle records every fact's publisher reference period. Consumers own and
enforce any declaration that aligns those facts to another period; Chronicle
returns the published level and never an aligned number.

Only approved Chronicle agent roles in `.github/chronicle-agents.yml` should add or
modify source packages or contract schemas. Source-data PRs
need deterministic validation plus the listed Chronicle judge reviews before merge.
