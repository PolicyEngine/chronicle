# PE UK source checklist: uk-data targets → Chronicle packages

Tracker for the migration of every calibration-target family in
`policyengine-uk-data` (pinned ref for the migration:
[`ebf733c`](https://github.com/PolicyEngine/policyengine-uk-data/tree/ebf733c6ee7c0cea0afa7098bf4fbbe9922814bb),
2026-07-26) onto Chronicle source packages. Scope issues:
[#132](https://github.com/PolicyEngine/chronicle/issues/132) (wave 1, production
149-target surface), [#133](https://github.com/PolicyEngine/chronicle/issues/133)
(wave 2, remaining national registry; the consumer contract moved in
microcosm#707),
[#134](https://github.com/PolicyEngine/chronicle/issues/134) (wave 3, local
geography).

The consumption-tax extension in [#322](https://github.com/PolicyEngine/chronicle/issues/322)
widens the preserved ONS Consumer Trends workbook to every division and class,
national/domestic totals and annual tourism flows, and adds DESNZ road fuel by
vehicle type and fuel at country/region grain for 2005–2024. See
[UK consumption-tax source facts](uk-consumption-tax-facts.md) for selectors,
units, unavailable markers and methodology.

Issue 313's current-edition export grows the default bundle from 426,058 to
1,000,748 facts (+574,690; +134.9%; 2.35 times the previous volume) and from 278
to 318 packages, including the New Zealand and consumption sources already on main. The
[UK source catalogue](../packages/uk_local_2025_sources.md) records the exact
replacement scopes and retained historical archives; consumers should assess
ingestion costs before updating a Microcosm pin.

Status vocabulary:

- **ported** — the publisher's facts live in the linked Chronicle PR.
- **excluded (computed)** — the uk-data value is PolicyEngine-computed
  (uprating, flat-fill, share-split, rate×count product, cross-source
  composition); the facts-only ADR (`docs/adr-chronicle-facts-only.md`) keeps it
  out of Chronicle and the computation becomes a Microcosm-side declaration.
  Where the row says **base facts ported**, every publisher input the
  computation needs is in Chronicle, so a consumer can rebuild the value
  without Chronicle having computed it.
- **no publisher column / no publisher measure** — the artifact is pinned and
  parsed, but the publisher simply does not print the quantity uk-data uses.
  Resolving the affected target is a Microcosm contract decision, not a sourcing gap.
- **blocked** — the publisher source cannot be obtained (lost, never cited, or
  never published as a table), so the family stays out of Chronicle until a
  source surfaces. Each blocked row states what was tried.

"Source reuse / notes" says whether the Chronicle package ingests the
byte-for-byte artifact uk-data used, or had to re-pin because uk-data's source
was runtime-downloaded, link-rotted, or transcribed from a page.

## Target families — full inventory

One table for every calibration-target family in uk-data, national and local.
The local families (constituency and local-authority grain) emit no registry
`Target()`s: they are loss-matrix inputs read from committed per-area CSVs, so
their parity is measured against
`datasets/local_areas/{constituencies,local_authorities}/loss.py` and
`targets/sources/la_council_tax.py` rather than against the target registry.

Every family below is either **ported**, **excluded (computed)** with its
publisher base facts ported, or **blocked** with the reason the publisher source
cannot be obtained. Nothing in uk-data is absent from this table.

| uk-data family (module) | targets | status | Chronicle package(s) | PR | source reuse / notes |
|---|---|---|---|---|---|
| Region×age population ([`ons_demographics.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/ons_demographics.py)) | 142 `ons/{region}_age_{band}` | **ported** | `ons-mye-2023-uk-countries`, `ons-mye-2023-england-regions`, `ons-mye-2024-uk`, `ons-uk-population-projections-2024` | [#137](https://github.com/PolicyEngine/chronicle/pull/137) | **Replaced.** uk-data reads a committed `demographics.csv` with no artifact lineage (the SNPP has no stable machine-readable URL). Chronicle packages the publisher MYE workbooks ([mid-2023 UK](https://www.ons.gov.uk/peoplepopulationandcommunity/populationandmigration/populationestimates/datasets/populationestimatesforukenglandandwalesscotlandandnorthernireland), [mid-2023 E&W regions](https://www.ons.gov.uk/peoplepopulationandcommunity/populationandmigration/populationestimates/datasets/estimatesofthepopulationforenglandandwales), mid-2024 UK) and the [2024-based NPP principal](https://www.ons.gov.uk/peoplepopulationandcommunity/populationandmigration/populationprojections/datasets/z1zippedpopulationprojectionsdatafilesuk) at single year of age; the fixture's 10-year bands (proven exhaustive, `_age_80_89` = 80+) are a Microcosm-side mapping. |
| OBR EFO receipts + expenditure ([`obr.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/obr.py)) | ~28 realized `obr/*` | **ported** | `obr-efo-receipts-march-2026`, `obr-efo-expenditure-march-2026` (FY2024–30 until [chronicle#397](https://github.com/PolicyEngine/chronicle/issues/397), which leaves them FY2024-25, and FY2025-26 for sheet 3.10's seven duties; the years after are in `obr-efo-receipts-october-2026` and `obr-efo-expenditure-october-2026`, which carry the whole council tax block, including the GB receipts total, the accruals adjustment and the high-value surcharge rows) | [#139](https://github.com/PolicyEngine/chronicle/pull/139) | **Same bytes.** uk-data commits the March-2026 EFO workbooks under `storage/obr_efo/` (obr.uk 403s CI); the Chronicle artifacts are sha256-identical to them (`f65b6cb7…`, `700bfd70…`), double-fetched from [obr.uk](https://obr.uk/efo/economic-and-fiscal-outlook-march-2026/) on a residential connection. |
| ONS savings interest ([`ons_savings.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/ons_savings.py)) | 1 `ons/savings_interest_income` | **ported** | `ons-savings-interest-income` (8 facts, 2018–2025) | [#139](https://github.com/PolicyEngine/chronicle/pull/139) | **Same series, pinned snapshot.** Both read the [HAXV/UKEA series](https://www.ons.gov.uk/economy/grossdomesticproductgdp/timeseries/haxv/ukea); uk-data downloads at runtime and flat-fills the last actual through 2029 (**excluded, computed**); Chronicle pins the 2026-06-30 CSV release bytes. |
| Household types ([`ons_households.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/ons_households.py)) | household-type counts | **ported** | `ons-families-households-2025` (816 facts: Table 7 households by type, Table 5 household size, and, from [#235](https://github.com/PolicyEngine/chronicle/issues/235), Tables 1 and 3 families by family type and presence of children / number of dependent children with the published CI± half-widths and CV-category guards, UK, 2018–2025); `ons-households-by-type-country-2025` (1 fact, Scotland 2025 couple households with 3+ dependent children) | [#139](https://github.com/PolicyEngine/chronicle/pull/139), [#196](https://github.com/PolicyEngine/chronicle/issues/196) | **Same UK artifact plus country worksheet add-on.** The UK row uses `familiesandhouseholdsuk2025.xlsx` from [Families and households](https://www.ons.gov.uk/peoplepopulationandcommunity/birthsdeathsandmarriages/families/datasets/familiesandhouseholdsfamiliesandhouseholds). The #196 add-on pins [Households by type of household and family, regions and GB constituent countries](https://www.ons.gov.uk/peoplepopulationandcommunity/birthsdeathsandmarriages/families/datasets/householdsbytypeofhouseholdandfamilyregionsofenglandandgbconstituentcountries) and ports Scotland worksheet cell `B21`: 57 thousand couple households with 3+ dependent children in 2025 (`survey_aggregate`, LFS). |
| Salary-sacrifice relief ([`hmrc_salary_sacrifice.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/hmrc_salary_sacrifice.py)) | 3 `hmrc/salary_sacrifice_*`; #196 gross contribution base | **ported; contribution base has no publisher measure** | `hmrc-salary-sacrifice-relief-2024-25` (85 facts, TY2024-25), `hmrc-pension-contribution-relief-2023-24` (85 facts, TY2023-24) | [#139](https://github.com/PolicyEngine/chronicle/pull/139), [#196](https://github.com/PolicyEngine/chronicle/issues/196), [#302](https://github.com/PolicyEngine/chronicle/issues/302) | **Updated — uk-data's asset is dead; its archived copy is ported.** uk-data pins `media/687a294e…/Tables_6_1_and_6_2.csv`, which now returns `{"status":"gone"}` (its runtime download silently drops the targets). Chronicle packages the current asset from [Private pension statistics](https://www.gov.uk/government/statistics/personal-and-stakeholder-pensions-statistics) (updated 2026-07-30), every Table 6.1/6.2 row since [#302](https://github.com/PolicyEngine/chronicle/issues/302). uk-data's asset is the July 2025 edition (tax year 2023-24); its [UK Government Web Archive capture](https://webarchive.nationalarchives.gov.uk/ukgwa/20250731165355/https://assets.publishing.service.gov.uk/media/687a294e312ee8a5f0806b6d/Tables_6_1_and_6_2.csv) is `hmrc-pension-contribution-relief-2023-24`, so the rows uk-data reads are Chronicle facts at the publisher's 2023-24 (uk-data keys them at 2024). uk-data's ×1.03 growth uprating and #196's £24.72bn salary-sacrifice contribution base are **excluded (computed / no publisher measure)**; the current HMRC table prints relief values, not gross contributions. |
| CGT ([`hmrc_cgt.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/hmrc_cgt.py)) | CGT totals and distributions by gain, income, region, age, asset type, holding period, residential reporting channel, carried interest, and BADR/Investors’ Relief | **ported** | `hmrc-cgt-statistics-2026` (342 facts); `hmrc-cgt-size-of-gain-2026` (51); `hmrc-cgt-gain-by-income-2026` (290); `hmrc-cgt-country-region-2026` (84); `hmrc-cgt-age-2026` (60); `hmrc-cgt-asset-type-2026` (171); `hmrc-cgt-residential-property-2026` (268); `hmrc-cgt-carried-interest-2026` (68); `hmrc-cgt-badr-ir-2026` (126) | [#139](https://github.com/PolicyEngine/chronicle/pull/139), [#196](https://github.com/PolicyEngine/chronicle/issues/196), [#202](https://github.com/PolicyEngine/chronicle/pull/202), [#272](https://github.com/PolicyEngine/chronicle/issues/272), [#287](https://github.com/PolicyEngine/chronicle/issues/287) | **Updated to the 2026 release across Tables 1–9.** Table 7 records sample-based TY2023-24 disposal counts, proceeds, and gains for financial and non-financial asset types and published holding-period bands. Table 8 records TY2023-24 through TY2025-26 residential-property taxpayers, returns, disposals, gains, and tax by reporting channel, taxpayer type, and tax month; each named month covers the 6th through the 5th. Table 9 records carried-interest taxpayers, gains, and tax for TY2023-24 and TY2024-25, plus the TY2024-25 gain-size and age distributions. Table 4 records BADR/Investors’ Relief taxpayers, qualifying gains, and tax by qualifying-gain band for TY2021-22 through TY2024-25; the distinct concepts separate these relief claims from all CGT. Chronicle preserves `[Unavailable]`, `[Less than 1]`, and `[Fewer than 1]` cells without emitting numeric facts. Repeated publisher margins retain distinct table lineage and equal values. HMRC replaces attachment URLs in place, so each manifest pins the 2026 bytes and checksum. Target selection, asset imputation, and calibration remain Microcosm-owned. |
| SPI income bands ([`hmrc_spi.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/hmrc_spi.py)) | 4 `hmrc/spi_*` | **ported** | `hmrc-spi-income-bands-2023` (182 facts, Tables 3.6/3.7, TY2023-24) | [#139](https://github.com/PolicyEngine/chronicle/pull/139) | **Re-pinned.** uk-data's docstring cites the summarised-accounts page; Chronicle pins the [SPI collated tables ODS](https://www.gov.uk/government/statistics/personal-incomes-statistics-for-the-tax-year-2023-to-2024) that actually carries the 13 bands × 7 income types — the same artifact Microcosm's national HMRC stage parses (single-homing candidate). The ×1.9 property-income scale and uprated projections are **excluded (computed)**. |
| Benefit cap ([`dwp.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/dwp.py)) | `dwp/benefit_capped_households`; #196 total reduction | **ported; total reduction excluded (computed)** | `dwp-benefit-cap-november-2025` (15 facts, Table 4, Nov-2025) | [#139](https://github.com/PolicyEngine/chronicle/pull/139), [#196](https://github.com/PolicyEngine/chronicle/issues/196) | **Same publication, from bytes.** uk-data hand-transcribes 110,637 from the [Nov-2025 publication](https://www.gov.uk/government/statistics/benefit-cap-number-of-households-capped-to-november-2025) HTML; Chronicle parses the ODS (110,637 is the GB Total row) plus the 13 amount-capped bands. uk-data's £320.9m annualized reduction is **not** a publisher row and remains **excluded (computed)** — a midpoint-by-band annualization Microcosm can re-declare over the ported band distribution. |
| Two-child limit ([`dwp.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/dwp.py)) | 11 `dwp/uc/two_child_limit/*` | **ported** | `dwp-uc-two-child-limit-2025` (92 facts, tables 01/03A/03B/04A/04B, Apr-2025) | [#139](https://github.com/PolicyEngine/chronicle/pull/139) | **Same publication, from bytes.** uk-data hand-transcribes from the [April-2025 publication](https://www.gov.uk/government/statistics/universal-credit-claimants-statistics-on-the-two-child-limit-policy-april-2025) HTML; Chronicle parses the ODS data tables, adding the exception-granted rows uk-data skips. uk-data's `{2026: …}` timing on Apr-2025 values is a Microcosm-side declaration. |
| PIP daily-living awards ([`dwp.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/dwp.py)) | `dwp/pip_dl_{standard,enhanced}_claimants` (1,283,000 / 1,608,000 at 2025) | **ported** | `dwp-pip-daily-living-foi-2025` (2 facts, month 2025-01) | [#141](https://github.com/PolicyEngine/chronicle/pull/141) | **Re-pinned — scoping correction (2026-08-07):** uk-data cites [PIP statistics to January 2026](https://www.gov.uk/government/statistics/personal-independence-payment-statistics-to-january-2026), but that publication's tables carry clearance/journey statistics only. The true publisher is DWP FOI response **FOI2025/24990** (caseload at end-January 2025, PIP administrative data), published via [WhatDoTheyKnow](https://www.whatdotheyknow.com/request/personal_independence_payment_pi_7); its host blocks automated fetches, so the PDF was downloaded manually in a browser and its sha256 pins the bytes. Publisher scope carried as constraints: DWP policy ownership (England, Wales and Abroad), working-age, normal rules only. |
| ESA/JSA claimants ([`dwp.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/dwp.py)) | `dwp/esa_claimants`, `dwp/esa_contrib_claimants`, `dwp/esa_income_claimants`, `dwp/jsa_claimants` | **ported** | `dwp-benefit-statistics-february-2026` | [#141](https://github.com/PolicyEngine/chronicle/pull/141) | **Same publication, archived HTML.** The [Feb-2026 statistical summary](https://www.gov.uk/government/statistics/dwp-benefit-statistics-february-2026/dwp-benefit-statistics-february-2026) is HTML-only (data otherwise via Stat-Xplore); the summary quotes 620,000 / 180,000 / 71,000 exactly at Aug-2025. uk-data's ESA total 999,000 is Stat-Xplore precision — the publisher emits "1 million"; the ported fact follows the publisher, the delta is enumerated in the PR. |
| VOA council tax stock ([`voa_council_tax.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/voa_council_tax.py)) | 99 `voa/council_tax/{region}/{band,total}` (E&W) | **ported** | `voa-council-tax-bands-2025` | [#141](https://github.com/PolicyEngine/chronicle/pull/141) | **Same artifact, pinned.** uk-data regex-discovers the Summary Tables workbook URL from the [VOA stock of properties 2025 page](https://www.gov.uk/government/statistics/council-tax-stock-of-properties-2025) at runtime (no committed fallback); Chronicle pins the workbook bytes (sheet CTSOP2.0). The valuation list counts every banded dwelling, exempt, empty and second homes included; the councils' own taxbase returns, which count the dwellings charged, are ported beside it by [#262](https://github.com/PolicyEngine/chronicle/issues/262) (LA council tax row below). This package stays as the parity series. |
| Scotland council tax bands ([`voa_council_tax.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/voa_council_tax.py)) | 9 `voa/council_tax/SCOTLAND/*` | **ported** | `scotgov-council-tax-bands-2025` (297 facts); `scotgov-council-tax-bands-2024`, `scotgov-council-tax-bands-2023` (297 each) | [#141](https://github.com/PolicyEngine/chronicle/pull/141), [#262](https://github.com/PolicyEngine/chronicle/issues/262) | **Same artifact, pinned.** uk-data downloads the [CTAXBASE 2025 chargeable-dwellings workbook](https://www.gov.scot/publications/council-tax-datasets/) with a hardcoded band-share fallback (total 2,623,149 × 2024-25 shares) when gov.scot blocks it — the fallback is **excluded (computed)**; Chronicle pins the September-2025 workbook bytes. #262 adds the 32 council-area rows of each workbook in their own record set, with the Scotland row's concepts, measure ids and period, and the September 2023 and 2024 workbooks in the same shape. The Scotland row is the publisher's sum of the council rows, cell for cell. |
| Scottish child payment budget ([`scottish_government.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/scottish_government.py)) | `sss/scottish_child_payment` | **ported** | `scotgov-scottish-budget-social-security-assistance-2026` | [#141](https://github.com/PolicyEngine/chronicle/pull/141) | **Same publication, published years only.** [Scottish Budget 2026-27](https://www.gov.scot/publications/scottish-budget-2026-2027/pages/6/) Table 5.08 values for 2024–2026 (£455.8m / £471.0m / £484.8m). uk-data's 2027–2029 series (`471.0e6 × 1.03^(y−2025)`) is **excluded (computed)**. |
| NTS vehicle availability ([`nts_vehicles.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/nts_vehicles.py)) | 3 `nts/households_*_vehicle*` | **ported** | `dft-nts-vehicle-ownership-2024` (81 facts, NTS0205a, 27 single-year rows 1951–2024) | [#141](https://github.com/PolicyEngine/chronicle/pull/141) | **Re-pinned to publication table.** uk-data hand-transcribes rounded 22%/44%/34% from [NTS 2024](https://www.gov.uk/government/statistics/national-travel-survey-2024) and multiplies by a hand-transcribed 29.6m UK households — the products are **excluded (computed)**; Chronicle ports the publisher shares at full precision (2024: 21.78/44.25/33.97). NTS covers England-resident households; applying its shares UK-wide is a Microcosm-side declaration. The five combined-period rows (1985-86 … 1998-2000) are a named exclusion (no calendar-year period representation). |
| Bus fares ([`consumption.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/12a1e028afee/policyengine_uk_data/datasets/imputations/consumption.py)) and subsidy ([`services.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/12a1e028afee/policyengine_uk_data/datasets/imputations/services/services.py)) | Published passenger journeys, revenue, support, and NTS trip rates by income and age | **ported at publisher support** | `dft-bus01-passenger-journeys-2025` (804 facts); `dft-bus05i-revenue-support-2025` (102 facts, FY2023-25); `dft-nts0303-mode-trips-2025` (9 facts, CY2023-25); `dft-nts0601-age-mode-trips-2025` (81 facts, CY2023-25); `dft-nts0705-local-bus-trips-2024` (24 facts, CY2023-24); `dft-bus0415-fares-index-2026` (104 facts, 13 quarter ends Mar-2023 to Mar-2026) | [#202](https://github.com/PolicyEngine/chronicle/pull/202), [#274](https://github.com/PolicyEngine/chronicle/issues/274) | **Publisher facts replace hardcoded anchors.** BUS01 carries all passenger journeys from FY2004-05 through FY2024-25 across England, London, metropolitan and non-metropolitan areas, the nine English regions, and three urban-rural classes. It also carries older or disabled and total concessionary journeys from FY2007-08 for the 13 geographies that BUS01c publishes. BUS05ai carries passenger fare receipts, gross public transport support, and gross operating revenue where DfT publishes values; BUS05bi carries net public transport support, concessionary reimbursement, Bus Service Operators Grant, additional funding to operators, and fare-cap funding. London's all-zero BSOG series is omitted under the all-zero-series rule. NTS0303 and NTS0601 carry trips per person for London bus, other local bus, and all modes for all ages and nine age bands. NTS0705 supplies the income-quintile split, and BUS0415 supplies eight fare-index series. DfT does not cover Northern Ireland, DfT marks some BUS05 cells `[z]` as not applicable, and the NTS 2025 digital diary creates a survey-method break. Fare-paying journeys, support reconciliation, revenue per journey, NTS mode combinations, period alignment, and any England-to-UK estimate remain consumer calculations. |
| Road-fuel volume (`road_fuel_volume.py`) and LCFS fuel-price anchors (`lcfs_consumption_anchors.json`) | HMRC petrol/diesel clearances; DESNZ weekly/monthly/annual pump prices and weekly duty rate; licensed-car fuel type | **ported** | `hmrc-hydrocarbon-oils-quantities-june-2026`; `desnz-weekly-road-fuel-prices-september-2026`; `desnz-monthly-annual-road-fuel-prices-august-2026`; `dft-veh1103-cars-fuel-type-2025` | [#255](https://github.com/PolicyEngine/chronicle/pull/255) | **Publisher facts replace hand-copied volume and price anchors.** Weekly observations use ISO-week periods with exact observation-date coverage; monthly and annual rows retain their publisher aggregation. The DfT facts are end-December stock snapshots. Chronicle emits fuel-type counts, not a computed ICE share; share construction and donor-to-solve-year alignment remain consumer-owned. |
| Devolved bus journeys and finance (Microcosm #890 successor to #790) | Scotland, Wales, and Northern Ireland bus journeys, fare revenue and public support | **ported where published; Wales support is the local-authority route only and Wales fare revenue is not published** | `scotgov-bus-coach-statistics-2023-24`; `scotgov-bus-coach-statistics-2024-25`; `welshgov-bus-statistics-2024-25`; `welshgov-transport-revenue-outturn-2024-25`; `dfi-ni-public-transport-statistics-2025-26` (14 receipts and 7 Ulsterbus journey cells); `dfi-ni-public-transport-statistics-2024-25` (6 older-only combined Metro/Glider journey cells); `dfi-ni-bus-concessionary-journeys-2024-25`; `nithc-annual-report-accounts-2024-25` | [#255](https://github.com/PolicyEngine/chronicle/pull/255), [#257](https://github.com/PolicyEngine/chronicle/issues/257), [#274](https://github.com/PolicyEngine/chronicle/issues/274) | Scotland now runs to FY2024-25 on the 2025 edition, including passenger revenue, government support, support components, and the fare index. Wales's finance split comes from the StatsWales roads and transport revenue outturn rather than the Public Service Vehicles release. It covers concessionary fares and support to operators for 22 authorities and the Wales total. Welsh Government funding paid directly to operators sits outside that return, and Wales publishes no bus fare-receipts fact. DfI Figure 6 supplies Northern Ireland full-fare concession journeys for FY2019-20 through FY2024-25 under its SmartPass definition. Chronicle does not subtract them from total journeys to infer fare-paying journeys. Northern Ireland's financial amount comes from the Northern Ireland Transport Holding Company's audited accounts and covers bus and rail together, so each such fact carries `mode_scope: all_public_transport`. Neither DfI nor NITHC publishes a bus-only split. |
| Rail subsidy and fares (Microcosm #890 successor to #790) | ORR total support, support by source/recipient, fare income, and fares index | **ported** | `orr-government-support-7270-2024-25`; `orr-government-support-7271-2024-25`; `orr-rail-finance-7223-2024-25`; `orr-rail-fares-7180-2026` | [#255](https://github.com/PolicyEngine/chronicle/pull/255) | Table 7270 column N is the broad total including operational, enhancements and miscellaneous support. Table 7271 is the operational-funding source/recipient matrix and must not be substituted for that total. Which measure the rail scaler binds remains Microcosm-owned. |
| Domestic-energy margins (`need_energy_targets.json`) and LCFS expenditure/price controls (`lcfs_consumption_anchors.json`) | NEED gas/electricity consumption; DESNZ national and subnational consumption and meter counts; QEP prices and bills; Ofgem cap levels; ONS COICOP 04.5, 07.2.2 and 07.3.2 expenditure; census central-heating counts | **ported** | `desnz-need-england-wales-2023`; `desnz-need-scotland-2023`; `desnz-need-england-wales-2024`; `desnz-need-scotland-2024`; `desnz-energy-trends-domestic-electricity-2026`; `desnz-energy-trends-domestic-gas-2026`; `desnz-subnational-electricity-consumption-2024`; `desnz-subnational-gas-consumption-2024`; `desnz-qep-electricity-annual-bills-2026`; `desnz-qep-electricity-unit-fixed-costs-2026`; `desnz-qep-gas-annual-bills-2026`; `desnz-qep-gas-unit-fixed-costs-2026`; `ofgem-energy-price-cap-q1-2024`; `ofgem-energy-price-cap-levels-2024-2026`; `ons-consumer-trends-current-price-september-2026`; `ons-census2021-ts046-central-heating-ltla`; `nrs-census2022-uv407-central-heating-council-area` | [#255](https://github.com/PolicyEngine/chronicle/pull/255), [#257](https://github.com/PolicyEngine/chronicle/issues/257), [#270](https://github.com/PolicyEngine/chronicle/issues/270) | NEED carries publisher means and medians by income, tenure and property type, including explicit all-dwellings Scotland totals; the 2024 packages retain the 2023 packages' source-table scope. DESNZ Energy Trends supplies published national domestic electricity and gas consumption from 2022 through the latest release period. The subnational packages preserve published 2023 and 2024 domestic consumption and meter rows; the blank 2023 and explicit-zero 2024 Isles of Scilly, Orkney and Shetland cells are omitted consistently under the all-zero observation rule. The [annual domestic energy bills tables](https://www.gov.uk/government/statistical-data-sets/annual-domestic-energy-price-statistics) and the [March 2026 QEP timetable](https://assets.publishing.service.gov.uk/media/69ca357a4a06660f085443c1/quarterly-energy-prices-march-2026.pdf) classify Tables 2.2.1, 2.2.4, 2.3.1 and 2.3.4 as annual: Chronicle keeps their calendar-year and financial-year observations and marks the requested quarterly price facts publisher-unavailable. The electricity packages cover standard metering only; Economy 7 is a separate tariff/metering arrangement outside #270's payment-method metrics. ONS Consumer Trends now carries the 04.5.1 electricity, 04.5.2 gas, 04.5.3 liquid-fuels and 04.5.4 solid-fuels subclasses alongside 04.5 and the transport rows; annual and quarterly facts use distinct period types and keep `coicop` as a row dimension. ONS TS046 and NRS UV407 preserve each census's non-zero published central-heating categories at local-authority grain; TS046's all-zero `does_not_apply` category is excluded. The classifications differ, and Chronicle does not infer a gas-connected share from mixed-heating categories. The Ofgem cap-level package covers every charge restriction period from 2024-Q1 to 2026-Q4, all fourteen charge restriction regions plus the GB average, three payment methods, both electricity metering arrangements and gas. It and the earlier `ofgem-energy-price-cap-q1-2024` package sit on different VAT bases: the news-page rates include VAT and carry no `vat_treatment` filter, while the regional levels exclude it and only the GB rows carry both. Levelisation equalises direct debit and prepayment and leaves standard credit its own allowance. Ofgem publishes the levels in pounds per customer per year at nil and benchmark consumption. Daily and per-kWh forms, cross-source period and geography alignment, and the final volume, price and connection-share contracts remain consumer-owned. |
| Bus-use incidence (Microcosm #890 stage I) | Share of people by frequency of local bus use | **ported** | `dft-nts0313-mode-use-frequency-2025`; `dft-nts0621-local-bus-use-frequency-2025` | [#257](https://github.com/PolicyEngine/chronicle/issues/257) | NTS0313 gives the seven publisher frequency bands for every mode and year to 2025, England; NTS0621 gives the same bands for local bus among people aged 60 and over. DfT publishes no frequency-of-use breakdown by region, rural-urban area type or household income: the NTS99 and NTS07 series report trips and distance, not use frequency. Which band counts as a bus user, and how the shares are applied to households, are consumer declarations. |
| Public sector employment ([`ons_public_sector_employment.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/ons_public_sector_employment.py)) | 1 `ons/public_sector_employment` (5.90m 2023 / 5.94m 2024) | **ported** | `ons-public-sector-employment-2026` (12 facts, Table 1 headcount by sector, Dec-2023 + Dec-2024) | [#141](https://github.com/PolicyEngine/chronicle/pull/141) | **Re-pinned to dataset — vintage revised by ONS.** uk-data hand-transcribes headline headcounts from the [PSE bulletin `/latest`](https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/publicsectorpersonnel/bulletins/publicsectoremployment/latest) (no fixed vintage); Chronicle pins the March-2026 [reference table](https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/publicsectorpersonnel/datasets/publicsectoremploymentreferencetable), where reclassifications have revised the series to 6,089k (Dec 2023) / 6,146k (Dec 2024) total public sector. The pre-revision vintage stays portable via the backfill lane. |
| UC payment distribution ([`dwp.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/dwp.py) → `utils/uc_data.py`) | 104 `dwp/uc_payment_dist/*` | **ported** | `dwp-uc-payment-distribution-april-december-2025` (1,215 facts, 27 bands × 5 family types × 9 months, Stat-Xplore; the `£1500.01 or over` band applies to months up to August 2022 only and is not ported; the May-2025 snapshot package is retired) | [#141](https://github.com/PolicyEngine/chronicle/pull/141), [#234](https://github.com/PolicyEngine/chronicle/issues/234) | Monthly history covers the April–December 2025 caseload averaging window, including the `No payment` (nil-award) band per family type. uk-data parses a committed provisional export with no API provenance; its open `£2500.01 or over` band parses to NaN (4 impossible `nan_to_nan` targets) — here it is an ordinary category. Band identities are exact publisher labels; the ×12 annualization is Microcosm-side. |
| UC claimants by children ([`dwp.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/dwp.py)) | 5 `dwp/uc/claimants_with_{n}_children` | **ported** | `dwp-uc-households-children-april-december-2025` (72 facts, Stat-Xplore) | [#141](https://github.com/PolicyEngine/chronicle/pull/141), [#187](https://github.com/PolicyEngine/chronicle/issues/187) | Monthly history now covers the April–December 2025 caseload averaging window. Digit categories carry integer `number_of_children` constraints; `5 or more` and the unknown tail stay categorical (uk-data merged the tail into its `5+`). Raw revised publisher cells are preserved. |
| UC claimants by family type ([`dwp.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/dwp.py)) | 4 `dwp/uc/claimants_{family_type}` | **ported** | `dwp-uc-households-family-type-april-december-2025` (162 facts, Stat-Xplore: five family types plus the separately published Total for April–December 2023, 2024, and 2025); [#233](https://github.com/PolicyEngine/chronicle/issues/233) crosses: `dwp-uc-households-family-type-child-entitlement-april-december-2025` (90 facts, family type × child element in the award), `dwp-uc-households-children-child-entitlement-april-december-2025` (144 facts, number of children × child element), `dwp-uc-households-family-type-payment-indicator-april-december-2025` (90 facts, family type × in payment / nil award); [#251](https://github.com/PolicyEngine/chronicle/issues/251) crosses, April 2023 to May 2026: `dwp-uc-households-family-type-payment-indicator-child-entitlement-april-2023-may-2026` (760 facts, family type × payment indicator × child entitlement), `dwp-uc-households-children-payment-indicator-child-entitlement-april-2023-may-2026` (1,216 joint facts, number of children × payment indicator × child entitlement, plus 608 publisher Total-over-child-entitlement facts as `total_benefit_units`) | [#141](https://github.com/PolicyEngine/chronicle/pull/141), [#187](https://github.com/PolicyEngine/chronicle/issues/187), [#233](https://github.com/PolicyEngine/chronicle/issues/233), [#247](https://github.com/PolicyEngine/chronicle/issues/247), [#251](https://github.com/PolicyEngine/chronicle/issues/251) | Family-type history covers the April–December windows from 2023 onward through the latest complete window, with the DWP Total kept as `total_benefit_units` rather than derived from detail cells. DWP's family-type 'with children' counts any verified child or young person under 20 in the household; the Child Entitlement cross carries the child-element concept and the Payment Indicator cross the nil-award split on the 2025 months, both as published. The #251 crosses cover all 38 months from April 2023 to May 2026; DWP emits their margin as a Total item and Chronicle does not sum the joint cells. In the #251 extracts from the 18 August 2026 release, DWP flags June 2024–February 2026 as revised (`r`) and March–May 2026 as provisional (`p`). Raw publisher counts only — uk-data's `undercount_relative` inflation is **excluded (computed)** and stays Microcosm-side. |
| UC element caseloads | Childcare, housing, LCW/LCWRA and carer benefit units, by payment indicator | **ported** | `dwp-uc-childcare-element-march-2021-may-2026` (252 facts: Table 1 total, single and couple households receiving the element and the Table 3 mean monthly amount, March 2021 to May 2026); [#259](https://github.com/PolicyEngine/chronicle/issues/259) crosses, January 2023 to May 2026, each element category × payment indicator plus DWP's Total over payment indicator: `dwp-uc-households-housing-tenure-payment-indicator-january-2023-may-2026` (492 facts), `dwp-uc-households-housing-entitlement-payment-indicator-january-2023-may-2026` (123 facts, housing entitlement 'Yes'), `dwp-uc-households-lcw-entitlement-payment-indicator-january-2023-may-2026` (492 facts), `dwp-uc-households-lcw-entitlement-group-payment-indicator-january-2023-may-2026` (123 facts, LCWRA at either rate), `dwp-uc-households-carer-entitlement-payment-indicator-january-2023-may-2026` (246 facts) | [#187](https://github.com/PolicyEngine/chronicle/issues/187), [#259](https://github.com/PolicyEngine/chronicle/issues/259) | DWP's “household” is normalized to the UC benefit unit; coverage is Great Britain (`K03000001`), matching the source. #259 retired the April–December 2025 housing package: its grouped recode of tenure codes 1–3 was labelled 'Social Rented Sector', and DWP's own Housing Entitlement 'Yes' value now carries the same cells, with each tenure and 'No Housing Entitlement' emitted separately. With it, the concept `dwp.uc_households_with_housing_entitlement` leaves the feed: bind `dwp.uc_households` with `housing_entitlement_tenure: 'Yes'` (none of its nine keys survive). The #187 LCWRA - Higher and carer April–December 2025 packages are retired too: their nine cells each equal the crosses' all-claims rows exactly, so `dwp.uc_households_with_lcwra_entitlement` and `dwp.uc_households_with_carer_entitlement` also leave the feed. 'LCWRA - Lower' is DWP's second LCWRA rate from April 2026; 'LCW or LCWRA' is zero throughout and not ported. Values of one variable overlap across packages ('Yes' spans the three tenures; 'LCWRA' spans Higher and Lower), so never sum over a variable's values. UC_Households has no childcare field, so the childcare count stays on the ODS publication and covers all claims; DWP publishes only a mean amount, and no total amount is computed. The May 2026 tables superseded the August 2025 package: its 54 semantic keys persist, 25 with revised values (up to 5,000), and its aggregate keys are re-minted. DWP flags June 2024–February 2026 revised (`r`) and March–May 2026 provisional (`p`). No Chronicle-side summation or annual averaging is introduced. |
| UC employment indicator | People on UC in and not in employment (PAYE) or self-employment | **ported** | `dwp-uc-people-employment-indicator-january-2023-may-2026` (162 facts) | [#259](https://github.com/PolicyEngine/chronicle/issues/259) | Stat-Xplore People on Universal Credit, banded employment indicator plus DWP's Total, person grain: both partners of a joint claim are counted, so these are not benefit-unit shares. UC_Households carries no earnings or employment field. DWP holds the latest month back until its next release, so May 2026 is 'Not available' for everyone and its two employment categories are not ported. |
| Housing Benefit caseload | HB claimants by client type (working/pension age), private or social rented sector, and accommodation type | **ported** | `dwp-hb-claimants-client-type-tenure-january-2023-february-2026` (456 facts), `dwp-hb-claimants-client-type-tenure-accommodation-type-september-2025-february-2026` (288 facts) | [#259](https://github.com/PolicyEngine/chronicle/issues/259) | Stat-Xplore Housing Benefit (Single Housing Benefit Extract), Great Britain, monthly to February 2026, the latest month on Stat-Xplore, with DWP's margins over both axes. Accommodation type (specified, temporary, other) is published from September 2025 only; earlier months carry no breakdown and none is ported. DWP's Glasgow City (tenure, February–October 2024) and Calderdale (LHA, since January 2024) misclassification notes are carried in the package headers. Complements the OBR `obr.housing_benefit` spend line. |
| Childcare programme anchors | Tax-Free Childcare annual top-up and annual/monthly child activity; funded early-education registered and eligible child measures | **ported; downstream activity and mutually exclusive target arithmetic excluded (computed)** | `hmrc-tax-free-childcare-march-2026` (126 facts: 108 monthly used-account child counts, 9 annual-unique child counts, 9 annual top-up flows); `dfe-funded-early-education-childcare-2026` (770 national child headline facts, 2011–2026) | [#219](https://github.com/PolicyEngine/chronicle/issues/219) | **Publisher cells only.** HMRC's April-2025 used-account definition break is an exact filter and constraint on every monthly fact; consumers combining months must select one `definition_regime`. Annual figures use the revised treatment from FY2024-25. DfE facts are third-week-of-January England stocks: raw entitlement and age labels are row constraints, while registration/eligibility and nursery/reception identities use explicit guarded source-column dimension declarations rather than column-name inference. Total and component columns have distinct concepts, and the release vintage is pinned in provenance. The TFC duration proxy, `379,029 + 242,453`, and `778,327 - 361,790` remain consumer computations; overlapping universal and working-parent universes are not reconciled. |
| Scotland UC households, child under 1 ([`dwp.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/dwp.py)) | 1 `dwp/scotland_uc_households_child_under_1` (14,000) | **ported** | `dwp-uc-scotland-youngest-child-april-december-2025` (207 facts, single year of age × 9 months, Stat-Xplore; the May-2025 snapshot package is retired) | [#141](https://github.com/PolicyEngine/chronicle/pull/141), [#234](https://github.com/PolicyEngine/chronicle/issues/234) | The age-0 row (14,412 in the retired May snapshot; 14,448 in the revised May 2025 cell of the history) is the precise value behind uk-data's rounded 14,000. Single-year cells differ from the published 0–4 band by 4 households — Stat-Xplore disclosure-control rounding, both publisher-emitted. |
| Land values ([`_land.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/_land.py), [`ons_land_values.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/ons_land_values.py), [`mhclg_regional_land.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/mhclg_regional_land.py)) | `ons/{household,corporate,}_land_value` + 11 regional | **ported** | `ons-national-balance-sheet-land-2025` (360 facts: Land AN.211 × 12 sectors × 1995–2024; total/households/NFCs are the parity series, the other nine sectors were added by chronicle#408) | [#141](https://github.com/PolicyEngine/chronicle/pull/141) | **Re-pinned to the dataset, vintage partially revised.** From the [2025-edition NBS reference tables](https://www.ons.gov.uk/economy/nationalaccounts/uksectoraccounts/datasets/thenationalbalancesheetestimates) (E44R/E44N/E43B). uk-data's totals match exactly for 2021–2023; its 2024 (£7,100,000m) approximated the published £7,117,771m; its 2020 household/corporate split matches no series in this edition (earlier vintage, since revised). **Excluded (computed):** flat-fills, the fixed 2020 share split, and the regional split over the unattributed prices×dwellings CSV. |
| Salary-sacrifice headcounts ([`obr.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/obr.py)) | `obr/salary_sacrifice_users_{total,below_cap,above_cap}` (7.7m / 4.3m / 3.3m at 2024) | **ported** | `hmrc-salary-sacrifice-reform-2029-headcounts` (6 facts) | [#141](https://github.com/PolicyEngine/chronicle/pull/141), [#302](https://github.com/PolicyEngine/chronicle/issues/302) | **Re-pinned + relabeled.** The publisher is the [HMRC salary-sacrifice reform policy paper](https://www.gov.uk/government/publications/salary-sacrifice-reform-for-pension-contributions-effective-from-6-april-2029/salary-sacrifice-reform-for-pension-contributions) (2025-12-04), not OBR; the paper says "latest available data" with no reference period, so the 2024 keying and the ×1.024 growth extension are **excluded (computed)** Microcosm declarations. Since [#302](https://github.com/PolicyEngine/chronicle/issues/302) the package also carries the paper's 290,000 employers operating salary sacrifice and its forgone NICs (£5.8bn in 2023-24, £8bn projected for 2030-31); the NICs figures do not match Table 6.2's £4.1bn for 2023-24, so they keep their own concept. |
| ISC private-school census ([`obr.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/obr.py)) | `obr/private_school_students` (557,000 flat 2018–2031) | **ported** | `isc-annual-census-2023` + `isc-annual-census-2024` (1 fact each) | [#141](https://github.com/PolicyEngine/chronicle/pull/141) | **Re-pinned + relabeled — closed the last wave-1 row of #132.** True publisher is the [ISC annual census](https://www.isc.co.uk/research/annual-census/) (`isc` source, not `obr`): January-2023 census 554,243 pupils; January-2024 census 556,551 (uk-data's 557,000 is this figure rounded). The 2018–2031 flat-fill is **excluded (computed)**. ISC's HTML pages block non-browser fetches; the report PDFs download normally. |
| SLC student support + borrower forecasts ([`slc.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/slc.py)) | 10 `slc/*` | **ported** | `slc-student-loan-borrower-forecasts-england-2025` (116 facts, EES Table 6a, AY2024/25–2029/30, `source_projection`), `slc-student-support-england-2025` (72 facts, Tables 3A + 4C(i), AY2013/14–2024/25) | [#155](https://github.com/PolicyEngine/chronicle/pull/155) | **Same sources, pinned.** uk-data scrapes the [EES permalink](https://explore-education-statistics.service.gov.uk/data-tables/permalink/6ff75517-7124-487c-cb4e-08de6eccf22d) at runtime (hardcoded `TESTING=1` snapshots otherwise) and reads [`slcsp052025.xlsx`](https://assets.publishing.service.gov.uk/media/691d9e662c6b98ecdbc5003f/slcsp052025.xlsx) live; Chronicle pins both artifacts. First `academic_year` consumers (period type registered in #136) — fact periods store the opening year; uk-data's END-year calendar keying is Microcosm-side. uk-data's whole-pound roundings of published £m amounts enumerated on the PR. |
| SLC loan repayments ([`slc_repayments.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/slc_repayments.py)) | 8 `slc/student_loan_repayment/*` (FY2024-25) | **ported** | `slc-student-loan-repayments-england-2025` (8 facts, corrected Table 1A, all plan columns), `slc-student-loan-repayments-{scotland,wales,northern-ireland}-2025` (1 each, archived HTML pages) | [#155](https://github.com/PolicyEngine/chronicle/pull/155) | **Same sources, pinned.** England from the **corrected** workbook [`slcsp012025_Corrected.xlsx`](https://assets.publishing.service.gov.uk/media/6943ee619273c48f554cf5c5/slcsp012025_Corrected.xlsx) uk-data hand-transcribed; its plan_2 and postgraduate values are FT+PT / Masters+Doctoral sums of the ported columns (reconcile to the penny). Countries from the HTML-only [Scotland](https://www.gov.uk/government/statistics/student-loans-in-scotland-2024-to-2025/student-loans-for-higher-education-in-scotland-financial-year-2024-25) / [Wales](https://www.gov.uk/government/statistics/student-loans-in-wales-2024-to-2025/student-loans-for-higher-education-in-wales-financial-year-2024-25) / [NI](https://www.gov.uk/government/statistics/student-loans-in-northern-ireland-2024-to-2025/student-loans-for-higher-education-in-northern-ireland-financial-year-2024-25) statistics pages, archived (post-correction vintage; SLC also publishes xlsx table workbooks — a zero-fact-delta re-pin candidate). |
| Housing rents ([`housing.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/housing.py)) | rate factors of `housing/rent_private`, `housing/rent_social`; #196 aggregate rent totals | **ported; aggregate totals excluded (computed)** | `ons-pipr-private-rent-march-2026` (5 facts: UK/England/Wales/Scotland average monthly private rent at Feb-2026, NI at Dec-2025), `mhclg-ehs-weekly-housing-costs-2023-24` (304 facts: EHS Annex Table 1.7, mean+median weekly housing costs × 5 tenures × 6 characteristic blocks + all-households, England, FY2023-24) | [#159](https://github.com/PolicyEngine/chronicle/pull/159), [#196](https://github.com/PolicyEngine/chronicle/issues/196) | **Base facts only — the targets themselves are rate×count products (excluded (computed)).** The £1,374/month is the [March-2026 PIPR bulletin](https://www.ons.gov.uk/economy/inflationandpriceindices/bulletins/privaterentandhousepricesuk/march2026) UK figure (archived bulletin HTML; the 17.8MB monthly workbook's ~1.9M-cell parse is operationally prohibitive per bundle build — regional/property-size averages are a named exclusion pending a row-filtered lane, LA grain is #134). The £118/week is [EHS 2023-24 rented sectors](https://www.gov.uk/government/statistics/english-housing-survey-2023-to-2024-rented-sectors) AT1.7 all-households social-renter mean (118.12, England). #196's private-rent and social-rent GBP aggregate totals are not publisher rows in these sources and remain downstream compositions over rate/count facts. |
| Housing mortgage payment ([`housing.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/housing.py)) | rate factor of `housing/total_mortgage` (£1,100/month); #196 aggregate mortgage total | **blocked — no source; aggregate total excluded** | — | — | uk-data cites the ONS **rent** bulletin for the £1,100/month average mortgage payment, and that bulletin carries no mortgage figure — the citation is mismatched and no publisher source for the value has been found (filed upstream as [policyengine-uk-data#453](https://github.com/PolicyEngine/policyengine-uk-data/issues/453)). The target stays out of Chronicle until one surfaces (UK Finance publishes mortgage-payment data behind membership access). The nearest sourced anchor is EHS AT1.7's all-mortgagors mean weekly housing costs (£222.42/week ≈ £964/month, England, ported in [#159](https://github.com/PolicyEngine/chronicle/pull/159)), which Microcosm could re-declare `total_mortgage` on instead. #196's £99bn mortgage aggregate is likewise not a direct publisher fact and is not ported. |
| UK-wide tenure counts ([`housing.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/housing.py)) | count factors of `housing/*` (7.5m mortgagors / 5.4m private renters / 5.0m social renters) | **excluded (computed); base facts ported** | `ons-census2021-ts054-tenure-lad`, `nrs-census2022-uv404-tenure-council-area`, `nisra-census2021-tenure-lgd` | wave-3 branch, [#196](https://github.com/PolicyEngine/chronicle/issues/196) | **Re-based, not blocked.** uk-data marks all three counts `~` UK-wide with no table citation. No single publisher table carries a UK-wide tenure count, and summing the three census legs is a PolicyEngine composition — so the UK-wide figures stay **excluded (computed)**. What changed in wave 3 is that the legs themselves are ported at local-authority grain for England and Wales, Scotland and Northern Ireland, so a consumer can compose the UK total from facts instead of from uk-data's approximations. An earlier revision called this blocked; that is no longer true. |
| SPP Review NI-relief bases ([`obr.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/obr.py)) | `obr/salary_sacrifice_{employee,employer}_ni_relief` (£1.2bn / £2.9bn at 2024) | **ported** | `hmrc-pension-contribution-relief-2023-24` | [#302](https://github.com/PolicyEngine/chronicle/issues/302) | **Re-sourced — same values, publisher table.** uk-data's pinned asset (`media/67ce0e7c…/2025_SPP_Review.pdf`) returns `status: not found` and has no Wayback snapshot. The same two values are HMRC private pension statistics Table 6.2 (July 2025 edition): NICs relief on salary-sacrificed contributions in tax year 2023-24, Class 1 primary (employee) £1.2bn and Class 1 secondary (employer) £2.9bn. They are also the values uk-data's `hmrc_salary_sacrifice.py` reads from that table for `hmrc/salary_sacrifice_{employee,employer}_nics_relief` (the salary-sacrifice relief row), so the two uk-data families duplicate each other. The ×1.03 uprating from 2024 is **excluded (computed)**. `hmrc-salary-sacrifice-relief-2024-25` carries the successor TY2024-25 values (employee £1.0bn / employer £3.4bn). |
| Constituency age ([`local_age.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/local_age.py)) | 8 `age/{band}` × 650 constituencies | **ported** | `ons-pcon24-population-by-age-2024` (10,925 facts, 575 E&W seats), `nrs-pcon24-population-by-age-2024-revised-2026` (220,248 across 2011–2024 and three sexes; 5,244 revised 2024 Persons cells on the established selector families for 57 Scottish seats), `nisra-pcon24-population-by-age-2024` (360, 18 NI seats) | wave-3 branch | **Replaced, and re-based to 2024 boundaries.** uk-data's `age.csv` is a 2020 [House of Commons Library](https://commonslibrary.parliament.uk/constituency-statistics-population-by-age/) extract on **2010** constituencies, with constituencies missing from the source filled from country mean age profiles and NI derived from SNPP via `demographics.csv` — all **excluded (computed)**, along with the 2010→2024 mapping matrix and the `×0.9` national consistency scaling. Chronicle pins each nation's own publisher at PCON24: ONS mid-2024 via Nomis `NM_2014_1` (quinary bands), NRS September 2026 revised special area tables (single year; the older 2024 active package is retired), NISRA PxStat `MYE01T013` (five year bands). All 650 seats resolve under all eight ten-year `record_set_spec_id` groups. |
| LA age ([`local_age.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/local_age.py)) | 8 `age/{band}` × 360 local authorities | **ported** | `ons-lad-population-by-age-2024` (7,220 facts, 361 authorities) | wave-3 branch | **Same publisher, pinned.** uk-data reads a committed export of Nomis [`pestsyoala`](https://www.nomisweb.co.uk/datasets/pestsyoala); Chronicle pins the API response for `NM_31_1` at mid-2024 — the one UK-wide dataset at this grain, carrying the 11 NI local government districts. 361 authorities against uk-data's 360; delta enumerated with the parity fixture. |
| Constituency / LA income ([`local_income.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/local_income.py)) | `hmrc/{employment,self_employment}_income/{count,amount}` at both levels | **ported; amounts have no publisher column** | `hmrc-spi-income-by-area-2023-24` (19,816 facts: 650 constituencies, 360 local authorities, 27 counties, 9 regions, 3 countries × 19 measures) | wave-3 branch | **Same publication, from bytes.** Tables 3.15 and 3.14 of the TY2023-24 [collated ODS](https://assets.publishing.service.gov.uk/media/69f1f17cc42061e837e3ac3b/Collated_Tables_3_12_to_3_15a_2324.ods), on PCON24 boundaries. Counts are published in thousands and the total-tax amount in £ millions; both carry `value_scale`. **There is no income-amount column** — the publisher gives count, mean and median per income type and an amount only for total tax — so the Microcosm contract's two `*_amount` targets have no publisher fact and uk-data's count × mean is **excluded (computed)**. `[Not available]` cells emit no fact; Isles of Scilly is suppressed in every column of 3.14, so it carries none. The 9 regions and 3 countries appear in both worksheets cell for cell and are ported once, from 3.15. |
| Constituency / LA UC ([`local_uc.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/local_uc.py)) | `uc_households` at both levels, `uc_hh_{n}_children` at constituency | **ported (GB households; NI claimants)** | `dwp-uc-households-by-constituency-payment-indicator-january-2025-may-2026` (21,488), `dwp-uc-households-by-local-authority-payment-indicator-january-2025-may-2026` (11,900), `dwp-uc-households-by-constituency-children-payment-indicator-january-2025-may-2026` (150,416), `dfc-ni-uc-statistics-may-2026` (1,189 monthly claimant facts, Jan-2023 to May-2026) | wave-3 branch, [#202](https://github.com/PolicyEngine/chronicle/pull/202) | **Same publisher measures, queried directly, by Payment Indicator.** Since chronicle#339 each area-month carries 'Yes' (an award paid) and 'No' (a nil award), whose sum is the all-claims count; the all-claims extracts of 7 October 2026 and the May 2025 snapshots before them are retired, with no legacy selector family. The pre-April-2019 unavailable child marker carries no households in these months and emits no facts. Stat-Xplore carries a first-class PCON24 field, so the GB constituency cut is on 2024 boundaries. uk-data's by-children split applies November-2023 country shares to 2025 GB totals — **excluded (computed)**; the publisher tabulates constituency × children directly. DfC supplementary Tables 6 and 7 carry 41 published months for 18 PCON24 constituencies and 11 local government districts, but the measure is **claimants, not households**. The May 2026 release supersedes May 2025: all 841 earlier area-months reappear, 583 values are revised, and 348 facts extend the series from June 2025 through May 2026. Chronicle keeps only the current release, so Microcosm receives one person-level `dfc_ni.uc_claimants` fact per area-month without a vintage selector; any household interpretation remains a Microcosm measurement decision. Two DWP publisher facts remain unported because they are not geography-keyed: the "Unknown" area row (8,623 households in May 2026), and the cross-cube marginal difference (in May 2026, 580 and 583 of 632 constituencies differ between the totals and children cubes for 'No' and 'Yes', median 3 and 4 and at most 18 households — DWP adjusts cells at source). |
| LA ONS income ([`local_la_extras.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/local_la_extras.py)) | `ons/equiv_net_income_{bhc,ahc}`, `ons/equiv_housing_costs` | **ported at MSOA; housing costs have no publisher measure** | `ons-small-area-income-msoa-fye2023` (29,056 facts: 7,264 MSOAs × 4 measures) | wave-3 branch | **Re-pinned to the current edition.** [FYE2023 estimates](https://www.ons.gov.uk/peoplepopulationandcommunity/personalandhouseholdfinances/incomeandwealth/bulletins/smallareamodelbasedincomeestimates/financialyearending2023) (released 2025-12-10) against uk-data's FYE2020 file. Published at **MSOA only** — no LA-grain table exists — so facts land at `geography_level: msoa` and the Microcosm contract's three `ons_income` targets move there. `provenance_class: model_output` (small-area model over the FRS; Microcosm's `frs_model_based_target_circularity` adjudication applies). **`ons.equiv_housing_costs` has no publisher fact at all** — there is no housing-costs measure; uk-data forms one as BHC−AHC, **excluded (computed)**, as are its unweighted mean of MSOA means, household-count multiplication and uprating factors. |
| LA tenure ([`local_la_extras.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/local_la_extras.py), [`ons_tenure.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/ons_tenure.py)) | `tenure/{owned_outright,owned_mortgage,private_rent,social_rent}` | **ported, UK-wide** | `ons-census2021-ts054-tenure-lad` (2,862), `nrs-census2022-uv404-tenure-council-area` (288), `nisra-census2021-tenure-lgd` (121), plus `ons-subnational-dwellings-by-tenure-2024` (4,425) as a separate dwelling series | wave-3 branch | **Concept-correct and UK-wide.** The targets count households, so all three census legs are ported: [TS054](https://www.nomisweb.co.uk/datasets/c2021ts054) (318 E&W districts), NRS UV404 (32 Scottish councils, via the UK Data Service export), NISRA HH_TENURE (11 NI districts, full eleven-category classification, not the four-category roll-up). Classifications differ by leg, so matching concepts share a publisher-neutral `record_set_spec_id` bucket and unmatched ones (Scotland's Shared Equity) keep their own. uk-data instead applies [SPREE](https://www.ons.gov.uk/peoplepopulationandcommunity/housing/datasets/subnationaldwellingstockbytenureestimates) percentages (England, **dwellings**) to census household counts — that product is **excluded (computed)**; SPREE itself is ported as `entity: dwelling` with its own spec ids so it can never resolve into a household target. **NRS applies cell-level disclosure control**: in 26 of 32 councils the details differ from the published total by −6 to +10 households; values are carried as published, unreconciled. |
| LA private rent ([`local_la_extras.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/local_la_extras.py)) | `rent/private_rent` | **ported** | `ons-pipr-rents-by-area-june-2026` (14,656 monthly facts, Jan-2023 to Jun-2026) | wave-3 branch, [#202](https://github.com/PolicyEngine/chronicle/pull/202) | **No longer at risk — solved by a row-filtered lane.** The operational blocker recorded on #133 was the monthly workbook's ~2M-cell used-range parse. `xlsx_table_full_rows` preserves the sheet as source rows while `selected_rows` emits every coded numeric rent observation in the requested period: 349 geographies per month through April 2026, then 348 in May and June. The series includes 316 E&W districts every month, 9 English regions, UK/GB and country rows where published, and 18 Scottish BRMAs. uk-data reads the discontinued PRMS median-rent file and multiplies by 12 — **excluded (computed)**. The Northern Ireland country row is available through April 2026; its eight BRMAs are excluded because the publisher assigns all eight the same placeholder code `[z]`. City of London and Isles of Scilly do not appear in the table. |
| LA council tax ([`la_council_tax.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/targets/sources/la_council_tax.py)) | `voa/council_tax/{code}/{band}`, `ons/council_tax_band_d/{code}`, `housing/council_tax_net/{code}` | **ported (all three publisher inputs)** | `voa-council-tax-stock-by-lad-2025` (2,881), `mhclg-council-tax-levels-england-2026-27` (2,664), `mhclg-council-tax-levels-england-2025-26` (296), `scotgov-band-d-equivalents-2025` (1,419), `scotgov-band-d-council-tax-rates-2026-27` (1,023), `welshgov-council-tax-levels-2026-27` (198) | wave-3 branch | **Band counts** from [CTSOP1.1](https://www.gov.uk/government/statistics/council-tax-stock-of-properties-2025) LAUA rows (E&W; the REGL/NATL rows would collide with wave 2's CTSOP2.0 package, and 299 cells are `..`/`-` so emit no facts). **Band D** per authority from [MHCLG Table 10](https://www.gov.uk/government/statistics/council-tax-levels-set-by-local-authorities-in-england-2026-to-2027) (England, with the taxbase in the same table; Table 10 prints line 17, the area Band D with every precept, for its own year only, so 2025-26's comes from the [2025-26 Table 10](https://www.gov.uk/government/statistics/council-tax-levels-set-by-local-authorities-in-england-2025-to-2026)), [Welsh Government Table 1](https://www.gov.wales/council-tax-levels-april-2026-march-2027-html) and [ScotGov CTAS 2026](https://www.gov.scot/publications/council-tax-datasets/). **Net council tax**: Wales publishes its council tax income directly (WG Table 3, ported); England's is **excluded (computed)** as taxbase × Band D, and both inputs are now ported, so a consumer can re-declare it. gov.wales and gov.scot 403 a plain fetch; both artifacts were retrieved with browser headers. **Taxbase counts** ([#262](https://github.com/PolicyEngine/chronicle/issues/262)): the councils' own returns, which count the dwellings charged rather than every banded dwelling, at billing-authority grain with each nation's row. England: `mhclg-council-taxbase-england-2023`, `-2024`, `-2025` (38,610 facts each), MHCLG [Council Taxbase](https://www.gov.uk/government/collections/council-taxbase-statistics) local authority level data, CTB lines 1, 2, 4, 7, 8, 11 to 17, 22 and 24 by band for the England row and the 296 billing authorities, stamped at the October count month. Lines 8 and 11 to 17 count dwellings in line 7's disabled-relief-adjusted bands, so a band-by-band chargeable-minus-second-homes-minus-empty difference starts from line 7. No English region rows are published and none are computed. Wales: `welshgov-council-tax-dwellings-2023-24-to-2026-27` (8,646 facts), the StatsWales CT1 dataset for 2023-24 to 2026-27 (financial-year periods, since CT1 is the taxbase for the coming year): chargeable, disability-reduced, adjusted, discounted, empty and second homes by band A to I, plus exemptions and the discount and premium tiers by authority. Scotland: the per-council CTAXBASE rows (Scotland council tax bands row above). |
| Per-area household counts (Microcosm `uk_local_target_census`) | `households` at both levels | **ported, UK-wide at both levels** | `ons-census2021-ts041-households-pcon24` (575), `ons-census2021-ts041-households-lad` (318), `nrs-census2022-households-ukpc24` (57), `nisra-census2021-households-pcon24` (18), `nisra-census2021-households-lgd` (11) | wave-3 branch, [#269](https://github.com/PolicyEngine/chronicle/issues/269) | **Published grain, three census legs.** [TS041](https://www.nomisweb.co.uk/datasets/c2021ts041) for England and Wales at both levels, NRS UV404's all-occupied-households row at UK Parliamentary Constituency 2024 for Scotland, NISRA's HOUSEHOLD flexible table for Northern Ireland. 575 + 57 + 18 = 650 constituencies; 318 + 11 here plus the 32 Scottish councils = 361 local authorities, Scotland's leg being the `nrs.census2022.uv404.council.households` record set of `nrs-census2022-uv404-tenure-council-area` ([#253](https://github.com/PolicyEngine/chronicle/issues/253): the same UV404 all-occupied-households cells filed on the households spec beside their tenure filing, no new download or value). The three legs share one `record_set_spec_id` per level, so one Microcosm contract target spans them despite three census days (E&W 2021-03-21, Scotland 2022-03-20, NI 2021-03-21). Chronicle does not re-sum output areas. Issue #269 registers the sixteen ONS, NRS and NISRA publisher files behind Microcosm's sha-pinned atomic-area support ladder as raw-only manifests. Those registrations add no facts or consumer-bundle entries, and Microcosm continues to own the derived supports. |
| Census household composition (chronicle#237; microcosm ONS household-composition family) | none in uk-data | **ported, country level** | `ons-census2021-ts003-household-composition-country` (66 facts: England and Wales, England, Wales × 22 TS003 categories), `nrs-census2022-uv113-household-composition-country` (26 facts, Scotland), `nisra-census2021-household-composition-country` (23 facts, Northern Ireland) | [#237](https://github.com/PolicyEngine/chronicle/issues/237) | **Independent census benchmark for the LFS-based Table 7 rows.** [TS003](https://www.nomisweb.co.uk/datasets/c2021ts003) via the Nomis API (2021 countries geography type), NRS UV113 via the UK Data Service export, NISRA `HH_FAMILY_COMPOSITION_AGG23` via the Flexible Table Builder. Each leg keeps its own publisher classification and labels; the map onto the ONS Table 7 categories (one-family vs multi-family, dependent vs non-dependent) is a consumer declaration. Local-authority and constituency grain (TS003 at 318 districts, UV113 at 32 councils / 57 constituencies, AGG23 at 11 districts / 18 constituencies) is in the same publisher tables and not yet ported. |
| Constituency ASHE earnings ([`create_employment_incomes.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/datasets/local_areas/constituencies/targets/create_employment_incomes.py)) | `employment_income.csv` band distribution | **excluded (computed)** | — | — | The committed NOMIS ASHE workbook feeds an interpolated band distribution (`interp1d` + `quad` over earnings percentiles) that `loss.py` never reads — it is not a target input. The publisher percentiles could be ported if a target ever needs them. |
| Devolved constituency rent anchors ([`devolved_housing.py`](https://github.com/PolicyEngine/policyengine-uk-data/blob/ebf733c/policyengine_uk_data/datasets/local_areas/constituencies/devolved_housing.py)) | Wales/Scotland `private_renter_households`, `annual_private_rent` at constituency | **excluded (computed); base facts ported** | `ons-pipr-rents-by-area-june-2026`, `ons-census2021-ts054-tenure-lad`, `nrs-census2022-uv404-tenure-council-area` | wave-3 branch | **Re-based, not blocked.** uk-data hardcodes country totals (200,700 households / £795pm Wales; 357,706 / £999pm Scotland) with no citation and allocates them across 2010 constituencies by population share — both the values and the allocation are **excluded (computed)**. The publisher facts that let a consumer rebuild them are now ported: PIPR carries an average private rent for Wales (`W92000004`) and Scotland (`S92000003`), and the census tenure legs carry private-rented household counts per local authority. An earlier revision of this checklist called this family blocked; that is no longer true. |

### Issue #196 consumer selectors

The #196 packages are registered in `SOURCE_PACKAGE_ALIASES` and
`UK_BUNDLE_SOURCES`, so the UK bundle and `consumer_facts.jsonl` include them.
Microcosm can select the new rows by `record_set_spec_id`, `source_concept` or
`concept`, and exact `dimensions` mappings. The smoke tests resolve:

- `hmrc-cgt-size-of-gain-2026`: `hmrc.cgt_gains_individuals` for
  `cgt_gain_band = gain_12300_to_24999`, TY2023.
- `ons-households-by-type-country-2025`: `source_concept`
  `ons.households_by_type_regions_countries_table7` and canonical `concept`
  `ons.households_by_type` for `household_type` =
  `couple_3_plus_children_households`, Scotland, CY2025.

The #196 benefit-cap annual reduction, salary-sacrifice contribution base, and
housing aggregate totals are not Chronicle facts unless a publisher emits those
exact measures; consumers should derive them from ported base facts with an
explicit Microcosm declaration.

## Beyond parity — council tax nation totals and CTR cost

Publisher comparators for the council-tax diagnosis in
[policyengine-uk-data#448](https://github.com/PolicyEngine/policyengine-uk-data/issues/448):
nation-level billed or collectable council tax and the cost of council tax
reduction, which uk-data never targeted (its nation rows come from OBR Table
4.1, already in `obr-efo-expenditure-march-2026`). Each package ports the
publisher's stored cells for the Scotland/Wales/England rows of the selected
table; within that table the only exclusions are cells the publisher itself
labels as arithmetic over other cells (Welsh columns `5=(1+2-3-4)`, `8=(7/6)`,
`10=(6-7-9)`, `11=(10+5)`, `12=(11-1)`; MHCLG and SLGFS "percentage change"
rows and columns). Out-of-scope rows and tables (per-authority rows,
non-domestic rates, caseload and percentage tables) are named in each header
comment.

| publisher table | Chronicle package(s) | facts | notes |
|---|---|---|---|
| Scottish Government Council Tax Collection Statistics 2025-26 and 2024-25, publication tables, Figure 1 (CTRR: net amount billed after CTR, excluding water and sewerage; amount received; uncollected; percentage received, by year billed 1999-00 onwards) | `scotgov-council-tax-collection-2025-26` (108), `scotgov-council-tax-collection-2024-25` (104) | 212 | Two vintages of the same table: each year row is restated as at the later 31 March, so 1999-00 to 2024-25 appear in both with different values (`duplicate_semantic_fact_key` warnings by design); consumers pin `source_table`. Scotland row only; per-authority rows on the other worksheets are wave-3 scope. |
| Scottish Local Government Finance Statistics 2024-25, publication tables: Table 2.11 (CTR funding from SG, final total reduction in liability), Table 2.8 (council tax income after CTR), Table 2.6 (the same income 2020-21 to 2023-24), Chart 2.7 (potential yield by band: billed estimate, CTR, single person discount, exemptions, other discounts, gross), Table 2.10 (average bill before/after CTR 2020-21 to 2024-25) | `scotgov-slgfs-council-tax-2024-25` | 167 | The GBP 389m Scottish CTR cost (Table 2.11, GBP 389,010 thousand) and the GBP 390.3m CTRR-based estimate (Chart 2.7) are both ported. The collection statistics' own page attributes its Figure 9 to this chart. The 32 council rows of Tables 2.8 and 2.11 were added by chronicle#408 (96 facts). |
| Welsh Government Council tax collection rates 2025-26 and 2024-25, Table 2 (arrears brought forward, prior-year debits/credits, arrears collected and written off, in-year net collectable debit excluding CTRS, amount collected, written off) | `welshgov-council-tax-collection-2025-26` (161), `welshgov-council-tax-collection-2024-25` (161) | 322 | The Total Wales row and, since chronicle#408, the 22 authority rows. Table 1 (percentage rates, including a revised previous-year rate and a memo assumed rate) is outside the amounts-only packages. gov.wales 403s plain fetches (browser headers). |
| Welsh Government Council Tax Reduction Scheme annual reports 2025-26 and 2024-25 (PDF), Table 2 total value of CTRS awards in Wales, GBP thousand | `welshgov-ctrs-annual-report-2025-26` (46), `welshgov-ctrs-annual-report-2024-25` (46) | 92 | The Welsh CTRS cost: 2023-24 GBP 301,121 thousand, 2024-25 GBP 322,938 thousand (printed in both reports, so consumers selecting 2024-25 pin `source_table`), 2025-26 GBP 347,393 thousand. Since chronicle#502, also the 22 billing authority rows of both years (88 facts). Publisher PDF parsed with `pdf_text_numbers` (LIHEAP/ISC/PIP precedent). The annex workbooks carry caseloads only. |
| MHCLG Council Tax levels set by local authorities in England 2025-26, Tables 1-9 (re-issued 22 April 2026 with 2021-22 to 2025-26 revised), Table 1 England summary 2021-22 to 2025-26 (requirement excluding/including parish precepts, parish precepts, taxbase, average Band D) | `mhclg-council-tax-levels-england-summary-2025-26` | 30 | The GBP 44.1bn requirement and 19.3m Band D taxbase. England's LCTS is a taxbase deduction; this workbook prints no LCTS cost in GBP. The Council Taxbase workbooks do (Tables 3.01 to 3.03), and chronicle#502 ports them (see below). |
| MHCLG Collection rates for council tax and non-domestic rates in England 2025-26 (re-issued 31 July 2026 for Kensington & Chelsea), Table 5 (council tax net collectable debit and amount collected in year, 2021-22 to 2025-26) | `mhclg-council-tax-collection-england-2025-26` | 10 | The England counterpart of the Scottish net billed and Welsh net collectable debit. The 2024-25 release repeats these values for 2021-22 to 2024-25 and adds only 2020-21; Tables 1 (receipts irrespective of year) and 2 (rates by class) are not ported. |

An England LCTS cost in GBP was listed here as not published. It is: the
Council Tax Support Data worksheet of each Council Taxbase workbook prints the
council tax foregone through council tax support (Tables 3.01 to 3.03), by
band, for England and each billing authority. chronicle#502 ports it with the
tax base reductions (Tables 3.05 to 3.07); see the section on that PR below.
The Welsh rate tables are a cheap follow-up inside the pinned artifacts.

Activation in Microcosm is a separate change. The held ids
`obr.council_tax_{england,scotland,wales}` and `obr.domestic_rates` select
`source_name: obr`, and Chronicle already emits their facts from
`obr-efo-expenditure-march-2026`; they are held because microcosm's geography
pin (derived from the target id) is the nation while the OBR rows are stamped
`K02000001`. Pointing those ids at these packages, or re-pinning them, is a
microcosm-side decision recorded in the PR that added these packages.

## Beyond parity — UK pension facts (chronicle#302)

Publisher facts requested in
[#302](https://github.com/PolicyEngine/chronicle/issues/302) for the State
Pension and Pension Credit targets, workplace pension contributions, salary
sacrifice and Winter Fuel Payment. uk-data reaches these programmes only through
the OBR spending lines and the salary-sacrifice rows above, so the caseloads,
amounts, participation and contribution facts below are new measures. Every
reference period from 2023 to the latest published is ported, each from the
newest release that publishes it; superseded editions are not archived. 41 new
packages and 3 extended ones add 57,252 facts.

- **State Pension, Great Britain residents** (Stat-Xplore SP, February 2023 to
  March 2026): caseload and mean weekly amount by single year of age, gender and
  type (`dwp-state-pension-age-gender-type-february-2023-march-2026`), by region,
  type and gender (`dwp-state-pension-region-type-gender-february-2023-march-2026`)
  and by category and protected payment
  (`dwp-state-pension-category-protected-payment-february-2023-march-2026`), and
  caseload by weekly amount band and type
  (`dwp-state-pension-amount-band-type-february-2023-march-2026`). The residence
  field supplies Great Britain: cases abroad (1.09m at March 2026) and with an
  unknown address are not requested.
- **Pension Credit, Great Britain** (Stat-Xplore PC, same months): claims, one
  per benefit unit, and mean weekly award by region, type, partner indicator and
  age band (`dwp-pension-credit-region-type-partner-age-february-2023-march-2026`),
  the same cross for Great Britain
  (`dwp-pension-credit-type-partner-age-february-2023-march-2026`), by gender and
  type (`dwp-pension-credit-gender-type-february-2023-march-2026`), and claims by
  award band and type (`dwp-pension-credit-amount-band-type-february-2023-march-2026`).
- **Northern Ireland** (DfC Benefits Statistics Summary, May 2026 edition, whose
  rolling series run from February 2023): `dfc-ni-state-pension-statistics-may-2026`
  and `dfc-ni-pension-credit-statistics-may-2026`.
- **Workplace pensions:** DWP participation and saving trends, data years 2023 to
  2025, with amounts in 2025 earnings terms as the publisher restates them
  (`dwp-workplace-pension-savings-trends-2009-to-2025`); the ONS summary
  workbook, 2023 final and 2024 provisional
  (`ons-employee-workplace-pensions-summary-2024`); and ASHE tables P1 to P12,
  2024 provisional, sheet 'All': membership by age, industry, occupation and size
  of business against weekly earnings
  (`ons-ashe-pension-membership-by-{age,industry,occupation,business-size}-earnings-2024`),
  and employee and employer contribution rate bands by the same groupings on both
  bases (`ons-ashe-{employee,employer}-contribution-bands-by-{age,industry,occupation,business-size}-2024-{full-pay,qualifying-earnings}`).
- **Salary sacrifice:** the OBR costing's Table 1.1, projections for 2027-28 to
  2030-31 (`obr-salary-sacrifice-costing-february-2026`); the HMRC policy paper's
  forgone NICs and employer count (headcounts row above); and every row of HMRC
  Tables 6.1/6.2 for 2023-24 and 2024-25 (salary-sacrifice relief row above).
- **Winter Fuel Payment:** Stat-Xplore recipients by country, age band, amount
  and gender for winter 2023 to 2024 (Great Britain) and winters 2024 to 2025 and
  2025 to 2026 (England and Wales; Scotland pays its own from winter 2024 to 2025)
  (`dwp-winter-fuel-payment-recipients-winter-2023-24`,
  `dwp-winter-fuel-payment-recipients-winters-2024-25-2025-26`); the official
  statistics' region tables and beneficiaries for the three winters
  (`dwp-winter-fuel-payment-statistics-winter-{2023-24,2024-25,2025-26}`); and
  HMRC's estimate of the recipients the Winter Fuel Payment charge reaches, a
  projection for 2025-26 (`hmrc-winter-fuel-payment-charge-2025`).
- **Attendance Allowance** (Stat-Xplore, cases with entitlement by country, award
  type, age band and gender, February 2023 to March 2026):
  `dwp-attendance-allowance-entitled-country-award-age-gender-february-2023-march-2026`.
- **DWP benefit expenditure and caseload tables, Spring 2026:** the seven
  families already ported now run to 2030-31, and Tables 1c and 2c (caseloads by
  benefit and the pensioner blocks) and the Disability_benefits sheet are added
  (`dwp-benefit-expenditure-caseload-spring-2026`, 882 facts to 2,674). Lines for
  benefits whose Scottish cases moved to the Scottish Government (Carer's
  Allowance, DLA, PIP, Attendance Allowance, Severe Disablement Allowance, and
  Winter Fuel Payments from 2024-25) carry England and Wales, as the Notes tab
  describes them, including Severe Disablement Allowance's lines in the incapacity
  family first ported. Lines that sum moved and unmoved benefits (the incapacity
  and disability totals, Industrial Injuries benefits) keep Great Britain, marked
  `concept_relation: approximate`.

Not ported: the pension rows of the February 2026 HTML summary
(`dwp-benefit-statistics-february-2026`). The summaries ended in May 2026 and
Stat-Xplore carries the same statistics, revised, for every month from 2023;
the summary's State Pension and Attendance Allowance totals also count cases
abroad, which have no GSS geography, so Chronicle carries the resident series.

## Beyond parity — high-value housing (chronicle#343)

Published sources requested in
[#343](https://github.com/PolicyEngine/chronicle/issues/343) so that Microcosm can
build local targets for high-value owner-occupied homes (the high value council
tax surcharge, stamp duty and capital gains on property). uk-data has no such
target. Two fact packages add 23,003 facts, and four raw-only registrations pin
the record-level and lookup releases Microcosm builds from. Field contracts,
licences and parity are in
[`docs/data-sources/uk-high-value-housing.md`](data-sources/uk-high-value-housing.md).

- **OBR costing of the high value council tax surcharge** (2 April 2026),
  `obr-hvcts-costing-april-2026`, 63 source projections for England:
  - Table 1.1, properties in scope by value band, static (165,000 in 2028-29);
  - Table 1.2, the same post-behaviour (156,000);
  - Table 1.5, the costing, 2026-27 to 2030-31 (static −£605m and
    post-behavioural −£400m in 2028-29, where negative is a reduction in PSNB);
  - from paragraph 1.13: 40 per cent of liable properties non-owner-occupied, 14
    per cent with non-UK resident owners, and 75 per cent support-scheme take-up
    among households with net income under £30,000. The note does not date
    these, so they carry 2028-29, the charge's first year.
- **ONS house price statistics for small areas by parliamentary constituency**
  (year ending March 2026 edition), `ons-hpssa-pcon24-year-ending-march-2026`,
  22,940 facts:
  - sales counts and median price paid, all types and the four property types,
    for the 575 England and Wales constituencies;
  - July 2024 boundaries; the workbook's codes are exactly
    `ons-oa21-pcon-jul2024-lookup`'s set;
  - the years ending March 2023 to 2026, stamped as fiscal years;
  - 60 medians the publisher suppresses as `[x]` (fewer than five sales) emit no
    fact.
- **Raw-only registrations** (no package, alias or bundle entry):
  - `hmlr-price-paid-data-yearly-august-2026`: the 32 Price Paid yearly files of
    the August 2026 release;
  - `hmlr-price-paid-data-monthly-update-august-2026`: that release's change
    file;
  - `hmlr-uk-hpi-full-file-july-2026`: the UK House Price Index full file;
  - `ons-nspl-august-2026`: the National Statistics Postcode Lookup.

  Their bytes are archived in R2 only, marked `storage.local: false`. Price
  Paid's address fields carry Royal Mail and OS terms that limit them to
  non-commercial use, the NSPL zip is above GitHub's file limit, and each monthly
  UK HPI full file revises the last.

Not ported:
- the other 118 rolling years of the ONS workbook and its lower-quartile tables;
- OBR Tables 1.3 and 1.4;
- UK HPI index levels as facts. Microcosm reads the registered full file for
  uprating; about two million published cells do not belong in the bundle as
  facts.

## Beyond parity — area inputs for the geography-first spine (chronicle#412)

Published area inputs requested in
[#412](https://github.com/PolicyEngine/chronicle/issues/412) for
PolicyEngine/microcosm#931, which draws each household's output area conditioned on its
FRS deprivation decile and council tax band. uk-data has no such input. All 23 were
registered raw-only (no package, alias, bundle entry or fact); chronicle#493 later parsed
the StatsWales band D composition into facts. Field contracts, checks and gaps are in
[`docs/data-sources/uk-geography-first-area-inputs.md`](data-sources/uk-geography-first-area-inputs.md).

- **Deprivation by small area**, at both candidate vintages:
  - IoD 2019 and IoD 2025 File 1 (England);
  - WIMD 2019 and WIMD 2025 ranks (Wales);
  - SIMD 2020v2 ranks and data zone lookup (Scotland);
  - NIMDM 2017 SOA and Small Area results (Northern Ireland).
- **Crosswalks**:
  - the ONS LSOA 2011 to 2021 exact-fit lookup (V3);
  - the May 2026 NSPL (`ons-nspl-may-2026`, R2 only), whose `imd20ind` carries the
    2019-vintage ranks of all four nations beside each postcode's 2021/22 small area.
    The August 2026 edition carries IoD 2025 and WIMD 2025, and nothing for Scotland or
    Northern Ireland.
  - Scotland is already covered by `nrs-census2022-index`. NISRA publishes no lookup from
    SOAs or Small Areas to Data Zones 2021.
- **Council tax Band D, 2024-25**:
  - England's nine 2024-25 table files, where the band table is Table 8;
  - the Welsh 2024-25 release (PDF);
  - the unrounded StatsWales band D composition by billing authority.
- **Output Area Classification**:
  - the ONS 2011 OAC (v3);
  - the ONS OA 2011 to 2021 exact-fit lookup (V3, R2 only).
  - The 2021 OAC is not registered: GeoDS downloads need a sign-in. The August 2026
    NSPL's `oac21ind` carries it by postcode.

## Beyond parity — HMRC annual savings statistics (PolicyEngine/microcosm#1415)

Published sources for
[microcosm#1415](https://github.com/PolicyEngine/microcosm/issues/1415), which imputes
yearly ISA subscriptions per adult by type. uk-data has no ISA target. Three packages add
3,272 facts; field contracts and caveats are in
[`docs/data-sources/uk-hmrc-annual-savings-statistics-2026.md`](data-sources/uk-hmrc-annual-savings-statistics-2026.md).

- **ISA tables, September 2026** (`hmrc-isa-statistics-2026`, 3,230 facts):
  - Table 9.4's accounts and amounts subscribed by component, 2008-09 to 2024-25;
  - Table 9.6's market values by type of investment, 2011-12 to 2024-25;
  - Tables 9.7 to 9.12's 2023-24 individuals subscribing and holding, by income, age,
    sex, region, subscription band and market value.
- **Lifetime ISA tables, September 2026** (`hmrc-lisa-statistics-2026`, 40 facts): Table
  1a's yearly house-purchase and unauthorised withdrawals, 2018-19 to 2025-26.
- **Cash ISA limit reduction impact note** (`hmrc-cash-isa-limit-reduction-2026`, 2
  facts): the shares of cash ISA subscribers aged under 65 either side of GBP 12,000 in
  2022-23.

## Beyond parity — HMRC benefits in kind statistics (PolicyEngine/uk-autumn-budget-dashboard-2026#316)

Budget 2026 raises company car tax by one percentage point in every band from 2030-31,
and policyengine-uk 2.165.0 (PolicyEngine/policyengine-uk#2750) models the company car and
car fuel benefits. Microcosm fills those inputs and measures them against HMRC's tables.
uk-data has no company car target. One package adds 544 facts; its field contracts and
caveats are in the header of `packages/hmrc/benefits_in_kind_july_2026/source_package.yaml`,
which `build_package.py` in the same directory writes.

- **Benefits in kind statistics, July 2026, Tables 1 to 4**
  (`hmrc-benefits-in-kind-july-2026`, 544 facts):
  - Table 1's car and car fuel benefit recipients, taxable value, average taxable value,
    and Income Tax and Class 1A NIC liabilities, 2011-12 to 2024-25;
  - Tables 2A and 2C's car benefit recipients by CO2 emission band and by fuel type,
    2011-12 to 2024-25, each year in the bands it prints, and Table 2E's average CO2
    emissions of company cars;
  - Tables 3A, 3B and 4's 2024-25 recipients, taxable value and average taxable value by
    range of total income and by region, grossed by HMRC from the Survey of Personal
    Incomes cases matched to the P11D and RTI records (`survey_aggregate`).
- Not ported: Tables 2B and 2D (Tables 2A and 2C as whole-percent shares), the 'All' rows
  of Tables 3A, 3B and 4 (their recipients and taxable value print the same as Table 1's,
  and their averages would share Table 1's keys), and Table 5 (a separate workbook).

## Beyond parity — OBR EFO October 2026 (chronicle#393)

The October 2026 Economic and fiscal outlook, published with the Budget on 28 October 2026,
as a vintage beside the March 2026 packages: five packages and 4,317 facts. Where both
vintages publish a number for the same line and year, Chronicle keeps October's: since
chronicle#397 the March packages keep only the 74 line-years October lacks (each line's
2024-25 outturn, and 2025-26 for the lines October starts in 2026-27). Field contracts and
caveats are in
[`docs/data-sources/uk-obr-efo-october-2026.md`](data-sources/uk-obr-efo-october-2026.md).

- **Receipts** (`obr-efo-receipts-october-2026`, 1,551 facts): the March package's 42 lines
  and every other row of tables 4.1 to 4.22 except 4.9 and 4.19, Table 4.5's savings
  income included.
- **Expenditure, economy and aggregates** (`obr-efo-expenditure-october-2026`,
  `obr-efo-economy-october-2026`, `obr-efo-aggregates-october-2026`: 165, 56 and 25 facts):
  the March packages' lines, plus the deposit rate and household financial assets.
- **Policy** (`obr-efo-policy-october-2026`, 2,520 facts): Table 1.1's costing of each
  policy decision by head and category, 2026-27 to 2031-32.

## Beyond parity — facts for the next policyengine-uk bump (chronicle#395)

Facts that rows of Microcosm's next policyengine-uk bump wait on
([microcosm#1095](https://github.com/PolicyEngine/microcosm/issues/1095)): thirteen packages
and 1,075 facts, plus the March EFO's VED line (1 fact, its 2024-25 outturn). Field
contracts and caveats are in
[`docs/data-sources/uk-facts-395.md`](data-sources/uk-facts-395.md).

- **Northern Ireland domestic rates.**
  - LPS's domestic rates paid and paying occupancies by district council, rating years
    2020-21 to 2025-26 (`lps-domestic-rates-paid-2026`, 144 facts).
  - ONS's regional and district domestic rates, 1999-00 to 2024-25
    (`ons-crpsf-ni-domestic-rates-fye2025`, 52 facts).
  - LPS's Lone Pensioner Allowance and Disabled Person's Allowance statistics: awards and
    net amounts by council, 2009-10 to 2023-24
    (`lps-lone-pensioner-allowance-ye-2024`, 420 facts;
    `lps-disabled-persons-allowance-ye-2024`, 360 facts). Rate rebate has no published
    series.
- **Wales's bus journeys.** DfT BUS01's Wales passenger and concessionary journeys
  (`dft-bus01-wales-journeys-2025`, 57 facts). Passenger fare receipts are not published
  for Wales.
- **The Childcare Offer for Wales.** Report Table 4: children funded, the estimated
  eligible population and the take-up rate in 2023-24
  (`welshgov-childcare-offer-report-2023-24`, 3 facts).
- **Vehicle excise duty.**
  - The OBR's line in both EFO vintages under `obr.vehicle_excise_duties`: March for its
    2024-25 outturn, October for 2025-26 on.
  - ONS's split, vehicle duty paid by households (CDDZ) and by businesses (EKED), 2018
    to 2025 (`ons-pusf-vehicle-duty-*-october-2026`, 16 facts).
- **Gas in the CPI.** The CPI weights for 04.5.2 and its two classes, 2024 to 2026, and
  the two classes' indices (`ons-mm23-cpi-*-october-2026`, 23 facts).

## Beyond parity — UK occupation facts (chronicle#407)

Published totals for Microcosm UK's occupation variable
([microcosm#1490](https://github.com/PolicyEngine/microcosm/issues/1490)): its
report-only check compares the build's shares of people in work by SOC 2020 major and
sub-major group with the APS, and full-time employee pay by major group with ASHE. The
pinned feed had no Labour Force Survey employment series. Fifteen packages add 73,039
facts; field contracts and caveats are in
[`docs/data-sources/uk-occupation-facts.md`](data-sources/uk-occupation-facts.md).

- **APS employment by occupation, Nomis APS218** (`ons-aps218-occupation-*`, 24,956
  facts):
  - people in employment, and the half-width of the estimate's confidence interval
    where Nomis publishes one;
  - by all occupations, the 9 major groups and the 26 sub-major groups;
  - by sex and by employment type (all, employees, self-employed);
  - for the UK, its four countries and the nine English regions;
  - for Apr 2024-Mar 2025, Jan-Dec 2025 and Apr 2025-Mar 2026.
- **ASHE Table 2, earnings by two-digit SOC** (`ons-ashe-table2-*`, 48,083 facts):
  - gross weekly and gross annual pay (median, mean and ten percentiles) and the number
    of jobs, with the coefficients of variation ONS publishes for each;
  - for all employee jobs and each sex by working-pattern sheet;
  - for 2024 revised, 2025 revised and 2026 provisional.
- Not ported:
  - APS periods ending in June or September, including the latest, Jul 2025-Jun 2026:
    Chronicle has no period type for those twelve-month windows;
  - the APS "Other" employment type, its full-time/part-time split and its "Rate"
    measure;
  - ASHE's annual percentage changes, its other tables (2.2 to 2.11) and the 2025
    provisional edition.

## Beyond parity — UK land value inputs (chronicle#408)

Published inputs for Microcosm's land value work
([PolicyEngine/uk-land-value-tax](https://github.com/PolicyEngine/uk-land-value-tax)). Eight of
the issue's nine items came first: about 326,500 new facts, plus three raw-only registrations.
The ninth, UCL's house price per square metre, followed once `publish-raw` could upload files
above 300 MiB ([chronicle#409](https://github.com/PolicyEngine/chronicle/issues/409)).
Field contracts and caveats are in
[`docs/data-sources/uk-land-value-inputs-408.md`](data-sources/uk-land-value-inputs-408.md).

- **Land values by authority.** MHCLG's land value estimates for policy appraisal 2023, all
  eight sheets (`mhclg-land-value-estimates-2023`, 10,101 facts).
- **The VOA's 2026 stock of properties.**
  - Tables CTSOP1.0 to 4.0 at every geography printed: `voa-council-tax-bands-2026` (8,566
    facts), `voa-council-tax-property-types-2026` (120,493) and
    `voa-council-tax-build-periods-2026` (93,529).
  - The three small-area zips, registered raw-only.
- **Floor area and dwelling density.** EPC live table D3 by quarter
  (`mhclg-epc-d3-domestic-2026-q3`, 75,051 facts), and Live Table 126
  (`mhclg-live-table-126-dwelling-density-2026`, 5,406).
- **Council tax by billing authority.**
  - England's Tables 6a and 9a: `mhclg-council-tax-collection-by-authority-2025-26` (1,208
    facts) and `mhclg-council-tax-qrc4-2025-26` (5,757).
  - The Welsh and Scottish authority rows, added to the pinned packages (404 facts).
- **The Market Value Survey 2024.** The annex tables the issue lists:
  `mhclg-market-value-survey-2024-chapter-{1,3,4}` (4,458 facts).
- **Land by sector.**
  - The other nine sectors in both balance sheet packages (279 facts).
  - ONS's 2022 land-under-dwellings series (`ons-land-underlying-buildings-2022`, 108 facts).
- **Stamp duty.** HMRC Tables 7, 3a, 5a, 9a, 9d and 2e, added to
  `hmrc-stamp-tax-statistics-2024-25` (1,135 facts).
- **Tax Policy Associates' model.** Three files pinned raw at one commit, with no facts
  (`tpa-lvt-model-2026`).
- **UCL's house price per square metre (item 6).** UK Data Service ReShare 856542's two
  bundles, 3.2 and 4.4 GB, pinned raw with no facts (`ucl-house-price-per-square-metre-856542`).

## Beyond parity — UK dwellings and tenure inputs (chronicle#438)

Inputs for Microcosm's stock table of homes
([PolicyEngine/microcosm#1524](https://github.com/PolicyEngine/microcosm/issues/1524)) and its
base ledger, following chronicle#408's land by sector. Five packages add 66,230 facts; field
contracts, parity checks and caveats are in
[`docs/data-sources/uk-dwellings-capital-stocks-438.md`](data-sources/uk-dwellings-capital-stocks-438.md).

- **Dwellings by sector.** Dwellings (AN.111) for the twelve sectors of the two pinned balance
  sheet workbooks, with no new file: `ons-national-balance-sheet-dwellings-2025` (360 facts,
  1995 to 2024) and `ons-national-balance-sheet-dwellings-preliminary-2026` (12, end-2025).
- **ONS capital stocks of dwellings.** The gross and net stock at current prices:
  `ons-capital-stocks-dwellings-2025` (480 facts, eight sector rows, 1995 to 2024) and
  `ons-capital-stocks-dwellings-preliminary-2026` (2, the whole economy in 2025).
- **Tenure by MSOA.** Census 2021 TS054 for the 7,264 MSOAs of England and Wales, in the
  categories and spec ids of `ons-census2021-ts054-tenure-lad`, from Nomis's bulk download
  (`ons-census2021-ts054-tenure-msoa`, 65,376 facts).

## Beyond parity — UK young people and work facts (chronicle#420)

Published facts for the review of young people and work
([PolicyEngine/uk-young-people-work-review](https://github.com/PolicyEngine/uk-young-people-work-review)),
items 1 to 4 and 9 of [chronicle#420](https://github.com/PolicyEngine/chronicle/issues/420):
comparators for the event, and inputs for Microcosm targets or diagnostics if the next
national pair takes them up. Eighteen packages add 33,641 facts; field contracts and
caveats are in
[`docs/data-sources/uk-young-people-facts-420.md`](data-sources/uk-young-people-facts-420.md).

- **ONS NEET, August 2026** (`ons-neet-august-2026`, 945 facts): NEET people (all,
  unemployed, inactive), the population and the NEET share, ages 16-17, 18-24 and 16-24
  by sex, and 18-20, 21-22 and 23-24, seasonally adjusted and not, April to June 2024 to
  April to June 2026.
- **LFS table A06, October 2026** (`ons-a06-sa-october-2026`, 1,701;
  `ons-a06-nsa-october-2026`, 2,831): people aged 16 to 24 by full-time education and
  economic activity, levels and rates, by sex, each calendar quarter of the same window;
  the NSA edition adds 18-21 and 22-24.
- **People on Universal Credit by age and conditionality regime**
  (`dwp-uc-people-country-age-conditionality-regime-april-2024-may-2026`, 16,510): Great
  Britain and its countries, single years 16 to 24 and bands above, the six regimes,
  April 2024 to May 2026.
- **PAYE RTI by age, October 2026** (`ons-paye-rti-age-nsa-october-2026`, 826): payrolled
  employees and median, mean and aggregate monthly pay by age band, UK, not seasonally
  adjusted, April 2024 to September 2026.
- **ASHE Table 6, earnings by age group** (`ons-ashe-table6-*`, 10,806): gross weekly and
  annual pay and jobs, with CVs, 2024 revised, 2025 revised and 2026 provisional.
- **HMRC's employer NICs reliefs, January 2026**
  (`hmrc-employer-nics-age-reliefs-january-2026`, 22): the cost of the zero rates for
  employees under 21 and apprentices under 25, 2020-21 to 2025-26 (2025-26 forecast), and
  the employers claiming them.
- Not ported:
  - A06's rolling windows that are not calendar quarters, including the latest, June to
    August 2026: Chronicle has no period type for them;
  - single years of age from PAYE RTI, which publishes bands only;
  - the NEET sampling variability dataset, and ASHE Table 6's other tables (6.2 to 6.11).

## Beyond parity — UK PIP review facts (chronicle#420)

Published facts for the PIP review
([PolicyEngine/uk-pip-review-2026](https://github.com/PolicyEngine/uk-pip-review-2026)), items 5
and 6 of [chronicle#420](https://github.com/PolicyEngine/chronicle/issues/420): comparators for
the event, and inputs for Microcosm's PIP points draw and caseload checks if the next pair takes
them up. Seven packages add 23,947 facts; field contracts and caveats are in
[`docs/data-sources/uk-pip-review-facts-420.md`](data-sources/uk-pip-review-facts-420.md).

- **Pathways to Work evidence pack, chapter 2** (`dwp-pathways-to-work-pip-points-january-2025`,
  1,240 facts): PIP daily living and mobility points by age and condition, the most points on
  any one daily living activity (overall, by award, age and condition) and the points on each
  activity (with Table 2.28 by condition), for working-age normal-rules claimants under DWP
  policy ownership at the end of January 2025.
- **PIP cases with entitlement, Stat-Xplore** (`dwp-pip-cases-*`, 22,707 facts): each
  quarter-end month from January 2024 to July 2026, by country with the daily living and
  mobility awards crossed with age band, End of Life Rules or disability category, and the
  English regions by award; and July 2026 totals by constituency and local authority.
- Not ported:
  - the evidence pack's Tables 2.25 and 2.26 (by area; not requested), 2.18, 2.23 and 2.24,
    and 12 cells DWP misprints (Table 2.11's all-conditions bands, one Table 2.28 cell);
  - Stat-Xplore's disability subgroups and conditions, cases abroad and of unknown residence.

## Beyond parity — UK Scottish Budget facts (chronicle#420)

Published facts for the Scottish Budget 2027-28
([PolicyEngine/uk-scottish-budget-2027-28](https://github.com/PolicyEngine/uk-scottish-budget-2027-28)),
items 7 and 8 of [chronicle#420](https://github.com/PolicyEngine/chronicle/issues/420):
caseloads to anchor Scottish disability and carer payments beside Table 5.08's spending, and a
diagnostic of Scottish NSND income tax and its band shares. Five packages add 3,966 facts;
field contracts and caveats are in
[`docs/data-sources/uk-scottish-budget-facts-420.md`](data-sources/uk-scottish-budget-facts-420.md).

- **Adult Disability Payment to 31 July 2026** (`scotgov-adp-caseload-july-2026`, 1,885
  facts): each month from April 2024, for all clients, new applicants and case transfers from
  DWP, the caseload by award type, Daily Living and Mobility level and their combinations; at
  31 July 2026, by age band and council area.
- **Carer Support Payment to 30 June 2026** (`scotgov-carer-support-payment-caseload-june-2026`,
  282): the caseload in payment and with underlying entitlement each month from April 2024 by
  type of client; at 30 June 2026, by age group and council area.
- **Child Disability Payment and Pension Age Disability Payment**
  (`scotgov-child-disability-payment-caseload-june-2026`, 81;
  `scotgov-padp-caseload-july-2026`, 66): totals each month by type of client.
- **HMRC Scottish income tax outturn, 2024 to 2025** (`hmrc-scottish-income-tax-outturn-2024-25`,
  1,652): all four tables, with the earlier years and the rest of the UK and UK lines they
  carry.
- Not ported:
  - percentages, ADP's Accessible Vehicles and Equipment counts, months before April 2024,
    and the CDP and PADP award-level, age and council tables (#420 asks for their totals);
  - the "Other" council rows, which have no code.

## Beyond parity — UK Scottish second homes and empty dwellings (chronicle#435)

Published facts for Microcosm's Scottish council tax level (PolicyEngine/microcosm#1095), item 1
of [chronicle#435](https://github.com/PolicyEngine/chronicle/issues/435). Microcosm levels
Scotland's bills to the liability of every chargeable dwelling, and these counts let it take
out the second homes and empty dwellings no survey household lives in. One package adds 396
facts; field contracts and caveats are in
[`docs/data-sources/uk-scottish-second-homes-facts-435.md`](data-sources/uk-scottish-second-homes-facts-435.md).

- **Second homes and empty properties, September 2025 edition**
  (`scotgov-second-homes-empty-properties-2025`, 396 facts): second homes, empty properties
  (more than 6 months, liable for council tax), long-term empty properties (12 months or more),
  those with a discount below 10% or an increase, unoccupied exemptions, and second homes plus
  empty properties, for Scotland and its 32 council areas at September 2024 and September 2025.
- Not ported:
  - the years before 2024, which #435 does not ask for;
  - the "Charts and Tables" workbook, which repeats the September 2025 counts with rates per
    10,000 dwellings.
- Not published: any split by council tax band or by discount or premium rate beyond the
  long-term empty table, or Band D equivalents by class.
- Item 2, NEET's November 2026 edition, follows ONS's release.

## Beyond parity — UK payment methods and Bands I and J (chronicle#420 items 12 and 13)

Two items of [chronicle#420](https://github.com/PolicyEngine/chronicle/issues/420) that
Microcosm's next data PR also needs, carried with chronicle#435's package PR. Five packages add
1,991 facts; field contracts and caveats are in
[`docs/data-sources/uk-payment-methods-and-high-value-bands-420.md`](data-sources/uk-payment-methods-and-high-value-bands-420.md).

- **Quarterly Energy Prices payment methods** (item 12;
  `desnz-qep-electricity-payment-methods-2026`, 627 facts;
  `desnz-qep-time-of-use-electricity-payment-methods-2026`, 627;
  `desnz-qep-gas-payment-methods-2026`, 561). These are tables 2.4.2, 2.4.3 and 2.5.2: the
  percentage of domestic customers paying by standard credit, Direct Debit and prepayment.
  - Standard electricity, Economy 7 and other time of use electricity, and gas.
  - By former PES region and nation, each quarter from April 2024 to June 2026 and in 2024 and
    2025.
- **Bands I and J** (item 13; `scotgov-council-tax-high-value-bands-consultation-2026`, 8),
  from the Scottish Government's consultation of 6 July 2026. These are the published low and
  high estimates of properties in the proposed Bands I and J at 1 April 2026 values, and of
  their additional revenue per year.
- **Sales over £1 million** (item 13; `ros-property-market-report-2025-26`, 168), from
  Registers of Scotland's Property Market Report 2025-26 tables 9 and 10. These are the volume
  and value of residential sales of more than £1 million by local authority, 2023-24 to
  2025-26.
  - `ros` is a new UK publisher. The RoS site refuses scripted requests, so the workbook was
    downloaded in a browser.
- Not ported:
  - QEP's earlier periods, its fixed-tariff sheets, and its supplier-type tables 2.4.1 and
    2.5.1;
  - RoS's years before 2023-24.
- Not published: any RoS split of sales above £2 million, which needs an ad hoc table from RoS.

## Beyond parity — UK young people and work review facts (chronicle#442)

Facts the benchmarks check of the Milburn review dashboard
(PolicyEngine/uk-milburn-review-dashboard#1) asks for, from DWP's publications for the Young
People and Work review. Two packages add 117 facts; field contracts and caveats are in
[`docs/data-sources/uk-young-people-work-review-442.md`](data-sources/uk-young-people-work-review-442.md).

- **PIP and UC health element by age** (item 1; `dwp-young-people-pip-lcwra-projections-2026`,
  88 facts). These come from the interim report's analytical annex Table 28: caseloads and
  spending of 16 to 24 year olds in England and Wales.
  - Every year 2019-20 to 2040-41.
  - DWP's projections from 2025-26, the first year the Autumn Budget 2025 tables forecast.
- **The final report's comparators** (item 2; `dwp-welfare-state-to-working-state-tables-2026`,
  29). These are data tables 2 and 3: the recommended policies' cost or saving in 2036-37 by
  policy area, and the NEET rate projected with and without them, 2026-27 to 2036-37. The
  tables carry no caseload or spending series for young people; the review takes those from
  the interim report.
- Not packaged:
  - item 3, because no Stat-Xplore Universal Credit cube crosses LCW entitlement with the
    claimant's age;
  - item 4, already in Chronicle as `hmrc-employer-nics-age-reliefs-january-2026` (January 2026
    is still HMRC's latest edition).

## Beyond parity — CenTax childcare cliff-edge workbook (PolicyEngine/microcosm#1399)

The data for the charts of CenTax's *Removing the £100,000 childcare cliff-edge* (Advani, Flew,
Pepin-Hall and Summers, 2026), which microcosm's parent cells for the £100k childcare costing
derive from. Field notes and the licence position are in
[`docs/data-sources/uk-centax-childcare-cliff-edge-2026.md`](data-sources/uk-centax-childcare-cliff-edge-2026.md).

- **Raw only** (`centax-childcare-cliff-edge-2026`): the workbook is pinned by its manifest and
  held in R2. microcosm checks the bytes against the manifest and reads Figures 3.1, 3.3, 3.6 and
  3.7, and Table A.1 and Figure 3.12 as diagnostics.
  - `centax` is a new UK publisher.
  - No licence is stated; Arun Advani (CenTax) has said PolicyEngine may use the published data,
    so the bytes are git-ignored, as the GSGB tables are.
- Not ported as facts: every sheet. The figures are chart data for one consumer, and the other
  sheets are the authors' model outputs (bunching, frictions, elasticities, costs).

## Beyond parity — UK household spending by income decile (chronicle#446)

ONS's published spending by income decile, the official reference for microcosm's LCFS stage
decile check ([PolicyEngine/microcosm#1717](https://github.com/PolicyEngine/microcosm/issues/1717)).
One package adds 487 facts; field contracts and caveats are in
[`docs/data-sources/uk-family-spending-income-deciles-446.md`](data-sources/uk-family-spending-income-deciles-446.md).

- **Family Spending workbook 1, FYE 2025** (`ons-family-spending-workbook1-fye2025`, 487 facts).
  - Mean weekly household expenditure by COICOP division, categories 1 to 12, other
    expenditure items and total expenditure, with each decile's weighted households and
    sample size.
  - By equivalised disposable income decile in both versions Table 3.1E prints (the updated
    OECD-modified scale with a 2-adult reference, and the 1-adult reference used before FYE
    2025), and by gross income decile (Table A6).
  - The issue names workbook 2, which has no equivalised decile table for all households.
- Not ported: the detailed items, the groups' income boundaries, the percentage and quintile
  tables, workbook 2 and earlier editions.

## Beyond parity — Welsh band D and council tax base by authority (chronicle#493)

Published facts for Microcosm's council tax check by authority
(PolicyEngine/microcosm#2116), item 1 of
[chronicle#493](https://github.com/PolicyEngine/chronicle/issues/493). Two packages add
3,154 facts from two StatsWales CSV exports Chronicle already pins; field contracts and
caveats are in
[`docs/data-sources/uk-welsh-band-d-taxbase-facts-493.md`](data-sources/uk-welsh-band-d-taxbase-facts-493.md).

- **Band D composition** (`welshgov-band-d-council-tax-composition-1993-94-to-2026-27`,
  2,970 facts): the average band D and its county council, community council and police
  elements, for Wales and its 22 billing authorities from 1996-97 to 2026-27, and Wales's
  average band D for 1993-94 to 1995-96. The 1996-97 to 2000-01 reorganisation reduction
  scheme row is ported too, so that the elements add to the average in those years.
- **Council tax base** (`welshgov-council-tax-base-2023-24-to-2026-27`, 184 facts): CT1 line
  E5, the tax base for tax-setting purposes, and line E1, the band D equivalents before the
  collection rate and the class O contribution, for Wales and its 22 billing authorities,
  2023-24 to 2026-27. Neither line deducts the council tax reduction scheme.
- Not ported: the percentage change rows, the county element with community councils (the
  sum of two ported elements), CT1 lines E2 to E4 and E6, and E1 and E5 before 2023-24.
- Items 2 to 4 of #493 ask only for sources to be found and confirmed; nothing is packaged
  for them.

## Beyond parity — England's area Band D and tax base by authority (chronicle#498)

Published facts for the same check (PolicyEngine/microcosm#2116), which carries England's
2025-26 net collectable debit to 2026-27 by each billing authority's area Band D times its
tax base. Both come from MHCLG's Table 10.

- **Area Band D**: line 17, which Table 10 prints for its own year only. 2025-26's is
  `mhclg-council-tax-levels-england-2025-26` (296 facts), and 2026-27's is in
  `mhclg-council-tax-levels-england-2026-27`. Line 17 is line 8, the billing authority's
  Band D with the adult social care precept and parish precepts, plus lines 16(a) to
  16(d), the county council or GLA, police, fire and combined authority precepts. So it
  covers every precept on the bill. Line 8 alone leaves out the major precepts, and line
  9 also leaves out parish precepts.
- **Tax base**: lines 7 and 4, in `mhclg-council-tax-levels-england-2026-27` for 2025-26
  and 2026-27 (592 facts each). Line 7 is the council tax base for council tax setting
  purposes. Table 10 builds it as line 4, the tax base after the council tax reduction
  scheme, times line 5, the estimated collection rate, plus line 6, contributions in lieu
  of class O exempt dwellings. So line 7 is after the collection rate, like Wales's CT1
  line E5, and line 8 times line 7 is line 1, the council tax requirement, not the
  collectable debit. Line 4
  (`mhclg.council_tax.band_d_equivalents_after_council_tax_reduction`) is before the
  collection rate and the class O contribution, like line E1. Unlike E1 and E5, both
  lines are after the council tax reduction scheme, as England's net collectable debit
  is. Lines 1, 5 and 6 are not ported.

## Beyond parity — UK home purchase facts (chronicle#501)

Published facts for Microcosm's `property_purchases` stage (PolicyEngine/microcosm#2225):
home purchases, first purchases and the tax on them, for the three UK tax areas. Field
contracts, parity checks and caveats are in
[`docs/data-sources/uk-home-purchase-facts-501.md`](data-sources/uk-home-purchase-facts-501.md).

- **England and Northern Ireland** (`hmrc-stamp-tax-statistics-2025-26`, 1,496 facts):
  HMRC's Annual Stamp Tax Statistics 2025 to 2026, Tables 2e, 3a, 5a, 6b, 7, 8a, 8b, 9a
  and 9d, in the layout of `hmrc-stamp-tax-statistics-2024-25` and for both years the
  edition prints, 2025-26 and 2024-25. The 2024-25 package does not change; where the two
  editions print 2024-25 differently (Table 7 and Table 2e's last four quarters, now
  rounded), Chronicle keeps both.
- **Wales** (`wra-residential-ltt-by-transaction-value-2018-19-to-2025-26`, 691 facts):
  the Welsh Revenue Authority's residential Land Transaction Tax statistics on StatsWales
  (revision 16, 20 November 2026), by transaction value band and transaction type, for the
  financial years 2018-19 to 2025-26 by effective date. StatsWales's 'Revised' marker is
  guarded on every row; the 13 cells it withholds give no fact.
- **Scotland** (`revenue-scotland-annual-lbtt-statistics-2024-25`, 498 facts): Revenue
  Scotland's Annual LBTT Statistics 2024/25, Tables 1.1 to 3.3 and 6.1 to 6.3, 2015/16 to
  2024/25 by the date the return was received: LBTT and returns by type of transaction and
  by residential band, the Additional Dwelling Supplement and reliefs. No annual edition
  for 2025/26 exists yet.
- **Scotland, 2025/26 by month** (`revenue-scotland-monthly-lbtt-statistics-2026-11`, 204
  facts): Revenue Scotland's LBTT monthly statistics for November 2026, Tables 2 and 3,
  for each month of 2025/26 (provisional): residential returns and LBTT excluding ADS by
  residential band, and the Additional Dwelling Supplement on all returns.
- **Scotland, First-Time Buyer Relief by month**
  (`revenue-scotland-lbtt-first-time-buyer-relief-2026-09`, 72 facts): Revenue Scotland's
  First Time Buyer Relief data for September 2026, for each month of 2024/25 and 2025/26:
  the claims, which the annual workbook does not count, their estimated cost and the LBTT
  excluding ADS declared due on them.
- Neither devolved publisher has a table by the buyer's age.

## Beyond parity — UK council tax support by authority (chronicle#502)

Published facts for Microcosm's council tax check (PolicyEngine/microcosm#2116, reading 5
on PolicyEngine/microcosm#2123), which needs to separate bills from reductions by
authority in England and Wales. Field contracts, checks and caveats are in
[`docs/data-sources/uk-council-tax-support-502.md`](data-sources/uk-council-tax-support-502.md).
Both sources were already pinned; no raw file is added.

- **England** (`mhclg-council-taxbase-support-england-{2023,2024,2025}`, 17,820 facts
  each): the Council Tax Support Data worksheet of the Council Taxbase workbooks that
  `mhclg-council-taxbase-england-{2023,2024,2025}` pin. Tables 3.01 to 3.03, the council
  tax foregone through council tax support for pensioners, for working age people and in
  total (GBP, for the fiscal year the form prints), and Tables 3.05 to 3.07, the same as
  reductions in the tax base (dwelling equivalents, at the CTB count month), by band and
  in total, for England and its 296 billing authorities, keyed by ONS code. The CTB line
  packages do not change.
- **Wales** (`welshgov-ctrs-annual-report-2024-25` and `-2025-26`, 44 more facts each):
  the 22 billing authority rows of Table 2, total value of CTRS awards, for both years
  each report prints, keyed by ONS code as the Welsh collection packages' rows are.

## Consumer contracts

The UK national, local-geography, and firms selection contracts now live in
Microcosm. The national contract moved in microcosm#707; local geography and
firms moved in microcosm#795. Chronicle publishes only the facts those contracts
select.

## Legacy ETL cleanup

| ETL series | Chronicle package concept | new package | gap |
|---|---|---|---|
| `db/etl_obr.py` `gdp` (2024-2029) | `obr.nominal_gdp_nsa` (calendar-year nominal GDP, GBP) | `obr-efo-economy-march-2026` (2024), `obr-efo-economy-october-2026` (2025-2031) | None for 2024-2029. Source table 1.4 publishes calendar-year nominal GDP in GBP billion; Chronicle stores the published level with `value_scale`. Since chronicle#397 the March package keeps 2024 and October carries the later years. |
| `db/etl_obr.py` `total_receipts` (2024-2029) | `obr.public_sector_current_receipts` (fiscal-year public sector current receipts, GBP) | `obr-efo-aggregates-march-2026` (FY2025-26), `obr-efo-aggregates-october-2026` (FY2026-27 on) | FY2024-25 remains a gap in the staged aggregates workbook: sheet 6.2 starts the public-sector current-receipts row at FY2025-26. FY2025-26 through FY2029-30 are ported, FY2026-27 on from October since chronicle#397. |
| `db/etl_obr.py` `total_managed_expenditure` (2024-2029) | `obr.total_managed_expenditure` (fiscal-year TME, GBP) | `obr-efo-aggregates-march-2026` (FY2025-26), `obr-efo-aggregates-october-2026` (FY2026-27 on) | FY2024-25 remains a gap in the staged aggregates workbook: sheet 6.1 starts the TME row at FY2025-26. FY2025-26 through FY2029-30 are ported, FY2026-27 on from October since chronicle#397. |
| `db/etl_obr.py` `public_sector_net_borrowing` (2024-2029) | `obr.public_sector_net_borrowing` (fiscal-year net borrowing, GBP) | `obr-efo-aggregates-march-2026` (FY2025-26), `obr-efo-aggregates-october-2026` (FY2026-27 on) | FY2024-25 remains a gap in the staged aggregates workbook: sheet 6.5 starts the net-borrowing row at FY2025-26. FY2025-26 through FY2029-30 are ported, FY2026-27 on from October since chronicle#397. |
| `db/etl_obr.py` `public_sector_net_debt` (2024-2029) | `obr.public_sector_net_debt_percent_gdp` (fiscal-year PSND, percent of GDP) | `obr-efo-aggregates-march-2026` (FY2024-25), `obr-efo-aggregates-october-2026` (FY2025-26 on) | The staged aggregates workbook publishes PSND directly as percent of GDP in sheet 6.13, not as a GBP amount. The old ETL's GBP amount remains a gap because converting percent of GDP to GBP would be Chronicle-computed. |
| `db/etl_obr.py` `real_gdp_growth` (2024-2029) | — | — | Gap: the staged economy workbook publishes real GDP levels in sheet 1.1; annual real GDP growth would be derived from those levels and is therefore not a Chronicle fact. |
| `db/etl_obr.py` `unemployment_rate` (2024-2029) | `obr.ilo_unemployment_rate_16_plus` | `obr-efo-economy-march-2026` (2024), `obr-efo-economy-october-2026` (2025-2031) | None for 2024-2029 (the later years from October since chronicle#397). Source table 1.6 publishes calendar-year ILO unemployment rate, 16+, percent. |
| `db/etl_obr.py` `cpi_inflation` (2024-2029) | `obr.cpi_inflation` | `obr-efo-economy-march-2026` (2024), `obr-efo-economy-october-2026` (2025-2031) | None for 2024-2029 (the later years from October since chronicle#397). Source table 1.7 publishes CPI year-on-year growth. |
| `db/etl_obr.py` `rpi_inflation` (2024-2029) | `obr.rpi_inflation` | `obr-efo-economy-march-2026` (2024), `obr-efo-economy-october-2026` (2025-2031) | None for 2024-2029 (the later years from October since chronicle#397). Source table 1.7 publishes RPI year-on-year growth. |
| `db/etl_obr.py` `bank_rate` (2024-2029) | `obr.bank_rate` | `obr-efo-economy-march-2026` (2024), `obr-efo-economy-october-2026` (2025-2031) | None for 2024-2029 (the later years from October since chronicle#397). Source table 1.9 publishes the Bank Rate conditioning assumption. |
| `db/etl_obr.py` `employment` (2024-2029) | `obr.employment_16_plus` | `obr-efo-economy-march-2026` (2024), `obr-efo-economy-october-2026` (2025-2031) | None for 2024-2029 (the later years from October since chronicle#397). Source table 1.6 publishes calendar-year employment, 16+, in millions; Chronicle stores the published level with `value_scale`. |
| `db/etl_ons.py` `population_total` (2024-2034) | `ons.mid_year_population_estimate` for 2024; `ons.projected_population_principal` for 2024-based projections | existing `ons-mye-2024-uk`; existing `ons-uk-population-projections-2024` | None for 2024-2034 at fact level. The packages publish single-age/sex rows; broad totals are consumer rollups, not separate Chronicle-computed facts. |
| `db/etl_ons.py` `population_age_0_15` (2024-2034) | `ons.mid_year_population_estimate` for 2024; `ons.projected_population_principal` for 2024-based projections | existing `ons-mye-2024-uk`; existing `ons-uk-population-projections-2024` | None for 2024-2034 at fact level. The broad band is a consumer rollup from source-published single-age rows. |
| `db/etl_ons.py` `population_age_16_64` (2024-2034) | `ons.mid_year_population_estimate` for 2024; `ons.projected_population_principal` for 2024-based projections | existing `ons-mye-2024-uk`; existing `ons-uk-population-projections-2024` | None for 2024-2034 at fact level. The broad band is a consumer rollup from source-published single-age rows. |
| `db/etl_ons.py` `population_age_65_plus` (2024-2034) | `ons.mid_year_population_estimate` for 2024; `ons.projected_population_principal` for 2024-based projections | existing `ons-mye-2024-uk`; existing `ons-uk-population-projections-2024` | None for 2024-2034 at fact level. The broad band is a consumer rollup from source-published single-age rows. |
| `db/etl_ons.py` `households_total` (2024-2034) | `ons.households_total` for 2024-2025; `ons.households_by_type` and census TS041 for household-count source surfaces | existing `ons-families-households-2025` (new Table 5 record sets); existing census household packages | 2026-2034 remain gaps for UK household projections: the committed ONS Families & Households workbook publishes estimates through 2025 only. |
| `db/etl_ons.py` `average_household_size` (2024-2034) | `ons.average_household_size` for 2024-2025 | existing `ons-families-households-2025` (new Table 5 record sets) | 2026-2034 remain gaps: the committed ONS Families & Households workbook publishes average household size through 2025 only. |
| `db/etl_hmrc.py` `income_tax` (2021-2022) | HMRC publishes taxpayer counts and liabilities from SPI in its [Income Tax liabilities statistics](https://www.gov.uk/government/statistics/income-tax-liabilities-statistics-tax-year-2020-to-2021-to-tax-year-2023-to-2024). | — | **Explicit source gap or non-equivalence.** The legacy amount is an unexplained hardcoded value and cannot be replaced by a liability or receipts fact without proving the measure and definition year match. |
| `db/etl_hmrc.py` `national_insurance` (2021-2022) | HMRC's [National Insurance contributions statistics](https://www.gov.uk/government/statistics/main-features-of-national-insurance-contributions) and receipts tables are candidate sources, but the legacy amount does not identify contributions versus receipts. | — | **Explicit source gap or non-equivalence.** No exact publisher measure has been established for the legacy value. |
| `db/etl_hmrc.py` `capital_gains_tax` (2021-2022) | `hmrc.cgt_tax_total` in `hmrc-cgt-statistics-2026` (tax-year periods through 2024; Table 1 total tax liabilities). | `hmrc-cgt-statistics-2026` | **Covered by publisher fact, not by the legacy value.** The latest package is the active source of CGT facts; the legacy hardcoded amounts are not duplicated because their provenance and values do not match the Table 1 liabilities. |
| `db/etl_hmrc.py` `inheritance_tax` (2021-2022) | HMRC tax receipts tables are a candidate receipts source, but no Chronicle package currently carries an IHT record set. | — | **Explicit source gap or non-equivalence.** The legacy amount does not identify IHT liabilities, receipts, or fiscal-year definition. |
| `db/etl_hmrc.py` `taxpayers`, `higher_rate_taxpayers`, `additional_rate_taxpayers` (2021-2022) | `hmrc-spi-income-bands-2023-24` publishes 2023 tax-year income-band counts; HMRC's 2021-22 [Personal Incomes Statistics](https://www.gov.uk/government/statistics/personal-incomes-statistics-for-the-tax-year-2021-to-2022) is a candidate older artifact. | `hmrc-spi-income-bands-2023-24` for tax year 2023 only | **Explicit source gap or non-equivalence** for the legacy 2021-2022 counts. The existing SPI package must not be silently backdated or treated as the same band universe. |
| `db/etl_hmrc.py` `total_income` (2021-2022) | `hmrc-spi-income-bands-2023-24` publishes income-type distributions by total-income band for tax year 2023, not a national total-income amount. | `hmrc-spi-income-bands-2023-24` for its published band facts | **Explicit source gap or non-equivalence.** A national total would require a publisher total and cannot be reconstructed in Chronicle by summing/adjusting bands. |
| `db/etl_hmrc.py` `benefits.universal_credit.{recipients,expenditure}` (2021-2022) | Existing DWP packages cover 2025 UC caseload dimensions. The [DWP expenditure and caseload tables](https://www.gov.uk/government/publications/benefit-expenditure-and-caseload-tables-2022) are candidate sources for historical national rows. | — | **Explicit source gap or non-equivalence.** The legacy recipient universe and expenditure period are not defined well enough to map to the existing 2025 household facts. |
| `db/etl_hmrc.py` `benefits.child_benefit.{recipients,expenditure}` (2021-2022) | Caseload: `hmrc.child_benefit_families_in_payment` / `hmrc.child_benefit_families_registered` (August reference months 2003–2025) in `hmrc-child-benefit-august-2025` ([#236](https://github.com/PolicyEngine/chronicle/issues/236)); receipts/expenditure still requires a separate fiscal-year source. | `hmrc-child-benefit-august-2025` | **Caseload covered by publisher facts; expenditure remains a source gap.** The legacy recipient definition is not interchangeable with the August caseload (registered vs in payment vs opted out are separate publisher measures), so the legacy value is not duplicated. |
| `db/etl_hmrc.py` `benefits.state_pension.{recipients,expenditure}` (2021-2022) | DWP expenditure/caseload tables are candidate sources; the existing SPI package's state-pension income bands are a different person/income measure. | — | **Explicit source gap or non-equivalence.** No exact DWP national recipient/expenditure record set is currently packaged. |
| `db/etl_hmrc.py` `benefits.housing_benefit.{recipients,expenditure}` (2021-2022) | DWP's benefit expenditure/caseload and [income-related benefit take-up](https://www.gov.uk/government/statistics/income-related-benefits-estimates-of-take-up-financial-year-ending-2022) tables are candidate sources. | — | **Explicit source gap or non-equivalence.** Existing OBR forecasts and DWP caseload/take-up measures cannot silently replace the legacy value. |
| `db/etl_hmrc.py` `benefits.pension_credit.{recipients,expenditure}` (2021-2022) | DWP benefit expenditure/caseload and income-related take-up tables are candidate sources. | — | **Explicit source gap or non-equivalence.** No exact packaged record set has been established for the legacy recipient and expenditure definitions. |

### HMRC identity and period gate

The rows above are an inventory of the legacy target surface, not permission to
carry its hardcoded values into Chronicle. A source fact is considered covered
only when its canonical concept, `source_concept`, unit and scale, geography,
entity/universe, aggregation, `period_type`, period, `assertion`, source
vintage, `artifact_year`, and `record_set_spec_id` have been checked. In
particular, an observation and a publisher projection for the same variable,
year, and unit are distinct facts and may coexist only when the consumer
selector distinguishes their `assertion`; no selector may silently choose
between them.

For each HMRC source artifact, all publisher-provided definition years from
2023 through 2026 must be retained in Chronicle when available, even when a
Microcosm contract materializes only one year. Tax, fiscal, calendar, and
publication years must remain distinct. `artifact_year` identifies the
publication vintage; it does not redefine the fact period.

## Link-rot found during the migration

- uk-data's pinned salary-sacrifice asset returns `{"status":"gone"}` — its
  runtime download silently drops 3 targets today. The UK Government Web Archive
  holds the asset (the July 2025 edition, tax year 2023-24), which
  `hmrc-pension-contribution-relief-2023-24` packages.
- The NRS statistics-by-theme URLs in `ons_demographics.py` have moved; the
  current publication is the mid-2025 estimates (which also revise mid-23/24).
- gov.scot binaries intermittently block non-browser fetches (uk-data ships a
  hardcoded Scottish band-share fallback for exactly this).
- uk-data's Scottish-budget citation `scottish-budget-2026-2027/pages/6/` now
  serves Chapter 4 — the chapter pagination drifted; Table 5.08 lives at
  `pages/7/` (Chapter 5 Social Justice).
- The PIP daily-living split's cited publication never carried the values
  (see the PIP row in the inventory table above — the true source is FOI2025/24990).
