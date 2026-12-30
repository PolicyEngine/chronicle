"""Declarative source-package loading for Chronicle build suites."""

from __future__ import annotations

import hashlib
import os
from dataclasses import asdict, dataclass, field, replace
from importlib.resources import files
from io import BytesIO
from pathlib import Path
import re
import time
from collections.abc import Iterator, Mapping, Sequence
from typing import Any
from urllib.parse import unquote, urlparse
from zipfile import ZipFile

import httpx

from chronicle.core import (
    ALLOWED_AGGREGATIONS,
    ALLOWED_ASSERTIONS,
    ALLOWED_PROVENANCE_CLASSES,
    DEFAULT_ASSERTION,
    Aggregation,
    AggregateConstraint,
    EntityDimension,
    GeographyDimension,
    Measure,
    PeriodCoverage,
    PeriodDimension,
    SourceProvenance,
    AggregateFact,
    build_label,
)
from chronicle.dimension_labels import (
    REGISTER_DISPLAY_PATH,
    canonical_value_label,
    declared_value_label_issues,
    dimension_value_id,
    in_package_value_label_remedy,
    label_facts,
    unused_label_declarations,
)
from chronicle.epoch import SCHEMA_IDS, schema_id
from chronicle.sources.cells import (
    SourceArtifactMetadata,
    SourceCell,
    source_cells_from_delimited_text,
    source_cells_from_html_tables_and_text,
    source_cells_from_ods,
    source_cells_from_pdf_text_numbers,
    source_cells_from_xls,
    source_cells_from_xlsx,
)
from chronicle.sources.rows import (
    SourceRow,
    source_cells_from_source_rows,
    source_rows_from_census_acs_s0101_age_json,
    source_rows_from_census_acs_s1501_attainment_json,
    source_rows_from_census_acs_s2201_snap_json,
    source_rows_from_census_b01001_female_age_json,
    source_rows_from_cdc_vsrr_live_births_json,
    source_rows_from_json_table,
    source_rows_from_statxplore_table,
    source_rows_from_ons_census_observations_json,
    source_rows_from_ees_permalink_table_html,
    source_rows_from_json_stat_2,
    source_rows_from_kff_state_indicator_gdocs_html,
    source_rows_from_ons_timeseries_json,
    source_rows_from_delimited_text,
    source_rows_from_xlsx_table,
    statxplore_field_labels,
    ons_census_observation_labels,
)
from chronicle.sources.specs import (
    SourceRecord,
    SourceRecordSetMeasure,
    SourceRecordSetRangeLabelGuard,
    SourceRecordSetRow,
    SourceRecordSetRowGuard,
    SourceRecordSetSpec,
    SourceRecordSpec,
    build_cells_by_sheet_address,
    compile_source_record_set_specs,
    resolve_source_record,
    source_regions_from_record_set_spec,
)
from chronicle.yaml_io import safe_load as safe_load_yaml

