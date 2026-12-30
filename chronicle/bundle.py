"""Bundle-level Chronicle build artifacts for downstream consumers."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

from chronicle.database import build_created_at
from chronicle.dimension_labels import (
    cross_package_value_label_remedy,
    dimension_label_issues,
    dimension_labels_by_id,
)
from chronicle.epoch import canonicalize_key, schema_id
from chronicle.source_package import (
    ARTIFACT_YEAR_RESTAMP_CODE,
    SOURCE_PACKAGE_ALIASES,
    SourcePackage,
    assert_alias_map_covers_packages,
    load_source_package,
    validate_source_package,
)
from chronicle.suite import BuildSuiteReport, build_source_suite
from policyengine_chronicle.schema import (
    validate_consumer_fact_row_epochs,
)

BUNDLE_SCHEMA_VERSION = schema_id("bundle")
BUNDLE_COVERAGE_SCHEMA_VERSION = schema_id("bundle_coverage")
BUNDLE_SOURCES_SCHEMA_VERSION = schema_id("bundle_sources")
DEFAULT_BUNDLE_SOURCES = tuple(sorted(SOURCE_PACKAGE_ALIASES))
# Per-source suite files that bundle assembly never reads back: it merges each
# suite's consumer_facts.jsonl and keeps its reports. A slim bundle
# (keep_suite_intermediates=False) deletes these as each suite finishes; the
# BEA NIPA suites alone write a 1 GB ledger.db each for under 100 KB of facts.
SUITE_INTERMEDIATE_FILES = (
    "source_rows.jsonl",
    "source_cells.jsonl",
    "facts.jsonl",
    "ledger.db",
)
PRUNED_INTERMEDIATES_REPORT = "pruned_intermediates.json"
UK_BUNDLE_SOURCE_PREFIXES = (
    "desnz",
    "dfc_ni",
    "dfe",
    "dfi_ni",
    "dft",
    "dwp",
    "gambling_commission",
    "hmrc",
    "isc",
    "lps",
    "mhclg",
    "nisra",
    "nithc",
    "nrs",
    "obr",
    "ofgem",
    "ons",
    "orr",
    "revenue_scotland",
    "ros",
    "scotgov",
    "slc",
    "voa",
    "welshgov",
    "wra",
)
UK_BUNDLE_SOURCES = (
    "desnz-energy-trends-domestic-electricity-2026",
    "desnz-energy-trends-domestic-gas-2026",
    "desnz-lsoa-domestic-electricity-consumption-2024",
    "desnz-lsoa-domestic-gas-consumption-2024",
    "desnz-monthly-annual-road-fuel-prices-august-2026",
    "desnz-need-england-wales-2023",
    "desnz-need-england-wales-2024",
    "desnz-need-scotland-2023",
    "desnz-need-scotland-2024",
    "desnz-qep-electricity-annual-bills-2026",
    "desnz-qep-electricity-payment-methods-2026",
    "desnz-qep-electricity-unit-fixed-costs-2026",
    "desnz-qep-gas-annual-bills-2026",
    "desnz-qep-gas-payment-methods-2026",
    "desnz-qep-gas-unit-fixed-costs-2026",
    "desnz-qep-time-of-use-electricity-payment-methods-2026",
    "desnz-road-transport-fuel-consumption-2024",
    "desnz-subnational-electricity-consumption-2024",
    "desnz-subnational-electricity-consumption-northern-ireland-2024",
    "desnz-subnational-gas-consumption-2024",
    "desnz-subnational-gas-consumption-northern-ireland-2024",
    "desnz-weekly-road-fuel-prices-september-2026",
    "dfc-ni-pension-credit-statistics-may-2026",
    "dfc-ni-state-pension-statistics-may-2026",
    "dfc-ni-uc-statistics-may-2026",
    "dfe-funded-early-education-childcare-2026",
    "dfi-ni-bus-concessionary-journeys-2024-25",
    "dfi-ni-public-transport-statistics-2024-25",
    "dfi-ni-public-transport-statistics-2025-26",
    "dft-bus01-passenger-journeys-2025",
    "dft-bus01-wales-journeys-2025",
    "dft-bus0415-fares-index-2026",
    "dft-bus04i-operating-revenue-2025",
    "dft-bus05i-revenue-support-2025",
    "dft-nts-vehicle-ownership-2024",
    "dft-nts0303-mode-trips-2025",
    "dft-nts0313-mode-use-frequency-2025",
    "dft-nts0601-age-mode-trips-2025",
    "dft-nts0621-local-bus-use-frequency-2025",
    "dft-nts0705-local-bus-trips-2024",
    "dft-veh1103-cars-fuel-type-2025",
    "dwp-attendance-allowance-entitled-country-award-age-gender-february-2023-march-2026",
    "dwp-benefit-cap-november-2025",
    "dwp-benefit-expenditure-caseload-spring-2026",
    "dwp-benefit-statistics-february-2026",
    "dwp-esa-caseload-payment-type-phase-may-2018-march-2026",
    "dwp-hb-claimants-client-type-tenure-accommodation-type-september-2025-february-2026",
    "dwp-hb-claimants-client-type-tenure-january-2023-february-2026",
    "dwp-hbai-summary-fye2025",
    "dwp-hbai-uncertainty-fye2025",
    "dwp-mtuc-households-legacy-benefit-move-status-july-2022-june-2026",
    "dwp-pathways-to-work-pip-points-january-2025",
    "dwp-pension-credit-amount-band-type-february-2023-march-2026",
    "dwp-pension-credit-gender-type-february-2023-march-2026",
    "dwp-pension-credit-region-type-partner-age-february-2023-march-2026",
    "dwp-pension-credit-type-partner-age-february-2023-march-2026",
    "dwp-pip-cases-by-constituency-july-2026",
    "dwp-pip-cases-by-local-authority-july-2026",
    "dwp-pip-cases-country-award-age-january-2024-july-2026",
    "dwp-pip-cases-country-disability-award-january-2024-july-2026",
    "dwp-pip-cases-country-end-of-life-rules-award-january-2024-july-2026",
    "dwp-pip-cases-region-award-january-2024-july-2026",
    "dwp-pip-daily-living-foi-2025",
    "dwp-state-pension-age-gender-type-february-2023-march-2026",
    "dwp-state-pension-amount-band-type-february-2023-march-2026",
    "dwp-state-pension-category-protected-payment-february-2023-march-2026",
    "dwp-state-pension-region-type-gender-february-2023-march-2026",
    "dwp-uc-childcare-element-march-2021-may-2026",
    "dwp-uc-deductions-march-2025-february-2026",
    "dwp-uc-households-by-constituency-children-payment-indicator-january-2025-may-2026",
    "dwp-uc-households-by-constituency-payment-indicator-january-2025-may-2026",
    "dwp-uc-households-by-local-authority-payment-indicator-january-2025-may-2026",
    "dwp-uc-households-carer-entitlement-payment-indicator-january-2023-may-2026",
    "dwp-uc-households-children-april-december-2025",
    "dwp-uc-households-children-child-entitlement-april-december-2025",
    "dwp-uc-households-children-payment-indicator-child-entitlement-april-2023-may-2026",
    "dwp-uc-households-family-type-april-december-2025",
    "dwp-uc-households-family-type-child-entitlement-april-december-2025",
    "dwp-uc-households-family-type-payment-indicator-april-december-2025",
    "dwp-uc-households-family-type-payment-indicator-child-entitlement-april-2023-may-2026",
    "dwp-uc-households-housing-entitlement-payment-indicator-january-2023-may-2026",
    "dwp-uc-households-housing-tenure-payment-indicator-january-2023-may-2026",
    "dwp-uc-households-lcw-entitlement-group-payment-indicator-january-2023-may-2026",
    "dwp-uc-households-lcw-entitlement-payment-indicator-january-2023-may-2026",
    "dwp-uc-payment-distribution-april-december-2025",
    "dwp-uc-people-country-age-conditionality-regime-april-2024-may-2026",
    "dwp-uc-people-employment-indicator-january-2023-may-2026",
    "dwp-uc-scotland-youngest-child-april-december-2025",
    "dwp-uc-two-child-limit-2025",
    "dwp-welfare-state-to-working-state-tables-2026",
    "dwp-winter-fuel-payment-recipients-winter-2023-24",
    "dwp-winter-fuel-payment-recipients-winters-2024-25-2025-26",
    "dwp-winter-fuel-payment-statistics-winter-2023-24",
    "dwp-winter-fuel-payment-statistics-winter-2024-25",
    "dwp-winter-fuel-payment-statistics-winter-2025-26",
    "dwp-workplace-pension-savings-trends-2009-to-2025",
    "dwp-young-people-pip-lcwra-projections-2026",
    "gambling-commission-gsgb-annual-report-2025",
    "gambling-commission-industry-statistics-fy2025-26",
    "hmrc-alcohol-bulletin-july-2026",
    "hmrc-benefits-in-kind-july-2026",
    "hmrc-betting-gaming-statistics-july-2026",
    "hmrc-cash-isa-limit-reduction-2026",
    "hmrc-cgt-age-2026",
    "hmrc-cgt-asset-type-2026",
    "hmrc-cgt-badr-ir-2026",
    "hmrc-cgt-carried-interest-2026",
    "hmrc-cgt-country-region-2026",
    "hmrc-cgt-gain-by-income-2026",
    "hmrc-cgt-residential-property-2026",
    "hmrc-cgt-size-of-gain-2026",
    "hmrc-cgt-statistics-2026",
    "hmrc-child-benefit-august-2025",
    "hmrc-employer-nics-age-reliefs-january-2026",
    "hmrc-hydrocarbon-oils-quantities-june-2026",
    "hmrc-income-tax-liabilities-july-2026",
    "hmrc-isa-statistics-2026",
    "hmrc-lisa-statistics-2026",
    "hmrc-pension-contribution-relief-2023-24",
    "hmrc-property-rental-income-2026",
    "hmrc-salary-sacrifice-reform-2029-headcounts",
    "hmrc-salary-sacrifice-relief-2024-25",
    "hmrc-scottish-income-tax-outturn-2024-25",
    "hmrc-spi-income-bands-2023-24",
    "hmrc-spi-income-by-area-2023-24",
    "hmrc-spi-income-by-region-2023-24",
    "hmrc-stamp-tax-statistics-2024-25",
    "hmrc-stamp-tax-statistics-2025-26",
    "hmrc-tax-free-childcare-march-2026",
    "hmrc-tobacco-bulletin-july-2026",
    "hmrc-vat-firm-sector-targets-2024-25",
    "hmrc-vat-firm-targets-2024-25",
    "hmrc-winter-fuel-payment-charge-2025",
    "isc-annual-census-2023",
    "isc-annual-census-2024",
    "isc-annual-census-2025",
    "isc-annual-census-2026",
    "lps-disabled-persons-allowance-ye-2024",
    "lps-domestic-rates-paid-2026",
    "lps-housing-stock-lgd-2026",
    "lps-lone-pensioner-allowance-ye-2024",
    "mhclg-council-tax-collection-by-authority-2025-26",
    "mhclg-council-tax-collection-england-2025-26",
    "mhclg-council-tax-levels-england-2025-26",
    "mhclg-council-tax-levels-england-2026-27",
    "mhclg-council-tax-levels-england-summary-2025-26",
    "mhclg-council-tax-qrc4-2025-26",
    "mhclg-council-taxbase-england-2023",
    "mhclg-council-taxbase-england-2024",
    "mhclg-council-taxbase-england-2025",
    "mhclg-council-taxbase-support-england-2023",
    "mhclg-council-taxbase-support-england-2024",
    "mhclg-council-taxbase-support-england-2025",
    "mhclg-ehs-weekly-housing-costs-2023-24",
    "mhclg-epc-d3-domestic-2026-q3",
    "mhclg-land-value-estimates-2023",
    "mhclg-live-table-126-dwelling-density-2026",
    "mhclg-market-value-survey-2024-chapter-1",
    "mhclg-market-value-survey-2024-chapter-3",
    "mhclg-market-value-survey-2024-chapter-4",
    "nisra-census2021-ct0105-communal-residents-lgd",
    "nisra-census2021-household-composition-country",
    "nisra-census2021-households-lgd",
    "nisra-census2021-households-pcon24",
    "nisra-census2021-ms-f04-communal-residents-ward",
    "nisra-census2021-residence-type-age-persons-lgd14",
    "nisra-census2021-residence-type-age-persons-ni",
    "nisra-census2021-residence-type-age-persons-parlcon24",
    "nisra-census2021-residence-type-age-sex-lgd14",
    "nisra-census2021-residence-type-age-sex-ni",
    "nisra-census2021-residence-type-age-sex-parlcon24",
    "nisra-census2021-tenure-lgd",
    "nisra-mye-2025-lgd-single-year-age",
    "nisra-pcon24-population-by-age-2024",
    "nithc-annual-report-accounts-2024-25",
    "nrs-census2022-households-ukpc24",
    "nrs-census2022-uv101a-council-area",
    "nrs-census2022-uv101a-scotland",
    "nrs-census2022-uv101a-ukpc24",
    "nrs-census2022-uv113-household-composition-country",
    "nrs-census2022-uv404-tenure-council-area",
    "nrs-census2022-uv404-tenure-output-area",
    "nrs-census2022-uv407-central-heating-council-area",
    "nrs-dwellings-data-zone-2025",
    "nrs-households-data-zone-2025",
    "nrs-households-dwellings-2025",
    "nrs-mye-2025-council-area",
    "nrs-pcon24-population-by-age-2024-revised-2026",
    "obr-efo-aggregates-march-2026",
    "obr-efo-aggregates-october-2026",
    "obr-efo-economy-march-2026",
    "obr-efo-economy-october-2026",
    "obr-efo-expenditure-march-2026",
    "obr-efo-expenditure-october-2026",
    "obr-efo-policy-october-2026",
    "obr-efo-receipts-march-2026",
    "obr-efo-receipts-october-2026",
    "obr-fuel-duty-receipts-by-vehicle-april-2024",
    "obr-hvcts-costing-april-2026",
    "obr-salary-sacrifice-costing-february-2026",
    "ofgem-energy-price-cap-levels-2024-2026",
    "ofgem-energy-price-cap-q1-2024",
    "ons-a06-nsa-october-2026",
    "ons-a06-sa-october-2026",
    "ons-aps218-occupation-apr-2024-mar-2025",
    "ons-aps218-occupation-apr-2025-mar-2026",
    "ons-aps218-occupation-jan-dec-2025",
    "ons-ashe-employee-contribution-bands-by-age-2024-full-pay",
    "ons-ashe-employee-contribution-bands-by-age-2024-qualifying-earnings",
    "ons-ashe-employee-contribution-bands-by-business-size-2024-full-pay",
    "ons-ashe-employee-contribution-bands-by-business-size-2024-qualifying-earnings",
    "ons-ashe-employee-contribution-bands-by-industry-2024-full-pay",
    "ons-ashe-employee-contribution-bands-by-industry-2024-qualifying-earnings",
    "ons-ashe-employee-contribution-bands-by-occupation-2024-full-pay",
    "ons-ashe-employee-contribution-bands-by-occupation-2024-qualifying-earnings",
    "ons-ashe-employer-contribution-bands-by-age-2024-full-pay",
    "ons-ashe-employer-contribution-bands-by-age-2024-qualifying-earnings",
    "ons-ashe-employer-contribution-bands-by-business-size-2024-full-pay",
    "ons-ashe-employer-contribution-bands-by-business-size-2024-qualifying-earnings",
    "ons-ashe-employer-contribution-bands-by-industry-2024-full-pay",
    "ons-ashe-employer-contribution-bands-by-industry-2024-qualifying-earnings",
    "ons-ashe-employer-contribution-bands-by-occupation-2024-full-pay",
    "ons-ashe-employer-contribution-bands-by-occupation-2024-qualifying-earnings",
    "ons-ashe-pension-membership-by-age-earnings-2024",
    "ons-ashe-pension-membership-by-business-size-earnings-2024",
    "ons-ashe-pension-membership-by-industry-earnings-2024",
    "ons-ashe-pension-membership-by-occupation-earnings-2024",
    "ons-ashe-table2-annual-pay-gross-2024-revised",
    "ons-ashe-table2-annual-pay-gross-2025-revised",
    "ons-ashe-table2-annual-pay-gross-2026-provisional",
    "ons-ashe-table2-annual-pay-gross-cv-2024-revised",
    "ons-ashe-table2-annual-pay-gross-cv-2025-revised",
    "ons-ashe-table2-annual-pay-gross-cv-2026-provisional",
    "ons-ashe-table2-weekly-pay-gross-2024-revised",
    "ons-ashe-table2-weekly-pay-gross-2025-revised",
    "ons-ashe-table2-weekly-pay-gross-2026-provisional",
    "ons-ashe-table2-weekly-pay-gross-cv-2024-revised",
    "ons-ashe-table2-weekly-pay-gross-cv-2025-revised",
    "ons-ashe-table2-weekly-pay-gross-cv-2026-provisional",
    "ons-ashe-table6-annual-pay-gross-2024-revised",
    "ons-ashe-table6-annual-pay-gross-2025-revised",
    "ons-ashe-table6-annual-pay-gross-2026-provisional",
    "ons-ashe-table6-annual-pay-gross-cv-2024-revised",
    "ons-ashe-table6-annual-pay-gross-cv-2025-revised",
    "ons-ashe-table6-annual-pay-gross-cv-2026-provisional",
    "ons-ashe-table6-weekly-pay-gross-2024-revised",
    "ons-ashe-table6-weekly-pay-gross-2025-revised",
    "ons-ashe-table6-weekly-pay-gross-2026-provisional",
    "ons-ashe-table6-weekly-pay-gross-cv-2024-revised",
    "ons-ashe-table6-weekly-pay-gross-cv-2025-revised",
    "ons-ashe-table6-weekly-pay-gross-cv-2026-provisional",
    "ons-capital-stocks-dwellings-2025",
    "ons-capital-stocks-dwellings-preliminary-2026",
    "ons-census2021-rm120-lad-residence1-sex0",
    "ons-census2021-rm120-lad-residence1-sex1",
    "ons-census2021-rm120-lad-residence1-sex2",
    "ons-census2021-rm120-lad-residence2-sex0",
    "ons-census2021-rm120-lad-residence2-sex1",
    "ons-census2021-rm120-lad-residence2-sex2",
    "ons-census2021-rm120-pcon24-residence1-sex0",
    "ons-census2021-rm120-pcon24-residence1-sex1",
    "ons-census2021-rm120-pcon24-residence1-sex2",
    "ons-census2021-rm120-pcon24-residence2-sex0",
    "ons-census2021-rm120-pcon24-residence2-sex1",
    "ons-census2021-rm120-pcon24-residence2-sex2",
    "ons-census2021-ts003-household-composition-country",
    "ons-census2021-ts041-households-lad",
    "ons-census2021-ts041-households-pcon24",
    "ons-census2021-ts046-central-heating-ltla",
    "ons-census2021-ts054-tenure-lad",
    "ons-census2021-ts054-tenure-msoa",
    "ons-census2021-ur-ce-age101-persons-ctry",
    "ons-census2021-ur-ce-age101-persons-rgn",
    "ons-census2021-ur-ce-age101-sex-ctry",
    "ons-census2021-ur-ce-age101-sex-rgn",
    "ons-census2021-ur-hh-age101-persons-ctry",
    "ons-census2021-ur-hh-age101-persons-rgn",
    "ons-census2021-ur-hh-age101-sex-ctry",
    "ons-census2021-ur-hh-age101-sex-rgn",
    "ons-consumer-trends-current-price-september-2026",
    "ons-crpsf-ni-domestic-rates-fye2025",
    "ons-employee-workplace-pensions-summary-2024",
    "ons-families-households-2025",
    "ons-family-spending-workbook1-fye2025",
    "ons-household-projections-2022-based",
    "ons-household-totals-country-region-2015-2025",
    "ons-households-by-type-country-2025",
    "ons-hpssa-pcon24-year-ending-march-2026",
    "ons-lad-population-by-age-2024",
    "ons-lad-population-by-age-2025",
    "ons-land-underlying-buildings-2022",
    "ons-mm23-cpi-index-liquefied-hydrocarbons-october-2026",
    "ons-mm23-cpi-index-natural-gas-october-2026",
    "ons-mm23-cpi-weight-gas-october-2026",
    "ons-mm23-cpi-weight-liquefied-hydrocarbons-october-2026",
    "ons-mm23-cpi-weight-natural-gas-october-2026",
    "ons-mye-2023-england-regions",
    "ons-mye-2023-uk-countries",
    "ons-mye-2024-uk",
    "ons-mye-2024-uk-revised-2026",
    "ons-mye-2025-uk",
    "ons-national-balance-sheet-dwellings-2025",
    "ons-national-balance-sheet-dwellings-preliminary-2026",
    "ons-national-balance-sheet-land-2025",
    "ons-national-balance-sheet-land-preliminary-2026",
    "ons-neet-august-2026",
    "ons-paye-rti-age-nsa-october-2026",
    "ons-pcon24-population-by-age-2024",
    "ons-pipr-private-rent-march-2026",
    "ons-pipr-rents-by-area-august-2026",
    "ons-pipr-rents-by-area-june-2026",
    "ons-public-sector-employment-2026",
    "ons-public-sector-employment-june-2026",
    "ons-pusf-vehicle-duty-businesses-october-2026",
    "ons-pusf-vehicle-duty-households-october-2026",
    "ons-savings-interest-income",
    "ons-small-area-income-msoa-fye2023",
    "ons-subnational-dwellings-by-tenure-2024",
    "ons-uk-business-firm-sector-targets-2025",
    "ons-uk-business-firm-targets-2025",
    "ons-uk-population-projections-2024",
    "orr-government-support-7270-2024-25",
    "orr-government-support-7271-2024-25",
    "orr-rail-fares-7180-2026",
    "orr-rail-finance-7223-2024-25",
    "revenue-scotland-annual-lbtt-statistics-2024-25",
    "revenue-scotland-lbtt-first-time-buyer-relief-2026-09",
    "revenue-scotland-monthly-lbtt-statistics-2026-11",
    "ros-property-market-report-2025-26",
    "scotgov-adp-caseload-july-2026",
    "scotgov-band-d-council-tax-rates-2026-27",
    "scotgov-band-d-equivalents-2025",
    "scotgov-bus-coach-statistics-2023-24",
    "scotgov-bus-coach-statistics-2024-25",
    "scotgov-carer-support-payment-caseload-june-2026",
    "scotgov-child-disability-payment-caseload-june-2026",
    "scotgov-council-tax-bands-2023",
    "scotgov-council-tax-bands-2024",
    "scotgov-council-tax-bands-2025",
    "scotgov-council-tax-collection-2024-25",
    "scotgov-council-tax-collection-2025-26",
    "scotgov-council-tax-high-value-bands-consultation-2026",
    "scotgov-dwelling-stock-by-tenure-2024",
    "scotgov-padp-caseload-july-2026",
    "scotgov-private-sector-rents-2025",
    "scotgov-scottish-budget-social-security-assistance-2026",
    "scotgov-second-homes-empty-properties-2025",
    "scotgov-slgfs-council-tax-2024-25",
    "slc-student-loan-borrower-forecasts-england-2025",
    "slc-student-loan-repayments-england-2025",
    "slc-student-loan-repayments-england-2026",
    "slc-student-loan-repayments-northern-ireland-2025",
    "slc-student-loan-repayments-scotland-2025",
    "slc-student-loan-repayments-wales-2025",
    "slc-student-support-england-2025",
    "slc-student-support-england-2025-provisional-2025-26",
    "voa-council-tax-bands-2025",
    "voa-council-tax-bands-2026",
    "voa-council-tax-build-periods-2026",
    "voa-council-tax-property-types-2026",
    "voa-council-tax-stock-by-lad-2025",
    "welshgov-band-d-council-tax-composition-1993-94-to-2026-27",
    "welshgov-bus-statistics-2024-25",
    "welshgov-childcare-offer-report-2023-24",
    "welshgov-council-tax-base-2023-24-to-2026-27",
    "welshgov-council-tax-collection-2024-25",
    "welshgov-council-tax-collection-2025-26",
    "welshgov-council-tax-dwellings-2023-24-to-2026-27",
    "welshgov-council-tax-levels-2026-27",
    "welshgov-ctrs-annual-report-2024-25",
    "welshgov-ctrs-annual-report-2025-26",
    "welshgov-dwelling-stock-by-tenure-2025",
    "welshgov-household-estimates-mid2024",
    "welshgov-household-projections-2022-based",
    "welshgov-transport-revenue-outturn-2024-25",
    "wra-residential-ltt-by-transaction-value-2018-19-to-2025-26",
)
# Every package under these publisher directories is a New Zealand package:
# Inland Revenue, MBIE, MSD, Stats NZ and the New Zealand Treasury. "treasury"
# names no country, so a non-NZ treasury package must not be added under
# packages/treasury/; the drift guard would then pull it into the NZ suite.
NZ_BUNDLE_SOURCE_PREFIXES = (
    "ird",
    "mbie",
    "msd",
    "stats_nz",
    "treasury",
)
# The curated NZ suite (`build-bundle --suite nz`). Each member pins one
# artifact_year and declares nothing by year, so it reads the same file and
# emits the same facts at any --year; the suite's periods (calendar, tax,
# fiscal and monthly) are the publishers' own, whatever --year is passed.
NZ_BUNDLE_SOURCES = (
    "ird-taxable-income-distribution-2025",
    "ird-wage-salary-distribution-2026",
    "ird-working-for-families-statistics-sept-2025",
    "mbie-tenancy-bond-rents-tla-2026",
    "msd-annual-report-benefit-expenses-2025",
    "msd-benefit-fact-sheets-national-june-2026",
    "msd-benefit-fact-sheets-regional-june-2026",
    "msd-benefit-fact-sheets-supplementary-june-2026",
    "msd-benefit-fact-sheets-ta-june-2026",
    "msd-nzs-vp-fact-sheet-june-2026",
    "stats-nz-census-2023-family-type",
    "stats-nz-census-2023-family-type-rc-01",
    "stats-nz-census-2023-family-type-rc-02",
    "stats-nz-census-2023-family-type-rc-03",
    "stats-nz-census-2023-family-type-rc-04",
    "stats-nz-census-2023-family-type-rc-05",
    "stats-nz-census-2023-family-type-rc-06",
    "stats-nz-census-2023-family-type-rc-07",
    "stats-nz-census-2023-family-type-rc-08",
    "stats-nz-census-2023-family-type-rc-09",
    "stats-nz-census-2023-family-type-rc-12",
    "stats-nz-census-2023-family-type-rc-13",
    "stats-nz-census-2023-family-type-rc-14",
    "stats-nz-census-2023-family-type-rc-15",
    "stats-nz-census-2023-family-type-rc-16",
    "stats-nz-census-2023-family-type-rc-17",
    "stats-nz-census-2023-family-type-rc-18",
    "stats-nz-census-2023-family-type-rc-99",
    "stats-nz-census-2023-households-by-region",
    "stats-nz-census-2023-households-by-region-rc-01",
    "stats-nz-census-2023-households-by-region-rc-02",
    "stats-nz-census-2023-households-by-region-rc-03",
    "stats-nz-census-2023-households-by-region-rc-04",
    "stats-nz-census-2023-households-by-region-rc-05",
    "stats-nz-census-2023-households-by-region-rc-06",
    "stats-nz-census-2023-households-by-region-rc-07",
    "stats-nz-census-2023-households-by-region-rc-08",
    "stats-nz-census-2023-households-by-region-rc-09",
    "stats-nz-census-2023-households-by-region-rc-12",
    "stats-nz-census-2023-households-by-region-rc-13",
    "stats-nz-census-2023-households-by-region-rc-14",
    "stats-nz-census-2023-households-by-region-rc-15",
    "stats-nz-census-2023-households-by-region-rc-16",
    "stats-nz-census-2023-households-by-region-rc-17",
    "stats-nz-census-2023-households-by-region-rc-18",
    "stats-nz-census-2023-households-by-region-rc-99",
    "stats-nz-census-2023-weekly-rent",
    "stats-nz-census-2023-weekly-rent-rc-01",
    "stats-nz-census-2023-weekly-rent-rc-02",
    "stats-nz-census-2023-weekly-rent-rc-03",
    "stats-nz-census-2023-weekly-rent-rc-04",
    "stats-nz-census-2023-weekly-rent-rc-05",
    "stats-nz-census-2023-weekly-rent-rc-06",
    "stats-nz-census-2023-weekly-rent-rc-07",
    "stats-nz-census-2023-weekly-rent-rc-08",
    "stats-nz-census-2023-weekly-rent-rc-09",
    "stats-nz-census-2023-weekly-rent-rc-12",
    "stats-nz-census-2023-weekly-rent-rc-13",
    "stats-nz-census-2023-weekly-rent-rc-14",
    "stats-nz-census-2023-weekly-rent-rc-15",
    "stats-nz-census-2023-weekly-rent-rc-16",
    "stats-nz-census-2023-weekly-rent-rc-17",
    "stats-nz-census-2023-weekly-rent-rc-18",
    "stats-nz-census-2023-weekly-rent-rc-99",
    "stats-nz-household-net-worth-2024",
    "stats-nz-qes-average-weekly-earnings-june-2025",
    "stats-nz-qes-average-weekly-earnings-june-2026",
    "stats-nz-qes-average-weekly-earnings-september-2026",
    "stats-nz-subnational-population-estimates-2025",
    "stats-nz-subnational-population-ta-2025",
    "treasury-an24-01-fiscal-totals",
    "treasury-estimates-of-appropriations-2026-27",
    "treasury-estimates-of-appropriations-2026-27-revenue",
    "treasury-prefu26-economic-assumptions",
)
# Every package under these publisher directories is a Belgian package: Statbel,
# the Federal Planning Bureau (fpb, and bfp for its French initials), FPS Social
# Security, INASTI/RSVZ, the
# National Bank of Belgium, ONEM/RVA, ONSS and RSZ (the social security office's
# French and Dutch initials), Opgroeien, Ostbelgien, the Federal Pensions
# Service (sfpd) and SPF Finances. None of these names another country.
BE_BUNDLE_SOURCE_PREFIXES = (
    "bfp",
    "fpb",
    "fps_social_security",
    "inasti",
    "nbb",
    "onem_rva",
    "onss",
    "opgroeien",
    "ostbelgien",
    "rsz",
    "sfpd",
    "spf_finances",
    "statbel",
)
# Eurostat publishes for every EU member state, so packages/eurostat/ is not
# Belgian-only and its prefix cannot stand for membership. A Eurostat package
# joins the BE suite when its declarations cover Belgium: a row reports for the
# country BE or a Belgian NUTS region (BE1, BE21, ...), or the package reads a
# euro exchange-rate series (ert_bil_eur_*), which has no country axis and is
# Belgium's currency. A Eurostat package that covers only other countries
# stays out.
BE_EUROSTAT_SOURCE_PREFIX = "eurostat"
BE_EUROSTAT_EURO_RATE_SCOPE_PREFIX = "eurostat:ert_bil_eur_"
# The curated Belgian suite (`build-bundle --suite be`). Each member pins one
# artifact_year and declares nothing by year, so --year does not change what it
# builds; facts keep the publishers' own periods.
#
# Chronicle builds whole packages. Four multi-country Eurostat members
# (gov_10a_taxag, ilc_di01, ilc_li02 and spr_exp_func) also carry German and
# French rows, which consumers leave out by geography.
#
# jrc-euromod-be-baseline-statistics-2025 is not a member. JRC's EUROMOD-BE
# baseline statistics are a comparison statistic, and decision d1822, on moving
# that package out of Chronicle to the scorecard that uses it, is still open.
# packages/jrc/ is outside the prefixes above, so the drift guard leaves it out.
BE_BUNDLE_SOURCES = (
    "bfp-economic-outlook-2026-06",
    "eurostat-ert-bil-eur-a-usd",
    "eurostat-gov-10a-taxag",
    "eurostat-gov-10a-taxag-2025",
    "eurostat-gov-10a-taxag-november-2026",
    "eurostat-ilc-di01",
    "eurostat-ilc-li02",
    "eurostat-lfsa-egaps-2025",
    "eurostat-lfsa-pganws-2025",
    "eurostat-lfst-hhacwnc-2025",
    "eurostat-lfst-hhacwnc-children-2025",
    "eurostat-lfst-hhaceday-2025",
    "eurostat-lfst-hhindws-2025",
    "eurostat-lfst-hhsety-2025",
    "eurostat-lfst-r-lfe2estat-2025",
    "eurostat-lfst-r-lfsd2pop-2025",
    "eurostat-nasa-10-nf-tr",
    "eurostat-spr-exp-func",
    "eurostat-spr-exp-func-2024",
    "fpb-economic-outlook-2026-2031-june-2026",
    "fps-social-security-actuarial-study-self-employed-2019",
    "inasti-income-revaluation-coefficient-2025",
    "inasti-self-employed-contribution-schedule-2022",
    "inasti-self-employed-income-classes-2022",
    "nbb-income-tax-by-collection-2025",
    "nbb-national-accounts-household-disposable-income-2024",
    "onem-rva-unemployment-2024",
    "onem-rva-unemployment-2025",
    "onem-rva-unemployment-age-50-plus-2025",
    "onem-rva-unemployment-region-age-duration-2025",
    "onem-rva-unemployment-region-household-2025",
    "onem-rva-unemployment-region-status-2025",
    "onem-rva-unemployment-sex-household-2025",
    "onem-rva-unemployment-spending-2025",
    "onem-rva-unemployment-status-2025",
    "onss-contributions-2024",
    "onss-contributions-2025",
    "onss-personal-contribution-reductions-2023-2026",
    "opgroeien-groeipakket-caseload-2025",
    "ostbelgien-kindergeld-2025",
    "rsz-annual-wages-key-figures-2020-2025",
    "rsz-employment-by-residence-2025",
    "rsz-employment-daily-wage-class-2023-2026",
    "sfpd-legal-pension-caseload-2025",
    "sfpd-pension-amount-bands-2025",
    "spf-finances-municipal-tax-rate-ay2026",
    "spf-finances-pit-2023",
    "statbel-fiscal-income-2023-nis-2025",
    "statbel-fiscal-income-distribution-2023",
    "statbel-population-structure-15-to-59-2025",
    "statbel-population-structure-2025",
    "statbel-population-structure-2026",
    "statbel-population-structure-60-plus-2025",
    "statbel-population-structure-60-plus-marital-status-2025",
    "statbel-population-structure-commune-2025",
)
BUNDLE_SUITES = ("be", "nz", "uk")

_KEY_DOMAINS = {
    "aggregate_fact_key": "aggregate_fact",
    "semantic_fact_key": "semantic_fact",
    "legacy_fact_key": "fact",
    "source_release_key": "source_release",
    "source_series_key": "source_series",
    "observed_measure_key": "observed_measure",
    "dimension_set_key": "dimension_set",
    "universe_constraint_set_key": "universe_constraint_set",
}


def _prefixed_aliases(prefixes: Sequence[str]) -> tuple[str, ...]:
    """Return the sorted aliases whose package directory sits under ``prefixes``."""
    return tuple(
        sorted(
            alias
            for alias, path in SOURCE_PACKAGE_ALIASES.items()
            if path.parts and path.parts[0] in prefixes
        )
    )


def _assert_suite_matches_aliases(
    country: str,
    sources: tuple[str, ...],
    expected: tuple[str, ...],
    *,
    expected_from: str | None = None,
) -> None:
    if sources != expected:
        missing = sorted(set(expected) - set(sources))
        extra = sorted(set(sources) - set(expected))
        expected_from = expected_from or f"{country}-prefixed SOURCE_PACKAGE_ALIASES"
        raise ValueError(
            f"{country}_BUNDLE_SOURCES drifted from {expected_from}: "
            f"missing={missing}, extra={extra}"
        )


def uk_bundle_sources_from_aliases() -> tuple[str, ...]:
    """Return UK-package aliases implied by the source-package directory prefixes."""
    return _prefixed_aliases(UK_BUNDLE_SOURCE_PREFIXES)


def assert_uk_bundle_sources_match_aliases() -> None:
    """Fail loudly if the curated UK suite omits a UK-prefixed alias."""
    _assert_suite_matches_aliases(
        "UK", UK_BUNDLE_SOURCES, uk_bundle_sources_from_aliases()
    )


def nz_bundle_sources_from_aliases() -> tuple[str, ...]:
    """Return NZ-package aliases implied by the source-package directory prefixes.

    Nested packages count: each Census 2023 place-summary family has a national
    root, 16 regional-council ``rc_XX`` children and an area-outside-region
    ``rc_99`` child.

    ``--year`` does not select or relabel NZ facts: every member pins its
    ``artifact_year`` and uses year-independent declarations. A single build
    at any year preserves all members' published calendar, tax, fiscal and
    monthly reference periods.
    """
    return _prefixed_aliases(NZ_BUNDLE_SOURCE_PREFIXES)


def assert_nz_bundle_sources_match_aliases() -> None:
    """Fail loudly if the curated NZ suite omits or adds an NZ-prefixed alias."""
    _assert_suite_matches_aliases(
        "NZ", NZ_BUNDLE_SOURCES, nz_bundle_sources_from_aliases()
    )


def _declared_geographies(package: SourcePackage) -> set[tuple[Any, Any]]:
    """Return each ``(level, id)`` a package's rows report for.

    A row's own geography overrides its record set's, as it does in the facts.
    Read from the declarations, so the artifact is never parsed.
    """
    geographies = set()
    for record_set in package.record_sets:
        payload = record_set.payload
        for row in payload.get("rows") or ():
            geographies.add(
                (
                    row.get("geography_level") or payload.get("geography_level"),
                    row.get("geography_id") or payload.get("geography_id"),
                )
            )
    return geographies


def _covers_belgium(level: Any, geography_id: Any) -> bool:
    """Whether a geography is Belgium, a Belgian NUTS region or the euro's rate."""
    level, geography_id = str(level), str(geography_id)
    if level == "country":
        return geography_id == "BE"
    if level.startswith("nuts"):
        return geography_id.startswith("BE")
    return level == "statistical_scope" and geography_id.startswith(
        BE_EUROSTAT_EURO_RATE_SCOPE_PREFIX
    )


