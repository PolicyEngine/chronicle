# Chronicle Agent Rules

Chronicle is a source-backed fact store. It may parse publisher artifacts, normalize
representation, and preserve provenance. Selection and measurement contracts live
in consumers such as Microcosm.

Every fact value must trace to a publisher. The boundary is who asserted the
value, not level versus projection: a government's own projection (CBO
baseline, BFP outlook, SSA trustees) is a fact typed
`assertion: source_projection`. PolicyEngine-computed values — aged, uprated,
forecast, or reconciled levels — are never Chronicle facts.

Chronicle admits only government-produced records. Before adding a source
folder or package, confirm the publisher is part of a government and add or
update its entry in `docs/source-publishers.yaml`. `tests/test_source_publishers.py`
fails on an unclassified folder and on a new folder marked non-government or
edge case. It trusts the status you write and reads folder entries only, so
check the folder's publisher and each package's publisher yourself. Do not add records from trade associations, charities, think
tanks, universities, firms, or aggregators that republish government data:
take the series from the government publisher instead. Comparisons against
outside scores belong in PolicyEngine/policyengine-scorecard, not here. Six
existing non-government folders (`centax`, `ici`, `isc`, `kff`, `tpa`, `ucl`)
stay until their migration is ruled on. A new folder for a central bank,
regulator, public body, or supranational body is marked `edge_case`, even
when the publisher is also a department, and waits for a ruling. Three more
questions await a ruling: a government's estimates of a policy change, work a
government body commissions and publishes, and government records on a
third-party host. Until then, a new package in an existing edge-case folder,
or of those three kinds, follows the proposed treatment (name the government
body as publisher and prefer the government-hosted copy), and its pull
request says so. All of these are
listed in the 2026-10-21 amendment to `docs/adr-chronicle-facts-only.md`.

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