SOURCE_PACKAGE_RESOURCE_PACKAGE = "packages"
SOURCE_PACKAGE_SCHEMA_VERSION = schema_id("source_package")
SOURCE_PACKAGE_ALIASES = {
    "stats-nz-census-2023-weekly-rent": Path("stats_nz/census_2023_weekly_rent"),
    "stats-nz-census-2023-weekly-rent-rc-01": Path(
        "stats_nz/census_2023_weekly_rent/rc_01"
    ),
    "stats-nz-census-2023-weekly-rent-rc-02": Path(
        "stats_nz/census_2023_weekly_rent/rc_02"
    ),
    "stats-nz-census-2023-weekly-rent-rc-03": Path(
        "stats_nz/census_2023_weekly_rent/rc_03"
    ),
    "stats-nz-census-2023-weekly-rent-rc-04": Path(
        "stats_nz/census_2023_weekly_rent/rc_04"
    ),
    "stats-nz-census-2023-weekly-rent-rc-05": Path(
        "stats_nz/census_2023_weekly_rent/rc_05"
    ),
    "stats-nz-census-2023-weekly-rent-rc-06": Path(
        "stats_nz/census_2023_weekly_rent/rc_06"
    ),
    "stats-nz-census-2023-weekly-rent-rc-07": Path(
        "stats_nz/census_2023_weekly_rent/rc_07"
    ),
    "stats-nz-census-2023-weekly-rent-rc-08": Path(
        "stats_nz/census_2023_weekly_rent/rc_08"
    ),
    "stats-nz-census-2023-weekly-rent-rc-09": Path(
        "stats_nz/census_2023_weekly_rent/rc_09"
    ),
    "stats-nz-census-2023-weekly-rent-rc-12": Path(
        "stats_nz/census_2023_weekly_rent/rc_12"
    ),
    "stats-nz-census-2023-weekly-rent-rc-13": Path(
        "stats_nz/census_2023_weekly_rent/rc_13"
    ),
    "stats-nz-census-2023-weekly-rent-rc-14": Path(
        "stats_nz/census_2023_weekly_rent/rc_14"
    ),
    "stats-nz-census-2023-weekly-rent-rc-15": Path(
        "stats_nz/census_2023_weekly_rent/rc_15"
    ),
    "stats-nz-census-2023-weekly-rent-rc-16": Path(
        "stats_nz/census_2023_weekly_rent/rc_16"
    ),
    "stats-nz-census-2023-weekly-rent-rc-17": Path(
        "stats_nz/census_2023_weekly_rent/rc_17"
    ),
    "stats-nz-census-2023-weekly-rent-rc-18": Path(
        "stats_nz/census_2023_weekly_rent/rc_18"
    ),
    "stats-nz-census-2023-weekly-rent-rc-99": Path(
        "stats_nz/census_2023_weekly_rent/rc_99"
    ),
    "stats-nz-household-net-worth-2024": Path("stats_nz/household_net_worth_2024"),
    "stats-nz-census-2023-family-type": Path("stats_nz/census_2023_family_type"),
    "stats-nz-census-2023-family-type-rc-01": Path(
        "stats_nz/census_2023_family_type/rc_01"
    ),
    "stats-nz-census-2023-family-type-rc-02": Path(
        "stats_nz/census_2023_family_type/rc_02"
    ),
    "stats-nz-census-2023-family-type-rc-03": Path(
        "stats_nz/census_2023_family_type/rc_03"
    ),
    "stats-nz-census-2023-family-type-rc-04": Path(
        "stats_nz/census_2023_family_type/rc_04"
    ),
    "stats-nz-census-2023-family-type-rc-05": Path(
        "stats_nz/census_2023_family_type/rc_05"
    ),
    "stats-nz-census-2023-family-type-rc-06": Path(
        "stats_nz/census_2023_family_type/rc_06"
    ),
    "stats-nz-census-2023-family-type-rc-07": Path(
        "stats_nz/census_2023_family_type/rc_07"
    ),
    "stats-nz-census-2023-family-type-rc-08": Path(
        "stats_nz/census_2023_family_type/rc_08"
    ),
    "stats-nz-census-2023-family-type-rc-09": Path(
        "stats_nz/census_2023_family_type/rc_09"
    ),
    "stats-nz-census-2023-family-type-rc-12": Path(
        "stats_nz/census_2023_family_type/rc_12"
    ),
    "stats-nz-census-2023-family-type-rc-13": Path(
        "stats_nz/census_2023_family_type/rc_13"
    ),
    "stats-nz-census-2023-family-type-rc-14": Path(
        "stats_nz/census_2023_family_type/rc_14"
    ),
    "stats-nz-census-2023-family-type-rc-15": Path(
        "stats_nz/census_2023_family_type/rc_15"
    ),
    "stats-nz-census-2023-family-type-rc-16": Path(
        "stats_nz/census_2023_family_type/rc_16"
    ),
    "stats-nz-census-2023-family-type-rc-17": Path(
        "stats_nz/census_2023_family_type/rc_17"
    ),
    "stats-nz-census-2023-family-type-rc-18": Path(
        "stats_nz/census_2023_family_type/rc_18"
    ),
    "stats-nz-census-2023-family-type-rc-99": Path(
        "stats_nz/census_2023_family_type/rc_99"
    ),
    "stats-nz-census-2023-households-by-region": Path(
        "stats_nz/census_2023_households_by_region"
    ),
    "stats-nz-census-2023-households-by-region-rc-01": Path(
        "stats_nz/census_2023_households_by_region/rc_01"
    ),
    "stats-nz-census-2023-households-by-region-rc-02": Path(
        "stats_nz/census_2023_households_by_region/rc_02"
    ),
    "stats-nz-census-2023-households-by-region-rc-03": Path(
        "stats_nz/census_2023_households_by_region/rc_03"
    ),
    "stats-nz-census-2023-households-by-region-rc-04": Path(
        "stats_nz/census_2023_households_by_region/rc_04"
    ),
    "stats-nz-census-2023-households-by-region-rc-05": Path(
        "stats_nz/census_2023_households_by_region/rc_05"
    ),
    "stats-nz-census-2023-households-by-region-rc-06": Path(
        "stats_nz/census_2023_households_by_region/rc_06"
    ),
    "stats-nz-census-2023-households-by-region-rc-07": Path(
        "stats_nz/census_2023_households_by_region/rc_07"
    ),
    "stats-nz-census-2023-households-by-region-rc-08": Path(
        "stats_nz/census_2023_households_by_region/rc_08"
    ),
    "stats-nz-census-2023-households-by-region-rc-09": Path(
        "stats_nz/census_2023_households_by_region/rc_09"
    ),
    "stats-nz-census-2023-households-by-region-rc-12": Path(
        "stats_nz/census_2023_households_by_region/rc_12"
    ),
    "stats-nz-census-2023-households-by-region-rc-13": Path(
        "stats_nz/census_2023_households_by_region/rc_13"
    ),
    "stats-nz-census-2023-households-by-region-rc-14": Path(
        "stats_nz/census_2023_households_by_region/rc_14"
    ),
    "stats-nz-census-2023-households-by-region-rc-15": Path(
        "stats_nz/census_2023_households_by_region/rc_15"
    ),
    "stats-nz-census-2023-households-by-region-rc-16": Path(
        "stats_nz/census_2023_households_by_region/rc_16"
    ),
    "stats-nz-census-2023-households-by-region-rc-17": Path(
        "stats_nz/census_2023_households_by_region/rc_17"
    ),
    "stats-nz-census-2023-households-by-region-rc-18": Path(
        "stats_nz/census_2023_households_by_region/rc_18"
    ),
    "stats-nz-census-2023-households-by-region-rc-99": Path(
        "stats_nz/census_2023_households_by_region/rc_99"
    ),
    "stats-nz-qes-average-weekly-earnings-june-2025": Path(
        "stats_nz/qes_average_weekly_earnings_june_2025"
    ),
    "stats-nz-qes-average-weekly-earnings-june-2026": Path(
        "stats_nz/qes_average_weekly_earnings_june_2026"
    ),
    "stats-nz-qes-average-weekly-earnings-september-2026": Path(
        "stats_nz/qes_average_weekly_earnings_september_2026"
    ),
    "stats-nz-subnational-population-estimates-2025": Path(
        "stats_nz/subnational_population_estimates_2025"
    ),
    "stats-nz-subnational-population-ta-2025": Path(
        "stats_nz/subnational_population_ta_2025"
    ),
    "ons-mye-2025-uk": Path("ons/mye_2025_uk"),
    "ons-mye-2024-uk-revised-2026": Path("ons/mye_2024_uk_revised_2026"),
    "slc-student-loan-repayments-england-2026": Path(
        "slc/student_loan_repayments_england_2026"
    ),
    "slc-student-support-england-2025-provisional-2025-26": Path(
        "slc/student_support_england_2025_provisional_2025_26"
    ),
    "ons-public-sector-employment-june-2026": Path(
        "ons/public_sector_employment_june_2026"
    ),
    "ons-national-balance-sheet-land-preliminary-2026": Path(
        "ons/national_balance_sheet_land_preliminary_2026"
    ),
    "dfi-ni-public-transport-statistics-2025-26": Path(
        "dfi_ni/public_transport_statistics_2025_26"
    ),
    "isc-annual-census-2025": Path("isc/annual_census_2025"),
    "isc-annual-census-2026": Path("isc/annual_census_2026"),
    "welshgov-dwelling-stock-by-tenure-2025": Path(
        "welshgov/dwelling_stock_by_tenure_2025"
    ),
    "scotgov-dwelling-stock-by-tenure-2024": Path(
        "scotgov/dwelling_stock_by_tenure_2024"
    ),
    "ons-household-totals-country-region-2015-2025": Path(
        "ons/household_totals_country_region_2015_2025"
    ),
    "nrs-mye-2025-council-area": Path("nrs/mye_2025_council_area"),
    "nrs-pcon24-population-by-age-2024-revised-2026": Path(
        "nrs/pcon24_population_by_age_2024_revised_2026"
    ),
    "nisra-mye-2025-lgd-single-year-age": Path("nisra/mye_2025_lgd_single_year_age"),
    "nisra-census2021-ct0105-communal-residents-lgd": Path(
        "nisra/census2021_ct0105_communal_residents_lgd"
    ),
    "nisra-census2021-ms-f04-communal-residents-ward": Path(
        "nisra/census2021_ms_f04_communal_residents_ward"
    ),
    "nrs-census2022-uv101a-ukpc24": Path("nrs/census2022_uv101a_ukpc24"),
    "nrs-census2022-uv101a-council-area": Path("nrs/census2022_uv101a_council_area"),
    "ons-census2021-rm120-pcon24-residence1-sex0": Path(
        "ons/census2021_rm120_pcon24_residence1_sex0"
    ),
    "ons-census2021-rm120-pcon24-residence1-sex1": Path(
        "ons/census2021_rm120_pcon24_residence1_sex1"
    ),
    "ons-census2021-rm120-pcon24-residence1-sex2": Path(
        "ons/census2021_rm120_pcon24_residence1_sex2"
    ),
    "ons-census2021-rm120-pcon24-residence2-sex0": Path(
        "ons/census2021_rm120_pcon24_residence2_sex0"
    ),
    "ons-census2021-rm120-pcon24-residence2-sex1": Path(
        "ons/census2021_rm120_pcon24_residence2_sex1"
    ),
    "ons-census2021-rm120-pcon24-residence2-sex2": Path(
        "ons/census2021_rm120_pcon24_residence2_sex2"
    ),
    "ons-census2021-rm120-lad-residence1-sex0": Path(
        "ons/census2021_rm120_lad_residence1_sex0"
    ),
    "ons-census2021-rm120-lad-residence1-sex1": Path(
        "ons/census2021_rm120_lad_residence1_sex1"
    ),
    "ons-census2021-rm120-lad-residence1-sex2": Path(
        "ons/census2021_rm120_lad_residence1_sex2"
    ),
    "ons-census2021-rm120-lad-residence2-sex0": Path(
        "ons/census2021_rm120_lad_residence2_sex0"
    ),
    "ons-census2021-rm120-lad-residence2-sex1": Path(
        "ons/census2021_rm120_lad_residence2_sex1"
    ),
    "ons-census2021-rm120-lad-residence2-sex2": Path(
        "ons/census2021_rm120_lad_residence2_sex2"
    ),
    # chronicle#339: the area series with Payment Indicator replace the all-claims
    # extracts of 7 October 2026.
    "dwp-uc-households-by-constituency-payment-indicator-january-2025-may-2026": Path(
        "dwp/uc_households_by_constituency_payment_indicator_january_2025_may_2026"
    ),
    "dwp-uc-households-by-constituency-children-payment-indicator-january-2025-may-2026": Path(
        "dwp/uc_households_by_constituency_children_payment_indicator_january_2025_may_2026"
    ),
    "dwp-uc-households-by-local-authority-payment-indicator-january-2025-may-2026": Path(
        "dwp/uc_households_by_local_authority_payment_indicator_january_2025_may_2026"
    ),
    "welshgov-household-estimates-mid2024": Path(
        "welshgov/household_estimates_mid2024"
    ),
    "welshgov-household-projections-2022-based": Path(
        "welshgov/household_projections_2022_based"
    ),
    "nrs-households-dwellings-2025": Path("nrs/households_dwellings_2025"),
    "nrs-households-data-zone-2025": Path("nrs/households_data_zone_2025"),
    "nrs-dwellings-data-zone-2025": Path("nrs/dwellings_data_zone_2025"),
    "ons-household-projections-2022-based": Path(
        "ons/household_projections_2022_based"
    ),
    "lps-housing-stock-lgd-2026": Path("lps/housing_stock_lgd_2026"),
    "ons-pipr-rents-by-area-august-2026": Path("ons/pipr_rents_by_area_august_2026"),
    "scotgov-private-sector-rents-2025": Path("scotgov/private_sector_rents_2025"),
    "ons-lad-population-by-age-2025": Path("ons/lad_population_by_age_2025"),
    "bea-nipa-personal-income-components": Path("bea/nipa_personal_income_components"),
    "bea-nipa-personal-income-disposition": Path(
        "bea/nipa_personal_income_disposition"
    ),
    "bea-nipa-pension-contributions": Path("bea/nipa_pension_contributions"),
    "bea-nipa-private-group-health-insurance": Path(
        "bea/nipa_private_group_health_insurance"
    ),
    "bea-nipa-total-wages-salaries": Path("bea/nipa_total_wages_salaries"),
    "bea-regional-state-personal-income-components-2024": Path(
        "bea/regional_personal_income_state"
    ),
    "hmrc-spi-income-bands-2023-24": Path("hmrc/spi_income_bands_2023_24"),
    "hmrc-spi-income-by-region-2023-24": Path("hmrc/spi_income_by_region_2023_24"),
    "hmrc-income-tax-liabilities-july-2026": Path(
        "hmrc/income_tax_liabilities_july_2026"
    ),
    "hmrc-property-rental-income-2026": Path("hmrc/property_rental_income_2026"),
    "dwp-benefit-expenditure-caseload-spring-2026": Path(
        "dwp/benefit_expenditure_caseload_spring_2026"
    ),
    "dwp-esa-caseload-payment-type-phase-may-2018-march-2026": Path(
        "dwp/esa_caseload_payment_type_phase_may_2018_march_2026"
    ),
    # chronicle#302: UK pension facts (State Pension, Pension Credit, NI, workplace
    # pensions, salary sacrifice, Winter Fuel Payment).
    "dfc-ni-pension-credit-statistics-may-2026": Path(
        "dfc_ni/pension_credit_statistics_may_2026"
    ),
    "dfc-ni-state-pension-statistics-may-2026": Path(
        "dfc_ni/state_pension_statistics_may_2026"
    ),
    "dwp-attendance-allowance-entitled-country-award-age-gender-february-2023-march-2026": Path(
        "dwp/attendance_allowance_entitled_country_award_age_gender_february_2023_march_2026"
    ),
    "dwp-pension-credit-amount-band-type-february-2023-march-2026": Path(
        "dwp/pension_credit_amount_band_type_february_2023_march_2026"
    ),
    "dwp-pension-credit-gender-type-february-2023-march-2026": Path(
        "dwp/pension_credit_gender_type_february_2023_march_2026"
    ),
    "dwp-pension-credit-region-type-partner-age-february-2023-march-2026": Path(
        "dwp/pension_credit_region_type_partner_age_february_2023_march_2026"
    ),
    "dwp-pension-credit-type-partner-age-february-2023-march-2026": Path(
        "dwp/pension_credit_type_partner_age_february_2023_march_2026"
    ),
    "dwp-state-pension-age-gender-type-february-2023-march-2026": Path(
        "dwp/state_pension_age_gender_type_february_2023_march_2026"
    ),
    "dwp-state-pension-amount-band-type-february-2023-march-2026": Path(
        "dwp/state_pension_amount_band_type_february_2023_march_2026"
    ),
    "dwp-state-pension-category-protected-payment-february-2023-march-2026": Path(
        "dwp/state_pension_category_protected_payment_february_2023_march_2026"
    ),
    "dwp-state-pension-region-type-gender-february-2023-march-2026": Path(
        "dwp/state_pension_region_type_gender_february_2023_march_2026"
    ),
    "dwp-winter-fuel-payment-recipients-winter-2023-24": Path(
        "dwp/winter_fuel_payment_recipients_winter_2023_24"
    ),
    "dwp-winter-fuel-payment-recipients-winters-2024-25-2025-26": Path(
        "dwp/winter_fuel_payment_recipients_winters_2024_25_2025_26"
    ),
    "dwp-winter-fuel-payment-statistics-winter-2023-24": Path(
        "dwp/winter_fuel_payment_statistics_winter_2023_24"
    ),
    "dwp-winter-fuel-payment-statistics-winter-2024-25": Path(
        "dwp/winter_fuel_payment_statistics_winter_2024_25"
    ),
    "dwp-winter-fuel-payment-statistics-winter-2025-26": Path(
        "dwp/winter_fuel_payment_statistics_winter_2025_26"
    ),
    "dwp-workplace-pension-savings-trends-2009-to-2025": Path(
        "dwp/workplace_pension_savings_trends_2009_to_2025"
    ),
    "hmrc-pension-contribution-relief-2023-24": Path(
        "hmrc/pension_contribution_relief_2023_24"
    ),
    "hmrc-winter-fuel-payment-charge-2025": Path(
        "hmrc/winter_fuel_payment_charge_2025"
    ),
    "obr-salary-sacrifice-costing-february-2026": Path(
        "obr/salary_sacrifice_costing_february_2026"
    ),
    "ons-ashe-employee-contribution-bands-by-age-2024-full-pay": Path(
        "ons/ashe_employee_contribution_bands_by_age_2024_full_pay"
    ),
    "ons-ashe-employee-contribution-bands-by-age-2024-qualifying-earnings": Path(
        "ons/ashe_employee_contribution_bands_by_age_2024_qualifying_earnings"
    ),
    "ons-ashe-employee-contribution-bands-by-business-size-2024-full-pay": Path(
        "ons/ashe_employee_contribution_bands_by_business_size_2024_full_pay"
    ),
    "ons-ashe-employee-contribution-bands-by-business-size-2024-qualifying-earnings": Path(
        "ons/ashe_employee_contribution_bands_by_business_size_2024_qualifying_earnings"
    ),
    "ons-ashe-employee-contribution-bands-by-industry-2024-full-pay": Path(
        "ons/ashe_employee_contribution_bands_by_industry_2024_full_pay"
    ),
    "ons-ashe-employee-contribution-bands-by-industry-2024-qualifying-earnings": Path(
        "ons/ashe_employee_contribution_bands_by_industry_2024_qualifying_earnings"
    ),
    "ons-ashe-employee-contribution-bands-by-occupation-2024-full-pay": Path(
        "ons/ashe_employee_contribution_bands_by_occupation_2024_full_pay"
    ),
    "ons-ashe-employee-contribution-bands-by-occupation-2024-qualifying-earnings": Path(
        "ons/ashe_employee_contribution_bands_by_occupation_2024_qualifying_earnings"
    ),
    "ons-ashe-employer-contribution-bands-by-age-2024-full-pay": Path(
        "ons/ashe_employer_contribution_bands_by_age_2024_full_pay"
    ),
    "ons-ashe-employer-contribution-bands-by-age-2024-qualifying-earnings": Path(
        "ons/ashe_employer_contribution_bands_by_age_2024_qualifying_earnings"
    ),
    "ons-ashe-employer-contribution-bands-by-business-size-2024-full-pay": Path(
        "ons/ashe_employer_contribution_bands_by_business_size_2024_full_pay"
    ),
    "ons-ashe-employer-contribution-bands-by-business-size-2024-qualifying-earnings": Path(
        "ons/ashe_employer_contribution_bands_by_business_size_2024_qualifying_earnings"
    ),
    "ons-ashe-employer-contribution-bands-by-industry-2024-full-pay": Path(
        "ons/ashe_employer_contribution_bands_by_industry_2024_full_pay"
    ),
    "ons-ashe-employer-contribution-bands-by-industry-2024-qualifying-earnings": Path(
        "ons/ashe_employer_contribution_bands_by_industry_2024_qualifying_earnings"
    ),
    "ons-ashe-employer-contribution-bands-by-occupation-2024-full-pay": Path(
        "ons/ashe_employer_contribution_bands_by_occupation_2024_full_pay"
    ),
    "ons-ashe-employer-contribution-bands-by-occupation-2024-qualifying-earnings": Path(
        "ons/ashe_employer_contribution_bands_by_occupation_2024_qualifying_earnings"
    ),
    "ons-ashe-pension-membership-by-age-earnings-2024": Path(
        "ons/ashe_pension_membership_by_age_earnings_2024"
    ),
    "ons-ashe-pension-membership-by-business-size-earnings-2024": Path(
        "ons/ashe_pension_membership_by_business_size_earnings_2024"
    ),
    "ons-ashe-pension-membership-by-industry-earnings-2024": Path(
        "ons/ashe_pension_membership_by_industry_earnings_2024"
    ),
    "ons-ashe-pension-membership-by-occupation-earnings-2024": Path(
        "ons/ashe_pension_membership_by_occupation_earnings_2024"
    ),
    "ons-employee-workplace-pensions-summary-2024": Path(
        "ons/employee_workplace_pensions_summary_2024"
    ),
    # end chronicle#302
    # chronicle#407 (PolicyEngine/microcosm#1490): APS employment by occupation and
    # ASHE Table 2 earnings by two-digit SOC 2020.
    "ons-aps218-occupation-apr-2024-mar-2025": Path(
        "ons/aps218_occupation_apr_2024_mar_2025"
    ),
    "ons-aps218-occupation-jan-dec-2025": Path("ons/aps218_occupation_jan_dec_2025"),
    "ons-aps218-occupation-apr-2025-mar-2026": Path(
        "ons/aps218_occupation_apr_2025_mar_2026"
    ),
    "ons-ashe-table2-weekly-pay-gross-2024-revised": Path(
        "ons/ashe_table2_weekly_pay_gross_2024_revised"
    ),
    "ons-ashe-table2-weekly-pay-gross-cv-2024-revised": Path(
        "ons/ashe_table2_weekly_pay_gross_cv_2024_revised"
    ),
    "ons-ashe-table2-annual-pay-gross-2024-revised": Path(
        "ons/ashe_table2_annual_pay_gross_2024_revised"
    ),
    "ons-ashe-table2-annual-pay-gross-cv-2024-revised": Path(
        "ons/ashe_table2_annual_pay_gross_cv_2024_revised"
    ),
    "ons-ashe-table2-weekly-pay-gross-2025-revised": Path(
        "ons/ashe_table2_weekly_pay_gross_2025_revised"
    ),
    "ons-ashe-table2-weekly-pay-gross-cv-2025-revised": Path(
        "ons/ashe_table2_weekly_pay_gross_cv_2025_revised"
    ),
    "ons-ashe-table2-annual-pay-gross-2025-revised": Path(
        "ons/ashe_table2_annual_pay_gross_2025_revised"
    ),
    "ons-ashe-table2-annual-pay-gross-cv-2025-revised": Path(
        "ons/ashe_table2_annual_pay_gross_cv_2025_revised"
    ),
    "ons-ashe-table2-weekly-pay-gross-2026-provisional": Path(
        "ons/ashe_table2_weekly_pay_gross_2026_provisional"
    ),
    "ons-ashe-table2-weekly-pay-gross-cv-2026-provisional": Path(
        "ons/ashe_table2_weekly_pay_gross_cv_2026_provisional"
    ),
    "ons-ashe-table2-annual-pay-gross-2026-provisional": Path(
        "ons/ashe_table2_annual_pay_gross_2026_provisional"
    ),
    "ons-ashe-table2-annual-pay-gross-cv-2026-provisional": Path(
        "ons/ashe_table2_annual_pay_gross_cv_2026_provisional"
    ),
    # end chronicle#407
    # chronicle#343: high-value housing facts for the UK local calibration (the
    # Price Paid, UK HPI and NSPL releases are raw-only registrations, not packages).
    "obr-hvcts-costing-april-2026": Path("obr/hvcts_costing_april_2026"),
    "ons-hpssa-pcon24-year-ending-march-2026": Path(
        "ons/hpssa_pcon24_year_ending_march_2026"
    ),
    # end chronicle#343
    # chronicle#357: facts for Microcosm's ports of the policyengine-uk-data wave
    # (microcosm#1095).
    "hmrc-stamp-tax-statistics-2024-25": Path("hmrc/stamp_tax_statistics_2024_25"),
    "dwp-hbai-summary-fye2025": Path("dwp/hbai_summary_fye2025"),
    "dwp-hbai-uncertainty-fye2025": Path("dwp/hbai_uncertainty_fye2025"),
    "dwp-mtuc-households-legacy-benefit-move-status-july-2022-june-2026": Path(
        "dwp/mtuc_households_legacy_benefit_move_status_july_2022_june_2026"
    ),
    # end chronicle#357
    # chronicle#501: home purchase statistics for the three UK tax areas, for
    # Microcosm's property_purchases stage (PolicyEngine/microcosm#2225).
    "hmrc-stamp-tax-statistics-2025-26": Path("hmrc/stamp_tax_statistics_2025_26"),
    "revenue-scotland-annual-lbtt-statistics-2024-25": Path(
        "revenue_scotland/annual_lbtt_statistics_2024_25"
    ),
    "revenue-scotland-lbtt-first-time-buyer-relief-2026-09": Path(
        "revenue_scotland/lbtt_first_time_buyer_relief_2026_09"
    ),
    "revenue-scotland-monthly-lbtt-statistics-2026-11": Path(
        "revenue_scotland/monthly_lbtt_statistics_2026_11"
    ),
    "wra-residential-ltt-by-transaction-value-2018-19-to-2025-26": Path(
        "wra/residential_ltt_by_transaction_value_2018_19_to_2025_26"
    ),
    # end chronicle#501
    # chronicle#356: Northern Ireland and small-area domestic energy, and DfT bus
    # operating revenue by country (the MSOA energy workbooks and the rural-urban
    # lookups are raw-only registrations, not packages).
    "desnz-subnational-electricity-consumption-northern-ireland-2024": Path(
        "desnz/subnational_electricity_consumption_northern_ireland_2024"
    ),
    "desnz-subnational-gas-consumption-northern-ireland-2024": Path(
        "desnz/subnational_gas_consumption_northern_ireland_2024"
    ),
    "desnz-lsoa-domestic-gas-consumption-2024": Path(
        "desnz/lsoa_domestic_gas_consumption_2024"
    ),
    "desnz-lsoa-domestic-electricity-consumption-2024": Path(
        "desnz/lsoa_domestic_electricity_consumption_2024"
    ),
    "dft-bus04i-operating-revenue-2025": Path("dft/bus04i_operating_revenue_2025"),
    # end chronicle#356
    # chronicle#358: census residence type by age, with 90 and over split out
    # where the publisher allows (Scotland publishes nothing above 85 and over).
    "ons-census2021-ur-hh-age101-sex-ctry": Path(
        "ons/census2021_ur_hh_age101_sex_ctry"
    ),
    "ons-census2021-ur-hh-age101-sex-rgn": Path("ons/census2021_ur_hh_age101_sex_rgn"),
    "ons-census2021-ur-hh-age101-persons-ctry": Path(
        "ons/census2021_ur_hh_age101_persons_ctry"
    ),
    "ons-census2021-ur-hh-age101-persons-rgn": Path(
        "ons/census2021_ur_hh_age101_persons_rgn"
    ),
    "ons-census2021-ur-ce-age101-sex-ctry": Path(
        "ons/census2021_ur_ce_age101_sex_ctry"
    ),
    "ons-census2021-ur-ce-age101-sex-rgn": Path("ons/census2021_ur_ce_age101_sex_rgn"),
    "ons-census2021-ur-ce-age101-persons-ctry": Path(
        "ons/census2021_ur_ce_age101_persons_ctry"
    ),
    "ons-census2021-ur-ce-age101-persons-rgn": Path(
        "ons/census2021_ur_ce_age101_persons_rgn"
    ),
    "nisra-census2021-residence-type-age-sex-ni": Path(
        "nisra/census2021_residence_type_age_sex_ni"
    ),
    "nisra-census2021-residence-type-age-sex-lgd14": Path(
        "nisra/census2021_residence_type_age_sex_lgd14"
    ),
    "nisra-census2021-residence-type-age-sex-parlcon24": Path(
        "nisra/census2021_residence_type_age_sex_parlcon24"
    ),
    "nisra-census2021-residence-type-age-persons-ni": Path(
        "nisra/census2021_residence_type_age_persons_ni"
    ),
    "nisra-census2021-residence-type-age-persons-lgd14": Path(
        "nisra/census2021_residence_type_age_persons_lgd14"
    ),
    "nisra-census2021-residence-type-age-persons-parlcon24": Path(
        "nisra/census2021_residence_type_age_persons_parlcon24"
    ),
    "nrs-census2022-uv101a-scotland": Path("nrs/census2022_uv101a_scotland"),
    # end chronicle#358
    # chronicle#326: Scottish Census 2022 tenure by output area for BRMA rent targets.
    "nrs-census2022-uv404-tenure-output-area": Path(
        "nrs/census2022_uv404_tenure_output_area"
    ),
    # end chronicle#326
    # chronicle#420: young people and work (PolicyEngine/uk-young-people-work-review):
    # ONS NEET, LFS table A06, PAYE RTI by age, ASHE Table 6 and HMRC's employer
    # NICs reliefs for young employees, and DWP's people on Universal Credit by age
    # and conditionality regime.
    "ons-neet-august-2026": Path("ons/neet_august_2026"),
    "ons-a06-sa-october-2026": Path("ons/a06_sa_october_2026"),
    "ons-a06-nsa-october-2026": Path("ons/a06_nsa_october_2026"),
    "ons-paye-rti-age-nsa-october-2026": Path("ons/paye_rti_age_nsa_october_2026"),
    "ons-ashe-table6-weekly-pay-gross-2024-revised": Path(
        "ons/ashe_table6_weekly_pay_gross_2024_revised"
    ),
    "ons-ashe-table6-weekly-pay-gross-cv-2024-revised": Path(
        "ons/ashe_table6_weekly_pay_gross_cv_2024_revised"
    ),
    "ons-ashe-table6-annual-pay-gross-2024-revised": Path(
        "ons/ashe_table6_annual_pay_gross_2024_revised"
    ),
    "ons-ashe-table6-annual-pay-gross-cv-2024-revised": Path(
        "ons/ashe_table6_annual_pay_gross_cv_2024_revised"
    ),
    "ons-ashe-table6-weekly-pay-gross-2025-revised": Path(
        "ons/ashe_table6_weekly_pay_gross_2025_revised"
    ),
    "ons-ashe-table6-weekly-pay-gross-cv-2025-revised": Path(
        "ons/ashe_table6_weekly_pay_gross_cv_2025_revised"
    ),
    "ons-ashe-table6-annual-pay-gross-2025-revised": Path(
        "ons/ashe_table6_annual_pay_gross_2025_revised"
    ),
    "ons-ashe-table6-annual-pay-gross-cv-2025-revised": Path(
        "ons/ashe_table6_annual_pay_gross_cv_2025_revised"
    ),
    "ons-ashe-table6-weekly-pay-gross-2026-provisional": Path(
        "ons/ashe_table6_weekly_pay_gross_2026_provisional"
    ),
    "ons-ashe-table6-weekly-pay-gross-cv-2026-provisional": Path(
        "ons/ashe_table6_weekly_pay_gross_cv_2026_provisional"
    ),
    "ons-ashe-table6-annual-pay-gross-2026-provisional": Path(
        "ons/ashe_table6_annual_pay_gross_2026_provisional"
    ),
    "ons-ashe-table6-annual-pay-gross-cv-2026-provisional": Path(
        "ons/ashe_table6_annual_pay_gross_cv_2026_provisional"
    ),
    "hmrc-employer-nics-age-reliefs-january-2026": Path(
        "hmrc/employer_nics_age_reliefs_january_2026"
    ),
    "dwp-uc-people-country-age-conditionality-regime-april-2024-may-2026": Path(
        "dwp/uc_people_country_age_conditionality_regime_april_2024_may_2026"
    ),
    # end chronicle#420 (young people)
    # chronicle#420: the PIP review (PolicyEngine/uk-pip-review-2026): DWP's
    # Pathways to Work evidence pack (PIP points) and Stat-Xplore PIP cases with
    # entitlement.
    "dwp-pathways-to-work-pip-points-january-2025": Path(
        "dwp/pathways_to_work_pip_points_january_2025"
    ),
    "dwp-pip-cases-by-constituency-july-2026": Path(
        "dwp/pip_cases_by_constituency_july_2026"
    ),
    "dwp-pip-cases-by-local-authority-july-2026": Path(
        "dwp/pip_cases_by_local_authority_july_2026"
    ),
    "dwp-pip-cases-country-award-age-january-2024-july-2026": Path(
        "dwp/pip_cases_country_award_age_january_2024_july_2026"
    ),
    "dwp-pip-cases-country-disability-award-january-2024-july-2026": Path(
        "dwp/pip_cases_country_disability_award_january_2024_july_2026"
    ),
    "dwp-pip-cases-country-end-of-life-rules-award-january-2024-july-2026": Path(
        "dwp/pip_cases_country_end_of_life_rules_award_january_2024_july_2026"
    ),
    "dwp-pip-cases-region-award-january-2024-july-2026": Path(
        "dwp/pip_cases_region_award_january_2024_july_2026"
    ),
    # end chronicle#420 (PIP)
    # chronicle#420: the Scottish Budget 2027-28
    # (PolicyEngine/uk-scottish-budget-2027-28): HMRC's Scottish income tax outturn
    # and Social Security Scotland's caseloads.
    "hmrc-scottish-income-tax-outturn-2024-25": Path(
        "hmrc/scottish_income_tax_outturn_2024_25"
    ),
    "scotgov-adp-caseload-july-2026": Path("scotgov/adp_caseload_july_2026"),
    "scotgov-carer-support-payment-caseload-june-2026": Path(
        "scotgov/carer_support_payment_caseload_june_2026"
    ),
    "scotgov-child-disability-payment-caseload-june-2026": Path(
        "scotgov/child_disability_payment_caseload_june_2026"
    ),
    "scotgov-padp-caseload-july-2026": Path("scotgov/padp_caseload_july_2026"),
    # end chronicle#420 (Scotland)
    # chronicle#435: Scotland's second homes and empty dwellings by council area, for
    # Microcosm's Scottish council tax level (PolicyEngine/microcosm#1095).
    "scotgov-second-homes-empty-properties-2025": Path(
        "scotgov/second_homes_empty_properties_2025"
    ),
    # and the chronicle#420 items Microcosm's same PR needs: item 12, DESNZ's payment
    # methods by region (Quarterly Energy Prices tables 2.4.2, 2.4.3 and 2.5.2).
    "desnz-qep-electricity-payment-methods-2026": Path(
        "desnz/qep_electricity_payment_methods_2026"
    ),
    "desnz-qep-time-of-use-electricity-payment-methods-2026": Path(
        "desnz/qep_time_of_use_electricity_payment_methods_2026"
    ),
    "desnz-qep-gas-payment-methods-2026": Path("desnz/qep_gas_payment_methods_2026"),
    # Item 13, the Scottish Government's Band I and J estimates and Registers of
    # Scotland's residential sales over £1 million.
    "scotgov-council-tax-high-value-bands-consultation-2026": Path(
        "scotgov/council_tax_high_value_bands_consultation_2026"
    ),
    "ros-property-market-report-2025-26": Path("ros/property_market_report_2025_26"),
    # end chronicle#435
    # chronicle#442: DWP's young people and work review. The interim report's Table 28
    # (PIP and UC health element caseloads and spending at 16 to 24, England and Wales)
    # and the final report's data tables 2 and 3.
    "dwp-young-people-pip-lcwra-projections-2026": Path(
        "dwp/young_people_pip_lcwra_projections_2026"
    ),
    "dwp-welfare-state-to-working-state-tables-2026": Path(
        "dwp/welfare_state_to_working_state_tables_2026"
    ),
    # end chronicle#442
    "hmrc-cgt-age-2026": Path("hmrc/cgt_age_2026"),
    "hmrc-cgt-asset-type-2026": Path("hmrc/cgt_asset_type_2026"),
    "hmrc-cgt-badr-ir-2026": Path("hmrc/cgt_badr_ir_2026"),
    "hmrc-cgt-carried-interest-2026": Path("hmrc/cgt_carried_interest_2026"),
    "hmrc-cgt-country-region-2026": Path("hmrc/cgt_country_region_2026"),
    "hmrc-cgt-gain-by-income-2026": Path("hmrc/cgt_gain_by_income_2026"),
    "hmrc-cgt-residential-property-2026": Path("hmrc/cgt_residential_property_2026"),
    "hmrc-cgt-size-of-gain-2026": Path("hmrc/cgt_size_of_gain_2026"),
    "hmrc-cgt-statistics-2026": Path("hmrc/cgt_statistics_2026"),
    # PolicyEngine/microcosm#1415
    "hmrc-cash-isa-limit-reduction-2026": Path("hmrc/cash_isa_limit_reduction_2026"),
    "hmrc-isa-statistics-2026": Path("hmrc/isa_statistics_2026"),
    "hmrc-lisa-statistics-2026": Path("hmrc/lisa_statistics_2026"),
    # end PolicyEngine/microcosm#1415
    # PolicyEngine/uk-autumn-budget-dashboard-2026#316
    "hmrc-benefits-in-kind-july-2026": Path("hmrc/benefits_in_kind_july_2026"),
    "hmrc-spi-income-by-area-2023-24": Path("hmrc/spi_income_by_area_2023_24"),
    "hmrc-salary-sacrifice-relief-2024-25": Path(
        "hmrc/salary_sacrifice_relief_2024_25"
    ),
    "hmrc-salary-sacrifice-reform-2029-headcounts": Path(
        "hmrc/salary_sacrifice_reform_2029_headcounts"
    ),
    "hmrc-tax-free-childcare-march-2026": Path("hmrc/tax_free_childcare_march_2026"),
    "hmrc-child-benefit-august-2025": Path("hmrc/child_benefit_august_2025"),
    "ici-fact-book-table-30": Path("ici/fact_book_table_30"),
    "ird-taxable-income-distribution-2025": Path(
        "ird/taxable_income_distribution_2025"
    ),
    "ird-wage-salary-distribution-2026": Path("ird/wage_salary_distribution_2026"),
    "ird-working-for-families-statistics-sept-2025": Path(
        "ird/working_for_families_statistics_sept_2025"
    ),
    "mbie-tenancy-bond-rents-tla-2026": Path("mbie/tenancy_bond_rents_tla_2026"),
    "msd-benefit-fact-sheets-national-june-2026": Path(
        "msd/benefit_fact_sheets_national_june_2026"
    ),
    "msd-benefit-fact-sheets-regional-june-2026": Path(
        "msd/benefit_fact_sheets_regional_june_2026"
    ),
    "msd-benefit-fact-sheets-supplementary-june-2026": Path(
        "msd/benefit_fact_sheets_supplementary_june_2026"
    ),
    "msd-benefit-fact-sheets-ta-june-2026": Path(
        "msd/benefit_fact_sheets_ta_june_2026"
    ),
    "msd-nzs-vp-fact-sheet-june-2026": Path("msd/nzs_vp_fact_sheet_june_2026"),
    "msd-annual-report-benefit-expenses-2025": Path(
        "msd/annual_report_benefit_expenses_2025"
    ),
    "treasury-prefu26-economic-assumptions": Path(
        "treasury/prefu26_economic_assumptions"
    ),
    "treasury-an24-01-fiscal-totals": Path("treasury/an24_01_fiscal_totals"),
    "treasury-estimates-of-appropriations-2026-27": Path(
        "treasury/estimates_of_appropriations_2026_27"
    ),
    "treasury-estimates-of-appropriations-2026-27-revenue": Path(
        "treasury/estimates_of_appropriations_2026_27_revenue"
    ),
    "isc-annual-census-2023": Path("isc/annual_census_2023"),
    "isc-annual-census-2024": Path("isc/annual_census_2024"),
    # 2025-26's line 17, the area Band D, which the 2026-27 table prints for 2026-27
    # only (PolicyEngine/microcosm#2116).
    "mhclg-council-tax-levels-england-2025-26": Path(
        "mhclg/council_tax_levels_england_2025_26"
    ),
    "mhclg-council-tax-levels-england-2026-27": Path(
        "mhclg/council_tax_levels_england_2026_27"
    ),
    "mhclg-council-tax-levels-england-summary-2025-26": Path(
        "mhclg/council_tax_levels_england_summary_2025_26"
    ),
    "mhclg-council-tax-collection-england-2025-26": Path(
        "mhclg/council_tax_collection_england_2025_26"
    ),
    "mhclg-council-taxbase-england-2023": Path("mhclg/council_taxbase_england_2023"),
    "mhclg-council-taxbase-england-2024": Path("mhclg/council_taxbase_england_2024"),
    "mhclg-council-taxbase-england-2025": Path("mhclg/council_taxbase_england_2025"),
    # chronicle#502: the Council Tax Support Data worksheet of the same three workbooks.
    "mhclg-council-taxbase-support-england-2023": Path(
        "mhclg/council_taxbase_support_england_2023"
    ),
    "mhclg-council-taxbase-support-england-2024": Path(
        "mhclg/council_taxbase_support_england_2024"
    ),
    "mhclg-council-taxbase-support-england-2025": Path(
        "mhclg/council_taxbase_support_england_2025"
    ),
    "mhclg-ehs-weekly-housing-costs-2023-24": Path(
        "mhclg/ehs_weekly_housing_costs_2023_24"
    ),
    "rsz-employment-daily-wage-class-2023-2026": Path(
        "rsz/employment_daily_wage_class_2023_2026"
    ),
    "rsz-employment-by-residence-2025": Path("rsz/employment_by_residence_2025"),
    "rsz-annual-wages-key-figures-2020-2025": Path(
        "rsz/annual_wages_key_figures_2020_2025"
    ),
    "statbel-population-structure-2025": Path("statbel/population_structure_2025"),
    "statbel-population-structure-15-to-59-2025": Path(
        "statbel/population_structure_15_to_59_2025"
    ),
    "statbel-population-structure-60-plus-2025": Path(
        "statbel/population_structure_60_plus_2025"
    ),
    "statbel-population-structure-60-plus-marital-status-2025": Path(
        "statbel/population_structure_60_plus_marital_status_2025"
    ),
    "statbel-population-structure-commune-2025": Path(
        "statbel/population_structure_commune_2025"
    ),
    "statbel-population-structure-2026": Path("statbel/population_structure_2026"),
    "statbel-fiscal-income-2023-nis-2025": Path("statbel/fiscal_income_2023_nis_2025"),
    "statbel-fiscal-income-distribution-2023": Path(
        "statbel/fiscal_income_distribution_2023"
    ),
    "spf-finances-pit-2023": Path("spf_finances/pit_2023"),
    "spf-finances-municipal-tax-rate-ay2026": Path(
        "spf_finances/municipal_tax_rate_ay2026"
    ),
    "onss-contributions-2024": Path("onss/contributions_2024"),
    "onss-contributions-2025": Path("onss/contributions_2025"),
    "onss-personal-contribution-reductions-2023-2026": Path(
        "onss/personal_contribution_reductions_2023_2026"
    ),
    "onem-rva-unemployment-2024": Path("onem_rva/unemployment_2024"),
    "onem-rva-unemployment-2025": Path("onem_rva/unemployment_2025"),
    "onem-rva-unemployment-age-50-plus-2025": Path(
        "onem_rva/unemployment_age_50_plus_2025"
    ),
    "onem-rva-unemployment-region-age-duration-2025": Path(
        "onem_rva/unemployment_region_age_duration_2025"
    ),
    "onem-rva-unemployment-region-household-2025": Path(
        "onem_rva/unemployment_region_household_2025"
    ),
    "onem-rva-unemployment-region-status-2025": Path(
        "onem_rva/unemployment_region_status_2025"
    ),
    "onem-rva-unemployment-sex-household-2025": Path(
        "onem_rva/unemployment_sex_household_2025"
    ),
    "onem-rva-unemployment-spending-2025": Path("onem_rva/unemployment_spending_2025"),
    "onem-rva-unemployment-status-2025": Path("onem_rva/unemployment_status_2025"),
    "nbb-income-tax-by-collection-2025": Path("nbb/income_tax_by_collection_2025"),
    "nbb-national-accounts-household-disposable-income-2024": Path(
        "nbb/national_accounts_household_disposable_income_2024"
    ),
    "jrc-euromod-be-baseline-statistics-2025": Path(
        "jrc/euromod_be_baseline_statistics_2025"
    ),
    "sfpd-legal-pension-caseload-2025": Path("sfpd/legal_pension_caseload_2025"),
    "sfpd-pension-amount-bands-2025": Path("sfpd/pension_amount_bands_2025"),
    "opgroeien-groeipakket-caseload-2025": Path("opgroeien/groeipakket_caseload_2025"),
    "ostbelgien-kindergeld-2025": Path("ostbelgien/kindergeld_2025"),
    "bfp-economic-outlook-2026-06": Path("bfp/economic_outlook_2026_06"),
    "fpb-economic-outlook-2026-2031-june-2026": Path(
        "fpb/economic_outlook_2026_2031_june_2026"
    ),
    "fps-social-security-actuarial-study-self-employed-2019": Path(
        "fps_social_security/actuarial_study_self_employed_2019"
    ),
    "inasti-income-revaluation-coefficient-2025": Path(
        "inasti/income_revaluation_coefficient_2025"
    ),
    "inasti-self-employed-contribution-schedule-2022": Path(
        "inasti/self_employed_contribution_schedule_2022"
    ),
    "inasti-self-employed-income-classes-2022": Path(
        "inasti/self_employed_income_classes_2022"
    ),
    "dfe-funded-early-education-childcare-2026": Path(
        "dfe/funded_early_education_childcare_2026"
    ),
    "dfi-ni-bus-concessionary-journeys-2024-25": Path(
        "dfi_ni/bus_concessionary_journeys_2024_25"
    ),
    "dft-bus01-passenger-journeys-2025": Path("dft/bus01_passenger_journeys_2025"),
    "dft-bus0415-fares-index-2026": Path("dft/bus0415_fares_index_2026"),
    "dft-bus05i-revenue-support-2025": Path("dft/bus05i_revenue_support_2025"),
    "dft-veh1103-cars-fuel-type-2025": Path("dft/veh1103_cars_fuel_type_2025"),
    "dft-nts0303-mode-trips-2025": Path("dft/nts0303_mode_trips_2025"),
    "dft-nts0313-mode-use-frequency-2025": Path("dft/nts0313_mode_use_frequency_2025"),
    "dft-nts0601-age-mode-trips-2025": Path("dft/nts0601_age_mode_trips_2025"),
    "dft-nts0621-local-bus-use-frequency-2025": Path(
        "dft/nts0621_local_bus_use_frequency_2025"
    ),
    "dft-nts0705-local-bus-trips-2024": Path("dft/nts0705_local_bus_trips_2024"),
    "dft-nts-vehicle-ownership-2024": Path("dft/nts_vehicle_ownership_2024"),
    "dfc-ni-uc-statistics-may-2026": Path("dfc_ni/uc_statistics_may_2026"),
    "dfi-ni-public-transport-statistics-2024-25": Path(
        "dfi_ni/public_transport_statistics_2024_25"
    ),
    "desnz-energy-trends-domestic-electricity-2026": Path(
        "desnz/energy_trends_domestic_electricity_2026"
    ),
    "desnz-energy-trends-domestic-gas-2026": Path(
        "desnz/energy_trends_domestic_gas_2026"
    ),
    "desnz-monthly-annual-road-fuel-prices-august-2026": Path(
        "desnz/monthly_annual_road_fuel_prices_august_2026"
    ),
    "desnz-need-england-wales-2023": Path("desnz/need_england_wales_2023"),
    "desnz-need-england-wales-2024": Path("desnz/need_england_wales_2024"),
    "desnz-need-scotland-2023": Path("desnz/need_scotland_2023"),
    "desnz-need-scotland-2024": Path("desnz/need_scotland_2024"),
    "desnz-qep-electricity-annual-bills-2026": Path(
        "desnz/qep_electricity_annual_bills_2026"
    ),
    "desnz-qep-electricity-unit-fixed-costs-2026": Path(
        "desnz/qep_electricity_unit_fixed_costs_2026"
    ),
    "desnz-qep-gas-annual-bills-2026": Path("desnz/qep_gas_annual_bills_2026"),
    "desnz-qep-gas-unit-fixed-costs-2026": Path("desnz/qep_gas_unit_fixed_costs_2026"),
    "desnz-road-transport-fuel-consumption-2024": Path(
        "desnz/road_transport_fuel_consumption_2024"
    ),
    "desnz-subnational-electricity-consumption-2024": Path(
        "desnz/subnational_electricity_consumption_2024"
    ),
    "desnz-subnational-gas-consumption-2024": Path(
        "desnz/subnational_gas_consumption_2024"
    ),
    "desnz-weekly-road-fuel-prices-september-2026": Path(
        "desnz/weekly_road_fuel_prices_september_2026"
    ),
    "dwp-benefit-cap-november-2025": Path("dwp/benefit_cap_november_2025"),
    "dwp-benefit-statistics-february-2026": Path(
        "dwp/benefit_statistics_february_2026"
    ),
    "dwp-hb-claimants-client-type-tenure-january-2023-february-2026": Path(
        "dwp/hb_claimants_client_type_tenure_january_2023_february_2026"
    ),
    "dwp-hb-claimants-client-type-tenure-accommodation-type-september-2025-february-2026": Path(
        "dwp/hb_claimants_client_type_tenure_accommodation_type_september_2025_february_2026"
    ),
    "dwp-uc-childcare-element-march-2021-may-2026": Path(
        "dwp/uc_childcare_element_march_2021_may_2026"
    ),
    "dwp-uc-deductions-march-2025-february-2026": Path(
        "dwp/uc_deductions_march_2025_february_2026"
    ),
    "dwp-pip-daily-living-foi-2025": Path("dwp/pip_daily_living_foi_2025"),
    "dwp-uc-households-children-april-december-2025": Path(
        "dwp/uc_households_children_april_december_2025"
    ),
    "dwp-uc-households-family-type-april-december-2025": Path(
        "dwp/uc_households_family_type_april_december_2025"
    ),
    "dwp-uc-households-family-type-child-entitlement-april-december-2025": Path(
        "dwp/uc_households_family_type_child_entitlement_april_december_2025"
    ),
    "dwp-uc-households-children-child-entitlement-april-december-2025": Path(
        "dwp/uc_households_children_child_entitlement_april_december_2025"
    ),
    "dwp-uc-households-family-type-payment-indicator-april-december-2025": Path(
        "dwp/uc_households_family_type_payment_indicator_april_december_2025"
    ),
    "dwp-uc-households-family-type-payment-indicator-child-entitlement-april-2023-may-2026": Path(
        "dwp/uc_households_family_type_payment_indicator_child_entitlement_april_2023_may_2026"
    ),
    "dwp-uc-households-children-payment-indicator-child-entitlement-april-2023-may-2026": Path(
        "dwp/uc_households_children_payment_indicator_child_entitlement_april_2023_may_2026"
    ),
    "dwp-uc-households-housing-tenure-payment-indicator-january-2023-may-2026": Path(
        "dwp/uc_households_housing_tenure_payment_indicator_january_2023_may_2026"
    ),
    "dwp-uc-households-housing-entitlement-payment-indicator-january-2023-may-2026": Path(
        "dwp/uc_households_housing_entitlement_payment_indicator_january_2023_may_2026"
    ),
    "dwp-uc-households-lcw-entitlement-payment-indicator-january-2023-may-2026": Path(
        "dwp/uc_households_lcw_entitlement_payment_indicator_january_2023_may_2026"
    ),
    "dwp-uc-households-lcw-entitlement-group-payment-indicator-january-2023-may-2026": Path(
        "dwp/uc_households_lcw_entitlement_group_payment_indicator_january_2023_may_2026"
    ),
    "dwp-uc-households-carer-entitlement-payment-indicator-january-2023-may-2026": Path(
        "dwp/uc_households_carer_entitlement_payment_indicator_january_2023_may_2026"
    ),
    "dwp-uc-people-employment-indicator-january-2023-may-2026": Path(
        "dwp/uc_people_employment_indicator_january_2023_may_2026"
    ),
    "dwp-uc-payment-distribution-april-december-2025": Path(
        "dwp/uc_payment_distribution_april_december_2025"
    ),
    "dwp-uc-scotland-youngest-child-april-december-2025": Path(
        "dwp/uc_scotland_youngest_child_april_december_2025"
    ),
    "dwp-uc-two-child-limit-2025": Path("dwp/uc_two_child_limit_2025"),
    "cbo-revenue-projections-income-by-source-2026-02": Path(
        "cbo/revenue_projections_income_by_source_2026_02"
    ),
    "cbo-individual-income-tax-details-2026-02": Path(
        "cbo/individual_income_tax_details_2026_02"
    ),
    "cbo-individual-income-tax-receipts-2026-02": Path(
        "cbo/individual_income_tax_receipts_2026_02"
    ),
    "census-acs-s0101-congressional-district-age-2024": Path(
        "census/acs_s0101_district_2024"
    ),
    "census-acs-s0101-national-age-2024": Path("census/acs_s0101_national_2024"),
    "census-acs-s0101-state-age-2024": Path("census/acs_s0101_state_2024"),
    "census-acs-s1501-state-attainment-2024": Path("census/acs_s1501_state_2024"),
    **{
        f"census-acs5-{table}-county-2024": Path(f"census/acs5_{table}_county_2024")
        for table in (
            "b01003",
            "b11001",
            "b19001",
            "b19013",
            "b19025",
            "b19051",
            "b19061",
        )
    },
    **{
        f"census-acs1-{table}-{geography}-2024": Path(
            f"census/acs1_{table}_{geography}_2024"
        )
        for table, geography in (
            ("b09021", "national"),
            ("b09021", "state"),
            ("b11007", "national"),
            ("b11007", "state"),
            ("b12002", "national"),
            ("b12002", "state"),
            ("b11001", "national"),
            ("b11001", "state"),
            ("b11001", "district"),
            ("b11003", "national"),
            ("b11003", "state"),
            ("b19001", "national"),
            ("b19001", "state"),
            ("b19001", "district"),
            ("b19052", "national"),
            ("b19052", "state"),
            ("b19053", "national"),
            ("b19053", "state"),
            ("b19054", "national"),
            ("b19054", "state"),
            ("b19055", "national"),
            ("b19055", "state"),
            ("b19056", "national"),
            ("b19056", "state"),
            ("b19057", "national"),
            ("b19057", "state"),
            ("b19059", "national"),
            ("b19059", "state"),
            ("b19062", "national"),
            ("b19062", "state"),
            ("b19063", "national"),
            ("b19063", "state"),
            ("b19064", "national"),
            ("b19064", "state"),
            ("b19065", "national"),
            ("b19065", "state"),
            ("b19066", "national"),
            ("b19066", "state"),
            ("b19067", "national"),
            ("b19067", "state"),
            ("b19069", "national"),
            ("b19069", "state"),
            ("b25003", "national"),
            ("b25003", "state"),
            ("b25040", "national"),
            ("b25040", "state"),
            ("b25081", "national"),
            ("b25081", "state"),
            ("b25090", "national"),
            ("b25090", "state"),
            ("b25102", "national"),
            ("b25102", "state"),
            ("b25117", "national"),
            ("b25117", "state"),
            ("b25132", "national"),
            ("b25132", "state"),
            ("b25133", "national"),
            ("b25133", "state"),
            ("b25134", "national"),
            ("b25134", "state"),
            ("b25135", "national"),
            ("b25135", "state"),
            ("b25141", "national"),
            ("b25141", "state"),
            ("b25142", "national"),
            ("b25142", "state"),
        )
    },
    **{
        f"census-acs1-{table}-{geography}-2024": Path(
            f"census/acs1_{table}_{geography}_2024"
        )
        for table in ("b19013", "s1701")
        for geography in ("state", "district")
    },
    "census-acs-s2201-congressional-district-snap-2024": Path(
        "census/acs_s2201_district_2024"
    ),
    "census-b01001-female-age-2023": Path("census/b01001_female_15_44_2023"),
    "census-b01001-female-age-2024": Path("census/b01001_female_15_44_2024"),
    "census-b01001-female-age-2025": Path("census/b01001_female_15_44_2025"),
    "census-p60-280-table-a1-opm": Path("census/p60_280_a1"),
    "census-p60-280-table-b2-spm": Path("census/p60_280_b2"),
    "census-p60-280-table-b7-spm-elements": Path("census/p60_280_b7"),
    "census-p60-283-table-a1-opm": Path("census/p60_283_a1"),
    "census-p60-283-table-b2-spm": Path("census/p60_283_b2"),
    "census-p60-283-table-b7-spm-elements": Path("census/p60_283_b7"),
    "census-p60-287-table-a1-opm": Path("census/p60_287_a1"),
    "census-p60-287-table-b2-spm": Path("census/p60_287_b2"),
    "census-p60-287-table-b7-spm-elements": Path("census/p60_287_b7"),
    "census-p60-290-table-1-opm": Path("census/p60_290_1"),
    "census-p60-290-table-4-spm": Path("census/p60_290_4"),
    "census-p60-290-table-6-spm-elements": Path("census/p60_290_6"),
    **{
        f"census-pinc08-{year}-{code.replace('_', '-')}": Path(
            f"census/pinc08_{year}_{code}"
        )
        for year in (2024, 2025)
        for code in ("1_1_1", "2_1_1", "3_1_1", "1_3_1", "1_8_1")
    },
    "census-pep-county-population-2024": Path("census/pep_county_2024"),
    "census-pep-2024-national-age-sex": Path("census/pep_2024_national_age_sex"),
    "census-pep-2025-national-age-sex": Path("census/pep_2025_national_age_sex"),
    "census-pep-2024-state-age-sex": Path("census/pep_2024_state_age_sex"),
    "census-pep-2025-state-age-sex": Path("census/pep_2025_state_age_sex"),
    "census-pep-2025-state-age-bands": Path("census/pep_2025_state_age_bands"),
    "census-population-projections-2023": Path("census/population_projections_2023"),
    **{
        f"census-poverty-thresholds-{year}": Path(f"census/poverty_thresholds_{year}")
        for year in range(2018, 2026)
    },
    "census-sehsd-wp2024-05-hipm-2022": Path("census/sehsd_wp2024_05_hipm_2022"),
    "census-sehsd-wp-2024-24-hipm-2023": Path("census/sehsd_wp_2024_24_hipm_2023"),
    "census-sehsd-wp2025-14-hipm-2024": Path("census/sehsd_wp2025_14_hipm_2024"),
    "census-stc-individual-income-tax": Path("census/stc_individual_income_tax"),
    "cms-medicaid-chip-monthly-enrollment-december-2024": Path(
        "cms_medicaid/chip_monthly_enrollment_december_2024"
    ),
    "cms-medicaid-chip-monthly-enrollment-dataset": Path(
        "cms_medicaid/chip_monthly_enrollment_dataset"
    ),
    "cms-aca-oep-state-level": Path("cms_aca/oep_state_level"),
    "cms-aca-oep-state-level-2022": Path("cms_aca/oep_state_level_2022"),
    "cms-aca-oep-state-level-2025": Path("cms_aca/oep_state_level_2025"),
    "cms-aca-oep-state-level-2026": Path("cms_aca/oep_state_level_2026"),
    "cms-aca-effectuated-enrollment-2022": Path("cms_aca/effectuated_enrollment_2022"),
    "cms-aca-annual-effectuated-enrollment-2025": Path(
        "cms_aca/annual_effectuated_enrollment_2025"
    ),
    "cms-medicare-trustees-report-2025-part-b-premium-income": Path(
        "cms_medicare/medicare_trustees_report_2025"
    ),
    "cms-medicare-trustees-report-2026-part-b-premium-income": Path(
        "cms_medicare/medicare_trustees_report_2026"
    ),
    "cms-nhe-historical-service-source": Path("cms_nhe/historical_service_source"),
    "cms-nhe-table-24": Path("cms_nhe/table_24"),
    "federal-reserve-z1-household-net-worth": Path(
        "federal_reserve/z1_household_net_worth"
    ),
    "hhs-acf-liheap-fy2023-national-profile": Path(
        "hhs_acf_liheap/fy2023_national_profile"
    ),
    "hhs-acf-liheap-fy2024-national-profile": Path(
        "hhs_acf_liheap/fy2024_national_profile"
    ),
    "hhs-acf-liheap-fy2025-national-profile": Path(
        "hhs_acf_liheap/fy2025_national_profile"
    ),
    "jct-obbba-revenue-estimates-2025": Path("jct/obbba_revenue_estimates_2025"),
    "jct-tax-expenditures-2024": Path("jct/tax_expenditures_2024"),
    "jct-tax-expenditures-2025": Path("jct/tax_expenditures_2025"),
    "jct-tax-expenditures-2026": Path("jct/tax_expenditures_2026"),
    "ny-dtf-pit-summary-dataset-2": Path("ny_dtf/pit_summary_dataset_2"),
    "slc-student-loan-borrower-forecasts-england-2025": Path(
        "slc/student_loan_borrower_forecasts_england_2025"
    ),
    "slc-student-loan-repayments-england-2025": Path(
        "slc/student_loan_repayments_england_2025"
    ),
    "slc-student-loan-repayments-northern-ireland-2025": Path(
        "slc/student_loan_repayments_northern_ireland_2025"
    ),
    "slc-student-loan-repayments-scotland-2025": Path(
        "slc/student_loan_repayments_scotland_2025"
    ),
    "slc-student-loan-repayments-wales-2025": Path(
        "slc/student_loan_repayments_wales_2025"
    ),
    "slc-student-support-england-2025": Path("slc/student_support_england_2025"),
    "soi-table-1-1": Path("irs_soi/table_1_1"),
    "soi-table-1-2": Path("irs_soi/table_1_2"),
    "soi-table-1-3": Path("irs_soi/table_1_3"),
    "soi-table-1-4": Path("irs_soi/table_1_4"),
    "soi-table-2-1": Path("irs_soi/table_2_1"),
    "soi-table-2-5": Path("irs_soi/table_2_5"),
    "soi-table-2-5-eitc-agi-children-2022": Path(
        "irs_soi/table_2_5_eitc_agi_children_2022"
    ),
    "soi-table-2-5-eitc-agi-children-2023": Path(
        "irs_soi/table_2_5_eitc_agi_children_2023"
    ),
    **{
        f"soi-filing-season-week{week}-{year}": Path(
            f"irs_soi/filing_season_week{week}_{year}"
        )
        for week in (21, 30)
        for year in (2024, 2025)
    },
    "soi-filing-season-week47-2023": Path("irs_soi/filing_season_week47_2023"),
    "soi-filing-season-week47-2024": Path(
        "irs_soi/filing_season_week47_2024_other_lines"
    ),
    "soi-filing-season-week47-2024-eitc-total": Path(
        "irs_soi/filing_season_week47_2024"
    ),
    "soi-table-3-4": Path("irs_soi/table_3_4"),
    "soi-table-4-3": Path("irs_soi/table_4_3"),
    "soi-state-2022": Path("irs_soi/state_2022"),
    "soi-state-2023": Path("irs_soi/state_2023"),
    "soi-county-2022": Path("irs_soi/county_2022"),
    "soi-county-2023": Path("irs_soi/county_2023"),
    "soi-congressional-district-2022": Path("irs_soi/congressional_district_2022"),
    "soi-congressional-district-2023": Path("irs_soi/congressional_district_2023"),
    "soi-historic-table-2": Path("irs_soi/historic_table_2"),
    "soi-historic-table-2-2023": Path("irs_soi/historic_table_2_2023"),
    "soi-historic-table-2-state-agi-2022": Path(
        "irs_soi/historic_table_2_state_agi_2022"
    ),
    "soi-historic-table-2-state-agi-2023": Path(
        "irs_soi/historic_table_2_state_agi_2023"
    ),
    "soi-historic-table-2-state-broad-2022": Path(
        "irs_soi/historic_table_2_state_broad_2022"
    ),
    "soi-historic-table-2-state-broad-2023": Path(
        "irs_soi/historic_table_2_state_broad_2023"
    ),
    "soi-historic-table-2-state-eitc-2022": Path(
        "irs_soi/historic_table_2_state_eitc_2022"
    ),
    "soi-historic-table-2-state-eitc-2023": Path(
        "irs_soi/historic_table_2_state_eitc_2023"
    ),
    "soi-w2-statistics": Path("irs_soi/w2_statistics"),
    "soi-w2-statistics-2020": Path("irs_soi/w2_statistics_2020"),
    "soi-ira-traditional-contributions-2022": Path(
        "irs_soi/ira_traditional_contributions_2022"
    ),
    "soi-ira-traditional-contributions-2023": Path(
        "irs_soi/ira_traditional_contributions_2023"
    ),
    "soi-ira-roth-contributions-2022": Path("irs_soi/ira_roth_contributions_2022"),
    "soi-ira-roth-contributions-2023": Path("irs_soi/ira_roth_contributions_2023"),
    "hud-picture-subsidized-households-2024-state": Path(
        "hud/picture_subsidized_households_2024_state"
    ),
    "hud-picture-subsidized-households-2024-us": Path(
        "hud/picture_subsidized_households_2024_us"
    ),
    "ssa-annual-statistical-supplement-2025": Path(
        "ssa/annual_statistical_supplement_2025"
    ),
    "ssa-oasdi-table-5j1-2024": Path("ssa/oasdi_table_5j1_2024"),
    "ssa-ssi-monthly-statistics-2024-12": Path("ssa/ssi_monthly_statistics_2024_12"),
    "ssa-ssi-monthly-statistics-2025-12": Path("ssa/ssi_monthly_statistics_2025_12"),
    "ssa-ssi-table-7b1-2024": Path("ssa/ssi_table_7b1_2024"),
    "ssa-ssi-table-7b3-2024": Path("ssa/ssi_table_7b3_2024"),
    "ssa-ssi-table-7b7-2024": Path("ssa/ssi_table_7b7_2024"),
    "hhs-acf-tanf-caseload-2024": Path("hhs_acf/tanf_caseload_2024"),
    "hhs-acf-tanf-caseload-2025": Path("hhs_acf/tanf_caseload_2025"),
    "hhs-acf-tanf-financial-2024": Path("hhs_acf/tanf_financial_2024"),
    "hmrc-vat-firm-targets-2024-25": Path("hmrc/vat_firm_targets_2024_25"),
    "hmrc-vat-firm-sector-targets-2024-25": Path(
        "hmrc/vat_firm_sector_targets_2024_25"
    ),
    "hmrc-hydrocarbon-oils-quantities-june-2026": Path(
        "hmrc/hydrocarbon_oils_quantities_june_2026"
    ),
    "hmrc-alcohol-bulletin-july-2026": Path("hmrc/alcohol_bulletin_july_2026"),
    "hmrc-tobacco-bulletin-july-2026": Path("hmrc/tobacco_bulletin_july_2026"),
    "hmrc-betting-gaming-statistics-july-2026": Path(
        "hmrc/betting_gaming_statistics_july_2026"
    ),
    "ed-fsa-portfolio-summary-fy2026-q3": Path("ed_fsa/portfolio_summary_fy2026_q3"),
    "ed-fsa-portfolio-by-location-fy2026-q2": Path(
        "ed_fsa/portfolio_by_location_fy2026_q2"
    ),
    "ed-fsa-portfolio-by-age-fy2026-q2": Path("ed_fsa/portfolio_by_age_fy2026_q2"),
    "ed-fsa-portfolio-by-debt-size-fy2026-q2": Path(
        "ed_fsa/portfolio_by_debt_size_fy2026_q2"
    ),
    "ed-fsa-portfolio-by-loan-type-fy2026-q3": Path(
        "ed_fsa/portfolio_by_loan_type_fy2026_q3"
    ),
    "ed-fsa-dl-portfolio-by-repayment-plan-fy2026-q3": Path(
        "ed_fsa/dl_portfolio_by_repayment_plan_fy2026_q3"
    ),
    "eurostat-ert-bil-eur-a-usd": Path("eurostat/ert_bil_eur_a_usd"),
    "eurostat-gov-10a-taxag": Path("eurostat/gov_10a_taxag"),
    "eurostat-gov-10a-taxag-2025": Path("eurostat/gov_10a_taxag_2025"),
    "eurostat-gov-10a-taxag-november-2026": Path(
        "eurostat/gov_10a_taxag_november_2026"
    ),
    "eurostat-spr-exp-func": Path("eurostat/spr_exp_func"),
    "eurostat-spr-exp-func-2024": Path("eurostat/spr_exp_func_2024"),
    "eurostat-nasa-10-nf-tr": Path("eurostat/nasa_10_nf_tr"),
    "eurostat-ilc-li02": Path("eurostat/ilc_li02"),
    "eurostat-lfsa-egaps-2025": Path("eurostat/lfsa_egaps_2025"),
    "eurostat-lfsa-pganws-2025": Path("eurostat/lfsa_pganws_2025"),
    "eurostat-lfst-hhaceday-2025": Path("eurostat/lfst_hhaceday_2025"),
    "eurostat-lfst-hhacwnc-2025": Path("eurostat/lfst_hhacwnc_2025"),
    "eurostat-lfst-hhacwnc-children-2025": Path("eurostat/lfst_hhacwnc_children_2025"),
    "eurostat-lfst-hhindws-2025": Path("eurostat/lfst_hhindws_2025"),
    "eurostat-lfst-hhsety-2025": Path("eurostat/lfst_hhsety_2025"),
    "eurostat-lfst-r-lfe2estat-2025": Path("eurostat/lfst_r_lfe2estat_2025"),
    "eurostat-lfst-r-lfsd2pop-2025": Path("eurostat/lfst_r_lfsd2pop_2025"),
    "eurostat-ilc-di01": Path("eurostat/ilc_di01"),
    "kff-marketplace-effectuated-enrollment": Path(
        "kff/marketplace_effectuated_enrollment"
    ),
    "ons-census2021-ts041-households-lad": Path("ons/census2021_ts041_households_lad"),
    "ons-census2021-ts003-household-composition-country": Path(
        "ons/census2021_ts003_household_composition_country"
    ),
    "ons-census2021-ts041-households-pcon24": Path(
        "ons/census2021_ts041_households_pcon24"
    ),
    "ons-census2021-ts046-central-heating-ltla": Path(
        "ons/census2021_ts046_central_heating_ltla"
    ),
    "ons-mye-2023-uk-countries": Path("ons/mye_2023_uk_countries"),
    "ons-mye-2023-england-regions": Path("ons/mye_2023_england_regions"),
    "ons-mye-2024-uk": Path("ons/mye_2024_uk"),
    "ons-lad-population-by-age-2024": Path("ons/lad_population_by_age_2024"),
    "ons-pcon24-population-by-age-2024": Path("ons/pcon24_population_by_age_2024"),
    "ons-small-area-income-msoa-fye2023": Path("ons/small_area_income_msoa_fye2023"),
    "ons-census2021-ts054-tenure-lad": Path("ons/census2021_ts054_tenure_lad"),
    "ons-subnational-dwellings-by-tenure-2024": Path(
        "ons/subnational_dwellings_by_tenure_2024"
    ),
    "ons-pipr-rents-by-area-june-2026": Path("ons/pipr_rents_by_area_june_2026"),
    "ons-consumer-trends-current-price-september-2026": Path(
        "ons/consumer_trends_current_price_september_2026"
    ),
    "gambling-commission-industry-statistics-fy2025-26": Path(
        "gambling_commission/industry_statistics_fy2025_26"
    ),
    "gambling-commission-gsgb-annual-report-2025": Path(
        "gambling_commission/gsgb_annual_report_2025"
    ),
    "nrs-census2022-households-ukpc24": Path("nrs/census2022_households_ukpc24"),
    "nrs-census2022-uv113-household-composition-country": Path(
        "nrs/census2022_uv113_household_composition_country"
    ),
    "nrs-census2022-uv404-tenure-council-area": Path(
        "nrs/census2022_uv404_tenure_council_area"
    ),
    "nrs-census2022-uv407-central-heating-council-area": Path(
        "nrs/census2022_uv407_central_heating_council_area"
    ),
    "nisra-census2021-households-lgd": Path("nisra/census2021_households_lgd"),
    "nisra-census2021-households-pcon24": Path("nisra/census2021_households_pcon24"),
    "nisra-pcon24-population-by-age-2024": Path("nisra/pcon24_population_by_age_2024"),
    "nisra-census2021-tenure-lgd": Path("nisra/census2021_tenure_lgd"),
    "nisra-census2021-household-composition-country": Path(
        "nisra/census2021_household_composition_country"
    ),
    "nithc-annual-report-accounts-2024-25": Path(
        "nithc/annual_report_accounts_2024_25"
    ),
    "ons-uk-population-projections-2024": Path("ons/npp_2024_uk"),
    "scotgov-band-d-council-tax-rates-2026-27": Path(
        "scotgov/band_d_council_tax_rates_2026_27"
    ),
    "scotgov-band-d-equivalents-2025": Path("scotgov/band_d_equivalents_2025"),
    "scotgov-council-tax-bands-2023": Path("scotgov/council_tax_bands_2023"),
    "scotgov-council-tax-bands-2024": Path("scotgov/council_tax_bands_2024"),
    "scotgov-council-tax-bands-2025": Path("scotgov/council_tax_bands_2025"),
    "scotgov-council-tax-collection-2024-25": Path(
        "scotgov/council_tax_collection_2024_25"
    ),
    "scotgov-council-tax-collection-2025-26": Path(
        "scotgov/council_tax_collection_2025_26"
    ),
    "scotgov-slgfs-council-tax-2024-25": Path("scotgov/slgfs_council_tax_2024_25"),
    "scotgov-scottish-budget-social-security-assistance-2026": Path(
        "scotgov/scottish_budget_social_security_assistance_2026"
    ),
    "scotgov-bus-coach-statistics-2023-24": Path(
        "scotgov/bus_coach_statistics_2023_24"
    ),
    "scotgov-bus-coach-statistics-2024-25": Path(
        "scotgov/bus_coach_statistics_2024_25"
    ),
    "welshgov-council-tax-levels-2026-27": Path("welshgov/council_tax_levels_2026_27"),
    "welshgov-council-tax-dwellings-2023-24-to-2026-27": Path(
        "welshgov/council_tax_dwellings_2023_24_to_2026_27"
    ),
    # chronicle#493: Welsh band D and its elements by billing authority, every year
    # StatsWales publishes, and the CT1 tax base for tax-setting purposes, for
    # Microcosm's council tax check by authority (PolicyEngine/microcosm#2116).
    "welshgov-band-d-council-tax-composition-1993-94-to-2026-27": Path(
        "welshgov/band_d_council_tax_composition_1993_94_to_2026_27"
    ),
    "welshgov-council-tax-base-2023-24-to-2026-27": Path(
        "welshgov/council_tax_base_2023_24_to_2026_27"
    ),
    # end chronicle#493
    "welshgov-transport-revenue-outturn-2024-25": Path(
        "welshgov/transport_revenue_outturn_2024_25"
    ),
    "welshgov-council-tax-collection-2024-25": Path(
        "welshgov/council_tax_collection_2024_25"
    ),
    "welshgov-council-tax-collection-2025-26": Path(
        "welshgov/council_tax_collection_2025_26"
    ),
    "welshgov-ctrs-annual-report-2024-25": Path("welshgov/ctrs_annual_report_2024_25"),
    "welshgov-ctrs-annual-report-2025-26": Path("welshgov/ctrs_annual_report_2025_26"),
    "welshgov-bus-statistics-2024-25": Path("welshgov/bus_statistics_2024_25"),
    "voa-council-tax-bands-2025": Path("voa/council_tax_bands_2025"),
    "voa-council-tax-stock-by-lad-2025": Path("voa/council_tax_stock_by_lad_2025"),
    "obr-efo-receipts-march-2026": Path("obr/efo_receipts_march_2026"),
    "obr-efo-expenditure-march-2026": Path("obr/efo_expenditure_march_2026"),
    "obr-efo-economy-march-2026": Path("obr/efo_economy_march_2026"),
    "obr-efo-aggregates-march-2026": Path("obr/efo_aggregates_march_2026"),
    # PolicyEngine/chronicle#393: the October 2026 EFO, beside the March vintage.
    "obr-efo-receipts-october-2026": Path("obr/efo_receipts_october_2026"),
    "obr-efo-expenditure-october-2026": Path("obr/efo_expenditure_october_2026"),
    "obr-efo-economy-october-2026": Path("obr/efo_economy_october_2026"),
    "obr-efo-aggregates-october-2026": Path("obr/efo_aggregates_october_2026"),
    "obr-efo-policy-october-2026": Path("obr/efo_policy_october_2026"),
    # PolicyEngine/chronicle#395
    "lps-domestic-rates-paid-2026": Path("lps/domestic_rates_paid_2026"),
    "lps-lone-pensioner-allowance-ye-2024": Path(
        "lps/lone_pensioner_allowance_ye_2024"
    ),
    "lps-disabled-persons-allowance-ye-2024": Path(
        "lps/disabled_persons_allowance_ye_2024"
    ),
    "ons-crpsf-ni-domestic-rates-fye2025": Path("ons/crpsf_ni_domestic_rates_fye2025"),
    "dft-bus01-wales-journeys-2025": Path("dft/bus01_wales_journeys_2025"),
    "welshgov-childcare-offer-report-2023-24": Path(
        "welshgov/childcare_offer_report_2023_24"
    ),
    "ons-pusf-vehicle-duty-households-october-2026": Path(
        "ons/pusf_vehicle_duty_households_october_2026"
    ),
    "ons-pusf-vehicle-duty-businesses-october-2026": Path(
        "ons/pusf_vehicle_duty_businesses_october_2026"
    ),
    "ons-mm23-cpi-weight-gas-october-2026": Path(
        "ons/mm23_cpi_weight_gas_october_2026"
    ),
    "ons-mm23-cpi-weight-natural-gas-october-2026": Path(
        "ons/mm23_cpi_weight_natural_gas_october_2026"
    ),
    "ons-mm23-cpi-weight-liquefied-hydrocarbons-october-2026": Path(
        "ons/mm23_cpi_weight_liquefied_hydrocarbons_october_2026"
    ),
    "ons-mm23-cpi-index-natural-gas-october-2026": Path(
        "ons/mm23_cpi_index_natural_gas_october_2026"
    ),
    "ons-mm23-cpi-index-liquefied-hydrocarbons-october-2026": Path(
        "ons/mm23_cpi_index_liquefied_hydrocarbons_october_2026"
    ),
    # end PolicyEngine/chronicle#395
    # PolicyEngine/chronicle#408: UK land value inputs
    "mhclg-land-value-estimates-2023": Path("mhclg/land_value_estimates_2023"),
    "voa-council-tax-bands-2026": Path("voa/council_tax_bands_2026"),
    "voa-council-tax-property-types-2026": Path("voa/council_tax_property_types_2026"),
    "voa-council-tax-build-periods-2026": Path("voa/council_tax_build_periods_2026"),
    "mhclg-epc-d3-domestic-2026-q3": Path("mhclg/epc_d3_domestic_2026_q3"),
    "mhclg-live-table-126-dwelling-density-2026": Path(
        "mhclg/live_table_126_dwelling_density_2026"
    ),
    "mhclg-council-tax-collection-by-authority-2025-26": Path(
        "mhclg/council_tax_collection_by_authority_2025_26"
    ),
    "mhclg-council-tax-qrc4-2025-26": Path("mhclg/council_tax_qrc4_2025_26"),
    "mhclg-market-value-survey-2024-chapter-1": Path(
        "mhclg/market_value_survey_2024_chapter_1"
    ),
    "mhclg-market-value-survey-2024-chapter-3": Path(
        "mhclg/market_value_survey_2024_chapter_3"
    ),
    "mhclg-market-value-survey-2024-chapter-4": Path(
        "mhclg/market_value_survey_2024_chapter_4"
    ),
    "ons-land-underlying-buildings-2022": Path("ons/land_underlying_buildings_2022"),
    # end PolicyEngine/chronicle#408
    # PolicyEngine/chronicle#438: dwellings by sector and ONS's capital stocks
    "ons-national-balance-sheet-dwellings-2025": Path(
        "ons/national_balance_sheet_dwellings_2025"
    ),
    "ons-national-balance-sheet-dwellings-preliminary-2026": Path(
        "ons/national_balance_sheet_dwellings_preliminary_2026"
    ),
    "ons-capital-stocks-dwellings-2025": Path("ons/capital_stocks_dwellings_2025"),
    "ons-capital-stocks-dwellings-preliminary-2026": Path(
        "ons/capital_stocks_dwellings_preliminary_2026"
    ),
    "ons-census2021-ts054-tenure-msoa": Path("ons/census2021_ts054_tenure_msoa"),
    # end PolicyEngine/chronicle#438
    "obr-fuel-duty-receipts-by-vehicle-april-2024": Path(
        "obr/fuel_duty_receipts_by_vehicle_april_2024"
    ),
    "ofgem-energy-price-cap-q1-2024": Path("ofgem/energy_price_cap_q1_2024"),
    "ofgem-energy-price-cap-levels-2024-2026": Path(
        "ofgem/energy_price_cap_levels_2024_2026"
    ),
    "orr-government-support-7270-2024-25": Path("orr/government_support_7270_2024_25"),
    "orr-government-support-7271-2024-25": Path("orr/government_support_7271_2024_25"),
    "orr-rail-fares-7180-2026": Path("orr/rail_fares_7180_2026"),
    "orr-rail-finance-7223-2024-25": Path("orr/rail_finance_7223_2024_25"),
    "ons-national-balance-sheet-land-2025": Path(
        "ons/national_balance_sheet_land_2025"
    ),
    "ons-public-sector-employment-2026": Path("ons/public_sector_employment_2026"),
    "ons-savings-interest-income": Path("ons/savings_interest_income"),
    "ons-families-households-2025": Path("ons/families_households_2025"),
    "ons-family-spending-workbook1-fye2025": Path(
        "ons/family_spending_workbook1_fye2025"
    ),
    "ons-households-by-type-country-2025": Path("ons/households_by_type_country_2025"),
    "ons-pipr-private-rent-march-2026": Path("ons/pipr_private_rent_march_2026"),
    "ons-uk-business-firm-targets-2025": Path("ons/uk_business_firm_targets_2025"),
    "ons-uk-business-firm-sector-targets-2025": Path(
        "ons/uk_business_firm_sector_targets_2025"
    ),
    "usda-fns-nslp-national-monthly": Path("usda_fns/nslp_national_monthly"),
    "usda-fns-nslp-state-cash-payments": Path("usda_fns/nslp_state_cash_payments"),
    "usda-fns-sbp-national-monthly": Path("usda_fns/sbp_national_monthly"),
    "usda-fns-sbp-state-cash-payments": Path("usda_fns/sbp_state_cash_payments"),
    "usda-fns-school-food-program-costs": Path("usda_fns/school_food_program_costs"),
    "usda-fns-wic-program-participation-costs": Path(
        "usda_fns/wic_program_participation_costs"
    ),
    "usda-snap-household-characteristics-2024": Path(
        "usda_snap/household_characteristics_2024"
    ),
    "usda-snap-fy69-to-current": Path("usda_snap/fy69_to_current"),
    "usda-snap-fy69-to-current-fy2025": Path("usda_snap/fy69_to_current_fy2025"),
    "usda-snap-fy2025-monthly-state-caseloads": Path(
        "usda_snap/fy2025_monthly_state_caseloads"
    ),
    "usda-snap-fy2026-monthly-state-caseloads": Path(
        "usda_snap/fy2026_monthly_state_caseloads"
    ),
}
SOURCE_ARTIFACT_CACHE_ENV = "LEDGER_SOURCE_ARTIFACT_CACHE_DIR"
SOURCE_ARTIFACT_FETCH_ENV = "LEDGER_SOURCE_ARTIFACT_FETCH"
DEFAULT_SOURCE_ARTIFACT_CACHE_DIR = (
    Path.home() / ".cache" / "policyengine-chronicle" / "source-artifacts"
)
SOURCE_PACKAGE_FILENAME = "source_package.yaml"
# Repository ``packages/`` directory: the source-package authoring surface a
# complete bundle must cover (see PolicyEngine/chronicle#78).
SOURCE_PACKAGE_ROOT = (
    Path(__file__).resolve().parents[1] / SOURCE_PACKAGE_RESOURCE_PACKAGE
)
EXCEL_COLUMN_RE = re.compile(r"^[A-Z]+$")