def be_eurostat_bundle_sources_from_packages() -> tuple[str, ...]:
    """Return the Eurostat aliases whose packages cover Belgium."""
    members = []
    for alias in _prefixed_aliases((BE_EUROSTAT_SOURCE_PREFIX,)):
        try:
            geographies = _declared_geographies(load_source_package(alias))
        except Exception as exc:
            raise ValueError(
                f"BE bundle drift guard could not read Eurostat package {alias}: {exc}"
            ) from exc
        if any(_covers_belgium(*geography) for geography in geographies):
            members.append(alias)
    return tuple(members)


def be_bundle_sources_from_aliases() -> tuple[str, ...]:
    """Return the Belgian aliases implied by the packages themselves.

    Every alias under a Belgian publisher directory counts. Eurostat aliases
    count only when their packages cover Belgium, since packages/eurostat/ can
    hold packages that cover only other member states.
    """
    return tuple(
        sorted(
            (
                *_prefixed_aliases(BE_BUNDLE_SOURCE_PREFIXES),
                *be_eurostat_bundle_sources_from_packages(),
            )
        )
    )


def assert_be_bundle_sources_match_aliases() -> None:
    """Fail loudly if the curated BE suite omits or adds a Belgian alias."""
    _assert_suite_matches_aliases(
        "BE",
        BE_BUNDLE_SOURCES,
        be_bundle_sources_from_aliases(),
        expected_from="Belgian SOURCE_PACKAGE_ALIASES",
    )


