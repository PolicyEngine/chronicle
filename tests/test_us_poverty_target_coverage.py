"""Tests for US poverty/nonfiler source-target coverage."""

from __future__ import annotations

from pathlib import Path

from chronicle.source_package import SOURCE_PACKAGE_ALIASES, load_source_package
from chronicle.targets.us_poverty import (
    coverage_entries,
    hard_target_package_aliases,
    source_gap_family_ids,
    validate_us_poverty_nonfiler_source_coverage,
    validation_only_family_ids,
)


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_us_poverty_hard_target_aliases_are_registered_and_packaged():
    errors = validate_us_poverty_nonfiler_source_coverage(
        package_root=REPO_ROOT / "packages",
    )

    assert errors == ()


def test_us_poverty_all_named_package_aliases_are_registered():
    aliases = {alias for entry in coverage_entries() for alias in entry.package_aliases}

    assert aliases <= set(SOURCE_PACKAGE_ALIASES)


def test_us_poverty_hard_target_aliases_cover_required_sources():
    aliases = set(hard_target_package_aliases())

    assert "bea-nipa-personal-income-components" in aliases
    assert "bea-nipa-personal-income-disposition" in aliases
    assert "bea-nipa-pension-contributions" in aliases
    assert "soi-filing-season-week47-2024-eitc-total" in aliases
    assert "usda-snap-fy69-to-current" in aliases
    assert "ssa-ssi-table-7b1-2024" in aliases
    assert "hhs-acf-tanf-financial-2024" in aliases
    assert "cms-medicaid-chip-monthly-enrollment-dataset" in aliases


def test_existing_bea_pension_package_has_public_alias():
    package = load_source_package("bea-nipa-pension-contributions")

    assert SOURCE_PACKAGE_ALIASES["bea-nipa-pension-contributions"] == Path(
        "bea/nipa_pension_contributions"
    )
    assert package.package_id == "bea-nipa-pension-contributions"


def test_cps_and_dina_are_validation_only_not_hard_targets():
    hard_target_ids = {
        entry.family_id for entry in coverage_entries(role="hard_target")
    }
    validation_ids = set(validation_only_family_ids())

    assert "census_cps_spm" not in hard_target_ids
    assert "dina_distributional_accounts" not in hard_target_ids
    assert "census_cps_spm" in validation_ids
    assert "dina_distributional_accounts" in validation_ids


def test_cps_spm_validation_family_covers_p60_spm_tables():
    entry = next(
        entry
        for entry in coverage_entries(role="validation_only")
        if entry.family_id == "census_cps_spm"
    )
    aliases = set(entry.package_aliases)

    assert aliases == {
        "census-p60-280-table-b2-spm",
        "census-p60-280-table-b7-spm-elements",
        "census-p60-283-table-b2-spm",
        "census-p60-283-table-b7-spm-elements",
        "census-p60-287-table-b2-spm",
        "census-p60-287-table-b7-spm-elements",
        "census-p60-290-table-4-spm",
        "census-p60-290-table-6-spm-elements",
    }
    assert aliases.isdisjoint(hard_target_package_aliases())
    for alias in aliases:
        package = REPO_ROOT / "packages" / SOURCE_PACKAGE_ALIASES[alias]
        assert (package / "source_package.yaml").is_file(), alias


def test_us_poverty_source_gaps_include_spm_specific_components():
    gaps = set(source_gap_family_ids())

    assert {
        "hud_assisted_housing",
        "usda_wic",
        "usda_school_meals",
        "ocse_child_support",
        "dol_workers_compensation",
        "moop_work_childcare_costs",
    }.issubset(gaps)


def test_new_us_source_packages_fill_their_gap_entries():
    """Each package sits on its family; the filled items left the missing list."""
    entries = {entry.family_id: entry for entry in coverage_entries()}
    expected = {
        "usda_wic": ("usda-fns-wic-program-participation-costs",),
        "usda_school_meals": (
            "usda-fns-school-food-program-costs",
            "usda-fns-nslp-national-monthly",
            "usda-fns-sbp-national-monthly",
            "usda-fns-nslp-state-cash-payments",
            "usda-fns-sbp-state-cash-payments",
        ),
        "hud_assisted_housing": ("hud-picture-subsidized-households-2024-us",),
        "social_security_ssi": ("ssa-oasdi-table-5j1-2024",),
    }
    for family_id, aliases in expected.items():
        entry = entries[family_id]
        for alias in aliases:
            assert alias in entry.package_aliases, family_id
            package = REPO_ROOT / "packages" / SOURCE_PACKAGE_ALIASES[alias]
            assert (package / "source_package.yaml").exists(), alias
    filled = {
        "HUD Picture of Subsidized Households",
        "USDA FNS WIC program data",
        "USDA FNS National School Lunch Program data",
        "USDA FNS School Breakfast Program data",
    }
    named = {
        item for entry in coverage_entries() for item in entry.missing_source_packages
    }
    assert not filled & named