@dataclass(frozen=True)
class SourceArtifactSpec:
    """Declarative source artifact lookup and provenance metadata."""

    source_name: str
    source_table: str
    resource_package: str
    resource_directory: str
    manifest: str
    vintage: str
    extracted_at: str
    extraction_method: str
    parser: str = "xls_used_range"
    sheet_name: str | None = None
    archive_member: str | None = None
    artifact_year: int | None = None
    delimiter: str = ","
    header_row: int = 1
    selected_rows: tuple[dict[str, Any], ...] = ()
    sheets: tuple[str, ...] = ()

    def build_source_rows(self, year: int) -> list[SourceRow]:
        """Parse a delimited artifact for a year into full source-row records."""
        content, filename, source_url, raw_r2 = self._artifact_content(year)
        artifact = self._source_artifact_metadata(
            content,
            filename,
            source_url,
            raw_r2,
            year=year,
        )
        if self.parser in {"delimited_text_full_rows", "zip_delimited_text_full_rows"}:
            delimited_content = self._delimited_content(content, filename)
            return source_rows_from_delimited_text(
                delimited_content,
                artifact,
                sheet_name=self._sheet_name(filename, year=year),
                delimiter=self.delimiter,
                header_row=self.header_row,
            )
        if self.parser == "xlsx_table_full_rows":
            return source_rows_from_xlsx_table(
                content,
                artifact,
                sheet_name=self._sheet_name(filename, year=year),
                header_row=self.header_row,
            )
        if self.parser == "json_table_full_rows":
            return source_rows_from_json_table(
                content,
                artifact,
                sheet_name=self._sheet_name(filename, year=year),
            )
        if self.parser == "statxplore_table_json_rows":
            return source_rows_from_statxplore_table(
                content,
                artifact,
                sheet_name=self._sheet_name(filename, year=year),
            )
        if self.parser == "ons_census_observations_json_rows":
            return source_rows_from_ons_census_observations_json(
                content,
                artifact,
                sheet_name=self._sheet_name(filename, year=year),
            )
        if self.parser == "json_stat_2_full_rows":
            return source_rows_from_json_stat_2(
                content,
                artifact,
                sheet_name=self._sheet_name(filename, year=year),
            )
        if self.parser == "census_acs_s0101_age_json_rows":
            return source_rows_from_census_acs_s0101_age_json(
                content,
                artifact,
                sheet_name=self._sheet_name(filename, year=year),
            )
        if self.parser == "census_acs_s2201_snap_json_rows":
            return source_rows_from_census_acs_s2201_snap_json(
                content,
                artifact,
                sheet_name=self._sheet_name(filename, year=year),
            )
        if self.parser == "census_acs_s1501_attainment_json_rows":
            return source_rows_from_census_acs_s1501_attainment_json(
                content,
                artifact,
                sheet_name=self._sheet_name(filename, year=year),
            )
        if self.parser == "census_b01001_female_age_json_rows":
            return source_rows_from_census_b01001_female_age_json(
                content,
                artifact,
                sheet_name=self._sheet_name(filename, year=year),
            )
        if self.parser == "cdc_vsrr_live_births_json_rows":
            return source_rows_from_cdc_vsrr_live_births_json(
                content,
                artifact,
                sheet_name=self._sheet_name(filename, year=year),
            )
        if self.parser == "ons_timeseries_json_years":
            return source_rows_from_ons_timeseries_json(
                content,
                artifact,
                sheet_name=self.sheet_name or "years",
            )
        if self.parser == "ees_permalink_table_html":
            return source_rows_from_ees_permalink_table_html(
                content,
                artifact,
                sheet_name=self.sheet_name or "table",
            )
        if self.parser == "kff_state_indicator_gdocs_html_rows":
            return source_rows_from_kff_state_indicator_gdocs_html(
                content,
                artifact,
                sheet_name=self.sheet_name or "indicator",
            )
        return []

    def source_column_labels(self, year: int) -> dict[str, str]:
        """Return the publisher's labels for parsed source-row columns.

        Only Stat-Xplore and ONS census-observations responses carry them: each
        field's or dimension's label, keyed by the column the parser names after it.
        """
        if self.parser == "ons_census_observations_json_rows":
            content, _filename, _source_url, _raw_r2 = self._artifact_content(year)
            return ons_census_observation_labels(content)
        if self.parser != "statxplore_table_json_rows":
            return {}
        content, _filename, _source_url, _raw_r2 = self._artifact_content(year)
        return statxplore_field_labels(content)

    def build_source_cells(
        self,
        year: int,
        *,
        source_rows: list[SourceRow] | None = None,
    ) -> list[SourceCell]:
        """Parse the artifact for a year into source-cell records."""
        content, filename, source_url, raw_r2 = self._artifact_content(year)
        artifact = self._source_artifact_metadata(
            content,
            filename,
            source_url,
            raw_r2,
            year=year,
        )
        if self.parser == "xls_used_range":
            return source_cells_from_xls(content, artifact)
        if self.parser == "xlsx_used_range":
            return source_cells_from_xlsx(content, artifact, sheets=self.sheets)
        if self.parser == "xlsx_read_only_used_range":
            return source_cells_from_xlsx(
                content, artifact, sheets=self.sheets, read_only=True
            )
        if self.parser == "xlsx_numeric_text_used_range":
            return source_cells_from_xlsx(
                content, artifact, sheets=self.sheets, coerce_numeric_text=True
            )
        if self.parser == "zip_xlsx_used_range":
            member_content, member_name = self._archive_member_content(
                content,
                suffixes=(".xlsx",),
            )
            member_sha256 = hashlib.sha256(member_content).hexdigest()
            return source_cells_from_xlsx(
                member_content,
                replace(
                    artifact,
                    source_file=f"{filename}!{member_name}",
                    sha256=member_sha256,
                    size_bytes=len(member_content),
                    extraction_method=(
                        f"{artifact.extraction_method}; ZIP member {member_name} "
                        f"from outer SHA-256 {artifact.sha256}"
                    ),
                ),
            )
        if self.parser == "zip_xls_used_range":
            member_content, member_name = self._archive_member_content(
                content,
                suffixes=(".xls",),
            )
            member_sha256 = hashlib.sha256(member_content).hexdigest()
            return source_cells_from_xls(
                member_content,
                replace(
                    artifact,
                    source_file=f"{filename}!{member_name}",
                    sha256=member_sha256,
                    size_bytes=len(member_content),
                    extraction_method=(
                        f"{artifact.extraction_method}; ZIP member {member_name} "
                        f"from outer SHA-256 {artifact.sha256}"
                    ),
                ),
            )
        if self.parser == "zip_ods_used_range":
            member_content, member_name = self._archive_member_content(
                content,
                suffixes=(".ods",),
            )
            member_sha256 = hashlib.sha256(member_content).hexdigest()
            return source_cells_from_ods(
                member_content,
                replace(
                    artifact,
                    source_file=f"{filename}!{member_name}",
                    sha256=member_sha256,
                    size_bytes=len(member_content),
                    extraction_method=(
                        f"{artifact.extraction_method}; ZIP member {member_name} "
                        f"from outer SHA-256 {artifact.sha256}"
                    ),
                ),
            )
        if self.parser == "ods_used_range":
            return source_cells_from_ods(content, artifact)
        if self.parser == "ods_numeric_text_used_range":
            return source_cells_from_ods(
                content,
                artifact,
                coerce_numeric_text=True,
            )
        if self.parser == "html_tables_and_text":
            return source_cells_from_html_tables_and_text(content, artifact)
        if self.parser == "pdf_text_numbers":
            return source_cells_from_pdf_text_numbers(content, artifact)
        if self.parser == "delimited_text_selected_rows":
            return source_cells_from_delimited_text(
                content,
                artifact,
                sheet_name=self._sheet_name(filename, year=year),
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
                delimiter=self.delimiter,
            )
        if self.parser in {"delimited_text_full_rows", "zip_delimited_text_full_rows"}:
            delimited_content = self._delimited_content(content, filename)
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_delimited_text(
                    delimited_content,
                    artifact,
                    sheet_name=self._sheet_name(filename, year=year),
                    delimiter=self.delimiter,
                    header_row=self.header_row,
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "xlsx_table_full_rows":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_xlsx_table(
                    content,
                    artifact,
                    sheet_name=self._sheet_name(filename, year=year),
                    header_row=self.header_row,
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "json_table_full_rows":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_json_table(
                    content,
                    artifact,
                    sheet_name=self._sheet_name(filename, year=year),
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "json_stat_2_full_rows":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_json_stat_2(
                    content,
                    artifact,
                    sheet_name=self._sheet_name(filename, year=year),
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "census_acs_s0101_age_json_rows":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_census_acs_s0101_age_json(
                    content,
                    artifact,
                    sheet_name=self._sheet_name(filename, year=year),
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "census_b01001_female_age_json_rows":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_census_b01001_female_age_json(
                    content,
                    artifact,
                    sheet_name=self._sheet_name(filename, year=year),
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "census_acs_s2201_snap_json_rows":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_census_acs_s2201_snap_json(
                    content,
                    artifact,
                    sheet_name=self._sheet_name(filename, year=year),
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "census_acs_s1501_attainment_json_rows":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_census_acs_s1501_attainment_json(
                    content,
                    artifact,
                    sheet_name=self._sheet_name(filename, year=year),
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "cdc_vsrr_live_births_json_rows":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_cdc_vsrr_live_births_json(
                    content,
                    artifact,
                    sheet_name=self._sheet_name(filename, year=year),
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "ons_timeseries_json_years":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_ons_timeseries_json(
                    content,
                    artifact,
                    sheet_name=self.sheet_name or "years",
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "ees_permalink_table_html":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_ees_permalink_table_html(
                    content,
                    artifact,
                    sheet_name=self.sheet_name or "table",
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "kff_state_indicator_gdocs_html_rows":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_kff_state_indicator_gdocs_html(
                    content,
                    artifact,
                    sheet_name=self.sheet_name or "indicator",
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "statxplore_table_json_rows":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_statxplore_table(
                    content,
                    artifact,
                    sheet_name=self.sheet_name or "api_response",
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        if self.parser == "ons_census_observations_json_rows":
            rows = (
                source_rows
                if source_rows is not None
                else source_rows_from_ons_census_observations_json(
                    content,
                    artifact,
                    sheet_name=self.sheet_name or "observations",
                )
            )
            return source_cells_from_source_rows(
                rows,
                selected_rows=tuple(
                    {
                        key: str(_render_value(value, year=year))
                        for key, value in row.items()
                    }
                    for row in self.selected_rows
                ),
            )
        raise ValueError(f"Unsupported source artifact parser: {self.parser}")

    def _source_artifact_metadata(
        self,
        content: bytes,
        filename: str,
        source_url: str,
        raw_r2: dict[str, str],
        *,
        year: int,
    ) -> SourceArtifactMetadata:
        return SourceArtifactMetadata(
            source_name=self.source_name,
            source_table=_render_string(self.source_table, year=year),
            source_file=filename,
            url=source_url,
            vintage=_render_string(self.vintage, year=year),
            sha256=hashlib.sha256(content).hexdigest(),
            size_bytes=len(content),
            extracted_at=self.extracted_at,
            extraction_method=self.extraction_method,
            raw_r2_bucket=raw_r2.get("bucket"),
            raw_r2_key=raw_r2.get("key"),
            raw_r2_uri=raw_r2.get("uri"),
        )

    def _artifact_content(
        self,
        year: int,
    ) -> tuple[bytes, str, str, dict[str, str]]:
        manifest_path = files(self.resource_package).joinpath(
            self.resource_directory,
            self.manifest,
        )
        with manifest_path.open("r", encoding="utf-8") as file:
            manifest = safe_load_yaml(file)
        spec = _year_mapping(manifest["files"], self.artifact_year or year)
        artifact_path = files(self.resource_package).joinpath(
            self.resource_directory,
            spec["filename"],
        )
        content = _read_source_artifact_content(artifact_path, spec)
        expected_sha = spec.get("sha256")
        if expected_sha:
            _validate_source_artifact_sha(
                content,
                expected_sha=str(expected_sha),
                filename=str(spec["filename"]),
            )
        storage = spec.get("storage") if isinstance(spec, dict) else None
        raw_r2 = storage.get("r2") if isinstance(storage, dict) else {}
        return content, spec["filename"], spec["source_url"], raw_r2 or {}

    def _sheet_name(self, filename: str, *, year: int) -> str:
        if self.sheet_name:
            return _render_string(self.sheet_name, year=year)
        if self.archive_member:
            return self.archive_member
        return Path(filename).stem

    def _delimited_content(self, content: bytes, filename: str) -> bytes:
        if self.parser != "zip_delimited_text_full_rows":
            return content
        member, _member_name = self._archive_member_content(
            content,
            suffixes=(".csv", ".txt", ".tsv"),
        )
        return member

    def _archive_member_content(
        self,
        content: bytes,
        *,
        suffixes: tuple[str, ...],
    ) -> tuple[bytes, str]:
        with ZipFile(BytesIO(content)) as archive:
            member = self.archive_member or _single_archive_member(
                archive,
                suffixes=suffixes,
            )
            return archive.read(member), member


@dataclass(frozen=True)
class SourcePackageIssue:
    """One source-package authoring issue."""

    code: str
    message: str
    record_set_id: str | None = None
    row_id: str | None = None
    measure_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable issue."""
        return {
            key: value
            for key, value in {
                "code": self.code,
                "message": self.message,
                "record_set_id": self.record_set_id,
                "row_id": self.row_id,
                "measure_id": self.measure_id,
            }.items()
            if value is not None
        }


@dataclass(frozen=True)
class SourcePackageValidationReport:
    """Validation report for one declarative source package."""

    package_id: str | None
    package_path: str
    year: int
    counts: dict[str, int]
    errors: tuple[SourcePackageIssue, ...]
    warnings: tuple[SourcePackageIssue, ...] = ()

    @property
    def valid(self) -> bool:
        """Whether the package has no validation errors."""
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""
        return {
            "valid": self.valid,
            "package_id": self.package_id,
            "package_path": self.package_path,
            "year": self.year,
            "counts": self.counts,
            "errors": [issue.to_dict() for issue in self.errors],
            "warnings": [issue.to_dict() for issue in self.warnings],
        }


@dataclass(frozen=True)
class SourcePackageScaffoldReport:
    """Report for a scaffolded source package."""

    package_id: str
    source_id: str
    package_path: str
    source_package_path: str
    replaced: bool

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""
        return {
            "package_id": self.package_id,
            "source_id": self.source_id,
            "package_path": self.package_path,
            "source_package_path": self.source_package_path,
            "replaced": self.replaced,
        }


@dataclass(frozen=True)
class DeclarativeRecordSet:
    """One YAML record-set payload that compiles to source-record specs."""

    payload: dict[str, Any]

    def to_record_set_spec(self, year: int) -> SourceRecordSetSpec:
        """Compile this YAML payload into the core record-set spec."""
        provenance_class, survey_instrument = _provenance_fields_from_mapping(
            self.payload
        )
        rows = tuple(
            _row_from_mapping(row, year=year)
            for row in _required(self.payload, "rows", "record_set")
        )
        measures = tuple(
            _measure_from_mapping(measure, year=year)
            for measure in _required(self.payload, "measures", "record_set")
            if _mapping_applies_to_year(measure, year=year, context="measure")
        )
        spec = SourceRecordSetSpec(
            record_set_id=_render_required_string(
                self.payload,
                "record_set_id",
                year=year,
            ),
            record_set_spec_id=_required(
                self.payload,
                "record_set_spec_id",
                "record_set",
            ),
            source_record_id_prefix=_render_required_string(
                self.payload,
                "source_record_id_prefix",
                year=year,
            ),
            sheet_name=_record_set_sheet_name_from_mapping(
                self.payload,
                year=year,
            ),
            period_type=_required(self.payload, "period_type", "record_set"),
            period=_record_set_period_from_mapping(self.payload, year=year),
            geography_id=_required(self.payload, "geography_id", "record_set"),
            geography_level=_required(
                self.payload,
                "geography_level",
                "record_set",
            ),
            geography_name=self.payload.get("geography_name"),
            geography_vintage=self.payload.get("geography_vintage"),
            entity=_required(self.payload, "entity", "record_set"),
            entity_role=self.payload.get("entity_role"),
            domain=_required(self.payload, "domain", "record_set"),
            groupby_dimension=_required(
                self.payload,
                "groupby_dimension",
                "record_set",
            ),
            rows=rows,
            measures=measures,
            provenance_class=provenance_class,
            survey_instrument=survey_instrument,
            shared_filters={
                key: _render_dimension_value(key, value, year=year)
                for key, value in self.payload.get("shared_filters", {}).items()
            },
            shared_constraints=tuple(
                _constraint_from_mapping(constraint, year=year)
                for constraint in self.payload.get("shared_constraints", ())
            ),
            assertion=_assertion_from_mapping(self.payload),
            period_coverage=_period_coverage_from_mapping(
                self.payload.get("period_coverage"),
                year=year,
            ),
        )
        if "combined_agi_rows" not in self.payload:
            return spec
        groups = tuple(_agi_groups(self.payload, spec.period, rows, measures))
        return _CombinedAGIRecordSet(**vars(spec), groups=groups)


_Group = tuple[str, int, int] | tuple[str, int, int, str, str]


@dataclass(frozen=True)
class _CombinedAGIRecordSet(SourceRecordSetSpec):
    # Include the active selections in the existing layout hash.
    groups: tuple[_Group, ...] = ()


def _agi_groups(
    payload: dict[str, Any],
    year: int | str,
    rows: tuple[SourceRecordSetRow, ...],
    measures: tuple[SourceRecordSetMeasure, ...],
) -> Iterator[_Group]:
    """Select by the published period, including when a later build pins it."""
    groups = payload["combined_agi_rows"]
    if not isinstance(groups, list) or not groups:
        raise ValueError("combined_agi_rows must be a non-empty list")
    declared = {m["measure_id"]: m for m in payload["measures"]}
    active = {m.measure_id for m in measures}
    available = {row.row_number for row in rows if row.table_record_kind == "detail"}
    seen = set()
    for group in groups:
        fields = {"year", "measures", "rows"}
        if payload["groupby_dimension"] != "us:statutes/26/62#adjusted_gross_income":
            fields.update({"value_id", "label"})
        if not isinstance(group, dict) or set(group) != fields:
            raise ValueError("combined_agi_rows requires year, measures and rows")
        period, names, span = group["year"], group["measures"], group["rows"]
        if (
            type(period) is not int
            or not isinstance(names, list)
            or not names
            or not isinstance(span, list)
            or len(span) != 2
            or any(type(n) is not int or n not in available for n in span)
            or span[0] >= span[1]
        ):
            raise ValueError(f"Invalid combined_agi_rows entry: {group}")
        if any(
            not isinstance(group[k], str) or not group[k].strip()
            for k in ("value_id", "label")
            if k in group
        ):
            raise ValueError("Invalid combined_agi_rows class")
        start, end = span
        for name in names:
            if not isinstance(name, str) or name not in declared:
                raise ValueError(f"Unknown combined_agi_rows measure: {name}")
            if period not in declared[name].get("column_by_year", [payload["period"]]):
                raise ValueError(f"Invalid combined_agi_rows year for {name}: {period}")
            for number in range(start, end + 1):
                key = (period, name, number)
                if number not in available or key in seen:
                    raise ValueError(f"Missing or overlapping combined_agi_rows: {key}")
                seen.add(key)
            if period == year:
                if name not in active:
                    raise ValueError(f"Inactive combined_agi_rows measure: {name}")
                if "value_id" in group:
                    yield name, start, end, group["value_id"], group["label"]
                else:
                    yield name, start, end


def _combined_agi_row(rows: list[SourceRecordSetRow]) -> SourceRecordSetRow:
    first, last = rows[0], rows[-1]
    for left, right in zip(rows, rows[1:]):
        upper = [c.value for c in left.constraints if c.operator == "<"]
        lower = [c.value for c in right.constraints if c.operator == ">="]
        if len(upper) != 1 or upper != lower:
            raise ValueError("combined_agi_rows must be contiguous AGI classes")
    if any(
        r.row_end_number is not None
        or r.filters.get("income_range") != r.value_id
        or not r.constraints
        or any(
            c.variable != "us:statutes/26/62#adjusted_gross_income"
            or c.operator not in {">=", "<"}
            for c in r.constraints
        )
        for r in rows
    ):
        raise ValueError("combined_agi_rows requires single AGI detail rows")
    bounds = tuple(c for c in first.constraints if c.operator == ">=") + tuple(
        c for c in last.constraints if c.operator == "<"
    )
    if not bounds or (
        len(bounds) == 1
        and not (first.value_id.startswith("under_") or last.value_id.endswith("_plus"))
    ):
        raise ValueError("combined_agi_rows needs at least one outer bound")
    low = first.value_id.split("_to_")[0]
    high = last.value_id.split("_to_")[-1]
    if first.value_id.startswith("under_"):
        value_id = f"under_{high}"
        label = f"Under ${bounds[0].value:,}"
    elif last.value_id.endswith("_plus"):
        value_id = f"{low}_plus"
        label = f"${bounds[0].value:,} or more"
    else:
        value_id = f"{low}_to_{high}"
        label = f"${bounds[0].value:,} under ${bounds[1].value:,}"
    filters = dict(first.filters, income_range=value_id)
    filters.pop("agi_upper_usd", None)
    if "agi_upper_usd" in last.filters:
        filters["agi_upper_usd"] = last.filters["agi_upper_usd"]
    headers = tuple(r.expected_row_header or r.label for r in rows)
    return replace(
        first,
        value_id=value_id,
        label=label,
        row_end_number=last.row_number,
        filters=filters,
        constraints=bounds,
        expected_row_header=headers[0],
        range_label_guards=(SourceRecordSetRangeLabelGuard("A", headers),),
    )


def _package_record_specs(record_set: SourceRecordSetSpec) -> list[SourceRecordSpec]:
    """Retain the rectangular source region but replace grouped cells at expansion."""
    specs = compile_source_record_set_specs(record_set)
    if not isinstance(record_set, _CombinedAGIRecordSet):
        return specs

    rows = {r.row_number: r for r in record_set.rows}
    measures = {m.measure_id: m for m in record_set.measures}
    replacements = {}
    for name, start, end, *joint in record_set.groups:
        members = [rows[i] for i in range(start, end + 1)]
        measure = measures[name]
        if joint:
            value_id, label = joint
            dimension = record_set.groupby_dimension
            if any(
                r.row_end_number is not None or r.filters != {dimension: r.value_id}
                for r in members
            ):
                raise ValueError("combined_agi_rows requires single class rows")
            headers = tuple(r.expected_row_header or r.label for r in members)
            row = replace(
                members[0],
                value_id=value_id,
                label=label,
                filters={dimension: value_id},
                constraints=(
                    AggregateConstraint(dimension, "==", value_id, label=label),
                ),
                row_end_number=end,
                range_label_guards=(SourceRecordSetRangeLabelGuard("A", headers),),
            )
        else:
            row = _combined_agi_row(members)
        # The IRS stores the published sum first. Refuse a range if a later
        # cell is no longer a zero placeholder.
        row = replace(
            row,
            guard_cells=row.guard_cells
            + tuple(
                SourceRecordSetRowGuard(
                    measure.column, 0, r.row_number, "combined class zero"
                )
                for r in members[1:]
            ),
        )
        note = (
            "IRS ** combined these "
            + ("" if joint else "AGI ")
            + "classes to prevent disclosure: "
            + ", ".join(r.label for r in members)
            + ". The split is not published."
        )
        evidence = " ".join(filter(None, (measure.concept_evidence_notes, note)))
        (combined,) = compile_source_record_set_specs(
            replace(
                record_set,
                rows=(row,),
                measures=(replace(measure, concept_evidence_notes=evidence),),
            )
        )
        for member in members:
            replacements[member.value_id, name] = None
        replacements[members[0].value_id, name] = replace(
            combined,
            layout=replace(
                combined.layout,
                record_set_spec_hash=specs[0].layout.record_set_spec_hash,
            ),
        )
    return [
        result
        for spec in specs
        if (
            result := replacements.get(
                (spec.layout.groupby_value_id, spec.layout.measure_id), spec
            )
        )
        is not None
    ]


@dataclass(frozen=True)
class SourcePackage:
    """A declarative Chronicle source package."""

    package_id: str
    label: str | None
    artifact: SourceArtifactSpec
    record_sets: tuple[DeclarativeRecordSet, ...]
    package_path: Path
    # Declared labels for dimensions and values the parser cannot recover
    # (chronicle#261); see chronicle.dimension_labels for the other sources.
    dimension_labels: dict[str, str] | None = None
    dimension_value_labels: dict[str, dict[str, str]] | None = None
    # Memo of artifact_year_restamp_issues by build year. The verdict depends
    # only on the package's declarations, which a loaded package never changes.
    _restamp_issues_by_year: dict[Any, tuple[SourcePackageIssue, ...]] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )

    def build_source_rows(self, year: int) -> list[SourceRow]:
        """Build full source rows for row-oriented artifacts."""
        self._require_year_reads_its_own_data(year)
        return self.artifact.build_source_rows(year)

    def build_source_cells(
        self,
        year: int,
        *,
        source_rows: list[SourceRow] | None = None,
    ) -> list[SourceCell]:
        """Build whole-artifact source cells for this package."""
        self._require_year_reads_its_own_data(year)
        return self.artifact.build_source_cells(year, source_rows=source_rows)

    def build_source_record_set_specs(
        self,
        year: int,
    ) -> list[SourceRecordSetSpec]:
        """Build compact record-set specs for this package."""
        self._require_year_reads_its_own_data(year)
        return self._compile_record_set_specs(year)

    def _compile_record_set_specs(self, year: int) -> list[SourceRecordSetSpec]:
        """Compile record-set specs without the artifact-year restamp guard."""
        return [record_set.to_record_set_spec(year) for record_set in self.record_sets]

    def _require_year_reads_its_own_data(self, year: int) -> None:
        """Refuse a build whose year would only relabel the pinned artifact."""
        issues = artifact_year_restamp_issues(self, year)
        if issues:
            raise ArtifactYearRestampError(self, year, issues)

    def build_source_regions(self, year: int):
        """Build source-region specs implied by the package record sets."""
        regions = []
        for spec in self.build_source_record_set_specs(year):
            regions.extend(source_regions_from_record_set_spec(spec))
        return regions

    def build_source_record_specs(self, year: int) -> list[SourceRecordSpec]:
        """Build atomic source-record specs for this package."""
        specs: list[SourceRecordSpec] = []
        for record_set in self.build_source_record_set_specs(year):
            specs.extend(_package_record_specs(record_set))
        return specs

    def build_source_records(
        self,
        year: int,
        *,
        cells: list[SourceCell] | None = None,
        source_rows: list[SourceRow] | None = None,
    ) -> list[SourceRecord]:
        """Resolve package source-record specs against source cells."""
        if cells is None:
            cells = self.build_source_cells(year, source_rows=source_rows)
        cells_by_sheet_address = build_cells_by_sheet_address(cells)
        return [
            resolve_source_record(
                cells,
                spec,
                cells_by_sheet_address=cells_by_sheet_address,
            )
            for spec in self.build_source_record_specs(year)
        ]

    def build_facts(
        self,
        year: int,
        *,
        cells: list[SourceCell] | None = None,
        source_rows: list[SourceRow] | None = None,
    ) -> list[AggregateFact]:
        """Build source-lineaged Chronicle aggregate facts and their labels."""
        if source_rows is None:
            source_rows = self.build_source_rows(year)
        if cells is None:
            cells = self.build_source_cells(year, source_rows=source_rows)
        source = _source_provenance_from_cells(cells)
        facts = []
        for record in self.build_source_records(
            year,
            cells=cells,
            source_rows=source_rows,
        ):
            fact = _fact_from_source_record(record, source)
            facts.append(replace(fact, label=build_label(fact)))
        unused = unused_label_declarations(
            facts,
            dimension_labels=self.dimension_labels,
            dimension_value_labels=self.dimension_value_labels,
        )
        if unused:
            raise ValueError(
                f"Source package {self.package_id!r} declares labels no fact "
                f"uses: {unused}."
            )
        labels = self.dimension_value_labels
        if any("combined_agi_rows" in rs.payload for rs in self.record_sets):
            labels = dict(labels or {})
            income = dict(labels.get("income_range", {}))
            for fact in facts:
                if "income_range" not in fact.filters:
                    continue
                income.setdefault(
                    fact.filters["income_range"], fact.layout.groupby_value_label
                )
            labels["income_range"] = income
        return label_facts(
            facts,
            dimension_labels=self.dimension_labels,
            dimension_value_labels=labels,
            field_labels=self.artifact.source_column_labels(year),
            source_rows=source_rows,
        )


ARTIFACT_YEAR_RESTAMP_CODE = "artifact_year_restamp"

# The declarations that decide what a build reads: which file, sheet and
# selected rows, and per (row, measure) cell the column, rows, header and guard
# expectations and value scaling (_cell_selection). A pinned package always reads
# the file of its ``artifact_year``, so when these render the same at two build
# years, both builds read the same cells. Every other compiled field (period,
# record ids, legal_vintage, filters, constraints, geography, concept and layout
# labels) names or dates the facts built from those cells.
_ARTIFACT_SELECTION_FIELDS = (
    "parser",
    "archive_member",
    "sheets",
    "delimiter",
    "header_row",
)
_ARTIFACT_LABEL_FIELDS = ("vintage", "source_table")
_RESTAMP_MESSAGE_MOVES = 6


class ArtifactYearRestampError(ValueError):
    """A pinned-artifact build whose year would only relabel another year's data.

    ``artifact_year`` pins which file a package reads. When a build at another
    year selects exactly the cells the ``artifact_year`` build selects, every
    ``{year}`` label it renders (period, record ids, vintage, legal_vintage)
    would restamp that file's facts as the requested year.
    """

    def __init__(
        self,
        package: SourcePackage,
        year: int,
        issues: list[SourcePackageIssue] | tuple[SourcePackageIssue, ...],
    ) -> None:
        self.package_id = package.package_id
        self.artifact_year = package.artifact.artifact_year
        self.year = year
        self.issues = tuple(issues)
        more = len(self.issues) - 1
        suffix = f" ({more} more record set(s) affected.)" if more else ""
        super().__init__(f"{self.issues[0].message}{suffix}")


def artifact_year_restamp_issues(
    package: SourcePackage,
    year: int,
) -> list[SourcePackageIssue]:
    """Return restamp issues for building a pinned package at ``year``.

    A package pinned to ``artifact_year`` A reads A's file at every build year.
    A build at year Y != A is a restamp when a record set selects the same cells
    at Y as at A (same artifact and record-set selection) while any label the
    build renders differs, such as the period, record ids, artifact vintage or
    legal_vintage. Packages whose selection follows the year
    (``column_by_year``, ``sheet_name_by_year``, ``selected_rows`` that filter
    on ``{year}``, or a guard cell whose expected value follows the year) pass;
    a build at a year their file does not cover then fails with its own error.
    The check compiles record-set specs only and never parses the artifact.
    """
    artifact_year = package.artifact.artifact_year
    if (
        artifact_year is None
        or not isinstance(year, int)
        or isinstance(year, bool)
        or year == artifact_year
    ):
        return []
    cached = package._restamp_issues_by_year.get(year)
    if cached is None:
        cached = tuple(_restamp_issues(package, year, artifact_year))
        package._restamp_issues_by_year[year] = cached
    return list(cached)


def _restamp_issues(
    package: SourcePackage,
    year: int,
    artifact_year: int,
) -> list[SourcePackageIssue]:
    if not _declarations_depend_on_year(package):
        return []  # every declaration renders the same at every year
    artifact = package.artifact
    try:
        if _artifact_selection(artifact, year) != _artifact_selection(
            artifact, artifact_year
        ):
            return []
        entries_at_year = _selected_row_entries(artifact, year)
        entries_at_artifact_year = _selected_row_entries(artifact, artifact_year)
        specs_at_year = package._compile_record_set_specs(year)
        specs_at_artifact_year = package._compile_record_set_specs(artifact_year)
    except (KeyError, TypeError, ValueError):
        # A declaration that renders or compiles at only one of the two years
        # selects by year (for example a column_by_year without that year). A
        # build at a year that cannot compile fails with its own error.
        return []
    sheet_selects = _sheet_name_selects(artifact)
    artifact_moves = []
    label_fields = _ARTIFACT_LABEL_FIELDS + (
        ("sheet_name",) if _artifact_sheet_role(artifact) == "label" else ()
    )
    for name in label_fields:
        value = getattr(artifact, name)
        at_artifact_year = _render_string(value, year=artifact_year) if value else value
        at_year = _render_string(value, year=year) if value else value
        if at_artifact_year != at_year:
            artifact_moves.append((f"artifact.{name}", at_artifact_year, at_year))
    issues = []
    for spec_at_year, spec_at_artifact_year in zip(
        specs_at_year,
        specs_at_artifact_year,
        strict=True,
    ):
        moves = _restamped_cell_moves(
            spec_at_year,
            spec_at_artifact_year,
            entries_at_year=entries_at_year,
            entries_at_artifact_year=entries_at_artifact_year,
            sheet_selects=sheet_selects,
        )
        if moves is None:
            continue
        moves = [*artifact_moves, *moves]
        if not moves:
            continue
        issues.append(
            SourcePackageIssue(
                code=ARTIFACT_YEAR_RESTAMP_CODE,
                message=_restamp_message(
                    package,
                    year=year,
                    artifact_year=artifact_year,
                    record_set_id=spec_at_artifact_year.record_set_id,
                    moves=moves,
                ),
                record_set_id=spec_at_year.record_set_id,
            )
        )
    return issues


def _restamped_cell_moves(
    spec_at_year: SourceRecordSetSpec,
    spec_at_artifact_year: SourceRecordSetSpec,
    *,
    entries_at_year: tuple[Any, ...],
    entries_at_artifact_year: tuple[Any, ...],
    sheet_selects: bool,
) -> list[tuple[str, Any, Any]] | None:
    """The record set's moved fields when some cell is read alike at both years.

    A record set builds one fact per (row, measure) cell. A cell is read alike
    when its row, its measure, its guard cells, the record set's sheet (for a
    spreadsheet) and the ``selected_rows`` entries its rows come from all
    render the same at both years. Returns ``None`` when no cell is read alike.
    Otherwise it returns every field of the record set that differs. Each
    fact carries ``layout.record_set_spec_hash``, a hash of the whole compiled
    record set, so any difference relabels the alike cells' facts. One
    year-selected measure beside a fixed one, or one ``{year}`` selected row
    beside a fixed one, therefore no longer hides the fixed cells
    (chronicle#292 review).
    """

    if sheet_selects and spec_at_year.sheet_name != spec_at_artifact_year.sheet_name:
        return None
    alike = any(
        _cell_selection(row_at_year, measure_at_year, entries_at_year)
        == _cell_selection(
            row_at_artifact_year, measure_at_artifact_year, entries_at_artifact_year
        )
        for row_at_year, row_at_artifact_year in zip(
            spec_at_year.rows, spec_at_artifact_year.rows, strict=True
        )
        for measure_at_year, measure_at_artifact_year in zip(
            spec_at_year.measures, spec_at_artifact_year.measures, strict=True
        )
    )
    if not alike:
        return None
    return _changed_leaves(asdict(spec_at_artifact_year), asdict(spec_at_year))


def _cell_selection(
    row: Any, measure: Any, entries: tuple[Any, ...]
) -> tuple[Any, ...]:
    """What one (row, measure) cell reads, resolved as the compiler resolves it.

    ``compile_source_record_set_specs`` reads ``row.column or measure.column``
    and lets a row's column-header expectation override the measure's, so a
    fixed row column is read alike even when the measure's column follows the
    year.
    """

    referenced = {row.row_number}
    if row.row_end_number:
        referenced.update(range(row.row_number, row.row_end_number + 1))
    referenced.update(
        guard.row
        for guard in row.guard_cells
        if isinstance(guard.row, int) and not isinstance(guard.row, bool)
    )
    return (
        row.column or measure.column,
        (
            row.expected_column_header_row
            if row.expected_column_header_row is not None
            else measure.expected_column_header_row
        ),
        (
            row.expected_column_header
            if row.expected_column_header is not None
            else measure.expected_column_header
        ),
        row.row_number,
        row.row_end_number,
        row.value_scale,
        row.expected_row_header,
        row.expected_row_header_column,
        measure.divisor_column,
        measure.value_scale,
        measure.round_to,
        measure.expected_cell_type,
        tuple(
            (guard.column, guard.expected_value, guard.row) for guard in row.guard_cells
        ),
        tuple(
            (guard.column, guard.expected_values) for guard in row.range_label_guards
        ),
        tuple(
            _selected_row_entry(entries, row_number)
            for row_number in sorted(number for number in referenced if number)
        ),
    )


def _selected_row_entries(artifact: SourceArtifactSpec, year: int) -> tuple[Any, ...]:
    return tuple(
        tuple((key, str(_render_value(value, year=year))) for key, value in row.items())
        for row in artifact.selected_rows
    )


def _selected_row_entry(entries: tuple[Any, ...], row_number: int) -> Any:
    # A selected_rows extract numbers its rows from 2 in declaration order
    # (row 1 is the header): row r reads entry r - 2.
    if not entries:
        return None
    index = row_number - 2
    return entries[index] if 0 <= index < len(entries) else ("row", row_number)


def _sheet_name_selects(artifact: SourceArtifactSpec) -> bool:
    """Whether a record set's sheet name picks data (a spreadsheet) or only labels.

    Delimited text, JSON, HTML and PDF parsers name a virtual sheet; reading the
    same bytes under another sheet name reads the same cells.
    """

    parser = str(artifact.parser or "")
    return any(kind in parser for kind in ("xls", "ods"))


def _artifact_sheet_role(artifact: SourceArtifactSpec) -> str:
    """What the artifact-level ``sheet_name`` does for this parser.

    ``xlsx_table_full_rows`` reads the named sheet ("selects"). The used-range
    spreadsheet parsers never read it; their record sets name the sheet
    ("unused"). Every other parser names a virtual sheet with it, a label on
    each cell ("label").
    """

    parser = str(artifact.parser or "")
    if parser == "xlsx_table_full_rows":
        return "selects"
    if "used_range" in parser:
        return "unused"
    return "label"


def _declarations_depend_on_year(package: SourcePackage) -> bool:
    """Whether any declaration renders ``{year}``/``{filing_year}`` or is by-year."""
    return _mentions_year(asdict(package.artifact)) or any(
        _mentions_year(record_set.payload) for record_set in package.record_sets
    )


def _mentions_year(value: Any) -> bool:
    if isinstance(value, str):
        return "{year" in value or "{filing_year" in value
    if isinstance(value, dict):
        return any(
            (isinstance(key, str) and key.endswith("_by_year")) or _mentions_year(item)
            for key, item in value.items()
        )
    if isinstance(value, list | tuple):
        return any(_mentions_year(item) for item in value)
    return False


def _artifact_selection(artifact: SourceArtifactSpec, year: int) -> tuple[Any, ...]:
    """What the artifact reads apart from ``selected_rows`` (compared per row)."""

    sheet_name = None
    if artifact.sheet_name and _artifact_sheet_role(artifact) == "selects":
        sheet_name = _render_string(artifact.sheet_name, year=year)
    return (
        tuple(getattr(artifact, name) for name in _ARTIFACT_SELECTION_FIELDS),
        sheet_name,
        len(artifact.selected_rows),
    )


def _changed_leaves(
    before: Any,
    after: Any,
    path: str = "",
) -> list[tuple[str, Any, Any]]:
    if isinstance(before, dict) and isinstance(after, dict):
        changes = []
        for key in dict.fromkeys([*before, *after]):
            child = f"{path}.{key}" if path else str(key)
            changes.extend(_changed_leaves(before.get(key), after.get(key), child))
        return changes
    if (
        isinstance(before, list | tuple)
        and isinstance(after, list | tuple)
        and len(before) == len(after)
    ):
        changes = []
        for index, (item_before, item_after) in enumerate(
            zip(before, after, strict=True)
        ):
            changes.extend(_changed_leaves(item_before, item_after, f"{path}[{index}]"))
        return changes
    return [] if before == after else [(path, before, after)]


def _restamp_message(
    package: SourcePackage,
    *,
    year: int,
    artifact_year: int,
    record_set_id: str,
    moves: list[tuple[str, Any, Any]],
) -> str:
    shown = "; ".join(
        f"{path} {before!r} -> {after!r}"
        for path, before, after in moves[:_RESTAMP_MESSAGE_MOVES]
    )
    if len(moves) > _RESTAMP_MESSAGE_MOVES:
        shown += f"; and {len(moves) - _RESTAMP_MESSAGE_MOVES} more"
    return (
        f"Source package {package.package_id!r} pins artifact_year "
        f"{artifact_year}, so a build at year {year} reads the same cells as "
        f"the {artifact_year} build of record set {record_set_id!r} but "
        f"relabels them: {shown}. Write year labels as literals (for example "
        f"period: '{artifact_year}'), or select the year's data with "
        "column_by_year, sheet_name_by_year or a {year}-templated "
        "selected_rows filter."
    )


def load_source_package(source: str | Path) -> SourcePackage:
    """Load a declarative source package from an alias, directory, or YAML file."""
    path = resolve_source_package_path(source)
    with path.open("r", encoding="utf-8") as file:
        payload = safe_load_yaml(file)
    schema_version = _required(payload, "schema_version", str(path))
    source_package_schema = SCHEMA_IDS["source_package"]
    if schema_version not in source_package_schema.accepted:
        raise ValueError(
            f"Unsupported source package schema: {schema_version!r}; accepted "
            f"forms are {source_package_schema.ledger!r} and "
            f"{source_package_schema.chronicle!r}"
        )
    package_dir = path.parent
    return SourcePackage(
        package_id=_required(payload, "package_id", str(path)),
        label=payload.get("label"),
        artifact=_artifact_from_mapping(
            _required(payload, "artifact", str(path)),
        ),
        record_sets=_record_sets_from_mapping(payload, path),
        package_path=package_dir,
        dimension_labels=_dimension_labels_from_mapping(
            payload.get("dimension_labels"),
            context=f"{path}: dimension_labels",
        ),
        dimension_value_labels=_dimension_value_labels_from_mapping(
            payload.get("dimension_value_labels"),
            context=f"{path}: dimension_value_labels",
        ),
    )


def _dimension_labels_from_mapping(payload: Any, *, context: str) -> dict[str, str]:
    """Load one ``id: label`` block with string ids and non-empty labels.

    Ids must be strings in YAML: an unquoted ``No`` or ``Yes`` loads as a
    boolean and would label a value that does not exist.
    """
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise TypeError(f"{context} must be a mapping.")
    labels = {}
    for key, label in payload.items():
        if not isinstance(key, str) or not key:
            raise TypeError(
                f"{context}: id {key!r} must be a quoted, non-empty string."
            )
        if not isinstance(label, str) or not label.strip():
            raise TypeError(f"{context}.{key}: label must be a non-empty string.")
        labels[key] = label.strip()
    return labels


def _dimension_value_labels_from_mapping(
    payload: Any,
    *,
    context: str,
) -> dict[str, dict[str, str]]:
    """Load the ``dimension id: {value id: label}`` block of a package."""
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise TypeError(f"{context} must be a mapping.")
    value_labels = {}
    for dimension_id, labels in payload.items():
        if not isinstance(dimension_id, str) or not dimension_id:
            raise TypeError(
                f"{context}: dimension id {dimension_id!r} must be a quoted, "
                "non-empty string."
            )
        value_labels[dimension_id] = _dimension_labels_from_mapping(
            labels,
            context=f"{context}.{dimension_id}",
        )
    return value_labels


def try_load_source_package(source: str | Path) -> SourcePackage | None:
    """Return a declarative package if the source reference resolves to one."""
    try:
        return load_source_package(source)
    except FileNotFoundError:
        return None


def _row_value_label_issues(
    record_sets: Sequence[SourceRecordSetSpec],
    declared_value_labels: Mapping[str, Mapping[str, str]],
    *,
    package_path: Path | None = None,
) -> list[SourcePackageIssue]:
    """Refuse a groupby value the package's rows label two ways (chronicle#376).

    Each row's ``label:`` becomes its facts' value label unless Chronicle's
    register lists the value or the package declares one label for it in
    ``dimension_value_labels``; the rows' wording is then kept as the
    package's own, in ``package_dimension_value_labels``. Otherwise rows
    that word one value differently would give its facts two labels, which
    ``build-bundle`` refuses. This finds it from the package file alone, at
    any build year.
    """

    labels_by_value: dict[tuple[str, str], set[str]] = {}
    record_sets_by_value: dict[tuple[str, str], list[str]] = {}
    for record_set in record_sets:
        groupby = (record_set.groupby_dimension or "").strip()
        if not groupby:
            continue
        for row in record_set.rows:
            label = (row.label or "").strip()
            if not label:
                continue
            value_id = dimension_value_id(row.value_id)
            if canonical_value_label(groupby, value_id) or (
                declared_value_labels.get(groupby, {}).get(value_id)
            ):
                continue
            labels_by_value.setdefault((groupby, value_id), set()).add(label)
            record_sets_by_value.setdefault((groupby, value_id), []).append(
                record_set.record_set_id
            )
    where = f" in {_display_package_path(package_path)}" if package_path else ""
    return [
        SourcePackageIssue(
            code="conflicting_value_label",
            message=(
                f"Dimension {dimension_id!r} value {value_id!r} is labelled "
                f"{sorted(labels)!r} by the rows of this package{where}. "
                f"{in_package_value_label_remedy(dimension_id, value_id)}"
            ),
            record_set_id=record_sets_by_value[(dimension_id, value_id)][0],
            row_id=value_id,
        )
        for (dimension_id, value_id), labels in sorted(labels_by_value.items())
        if len(labels) > 1
    ]


def _declared_value_label_register_issues(
    declared_value_labels: Mapping[str, Mapping[str, Any]],
    *,
    package_path: Path | None = None,
) -> list[SourcePackageIssue]:
    """Refuse a declaration that Chronicle's register contradicts (chronicle#376).

    Every fact takes the register's label for a value it lists, so a package
    declaration with other text would never reach a fact and would mislead
    whoever reads the package file. The register is the one source of those
    labels; the package's rows keep their own wording.
    """

    where = f" in {_display_package_path(package_path)}" if package_path else ""
    return [
        SourcePackageIssue(
            code="declared_value_label_differs_from_register",
            message=(
                f"dimension_value_labels.{dimension_id}.{value_id} declares "
                f"{declared!r}{where}, but Chronicle's register "
                f"({REGISTER_DISPLAY_PATH}) labels this value {canonical!r}, "
                "and every fact takes the register's label (chronicle#376). "
                f"Change the declaration to {canonical!r}."
            ),
            row_id=value_id,
        )
        for dimension_id, value_id, declared, canonical in (
            declared_value_label_issues(declared_value_labels)
        )
    ]


def _display_package_path(package_path: str | Path) -> str:
    """Return a package file's path relative to the repository when it can."""

    path = Path(package_path)
    if path.is_dir():
        path = path / "source_package.yaml"
    try:
        return str(path.resolve().relative_to(Path(__file__).resolve().parents[1]))
    except ValueError:
        return str(path)


def validate_source_package(
    source: str | Path,
    *,
    year: int = 2023,
) -> SourcePackageValidationReport:
    """Validate declarative package structure before a full build-suite run."""
    package_path = _safe_package_path(source)
    errors: list[SourcePackageIssue] = []
    warnings: list[SourcePackageIssue] = []
    counts = {
        "record_set_count": 0,
        "row_count": 0,
        "measure_count": 0,
        "source_record_count": 0,
        "source_region_count": 0,
    }

    try:
        package = load_source_package(source)
    except (FileNotFoundError, KeyError, TypeError, ValueError) as exc:
        errors.append(
            SourcePackageIssue(
                code="source_package_load_failed",
                message=str(exc),
            )
        )
        return SourcePackageValidationReport(
            package_id=None,
            package_path=str(package_path),
            year=year,
            counts=counts,
            errors=tuple(errors),
        )

    try:
        package.artifact._artifact_content(year)
    except (FileNotFoundError, KeyError, OSError, ValueError) as exc:
        errors.append(
            SourcePackageIssue(
                code="source_artifact_unavailable",
                message=str(exc),
            )
        )

    try:
        record_sets = package._compile_record_set_specs(year)
    except (KeyError, TypeError, ValueError) as exc:
        errors.append(
            SourcePackageIssue(
                code="record_set_compile_failed",
                message=str(exc),
            )
        )
        return SourcePackageValidationReport(
            package_id=package.package_id,
            package_path=str(package.package_path),
            year=year,
            counts=counts,
            errors=tuple(errors),
            warnings=tuple(warnings),
        )

    # A pinned package that would only relabel its artifact at this year is
    # invalid here; the build methods refuse it with ArtifactYearRestampError.
    errors.extend(artifact_year_restamp_issues(package, year))
    counts["record_set_count"] = len(record_sets)
    record_set_ids: dict[str, list[int]] = {}
    source_record_ids: dict[str, list[int]] = {}
    for record_set_index, record_set in enumerate(record_sets):
        record_set_ids.setdefault(record_set.record_set_id, []).append(record_set_index)
        counts["row_count"] += len(record_set.rows)
        counts["measure_count"] += len(record_set.measures)
        errors.extend(_validate_record_set_authoring(record_set))
        try:
            counts["source_region_count"] += len(
                source_regions_from_record_set_spec(record_set)
            )
        except ValueError as exc:
            errors.append(
                SourcePackageIssue(
                    code="source_region_compile_failed",
                    message=str(exc),
                    record_set_id=record_set.record_set_id,
                )
            )
        try:
            specs = _package_record_specs(record_set)
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(
                SourcePackageIssue(
                    code="source_record_compile_failed",
                    message=str(exc),
                    record_set_id=record_set.record_set_id,
                )
            )
            continue
        for spec_index, spec in enumerate(specs):
            source_record_ids.setdefault(spec.source_record_id, []).append(spec_index)
            counts["source_record_count"] += 1

    errors.extend(
        _row_value_label_issues(
            record_sets,
            package.dimension_value_labels or {},
            package_path=package.package_path,
        )
    )
    errors.extend(
        _declared_value_label_register_issues(
            package.dimension_value_labels or {},
            package_path=package.package_path,
        )
    )
    for record_set_id, indices in record_set_ids.items():
        if len(indices) > 1:
            errors.append(
                SourcePackageIssue(
                    code="duplicate_record_set_id",
                    message=f"Duplicate record-set ID appears at indices {indices}.",
                    record_set_id=record_set_id,
                )
            )
    for source_record_id, indices in source_record_ids.items():
        if len(indices) > 1:
            errors.append(
                SourcePackageIssue(
                    code="duplicate_source_record_id",
                    message=(
                        "Duplicate compiled source-record ID appears at "
                        f"indices {indices}."
                    ),
                    record_set_id=source_record_id.rsplit(".", 2)[0],
                )
            )

    return SourcePackageValidationReport(
        package_id=package.package_id,
        package_path=str(package.package_path),
        year=year,
        counts=counts,
        errors=tuple(errors),
        warnings=tuple(warnings),
    )


def scaffold_source_package(
    output_dir: str | Path,
    *,
    source_id: str,
    package_id: str,
    source_table: str | None = None,
    resource_package: str = "db",
    resource_directory: str | None = None,
    manifest: str = "manifest.yaml",
    replace_existing: bool = False,
) -> SourcePackageScaffoldReport:
    """Write a starter declarative source package."""
    package_path = Path(output_dir)
    source_package_path = package_path / SOURCE_PACKAGE_FILENAME
    replaced = source_package_path.exists()
    if replaced and not replace_existing:
        raise FileExistsError(f"Source package already exists: {source_package_path}")
    package_path.mkdir(parents=True, exist_ok=True)
    source_package_path.write_text(
        _scaffold_template(
            source_id=source_id,
            package_id=package_id,
            source_table=source_table or "TODO source table title",
            resource_package=resource_package,
            resource_directory=(resource_directory or f"data/{source_id}/TODO_table"),
            manifest=manifest,
        ),
        encoding="utf-8",
    )
    return SourcePackageScaffoldReport(
        package_id=package_id,
        source_id=source_id,
        package_path=str(package_path),
        source_package_path=str(source_package_path),
        replaced=replaced,
    )


def resolve_source_package_path(source: str | Path) -> Path:
    """Resolve a package alias, directory, or YAML file to source_package.yaml."""
    source_path = Path(source)
    if source_path.exists():
        if source_path.is_dir():
            return source_path / SOURCE_PACKAGE_FILENAME
        return source_path
    alias = SOURCE_PACKAGE_ALIASES.get(str(source))
    if alias is None:
        raise FileNotFoundError(f"Source package not found: {source}")
    repo_path = _repo_root() / "packages" / alias / SOURCE_PACKAGE_FILENAME
    if repo_path.exists():
        return repo_path
    try:
        resource_path = files(SOURCE_PACKAGE_RESOURCE_PACKAGE).joinpath(
            alias,
            SOURCE_PACKAGE_FILENAME,
        )
        with resource_path.open("rb"):
            pass
        return Path(str(resource_path))
    except (FileNotFoundError, ModuleNotFoundError):
        raise FileNotFoundError(f"Source package not found: {source}") from None


class SourcePackageAliasDriftError(RuntimeError):
    """Raised when the alias map and ``packages/*`` layout have drifted.

    Drift means a bundle built from the alias map would be silently
    incomplete (an on-disk package with no alias entry is dropped) or would
    reference a directory that no longer exists (a stale alias). Both are
    reported here rather than silently skipped (see PolicyEngine/chronicle#78).
    """


def source_package_root() -> Path:
    """Return the repository ``packages/`` directory (the authoring surface)."""
    return SOURCE_PACKAGE_ROOT


def discover_source_package_dirs(root: Path | None = None) -> list[Path]:
    """Discover every directory holding a source package under a packages root.

    Returns repo-relative package paths (e.g. ``usda_snap/fy69_to_current``),
    matching the shape of the alias-map values, sorted for determinism. Nested
    members (e.g. ``stats_nz/census_2023_family_type/rc_01``) are found too, so
    the alias-drift guard sees every package a bundle could build. This is the
    authoring surface a complete bundle must cover.

    Symlinked directories are followed at every depth and reported under their
    link path, as the earlier two-level glob did at its two levels;
    ``Path.rglob`` does not follow them by default. Only a link back into its
    own ancestry is not entered, so a cycle ends the walk instead of recursing
    forever.
    """
    packages_root = root if root is not None else source_package_root()
    if not packages_root.exists():
        return []
    discovered: set[Path] = set()
    ancestry: dict[str, frozenset[str]] = {}
    for dirpath, dirnames, filenames in os.walk(packages_root, followlinks=True):
        real = os.path.realpath(dirpath)
        above = ancestry.get(os.path.dirname(dirpath), frozenset())
        if real in above:
            dirnames[:] = []
            continue
        ancestry[dirpath] = above | {real}
        if SOURCE_PACKAGE_FILENAME in filenames:
            discovered.add(Path(dirpath).relative_to(packages_root))
    return sorted(discovered, key=str)


def find_alias_map_drift(
    root: Path | None = None,
    aliases: dict[str, Path] | None = None,
) -> tuple[list[Path], list[Path]]:
    """Report alias/directory drift as ``(missing_dirs, unmapped_dirs)``.

    ``missing_dirs`` are alias targets with no directory on disk (stale
    aliases). ``unmapped_dirs`` are on-disk package directories with no alias
    entry (silently-dropped packages). Both are returned as repo-relative
    package paths, sorted.
    """
    packages_root = root if root is not None else source_package_root()
    alias_map = aliases if aliases is not None else SOURCE_PACKAGE_ALIASES

    discovered = set(discover_source_package_dirs(root=packages_root))
    alias_targets = {Path(target) for target in alias_map.values()}

    missing_dirs = sorted(
        (
            target
            for target in alias_targets
            if not (packages_root / target / SOURCE_PACKAGE_FILENAME).exists()
        ),
        key=str,
    )
    unmapped_dirs = sorted(discovered - alias_targets, key=str)
    return missing_dirs, unmapped_dirs


def assert_alias_map_covers_packages(
    root: Path | None = None,
    aliases: dict[str, Path] | None = None,
) -> None:
    """Fail loudly if the alias map and ``packages/*`` layout have drifted.

    Raises :class:`SourcePackageAliasDriftError` naming every stale alias
    target and every unmapped package directory, so a drifted map cannot
    silently produce a partial bundle.
    """
    missing_dirs, unmapped_dirs = find_alias_map_drift(root=root, aliases=aliases)
    if not missing_dirs and not unmapped_dirs:
        return

    problems: list[str] = []
    if unmapped_dirs:
        listing = ", ".join(str(path) for path in unmapped_dirs)
        problems.append(
            "packages/* directories with no SOURCE_PACKAGE_ALIASES entry "
            f"(would be silently dropped from bundles): {listing}"
        )
    if missing_dirs:
        listing = ", ".join(str(path) for path in missing_dirs)
        problems.append(
            "SOURCE_PACKAGE_ALIASES entries pointing at missing directories "
            f"(stale aliases): {listing}"
        )
    raise SourcePackageAliasDriftError(
        "Source-package alias map has drifted from the packages/* layout. "
        + " ".join(problems)
        + " Re-sync SOURCE_PACKAGE_ALIASES with the packages/* directories."
    )


def _validate_record_set_authoring(
    record_set: SourceRecordSetSpec,
) -> list[SourcePackageIssue]:
    errors: list[SourcePackageIssue] = []
    row_ids: dict[str, list[int]] = {}
    row_ordinals: dict[int, list[int]] = {}
    measure_ids: dict[str, list[int]] = {}
    measure_ordinals: dict[int, list[int]] = {}
    for index, row in enumerate(record_set.rows):
        row_ids.setdefault(row.value_id, []).append(index)
        row_ordinals.setdefault(row.ordinal, []).append(index)
        if row.column is not None and not EXCEL_COLUMN_RE.match(row.column):
            errors.append(
                SourcePackageIssue(
                    code="malformed_row_column",
                    message=("Row column must be an Excel column name like B or AA."),
                    record_set_id=record_set.record_set_id,
                    row_id=row.value_id,
                )
            )
        if _row_needs_constraints(row) and not row.constraints:
            errors.append(
                SourcePackageIssue(
                    code="missing_row_constraints",
                    message=(
                        "Detail row has semantic filters but no first-class "
                        "constraints."
                    ),
                    record_set_id=record_set.record_set_id,
                    row_id=row.value_id,
                )
            )
        errors.extend(_missing_filter_bound_constraints(record_set, row))

    for index, measure in enumerate(record_set.measures):
        measure_ids.setdefault(measure.measure_id, []).append(index)
        measure_ordinals.setdefault(measure.ordinal, []).append(index)
        if not EXCEL_COLUMN_RE.match(measure.column):
            errors.append(
                SourcePackageIssue(
                    code="malformed_measure_column",
                    message=(
                        "Measure column must be an Excel column name like B or AA."
                    ),
                    record_set_id=record_set.record_set_id,
                    measure_id=measure.measure_id,
                )
            )
        if measure.aggregation not in ALLOWED_AGGREGATIONS:
            errors.append(
                SourcePackageIssue(
                    code="malformed_measure_aggregation",
                    message=(
                        "Measure aggregation must be one of "
                        f"{sorted(ALLOWED_AGGREGATIONS)!r}."
                    ),
                    record_set_id=record_set.record_set_id,
                    measure_id=measure.measure_id,
                )
            )
        if measure.concept_relation == "exact" and not (
            measure.concept_evidence_url or measure.concept_evidence_notes
        ):
            errors.append(
                SourcePackageIssue(
                    code="missing_concept_evidence",
                    message="Exact concept alignments need evidence notes or a URL.",
                    record_set_id=record_set.record_set_id,
                    measure_id=measure.measure_id,
                )
            )
        if measure.source_concept and not measure.concept_relation:
            errors.append(
                SourcePackageIssue(
                    code="missing_concept_relation",
                    message="source_concept requires concept_relation.",
                    record_set_id=record_set.record_set_id,
                    measure_id=measure.measure_id,
                )
            )
        if measure.concept_relation and not measure.source_concept:
            errors.append(
                SourcePackageIssue(
                    code="missing_source_concept",
                    message="concept_relation requires source_concept.",
                    record_set_id=record_set.record_set_id,
                    measure_id=measure.measure_id,
                )
            )

    errors.extend(
        _duplicate_issues(
            row_ids,
            code="duplicate_row_id",
            message="Duplicate row ID appears within a record set.",
            record_set_id=record_set.record_set_id,
            row=True,
        )
    )
    errors.extend(
        _duplicate_ordinal_issues(
            row_ordinals,
            code="duplicate_row_ordinal",
            message="Duplicate row ordinal appears within a record set.",
            record_set_id=record_set.record_set_id,
            row=True,
        )
    )
    errors.extend(
        _duplicate_issues(
            measure_ids,
            code="duplicate_measure_id",
            message="Duplicate measure ID appears within a record set.",
            record_set_id=record_set.record_set_id,
            row=False,
        )
    )
    errors.extend(
        _duplicate_ordinal_issues(
            measure_ordinals,
            code="duplicate_measure_ordinal",
            message="Duplicate measure ordinal appears within a record set.",
            record_set_id=record_set.record_set_id,
            row=False,
        )
    )
    return errors


def _row_needs_constraints(row: SourceRecordSetRow) -> bool:
    if row.table_record_kind == "total":
        return False
    return any(
        key not in {"filing_status", "income_range"}
        for key, value in row.filters.items()
        if value not in (None, "all")
    )


def _missing_filter_bound_constraints(
    record_set: SourceRecordSetSpec,
    row: SourceRecordSetRow,
) -> list[SourcePackageIssue]:
    errors: list[SourcePackageIssue] = []
    for suffix, operator in (("_lower_usd", ">="), ("_upper_usd", "<")):
        for filter_key, value in row.filters.items():
            if not filter_key.endswith(suffix):
                continue
            if not any(
                constraint.operator == operator and constraint.value == value
                for constraint in row.constraints
            ):
                errors.append(
                    SourcePackageIssue(
                        code="missing_bound_constraint",
                        message=(
                            f"Filter {filter_key}={value!r} needs a matching "
                            f"{operator} constraint."
                        ),
                        record_set_id=record_set.record_set_id,
                        row_id=row.value_id,
                    )
                )
    return errors


def _duplicate_issues(
    indices_by_value: dict[str, list[int]],
    *,
    code: str,
    message: str,
    record_set_id: str,
    row: bool,
) -> list[SourcePackageIssue]:
    issues = []
    for value, indices in indices_by_value.items():
        if len(indices) <= 1:
            continue
        issues.append(
            SourcePackageIssue(
                code=code,
                message=f"{message} Indices: {indices}.",
                record_set_id=record_set_id,
                row_id=value if row else None,
                measure_id=None if row else value,
            )
        )
    return issues


def _duplicate_ordinal_issues(
    indices_by_value: dict[int, list[int]],
    *,
    code: str,
    message: str,
    record_set_id: str,
    row: bool,
) -> list[SourcePackageIssue]:
    issues = []
    for value, indices in indices_by_value.items():
        if len(indices) <= 1:
            continue
        issue = SourcePackageIssue(
            code=code,
            message=f"{message} Ordinal: {value}; indices: {indices}.",
            record_set_id=record_set_id,
            row_id=str(value) if row else None,
            measure_id=None if row else str(value),
        )
        issues.append(issue)
    return issues


def _artifact_from_mapping(payload: dict[str, Any]) -> SourceArtifactSpec:
    return SourceArtifactSpec(
        source_name=_required(payload, "source_name", "artifact"),
        source_table=_required(payload, "source_table", "artifact"),
        resource_package=_required(payload, "resource_package", "artifact"),
        resource_directory=_required(payload, "resource_directory", "artifact"),
        manifest=_required(payload, "manifest", "artifact"),
        vintage=_required(payload, "vintage", "artifact"),
        extracted_at=_required(payload, "extracted_at", "artifact"),
        extraction_method=_required(payload, "extraction_method", "artifact"),
        parser=payload.get("parser", "xls_used_range"),
        sheet_name=payload.get("sheet_name"),
        archive_member=payload.get("archive_member"),
        artifact_year=(
            int(payload["artifact_year"])
            if payload.get("artifact_year") is not None
            else None
        ),
        delimiter=payload.get("delimiter", ","),
        header_row=int(payload.get("header_row", 1)),
        selected_rows=tuple(payload.get("selected_rows", ())),
        sheets=tuple(payload.get("sheets", ())),
    )


def _row_from_mapping(payload: dict[str, Any], *, year: int) -> SourceRecordSetRow:
    row_column = _optional_excel_column_from_mapping(payload, "column", year=year)
    return SourceRecordSetRow(
        value_id=_required(payload, "value_id", "row"),
        label=_required(payload, "label", "row"),
        ordinal=int(_required(payload, "ordinal", "row")),
        row_number=int(_required(payload, "row_number", "row")),
        row_end_number=(
            int(payload["row_end_number"])
            if payload.get("row_end_number") is not None
            else None
        ),
        column=row_column,
        source_column_id=(
            str(_render_value(payload["source_column_id"], year=year))
            if payload.get("source_column_id") is not None
            else None
        ),
        expected_column_header_row=(
            int(payload["expected_column_header_row"])
            if payload.get("expected_column_header_row") is not None
            else None
        ),
        expected_column_header=_render_value(
            _year_mapping(payload["expected_column_header_by_year"], year)
            if "expected_column_header_by_year" in payload
            else payload["expected_column_header"],
            year=year,
        )
        if "expected_column_header" in payload
        or "expected_column_header_by_year" in payload
        else None,
        geography_id=payload.get("geography_id"),
        geography_level=payload.get("geography_level"),
        geography_name=payload.get("geography_name"),
        geography_vintage=payload.get("geography_vintage"),
        filters={
            key: _render_dimension_value(key, value, year=year)
            for key, value in payload.get("filters", {}).items()
        },
        constraints=tuple(
            _constraint_from_mapping(constraint, year=year)
            for constraint in payload.get("constraints", ())
        ),
        source_row_dimensions={
            str(key): _render_value(value, year=year)
            for key, value in payload.get("source_row_dimensions", {}).items()
        },
        value_scale=_render_value(payload.get("value_scale", 1), year=year),
        source_row_id=payload.get("source_row_id"),
        table_record_kind=payload.get("table_record_kind", "detail"),
        expected_row_header=_render_value(
            payload["expected_row_header"],
            year=year,
        )
        if "expected_row_header" in payload
        else None,
        expected_row_header_column=payload.get("expected_row_header_column"),
        guard_cells=tuple(
            _row_guard_from_mapping(guard, year=year)
            for guard in payload.get("guard_cells", ())
        ),
        range_label_guards=tuple(
            _range_label_guard_from_mapping(guard, year=year)
            for guard in payload.get("range_label_guards", ())
        ),
    )


def _row_guard_from_mapping(
    payload: dict[str, Any],
    *,
    year: int,
) -> SourceRecordSetRowGuard:
    unknown_keys = set(payload) - {"column", "expected_value", "row", "label"}
    if unknown_keys:
        unknown = ", ".join(sorted(unknown_keys))
        raise ValueError(f"Unknown row_guard field(s): {unknown}")
    column = str(_required(payload, "column", "row_guard")).upper()
    if EXCEL_COLUMN_RE.fullmatch(column) is None:
        raise ValueError(f"Malformed row_guard column: {column!r}")
    return SourceRecordSetRowGuard(
        column=column,
        expected_value=_render_value(
            _required(payload, "expected_value", "row_guard"),
            year=year,
        ),
        row=_render_value(payload.get("row", "start"), year=year),
        label=payload.get("label", "row guard"),
    )


def _range_label_guard_from_mapping(
    payload: dict[str, Any],
    *,
    year: int,
) -> SourceRecordSetRangeLabelGuard:
    unknown_keys = set(payload) - {"column", "expected_values", "label"}
    if unknown_keys:
        unknown = ", ".join(sorted(unknown_keys))
        raise ValueError(f"Unknown range_label_guard field(s): {unknown}")
    column = str(_required(payload, "column", "range_label_guard")).upper()
    if EXCEL_COLUMN_RE.fullmatch(column) is None:
        raise ValueError(f"Malformed range_label_guard column: {column!r}")
    expected_values = _range_label_values_from_payload(
        _required(payload, "expected_values", "range_label_guard"),
        year=year,
    )
    _validate_range_label_values(expected_values)
    return SourceRecordSetRangeLabelGuard(
        column=column,
        expected_values=expected_values,
        label=payload.get("label", "range label sequence"),
    )


def _range_label_values_from_payload(
    payload: Any,
    *,
    year: int,
) -> tuple[Any, ...]:
    if isinstance(payload, list):
        return tuple(_render_value(value, year=year) for value in payload)
    if not isinstance(payload, dict):
        raise ValueError("range_label_guard expected_values must be a list or mapping")
    unknown_keys = set(payload) - {"integer_range", "parts"}
    if unknown_keys:
        unknown = ", ".join(sorted(unknown_keys))
        raise ValueError(
            f"Unknown range_label_guard expected_values field(s): {unknown}"
        )
    compact_forms = {"integer_range", "parts"} & set(payload)
    if len(compact_forms) > 1:
        forms = ", ".join(sorted(compact_forms))
        raise ValueError(
            "range_label_guard expected_values must use exactly one compact "
            f"form; got {forms}"
        )
    if "integer_range" in payload:
        return _integer_range_values(payload["integer_range"], year=year)
    if "parts" in payload:
        values = []
        for part in payload["parts"]:
            values.extend(_range_label_values_from_payload(part, year=year))
        return tuple(values)
    raise ValueError("range_label_guard expected_values mapping is empty")


def _validate_range_label_values(values: tuple[Any, ...]) -> None:
    if any(value is None for value in values):
        raise ValueError("range_label_guard expected_values must not contain null")


def _integer_range_values(payload: dict[str, Any], *, year: int) -> tuple[Any, ...]:
    unknown_keys = set(payload) - {"start", "end", "final_value", "extra_values"}
    if unknown_keys:
        unknown = ", ".join(sorted(unknown_keys))
        raise ValueError(f"Unknown integer_range field(s): {unknown}")
    start = int(_render_value(_required(payload, "start", "integer_range"), year=year))
    end = int(_render_value(_required(payload, "end", "integer_range"), year=year))
    if end < start:
        raise ValueError("integer_range end must be greater than or equal to start")
    values: list[Any] = list(range(start, end + 1))
    if "final_value" in payload:
        values[-1] = _render_value(payload["final_value"], year=year)
    if "extra_values" in payload:
        extra_values = payload["extra_values"]
        if not isinstance(extra_values, list):
            extra_values = [extra_values]
        values.extend(_render_value(value, year=year) for value in extra_values)
    return tuple(values)


def _measure_from_mapping(
    payload: dict[str, Any],
    *,
    year: int,
) -> SourceRecordSetMeasure:
    return SourceRecordSetMeasure(
        measure_id=_required(payload, "measure_id", "measure"),
        label=_required(payload, "label", "measure"),
        ordinal=int(_required(payload, "ordinal", "measure")),
        column=_measure_column_from_mapping(payload, year=year),
        concept=_required(payload, "concept", "measure"),
        unit=_required(payload, "unit", "measure"),
        aggregation=_required(payload, "aggregation", "measure"),
        value_scale=_render_value(payload.get("value_scale", 1), year=year),
        divisor_column=payload.get("divisor_column"),
        round_to=(
            _render_value(payload["round_to"], year=year)
            if "round_to" in payload
            else None
        ),
        source_column_id=(
            str(_render_value(payload["source_column_id"], year=year))
            if payload.get("source_column_id") is not None
            else None
        ),
        source_column_dimensions={
            str(key): _render_value(value, year=year)
            for key, value in payload.get("source_column_dimensions", {}).items()
        },
        expected_cell_type=payload.get("expected_cell_type", "number"),
        expected_column_header_row=(
            int(payload["expected_column_header_row"])
            if payload.get("expected_column_header_row") is not None
            else None
        ),
        expected_column_header=_render_value(
            _year_mapping(payload["expected_column_header_by_year"], year)
            if "expected_column_header_by_year" in payload
            else payload["expected_column_header"],
            year=year,
        )
        if "expected_column_header" in payload
        or "expected_column_header_by_year" in payload
        else None,
        source_concept=payload.get("source_concept"),
        concept_relation=payload.get("concept_relation"),
        concept_authority=payload.get("concept_authority"),
        concept_evidence_url=payload.get("concept_evidence_url"),
        concept_evidence_notes=_optional_rendered_string(
            payload.get("concept_evidence_notes"),
            year=year,
        ),
        legal_vintage=(
            _render_string(payload["legal_vintage"], year=year)
            if payload.get("legal_vintage")
            else None
        ),
        filters={
            key: _render_dimension_value(key, value, year=year)
            for key, value in payload.get("filters", {}).items()
        },
        constraints=tuple(
            _constraint_from_mapping(constraint, year=year)
            for constraint in payload.get("constraints", ())
        ),
    )


def _measure_column_from_mapping(payload: dict[str, Any], *, year: int) -> str:
    if "column_by_year" in payload:
        return str(_year_mapping(payload["column_by_year"], year))
    return str(_required(payload, "column", "measure"))


def _optional_excel_column_from_mapping(
    payload: dict[str, Any],
    field: str,
    *,
    year: int,
) -> str | None:
    by_year_field = f"{field}_by_year"
    if by_year_field in payload:
        value = str(_year_mapping(payload[by_year_field], year)).upper()
    elif payload.get(field) is not None:
        value = str(_render_value(payload[field], year=year)).upper()
    else:
        return None
    if EXCEL_COLUMN_RE.fullmatch(value) is None:
        raise ValueError(f"Malformed row {field}: {value!r}")
    return value


def _record_set_period_from_mapping(
    payload: dict[str, Any],
    *,
    year: int,
) -> int | str:
    if "period_by_year" in payload:
        return _period_value(_year_mapping(payload["period_by_year"], year))
    return _period_value(
        _render_value(
            _required(payload, "period", "record_set"),
            year=year,
        )
    )


def _record_set_sheet_name_from_mapping(
    payload: dict[str, Any],
    *,
    year: int,
) -> str:
    if "sheet_name_by_year" in payload:
        return str(_year_mapping(payload["sheet_name_by_year"], year))
    return _render_string(
        str(_required(payload, "sheet_name", "record_set")), year=year
    )


def _period_value(value: Any) -> int | str:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            return int(stripped)
        return stripped
    raise ValueError(f"Unsupported period value: {value!r}")


def _constraint_from_mapping(
    payload: dict[str, Any],
    *,
    year: int,
) -> AggregateConstraint:
    variable = _required(payload, "variable", "constraint")
    return AggregateConstraint(
        variable=variable,
        operator=_required(payload, "operator", "constraint"),
        value=_render_dimension_value(
            variable, _required(payload, "value", "constraint"), year=year
        ),
        unit=payload.get("unit"),
        role=payload.get("role", "filter"),
        label=payload.get("label"),
    )


def _fact_from_source_record(
    record: SourceRecord,
    source: SourceProvenance,
) -> AggregateFact:
    spec = record.spec
    return AggregateFact(
        value=record.value,
        period=PeriodDimension(type=spec.period_type, value=spec.period),
        geography=GeographyDimension(
            level=spec.geography_level,
            id=spec.geography_id,
            vintage=spec.geography_vintage,
            name=spec.geography_name,
        ),
        entity=EntityDimension(name=spec.entity, role=spec.entity_role),
        measure=Measure(
            concept=spec.concept,
            unit=spec.unit,
            source_concept=spec.source_concept,
            concept_relation=spec.concept_relation,
            concept_authority=spec.concept_authority,
            concept_evidence_url=spec.concept_evidence_url,
            concept_evidence_notes=spec.concept_evidence_notes,
            legal_vintage=spec.legal_vintage,
        ),
        aggregation=Aggregation(method=spec.aggregation),
        source=source,
        provenance_class=spec.provenance_class,
        survey_instrument=spec.survey_instrument,
        filters=spec.filters,
        domain=spec.domain,
        source_record_id=record.source_record_id,
        source_cell_keys=record.source_cell_keys,
        source_row_keys=record.source_row_keys,
        constraints=spec.constraints,
        layout=spec.layout,
        assertion=spec.assertion,
        period_coverage=spec.period_coverage,
    )


def _source_provenance_from_cells(cells: list[SourceCell]) -> SourceProvenance:
    artifact = cells[0].artifact
    return SourceProvenance(
        source_name=artifact.source_name,
        source_table=artifact.source_table,
        source_file=artifact.source_file,
        url=artifact.url,
        vintage=artifact.vintage,
        extracted_at=artifact.extracted_at,
        extraction_method="CellSelectorSpec and SourceRecordSpec resolved from cells",
        method_notes=(
            "Each fact carries source_record_id, source_cell_keys, and "
            "source_row_keys when available."
        ),
        source_sha256=artifact.sha256,
        source_size_bytes=artifact.size_bytes,
        raw_r2_bucket=artifact.raw_r2_bucket,
        raw_r2_key=artifact.raw_r2_key,
        raw_r2_uri=artifact.raw_r2_uri,
    )


def _assertion_from_mapping(payload: dict[str, Any]) -> str:
    assertion = payload.get("assertion", DEFAULT_ASSERTION)
    if assertion not in ALLOWED_ASSERTIONS:
        raise ValueError(
            f"record_set assertion must be one of {sorted(ALLOWED_ASSERTIONS)}, "
            f"got {assertion!r}. PolicyEngine-computed values are not Chronicle "
            "facts; only publisher observations and publisher projections are."
        )
    return assertion


def _provenance_fields_from_mapping(
    payload: dict[str, Any],
) -> tuple[str, str | None]:
    if not isinstance(payload, dict):
        raise TypeError("record_set must be a mapping.")
    provenance_class = _required(payload, "provenance_class", "record_set")
    if type(provenance_class) is not str:
        raise TypeError(
            "record_set provenance_class must be a string, "
            f"got {type(provenance_class).__name__}."
        )
    if provenance_class not in ALLOWED_PROVENANCE_CLASSES:
        raise ValueError(
            "record_set provenance_class must be one of "
            f"{sorted(ALLOWED_PROVENANCE_CLASSES)}, got {provenance_class!r}."
        )

    has_survey_instrument = "survey_instrument" in payload
    survey_instrument = payload.get("survey_instrument")
    if provenance_class == "survey_aggregate":
        if not has_survey_instrument:
            raise KeyError("Missing required record_set field: survey_instrument")
        if type(survey_instrument) is not str or not survey_instrument.strip():
            raise TypeError(
                "record_set survey_instrument must be a non-empty string for "
                "survey_aggregate provenance."
            )
        return provenance_class, survey_instrument

    if has_survey_instrument:
        raise ValueError(
            "record_set survey_instrument is forbidden unless provenance_class "
            "is 'survey_aggregate'."
        )
    return provenance_class, None


def _record_sets_from_mapping(
    payload: dict[str, Any],
    path: Path,
) -> tuple[DeclarativeRecordSet, ...]:
    record_sets = _required(payload, "record_sets", str(path))
    if not isinstance(record_sets, list):
        raise TypeError("source package record_sets must be a list.")
    loaded = []
    for index, record_set in enumerate(record_sets):
        try:
            _provenance_fields_from_mapping(record_set)
        except (KeyError, TypeError, ValueError) as exc:
            raise type(exc)(f"record_sets[{index}]: {exc}") from exc
        loaded.append(DeclarativeRecordSet(record_set))
    return tuple(loaded)


def _period_coverage_from_mapping(
    payload: Any,
    *,
    year: int,
) -> PeriodCoverage | None:
    if payload is None:
        return None
    if not isinstance(payload, dict):
        raise ValueError("record_set period_coverage must be a mapping.")
    allowed_keys = {
        "start_date",
        "end_date",
        "basis",
        "source_period_label",
        "accounting_basis",
        "notes",
    }
    unknown = sorted(set(payload) - allowed_keys)
    if unknown:
        raise ValueError(f"record_set period_coverage has unknown keys: {unknown}.")
    return PeriodCoverage(
        **{
            key: _optional_rendered_string(payload.get(key), year=year)
            for key in allowed_keys
        }
    )


def _render_required_string(
    payload: dict[str, Any],
    key: str,
    *,
    year: int,
) -> str:
    return _render_string(_required(payload, key, "record_set"), year=year)


def _render_string(value: str, *, year: int) -> str:
    # Non-integer keys (release/vintage labels used as ``files:`` or
    # ``column_by_year`` keys) are labels, not years: there is no year to
    # interpolate and ``year + 1`` is undefined, so skip ``{year}`` templating
    # rather than crashing (see PolicyEngine/chronicle#79).
    if not isinstance(year, int):
        return value
    return value.format(year=year, filing_year=year + 1)


def _optional_rendered_string(value: Any, *, year: int) -> str | None:
    if value is None:
        return None
    return _render_string(str(value), year=year).strip()


def _render_dimension_value(variable: str, value: Any, *, year: int) -> Any:
    # COICOP codes are identifiers, even when all characters are digits.
    # Numeric workbook headers still use _render_value for selector guards.
    if variable == "coicop":
        if isinstance(value, str):
            return _render_string(value, year=year)
        if isinstance(value, list):
            return [
                _render_dimension_value(variable, item, year=year) for item in value
            ]
    return _render_value(value, year=year)


def _render_value(value: Any, *, year: int) -> Any:
    if isinstance(value, str):
        rendered = _render_string(value, year=year)
        if rendered.isdigit() and not (len(rendered) > 1 and rendered.startswith("0")):
            return int(rendered)
        return rendered
    if isinstance(value, list):
        return [_render_value(item, year=year) for item in value]
    if isinstance(value, dict):
        return {key: _render_value(item, year=year) for key, item in value.items()}
    return value


def _required(payload: dict[str, Any], key: str, context: str) -> Any:
    if key not in payload:
        raise ValueError(f"Missing required {context} field: {key}")
    return payload[key]


def _mapping_applies_to_year(
    payload: dict[str, Any],
    *,
    year: int,
    context: str,
) -> bool:
    """Return whether a declarative mapping applies to the requested year."""
    years = payload.get("years")
    if years is None:
        return True
    identifier = payload.get(f"{context}_id")
    context_label = f"{context} {identifier!r}" if identifier else context
    if not isinstance(years, list) or not years:
        raise ValueError(f"{context_label} years must be a non-empty list")
    if any(isinstance(item, bool) or not isinstance(item, int) for item in years):
        raise ValueError(f"{context_label} years entries must be integers")
    if len(set(years)) != len(years):
        raise ValueError(f"{context_label} years entries must be unique")
    # Every per-year map must cover exactly the declared years: a map year
    # outside ``years`` would drop the mapping at that year without an error.
    by_year_keys = sorted(
        key for key in payload if isinstance(key, str) and key.endswith("_by_year")
    )
    if "column_by_year" in by_year_keys:
        by_year_keys.remove("column_by_year")
        by_year_keys.insert(0, "column_by_year")
    for key in by_year_keys:
        mapped = payload[key]
        if not isinstance(mapped, dict):
            raise ValueError(f"{context_label} {key} must map years to values")
        for declared_year in years:
            if declared_year not in mapped and str(declared_year) not in mapped:
                raise ValueError(
                    f"{context_label} {key} has no entry for "
                    f"declared year {declared_year}"
                )
        extra = sorted(
            str(mapped_year)
            for mapped_year in mapped
            if str(mapped_year) not in {str(item) for item in years}
        )
        if extra:
            raise ValueError(
                f"{context_label} {key} maps year(s) {', '.join(extra)} "
                f"outside its years {years}"
            )
    return year in years


def _year_mapping(files_by_year: dict[Any, Any], year: int) -> dict[str, str]:
    if year in files_by_year:
        return files_by_year[year]
    if str(year) in files_by_year:
        return files_by_year[str(year)]
    raise ValueError(f"No source artifact for year {year}")


#: Pauses, in seconds, between retries of a publisher download that failed in
#: transport or with a 5xx answer; a 4xx answer is final.
SOURCE_ARTIFACT_FETCH_RETRY_PAUSES = (5, 20, 60)


def read_registered_artifact(manifest_path: str | Path, file_key: int | str) -> bytes:
    """Return one registered artifact's bytes the way a package build reads them.

    The file beside its manifest when it is committed, else the source-artifact
    cache, else (only with LEDGER_SOURCE_ARTIFACT_FETCH=1) a download from the
    manifest's ``source_url``; every route is checked against the pinned sha256.
    Package builders read artifacts stored in R2 only (``storage.local: false``)
    through it rather than from ``db/data``.
    """
    manifest_path = Path(manifest_path)
    with manifest_path.open("r", encoding="utf-8") as handle:
        manifest = safe_load_yaml(handle)
    spec = _year_mapping(manifest["files"], int(file_key))
    content = _read_source_artifact_content(
        manifest_path.parent / spec["filename"], spec
    )
    expected_sha = spec.get("sha256")
    if expected_sha:
        _validate_source_artifact_sha(
            content,
            expected_sha=str(expected_sha),
            filename=str(spec["filename"]),
        )
    return content


def r2_only_package_artifacts(data_root: str | Path) -> list[tuple[Path, Any]]:
    """List ``(manifest path, file key)`` for each R2-only artifact a package reads.

    These are manifest files stored in R2 only (``storage.local: false``) under a
    registration that builds facts; raw-only registrations, which no build reads,
    are left out. CI fetches them before its tests, and tests that need one skip
    when it is neither committed nor cached and fetching is off.
    """
    found: list[tuple[Path, Any]] = []
    for manifest_path in sorted(Path(data_root).glob("**/manifest.yaml")):
        with manifest_path.open("r", encoding="utf-8") as handle:
            manifest = safe_load_yaml(handle)
        if manifest.get("registration_kind") == "raw_only":
            continue
        for file_key, spec in (manifest.get("files") or {}).items():
            storage = spec.get("storage") if isinstance(spec, dict) else None
            if isinstance(storage, dict) and storage.get("local") is False:
                found.append((manifest_path, file_key))
    return found


def _read_source_artifact_content(
    artifact_path: Any,
    spec: dict[str, Any],
) -> bytes:
    """Read a source artifact from package data, cache, or explicit fetch."""
    try:
        return artifact_path.read_bytes()
    except FileNotFoundError:
        pass

    cache_path = _source_artifact_cache_path(spec)
    if cache_path.exists():
        return cache_path.read_bytes()

    if not _truthy_env(SOURCE_ARTIFACT_FETCH_ENV):
        raise FileNotFoundError(
            f"Source artifact {spec['filename']} is not packaged and was not "
            f"found in {cache_path}. Set {SOURCE_ARTIFACT_FETCH_ENV}=1 to fetch "
            "and cache missing source artifacts."
        )

    content = _fetch_source_artifact_content(str(spec["source_url"]))
    expected_sha = spec.get("sha256")
    if expected_sha:
        _validate_source_artifact_sha(
            content,
            expected_sha=str(expected_sha),
            filename=str(spec["filename"]),
        )
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_bytes(content)
    return content


def _source_artifact_cache_path(spec: dict[str, Any]) -> Path:
    cache_root = Path(
        _env_value(
            SOURCE_ARTIFACT_CACHE_ENV,
            default=DEFAULT_SOURCE_ARTIFACT_CACHE_DIR,
        )
    )
    source_identity = str(spec.get("source_url", spec["filename"])).encode()
    identifier = str(spec.get("sha256") or hashlib.sha256(source_identity).hexdigest())
    return cache_root / identifier / str(spec["filename"])


def _fetch_source_artifact_content(source_url: str) -> bytes:
    parsed = urlparse(source_url)
    if parsed.scheme == "file":
        return Path(unquote(parsed.path)).read_bytes()
    if parsed.scheme == "":
        return Path(source_url).read_bytes()
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported source artifact URL scheme: {parsed.scheme}")
    for pause in (*SOURCE_ARTIFACT_FETCH_RETRY_PAUSES, None):
        try:
            response = httpx.get(source_url, follow_redirects=True, timeout=60)
        except httpx.TransportError:
            if pause is None:
                raise
        else:
            if response.status_code < 500 or pause is None:
                response.raise_for_status()
                return response.content
        time.sleep(pause)
    raise AssertionError("unreachable")


def _validate_source_artifact_sha(
    content: bytes,
    *,
    expected_sha: str,
    filename: str,
) -> None:
    actual_sha = hashlib.sha256(content).hexdigest()
    if actual_sha != expected_sha:
        raise ValueError(
            f"Source artifact checksum mismatch for {filename}: "
            f"expected {expected_sha}, got {actual_sha}"
        )


def _env_value(*names: str, default: str | Path) -> str | Path:
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return default


def _truthy_env(*names: str) -> bool:
    return any(
        os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}
        for name in names
    )


def _single_archive_member(archive: ZipFile, *, suffixes: tuple[str, ...]) -> str:
    members = [
        name
        for name in archive.namelist()
        if not name.endswith("/") and name.lower().endswith(suffixes)
    ]
    if len(members) != 1:
        raise ValueError(
            "Archive parser needs exactly one matching member or an explicit "
            f"archive_member; found {members}."
        )
    return members[0]


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _safe_package_path(source: str | Path) -> Path:
    try:
        return resolve_source_package_path(source)
    except FileNotFoundError:
        return Path(source)


def _scaffold_template(
    *,
    source_id: str,
    package_id: str,
    source_table: str,
    resource_package: str,
    resource_directory: str,
    manifest: str,
) -> str:
    return f"""schema_version: {SOURCE_PACKAGE_SCHEMA_VERSION}
package_id: {package_id}
label: TODO package label
artifact:
  source_name: {source_id}
  source_table: {source_table}
  resource_package: {resource_package}
  resource_directory: {resource_directory}
  manifest: {manifest}
  vintage: tax_year_{{year}}
  extracted_at: "TODO YYYY-MM-DD"
  extraction_method: xlrd whole-workbook used-range cell parse
record_sets:
  - record_set_id: {source_id}.ty{{year}}.TODO_table
    provenance_class: TODO
    record_set_spec_id: {source_id}.TODO_table.v1
    source_record_id_prefix: {source_id}.ty{{year}}.TODO_table
    sheet_name: TODO
    period_type: tax_year
    period: "{{year}}"
    geography_id: TODO
    geography_level: country
    geography_name: TODO
    geography_vintage: TODO
    entity: tax_unit
    entity_role: filing_unit
    domain: TODO_domain
    groupby_dimension: TODO_concept
    rows:
      - value_id: all
        label: TODO row label
        ordinal: 0
        row_number: 1
        filters:
          TODO_filter: all
        table_record_kind: total
    measures:
      - measure_id: TODO_measure
        label: TODO measure label
        ordinal: 0
        column: B
        concept: TODO_concept
        unit: count
        aggregation: sum
"""