def bundle_suite_sources(suite: str) -> tuple[str, ...]:
    """Return a curated suite's sources once they pass its drift guard."""
    if suite == "be":
        assert_be_bundle_sources_match_aliases()
        return BE_BUNDLE_SOURCES
    if suite == "uk":
        assert_uk_bundle_sources_match_aliases()
        return UK_BUNDLE_SOURCES
    if suite == "nz":
        assert_nz_bundle_sources_match_aliases()
        return NZ_BUNDLE_SOURCES
    raise ValueError(f"Unknown bundle suite: {suite!r}")


@dataclass(frozen=True)
class BuildBundleIssue:
    """One bundle-level build issue."""

    code: str
    message: str
    source: str | None = None
    key: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable issue."""
        return {key: value for key, value in asdict(self).items() if value is not None}


@dataclass(frozen=True)
class SkippedSourceReport:
    """A source package omitted from a default bundle for this year."""

    source: str
    reason: str
    validation: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""
        return asdict(self)


@dataclass(frozen=True)
class BundleSourceReport:
    """Summary for one source-package suite inside a bundle."""

    source: str
    suite_source: str
    output_dir: str
    valid: bool
    counts: dict[str, Any]
    outputs: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""
        return asdict(self)


@dataclass(frozen=True)
class BuildBundleReport:
    """End-to-end report for a merged Chronicle consumer bundle."""

    schema_version: str
    year: int
    output_dir: str
    outputs: dict[str, str]
    source_packages: tuple[BundleSourceReport, ...]
    skipped_sources: tuple[SkippedSourceReport, ...]
    coverage: dict[str, Any]
    errors: tuple[BuildBundleIssue, ...]
    warnings: tuple[BuildBundleIssue, ...] = ()

    @property
    def valid(self) -> bool:
        """Whether the bundle passed source-suite and duplicate checks."""
        return not self.errors and all(source.valid for source in self.source_packages)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""
        duplicates = self.coverage["duplicates"]
        return {
            "schema_version": self.schema_version,
            "valid": self.valid,
            "year": self.year,
            "output_dir": self.output_dir,
            "outputs": self.outputs,
            "counts": {
                "source_package_count": len(self.source_packages),
                "skipped_source_count": len(self.skipped_sources),
                "fact_count": self.coverage["fact_count"],
                "source_count": len(self.coverage["counts"]["by_source"]),
                "period_count": len(self.coverage["counts"]["by_period"]),
                "geography_count": len(self.coverage["counts"]["by_geography"]),
                "entity_count": len(self.coverage["counts"]["by_entity"]),
                "aggregate_duplicate_key_count": len(duplicates["aggregate_fact_keys"]),
                "semantic_duplicate_key_count": len(duplicates["semantic_fact_keys"]),
                "error_count": len(self.errors),
                "warning_count": len(self.warnings),
            },
            "source_packages": [source.to_dict() for source in self.source_packages],
            "skipped_sources": [skipped.to_dict() for skipped in self.skipped_sources],
            "coverage": self.coverage,
            "errors": [issue.to_dict() for issue in self.errors],
            "warnings": [issue.to_dict() for issue in self.warnings],
        }


def build_bundle(
    output_dir: str | Path,
    *,
    year: int = 2023,
    sources: Sequence[str | Path] | None = None,
    axiom_command: Sequence[str] | None = None,
    axiom_roots: Sequence[str | Path] = (),
    require_axiom_validation: bool = False,
    replace: bool = False,
    keep_suite_intermediates: bool = True,
) -> BuildBundleReport:
    """Build source-package suites and merge their consumer-contract facts.

    With ``keep_suite_intermediates=False`` each suite's
    ``SUITE_INTERMEDIATE_FILES`` are deleted as soon as that suite finishes,
    whether or not it built, and ``reports/pruned_intermediates.json`` lists
    what was deleted. Slim mode changes no file the bundle keeps, so its
    reports and sidecars still name or hash the deleted files
    (tests/test_chronicle_bundle_slim.py compares every kept file with a full
    build's, byte for byte).
    """
    build_created_at()  # Refuse a malformed SOURCE_DATE_EPOCH before writing.
    output_path = Path(output_dir)
    _prepare_output_dir(output_path, replace=replace)
    reports_path = output_path / "reports"
    sources_path = output_path / "sources"
    reports_path.mkdir(parents=True, exist_ok=True)
    sources_path.mkdir(parents=True, exist_ok=True)

    explicit_sources = sources is not None
    if not explicit_sources:
        # A default bundle must cover every packages/* directory. Fail loudly
        # if the alias map has drifted from the layout rather than silently
        # dropping unmapped packages (see PolicyEngine/chronicle#78).
        assert_alias_map_covers_packages()
    requested_sources = tuple(
        str(source) for source in (sources or DEFAULT_BUNDLE_SOURCES)
    )
    build_sources, skipped_sources = _resolve_bundle_sources(
        requested_sources,
        year=year,
        explicit=explicit_sources,
    )

    errors: list[BuildBundleIssue] = []
    warnings: list[BuildBundleIssue] = []
    source_reports: list[BundleSourceReport] = []
    dimension_labels: dict[str, dict[str, list[str]]] = {}
    geography_names: dict[tuple[str, str], dict[str, list[str]]] = {}
    value_labels: dict[tuple[str, str], dict[str, list[str]]] = {}
    # Each package's rows are written and counted as soon as they are read, then
    # freed. Holding every package's rows until the end peaked at 15.0 GiB on CI
    # for the default bundle's 1.74M rows, close to the runner's memory. The file
    # takes its final name once every package is in it; a failed build removes it.
    coverage_counts = _BundleCoverage()
    pruned_suites: list[dict[str, Any]] = []
    consumer_facts_path = output_path / "consumer_facts.jsonl"
    partial_facts_path = output_path / "consumer_facts.jsonl.partial"
    partial_facts_path.write_text("", encoding="utf-8")

    try:
        for source in build_sources:
            suite_dir = sources_path / _safe_source_dir_name(source)
            try:
                suite_report = build_source_suite(
                    source,
                    suite_dir,
                    year=year,
                    axiom_command=axiom_command,
                    axiom_roots=axiom_roots,
                    require_axiom_validation=require_axiom_validation,
                    replace=True,
                )
            except Exception as exc:
                errors.append(
                    BuildBundleIssue(
                        code="source_suite_build_failed",
                        message=str(exc),
                        source=source,
                    )
                )
                continue
            finally:
                if not keep_suite_intermediates:
                    pruned_files = _prune_suite_intermediates(suite_dir)
                    if pruned_files:
                        pruned_suites.append(
                            {
                                "source": source,
                                "output_dir": str(suite_dir),
                                "files": pruned_files,
                            }
                        )

            if not suite_report.valid:
                errors.append(
                    BuildBundleIssue(
                        code="source_suite_invalid",
                        message="Nested source-package suite did not pass validation.",
                        source=source,
                    )
                )
            # The metadata pool is the package's own, so it is freed with its rows.
            rows = _load_jsonl(
                Path(suite_report.outputs["consumer_facts"]),
                shared_metadata={},
            )
            _append_jsonl(partial_facts_path, rows)
            coverage_counts.add(rows)
            source_reports.append(_bundle_source_report(source, suite_report))
            label_errors, label_warnings = _dimension_label_reports(source, rows)
            errors.extend(label_errors)
            warnings.extend(label_warnings)
            errors.extend(_geography_name_errors(source, rows))
            for area, names in _geography_names(rows).items():
                for name in names:
                    geography_names.setdefault(area, {}).setdefault(name, []).append(
                        source
                    )
            for pair, labels in _value_labels(rows).items():
                for label in labels:
                    value_labels.setdefault(pair, {}).setdefault(label, []).append(
                        source
                    )
            for dimension_id, labels in dimension_labels_by_id(rows).items():
                for label in labels:
                    dimension_labels.setdefault(dimension_id, {}).setdefault(
                        label, []
                    ).append(source)
            # Free this package's rows and suite reports before the next one builds.
            del rows, suite_report

        errors.extend(_cross_package_dimension_label_errors(dimension_labels))
        errors.extend(_cross_package_value_label_errors(value_labels))
        warnings.extend(_cross_package_geography_name_warnings(geography_names))
        aggregate_duplicates = coverage_counts.duplicates("aggregate_fact_key")
        semantic_duplicates = coverage_counts.duplicates("semantic_fact_key")
        for duplicate in aggregate_duplicates:
            errors.append(
                BuildBundleIssue(
                    code="duplicate_aggregate_fact_key",
                    message="Aggregate fact keys must be unique within a bundle.",
                    key=duplicate["key"],
                )
            )
        if semantic_duplicates:
            warnings.append(
                BuildBundleIssue(
                    code="duplicate_semantic_fact_key",
                    message=(
                        "One or more semantic facts appear in multiple rows; "
                        "downstream consumers should reconcile or select sources."
                    ),
                )
            )

        partial_facts_path.replace(consumer_facts_path)
    except BaseException:
        partial_facts_path.unlink(missing_ok=True)
        raise

    source_packages_path = output_path / "source_packages.json"
    coverage_path = output_path / "coverage.json"
    report_path = reports_path / "build_bundle.json"

    coverage = coverage_counts.report(
        aggregate_duplicates=aggregate_duplicates,
        semantic_duplicates=semantic_duplicates,
    )
    _write_report(coverage_path, coverage)
    _write_report(
        source_packages_path,
        {
            "schema_version": BUNDLE_SOURCES_SCHEMA_VERSION,
            "year": year,
            "source_package_count": len(source_reports),
            "skipped_source_count": len(skipped_sources),
            "source_packages": [
                source_report.to_dict() for source_report in source_reports
            ],
            "skipped_sources": [
                skipped_source.to_dict() for skipped_source in skipped_sources
            ],
        },
    )
    report = BuildBundleReport(
        schema_version=BUNDLE_SCHEMA_VERSION,
        year=year,
        output_dir=str(output_path),
        outputs={
            "consumer_facts": str(consumer_facts_path),
            "source_packages": str(source_packages_path),
            "coverage": str(coverage_path),
            "reports": str(reports_path),
            "build_bundle": str(report_path),
            "sources": str(sources_path),
        },
        source_packages=tuple(source_reports),
        skipped_sources=tuple(skipped_sources),
        coverage=coverage,
        errors=tuple(errors),
        warnings=tuple(warnings),
    )
    _write_report(report_path, report.to_dict())
    if not keep_suite_intermediates:
        _write_report(
            reports_path / PRUNED_INTERMEDIATES_REPORT,
            {
                "pruned_file_names": list(SUITE_INTERMEDIATE_FILES),
                "suite_count": len(pruned_suites),
                "file_count": sum(len(suite["files"]) for suite in pruned_suites),
                "bytes": sum(
                    file["bytes"] for suite in pruned_suites for file in suite["files"]
                ),
                "suites": pruned_suites,
            },
        )
    return report


def _dimension_label_reports(
    source: str,
    rows: list[dict[str, Any]],
) -> tuple[list[BuildBundleIssue], list[BuildBundleIssue]]:
    """Report one source's dimension-label issues (chronicle#261, #265, #376).

    Every package must label every dimension and value it emits, whichever
    country it publishes for: the row contract is one contract, and a consumer
    reads the labels the same way everywhere. A value one package labels two
    ways, the package's row labels (its record-set rows' ``label:``) that
    differ across one groupby value's rows included, is an error too: a
    consumer would see one value under two names (chronicle#376). Nothing
    about labels is only a warning.
    """
    errors: list[BuildBundleIssue] = []
    warnings: list[BuildBundleIssue] = []
    for issue in dimension_label_issues(rows):
        report = BuildBundleIssue(
            code=issue.code,
            message=issue.message,
            source=source,
            key=(
                issue.dimension_id
                if issue.value_id is None
                else f"{issue.dimension_id}={issue.value_id}"
            ),
        )
        errors.append(report)
    return errors, warnings


def _geography_name_errors(
    source: str,
    rows: list[dict[str, Any]],
) -> list[BuildBundleIssue]:
    """Report facts that leave a sub-national geography unnamed (chronicle#266).

    Microcosm's calibration hierarchy labels a target's geography from the fact
    it selects and falls back to its own catalog only for country-level
    identifiers it already knows, so every fact below country level must carry
    the name its publisher gives that area. One error per unnamed area, not per
    fact: a source names an area once and every row of it is unnamed together.
    """
    unnamed: dict[tuple[str, str], int] = {}
    for row in rows:
        geography = row.get("geography") or {}
        level = str(geography.get("level") or "")
        if not level or level == "country":
            continue
        if str(geography.get("name") or "").strip():
            continue
        key = (level, str(geography.get("id") or ""))
        unnamed[key] = unnamed.get(key, 0) + 1
    errors = [
        BuildBundleIssue(
            code="missing_geography_name",
            message=(
                f"Geography {geography_id!r} at level {level!r} has no "
                f"publisher name on {count} fact(s); Microcosm labels a "
                "sub-national tier from the fact, never from the identifier."
            ),
            source=source,
            key=f"{level}:{geography_id}",
        )
        for (level, geography_id), count in sorted(unnamed.items())
    ]
    # Two publishers may name one area differently and both be right, but one
    # package naming it twice is a package that disagrees with itself. Rows the
    # register names carry its one name, so this reaches only the identifiers
    # it does not carry (chronicle#281).
    errors.extend(
        BuildBundleIssue(
            code="conflicting_geography_name",
            message=(
                f"This package names geography {geography_id!r} at level "
                f"{level!r} "
                + " and ".join(repr(name) for name in sorted(names))
                + "; one source states one name for an area."
            ),
            source=source,
            key=f"{level}:{geography_id}",
        )
        for (level, geography_id), names in sorted(_geography_names(rows).items())
        if len(names) > 1
    )
    return errors


def _geography_names(rows: list[dict[str, Any]]) -> dict[tuple[str, str], set[str]]:
    """Return every name one source gives each area it publishes facts for."""
    found: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        geography = row.get("geography") or {}
        name = str(geography.get("name") or "").strip()
        if not name:
            continue
        area = (str(geography.get("level") or ""), str(geography.get("id") or ""))
        found.setdefault(area, set()).add(name)
    return found


def _spans_two_sources(labels: dict[str, list[str]]) -> bool:
    """Whether the disagreement is between packages rather than inside one.

    One package saying two things about one value or one area is its own
    package-level issue; repeating it here would report the same drift twice.
    """
    return len({source for sources in labels.values() for source in sources}) > 1


def _value_labels(rows: list[dict[str, Any]]) -> dict[tuple[str, str], set[str]]:
    """Return every label one source gives each dimension value.

    A value that is the fact's own geography is left out: publishers naming an
    area two ways is the geography-name warning's business, and reporting it
    again here would say the same thing in a second voice.
    """
    found: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        geography_id = str((row.get("geography") or {}).get("id") or "").casefold()
        pairs: list[tuple[str, str, Any]] = [
            (str(dimension_id), str(value_id), label)
            for dimension_id, value_labels in (
                row.get("dimension_value_labels") or {}
            ).items()
            for value_id, label in value_labels.items()
        ]
        layout = row.get("layout") or {}
        groupby = str(layout.get("groupby_dimension") or "")
        groupby_value = layout.get("groupby_value_id")
        if groupby and groupby_value is not None:
            pairs.append(
                (groupby, str(groupby_value), layout.get("groupby_value_label"))
            )
        for dimension_id, value_id, label in pairs:
            text = str(label or "").strip()
            if not text or value_id.casefold() == geography_id:
                continue
            found.setdefault((dimension_id, value_id), set()).add(text)
    return found


def _cross_package_value_label_errors(
    labels_by_value: dict[tuple[str, str], dict[str, list[str]]],
) -> list[BuildBundleIssue]:
    """Refuse a dimension value two packages label differently (chronicle#376).

    Microcosm copies each fact's labels into every target it compiles, so a
    release built from both packages would label one value two ways, and a
    consumer that groups targets by value cannot show it as one (the IRS
    filing-season week-47 table labelled adjusted gross income ``under_1`` "No
    adjusted gross income and deficit" where every other IRS SOI package writes
    "No adjusted gross income"). Every fact takes the label Chronicle's
    register gives a value it lists, so this finds values the register does not
    list yet. There are no accepted exceptions: two packages emit the value,
    so the one remedy is a register entry, and the message says how to choose
    its label (or names the register's label, for rows built before it).
    """
    return [
        BuildBundleIssue(
            code="conflicting_value_label_across_packages",
            message=(
                f"Packages label {dimension_id!r} value {value_id!r} "
                "differently: "
                + "; ".join(
                    f"{label!r} in {sorted(sources)}"
                    for label, sources in sorted(labels.items())
                )
                + f". {cross_package_value_label_remedy(dimension_id, value_id)}"
            ),
            key=f"{dimension_id}={value_id}",
        )
        for (dimension_id, value_id), labels in sorted(labels_by_value.items())
        if len(labels) > 1 and _spans_two_sources(labels)
    ]


def _cross_package_geography_name_warnings(
    names_by_area: dict[tuple[str, str], dict[str, list[str]]],
) -> list[BuildBundleIssue]:
    """Report an area two packages still name differently (chronicle#266).

    Chronicle's register answers with one name per identifier where it carries
    one, so for those areas this cannot fire: the export names them from the
    register and keeps each publisher's own text as ``geography.publisher_name``
    (chronicle#281). What is left is the areas the register has yet to reach -
    the IRS truncating county names to twenty characters, a publisher naming an
    identifier no ONS lookup Chronicle pins states - so the warning has become
    the register's coverage report. A Microcosm target that selects facts from
    two such packages for one area still sees both names and refuses them,
    which is why the bundle says where that can happen rather than choosing a
    spelling on the publishers' behalf.
    """
    return [
        BuildBundleIssue(
            code="conflicting_geography_name_across_packages",
            message=(
                f"Packages name geography {geography_id!r} at level {level!r} "
                "differently: "
                + "; ".join(
                    f"{name!r} in {sorted(sources)}"
                    for name, sources in sorted(names.items())
                )
                + "."
            ),
            key=f"{level}:{geography_id}",
        )
        for (level, geography_id), names in sorted(names_by_area.items())
        if len(names) > 1 and _spans_two_sources(names)
    ]


def _cross_package_dimension_label_errors(
    labels_by_dimension: dict[str, dict[str, list[str]]],
) -> list[BuildBundleIssue]:
    """Require one label per dimension id across packages (chronicle#265).

    A consumer target can select facts from several packages that share a
    dimension id, such as ``geography``, and must see one name for it. The
    bundle is one artifact, so the requirement spans every package in it.
    """
    return [
        BuildBundleIssue(
            code="conflicting_dimension_label_across_packages",
            message=(
                f"Packages label dimension {dimension_id!r} differently: "
                + "; ".join(
                    f"{label!r} in {sorted(sources)}"
                    for label, sources in sorted(labels.items())
                )
                + "."
            ),
            key=dimension_id,
        )
        for dimension_id, labels in sorted(labels_by_dimension.items())
        if len(labels) > 1
    ]


def build_bundle_coverage(
    rows: list[dict[str, Any]],
    *,
    aggregate_duplicates: list[dict[str, Any]] | None = None,
    semantic_duplicates: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build source/concept/geography coverage diagnostics for consumer rows."""
    coverage = _BundleCoverage()
    coverage.add(rows)
    return coverage.report(
        aggregate_duplicates=aggregate_duplicates,
        semantic_duplicates=semantic_duplicates,
    )


def _resolve_bundle_sources(
    requested_sources: tuple[str, ...],
    *,
    year: int,
    explicit: bool,
) -> tuple[list[str], list[SkippedSourceReport]]:
    build_sources: list[str] = []
    skipped_sources: list[SkippedSourceReport] = []
    for source in requested_sources:
        report = validate_source_package(source, year=year)
        if report.valid or explicit or not _source_unavailable_for_year(report, year):
            build_sources.append(source)
            continue
        restamp = any(
            error.code == ARTIFACT_YEAR_RESTAMP_CODE for error in report.errors
        )
        skipped_sources.append(
            SkippedSourceReport(
                source=source,
                reason=(
                    "source package pins another year's artifact and would only "
                    f"relabel it as {year} ({ARTIFACT_YEAR_RESTAMP_CODE})"
                    if restamp
                    else "source package is not available for requested year"
                ),
                validation=report.to_dict(),
            )
        )
    return build_sources, skipped_sources


def _source_unavailable_for_year(report: Any, year: int) -> bool:
    """Whether every validation error says the package has no data for ``year``.

    That is either no artifact or column for the year, or a pinned artifact that
    the year would only relabel (``artifact_year_restamp``): the package holds
    no facts for the requested year either way.
    """
    unavailable_messages = {repr(str(year)), f"No source artifact for year {year}"}
    unavailable_codes = {
        "record_set_compile_failed",
        "source_artifact_unavailable",
    }
    return bool(report.errors) and all(
        error.code == ARTIFACT_YEAR_RESTAMP_CODE
        or (error.code in unavailable_codes and error.message in unavailable_messages)
        for error in report.errors
    )


def _bundle_source_report(
    source: str,
    suite_report: BuildSuiteReport,
) -> BundleSourceReport:
    payload = suite_report.to_dict()
    return BundleSourceReport(
        source=source,
        suite_source=suite_report.source,
        output_dir=suite_report.output_dir,
        valid=suite_report.valid,
        counts=payload["counts"],
        outputs=suite_report.outputs,
    )


class _BundleCoverage:
    """Coverage diagnostics added up one package's rows at a time.

    It keeps counts, each identity's distinct values and, for each fact key,
    where its first row came from, never the rows themselves, so build_bundle
    can free a package's rows once they are added.
    """

    def __init__(self) -> None:
        self.fact_count = 0
        self.count_keys: dict[str, Callable[[dict[str, Any]], str | None]] = {
            "by_source": _source_name,
            "by_source_table": _source_table_key,
            "by_period": _period_key,
            "by_geography": _geography_key,
            "by_entity": _entity_key,
            "by_observed_measure": _observed_measure_key,
            "by_observed_concept": _observed_concept_key,
            "by_canonical_concept": _canonical_concept_key,
        }
        self.counts: dict[str, dict[str, int]] = {name: {} for name in self.count_keys}
        self.fact_keys = {
            key: _FactKeyIndex(key)
            for key in ("aggregate_fact_key", "semantic_fact_key")
        }
        self.identities: dict[str, set[Any]] = {
            key: set()
            for key in (
                "source_release_key",
                "source_series_key",
                "observed_measure_key",
                "dimension_set_key",
                "universe_constraint_set_key",
            )
        }
        # One string per source table, however many rows name it.
        self.source_tables: dict[str | None, str | None] = {}

    def add(self, rows: Iterable[dict[str, Any]]) -> None:
        for row in rows:
            self.fact_count += 1
            for name, key_fn in self.count_keys.items():
                key = key_fn(row)
                if key is not None:
                    counts = self.counts[name]
                    counts[key] = counts.get(key, 0) + 1
            for key, values in self.identities.items():
                if key in row:
                    values.add(_canonical_key(row[key], key))
            source_table = _source_table_key(row)
            origin = (
                self.source_tables.setdefault(source_table, source_table),
                row.get("legacy_fact_key") or None,
            )
            for index in self.fact_keys.values():
                index.add(row, origin)

    def duplicates(self, key: str) -> list[dict[str, Any]]:
        return self.fact_keys[key].duplicates()

    def report(
        self,
        *,
        aggregate_duplicates: list[dict[str, Any]] | None = None,
        semantic_duplicates: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if aggregate_duplicates is None:
            aggregate_duplicates = self.duplicates("aggregate_fact_key")
        if semantic_duplicates is None:
            semantic_duplicates = self.duplicates("semantic_fact_key")
        return {
            "schema_version": BUNDLE_COVERAGE_SCHEMA_VERSION,
            "fact_count": self.fact_count,
            "counts": {
                name: dict(sorted(counts.items()))
                for name, counts in self.counts.items()
            },
            "unique_counts": {
                **{key: len(index.first) for key, index in self.fact_keys.items()},
                **{key: len(values) for key, values in self.identities.items()},
            },
            "duplicates": {
                "aggregate_fact_keys": aggregate_duplicates,
                "semantic_fact_keys": semantic_duplicates,
            },
        }


@dataclass(slots=True)
class _RepeatedFactKey:
    count: int
    source_tables: set[str | None]
    legacy_fact_keys: set[Any]


class _FactKeyIndex:
    """Each distinct value of one fact key, and where the repeated ones come from.

    A key keeps its first row's source table and legacy fact key; only keys
    seen again collect the rest, so duplicates are reported without any row.
    """

    def __init__(self, key: str) -> None:
        self.key = key
        self.first: dict[Any, tuple[str | None, Any]] = {}
        self.repeated: dict[Any, _RepeatedFactKey] = {}
        self.missing = False

    def add(self, row: dict[str, Any], origin: tuple[str | None, Any]) -> None:
        if self.key not in row:
            self.missing = True
            return
        value = _canonical_key(row[self.key], self.key)
        first = self.first.get(value)
        if first is None:
            self.first[value] = origin
            return
        repeated = self.repeated.get(value)
        if repeated is None:
            repeated = self.repeated[value] = _RepeatedFactKey(
                count=1,
                source_tables={first[0]},
                legacy_fact_keys=set() if first[1] is None else {first[1]},
            )
        repeated.count += 1
        repeated.source_tables.add(origin[0])
        if origin[1] is not None:
            repeated.legacy_fact_keys.add(origin[1])

    def duplicates(self) -> list[dict[str, Any]]:
        if self.missing:
            # A row without the key fails here, as it did when every row was
            # grouped by it.
            raise KeyError(self.key)
        return [
            {
                "key": value,
                "count": repeated.count,
                "sources": sorted(repeated.source_tables),
                "legacy_fact_keys": sorted(
                    {
                        _canonical_key(legacy_key, "legacy_fact_key")
                        for legacy_key in repeated.legacy_fact_keys
                    },
                    key=_identity_sort_key,
                ),
            }
            for value, repeated in sorted(
                self.repeated.items(),
                key=lambda item: _identity_sort_key(item[0]),
            )
        ]


def _canonical_key(value: Any, field_name: str) -> Any:
    """Return a stable identity for either accepted naming epoch."""

    domain_name = _KEY_DOMAINS.get(field_name)
    if domain_name is None or not isinstance(value, str):
        return value
    return canonicalize_key(domain_name, value)


def _identity_sort_key(value: Any) -> tuple[int, str]:
    """Sort identity scalars deterministically without comparing their types."""

    if isinstance(value, str):
        return (0, value)
    return (1, f"{type(value).__name__}:{value!r}")


def _source_name(row: dict[str, Any]) -> str | None:
    return row.get("source", {}).get("source_name")


def _source_table_key(row: dict[str, Any]) -> str | None:
    source = row.get("source", {})
    source_name = source.get("source_name")
    source_table = source.get("source_table")
    if not source_name or not source_table:
        return source_name or source_table
    return f"{source_name}:{source_table}"


def _period_key(row: dict[str, Any]) -> str | None:
    period = row.get("period", {})
    period_type = period.get("type")
    period_value = period.get("value")
    if period_type is None or period_value is None:
        return None
    return f"{period_type}:{period_value}"


def _geography_key(row: dict[str, Any]) -> str | None:
    geography = row.get("geography", {})
    level = geography.get("level")
    geography_id = geography.get("id")
    if level is None or geography_id is None:
        return None
    return f"{level}:{geography_id}"


def _entity_key(row: dict[str, Any]) -> str | None:
    return row.get("entity", {}).get("name")


def _observed_measure_key(row: dict[str, Any]) -> str | None:
    measure = row.get("observed_measure", {})
    source_name = measure.get("source_name")
    source_measure_id = measure.get("source_measure_id")
    if not source_name or not source_measure_id:
        return source_measure_id or source_name
    return f"{source_name}:{source_measure_id}"


def _observed_concept_key(row: dict[str, Any]) -> str | None:
    return row.get("observed_measure", {}).get("source_concept")


def _canonical_concept_key(row: dict[str, Any]) -> str | None:
    return row.get("concept_alignment", {}).get("canonical_concept")


def _prune_suite_intermediates(suite_dir: Path) -> list[dict[str, Any]]:
    """Delete a suite's intermediate files and return each one's name and size."""
    pruned: list[dict[str, Any]] = []
    for name in SUITE_INTERMEDIATE_FILES:
        path = suite_dir / name
        if not path.is_file():
            continue
        size = path.stat().st_size
        path.unlink()
        pruned.append({"name": name, "bytes": size})
    return pruned


def _safe_source_dir_name(source: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", source).strip("-")
    return safe or "source"


def _prepare_output_dir(output_path: Path, *, replace: bool) -> None:
    if output_path.exists() and any(output_path.iterdir()):
        if not replace:
            raise FileExistsError(
                f"Build bundle output directory is not empty: {output_path}"
            )
        if output_path.resolve() in {Path("/").resolve(), Path.home().resolve()}:
            raise ValueError(
                f"Refusing to replace unsafe output directory: {output_path}"
            )
        shutil.rmtree(output_path)
    output_path.mkdir(parents=True, exist_ok=True)


def _load_jsonl(
    path: Path,
    *,
    shared_metadata: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            line = line.rstrip("\n")
            if not line:
                continue
            row = json.loads(line)
            # Bundle assembly historically consumes suite output without applying
            # the stricter consumer-artifact schema. Keep that boundary intact,
            # while still rejecting identifiers outside the two accepted epochs.
            validate_consumer_fact_row_epochs(row, line_number, path)
            if shared_metadata is not None:
                # These blocks are read-only during assembly. Pool exact JSON
                # representations, leaving values, identities and lineage per row.
                for field in (
                    "aggregation",
                    "dimension_labels",
                    "dimension_value_labels",
                    "dimensions",
                    "source",
                    "observed_measure",
                    "geography",
                    "entity",
                    "period",
                    "period_coverage",
                    "universe_constraints",
                ):
                    value = row.get(field)
                    if isinstance(value, dict):
                        key = (field, json.dumps(value, sort_keys=True))
                        row[field] = shared_metadata.setdefault(key, value)
            rows.append(row)
    return rows


def _append_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    with path.open("a", encoding="utf-8") as file:
        for row in rows:
            file.write(json.dumps(row, sort_keys=True))
            file.write("\n")


def _write_report(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
