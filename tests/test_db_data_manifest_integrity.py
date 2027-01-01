"""Offline checks of Git bytes and R2 declarations, without probing remote objects."""

import hashlib
import os
import re
import subprocess
from collections.abc import Hashable
from pathlib import Path

import pytest
import yaml
from yaml.constructor import ConstructorError

from chronicle.artifacts import DEFAULT_R2_RAW_BUCKET, build_r2_key
from chronicle.yaml_io import SafeLoader

ROOT = Path(__file__).resolve().parents[1]
DATA = Path("db/data")
RSZ = DATA / "rsz/employment_daily_wage_class_2023_2026"
SNAP = DATA / "usda_snap/household_characteristics_2024"
SUPPORT = {
    DATA / "eurostat/nasa_10_nf_tr/SOURCE_URL.txt",
    RSZ / "CAPTURED_AT.txt",
    RSZ / "SHA256SUMS.txt",
    DATA / "stats_nz/census_2023_place_summaries/.gitattributes",
    # Transcription evidence described in SOURCE.md, separate from the CSV
    # and the publisher PDF registered in household_characteristics_2024_raw_only.
    SNAP / "SOURCE.md",
    SNAP / "snap_fy2024_definitions.txt",
    SNAP / "snap_fy2024_tables.txt",
    # The first six months of FY2025 as first published. The monthly manifest
    # names it under regression_fixtures, and test_chronicle_offline_fetch.py
    # checks its bytes.
    DATA / "usda_snap/fy69_to_current/snap-zip-fy69tocurrent-6.zip",
    # How the ten PINC-08 workbooks were fetched and what they hold.
    DATA / "census/pinc08_source_of_income/SOURCE.md",
}

# These specific manifest.yaml entries predate raw/uk/. Only the country
# segment differs. Keep validating publisher, package, file key and bytes.
LEGACY_UK = {
    "dft/bus0415_fares_index_2026": 2026,
    "dft/bus05i_revenue_support_2025": 2025,
    "dft/nts0705_local_bus_trips_2024": 2024,
    "dft/nts_vehicle_ownership_2024": 2024,
    "dft/veh1103_cars_fuel_type_2025": 2025,
    "dwp/benefit_cap_november_2025": 2025,
    "dwp/benefit_statistics_february_2026": 2025,
    "dwp/pip_daily_living_foi_2025": 2025,
    "dwp/uc_deductions_march_2025_february_2026": 2026,
    "dwp/uc_households_by_constituency_children_may_2025": 2025,
    "dwp/uc_households_by_constituency_may_2025": 2025,
    "dwp/uc_households_by_local_authority_may_2025": 2025,
    "dwp/uc_households_children_april_december_2025": 2025,
    "dwp/uc_two_child_limit_2025": 2025,
    "hmrc/hydrocarbon_oils_quantities_june_2026": 2026,
    "hmrc/salary_sacrifice_reform_2029_headcounts": 2025,
    "hmrc/salary_sacrifice_relief_2024_25": 2025,
    "hmrc/spi_income_bands_2023_24": 2024,
    "hmrc/spi_income_by_area_2023_24": 2023,
    "hmrc/tax_free_childcare_march_2026": 2026,
    "hmrc/vat_firm_sector_targets_2024_25": 2024,
    "hmrc/vat_firm_targets_2024_25": 2024,
    "isc/annual_census_2023": 2023,
    "isc/annual_census_2024": 2024,
    "mhclg/council_tax_collection_england_2025_26": 2026,
    "mhclg/council_tax_levels_england_2026_27": 2026,
    "mhclg/council_tax_levels_england_summary_2025_26": 2026,
    "mhclg/ehs_weekly_housing_costs_2023_24": 2024,
    "nisra/census2021_households_lgd": 2021,
    "nisra/census2021_households_pcon24": 2021,
    "nisra/census2021_tenure_lgd": 2021,
    "nisra/pcon24_population_by_age_2024": 2024,
    "nrs/census2022_households_ukpc24": 2022,
    "nrs/census2022_uv404_tenure_council_area": 2022,
    "nrs/pcon24_population_by_age_2024": 2024,
    "obr/efo_aggregates_march_2026": 2026,
    "obr/efo_economy_march_2026": 2026,
    "obr/efo_expenditure_march_2026": 2026,
    "obr/efo_receipts_march_2026": 2026,
    "obr/fuel_duty_receipts_by_vehicle_april_2024": 2024,
    "ons/census2021_ts041_households_lad": 2021,
    "ons/census2021_ts041_households_pcon24": 2021,
    "ons/census2021_ts054_tenure_lad": 2021,
    "ons/consumer_trends_current_price_2026": 2026,
    "ons/families_households_2025": 2025,
    "ons/households_by_type_country_2025": 2025,
    "ons/lad_population_by_age_2024": 2024,
    "ons/mye_2023_england_regions": 2023,
    "ons/mye_2023_uk_countries": 2023,
    "ons/mye_2024_uk": 2024,
    "ons/national_balance_sheet_land_2025": 2024,
    "ons/npp_2024_uk": 2024,
    "ons/pcon24_population_by_age_2024": 2024,
    "ons/pipr_private_rent_march_2026": 2026,
    "ons/pipr_rents_by_area_june_2026": 2026,
    "ons/public_sector_employment_2026": 2026,
    "ons/savings_interest_income": 2025,
    "ons/small_area_income_msoa_fye2023": 2022,
    "ons/subnational_dwellings_by_tenure_2024": 2024,
    "ons/uk_business_firm_sector_targets_2025": 2025,
    "ons/uk_business_firm_targets_2025": 2025,
    "scotgov/band_d_council_tax_rates_2026_27": 2026,
    "scotgov/band_d_equivalents_2025": 2025,
    "scotgov/bus_coach_statistics_2023_24": 2024,
    "scotgov/council_tax_bands_2025": 2025,
    "scotgov/council_tax_collection_2024_25": 2025,
    "scotgov/council_tax_collection_2025_26": 2026,
    "scotgov/scottish_budget_social_security_assistance_2026": 2026,
    "scotgov/slgfs_council_tax_2024_25": 2026,
    "slc/student_loan_borrower_forecasts_england_2025": 2025,
    "slc/student_loan_repayments_england_2025": 2025,
    "slc/student_loan_repayments_northern_ireland_2025": 2025,
    "slc/student_loan_repayments_scotland_2025": 2025,
    "slc/student_loan_repayments_wales_2025": 2025,
    "slc/student_support_england_2025": 2025,
    "voa/council_tax_bands_2025": 2025,
    "voa/council_tax_stock_by_lad_2025": 2025,
    "welshgov/bus_statistics_2024_25": 2025,
    "welshgov/council_tax_collection_2024_25": 2025,
    "welshgov/council_tax_collection_2025_26": 2026,
    "welshgov/council_tax_levels_2026_27": 2026,
    "welshgov/ctrs_annual_report_2024_25": 2025,
    "welshgov/ctrs_annual_report_2025_26": 2026,
}

# (manifest, file key) -> (declared source and package, stored scope).
# Older Eurostat records use source_id for the package and omit package_id.
LEGACY_SCOPE = {
    (DATA / "eurostat" / name / "manifest.yaml", year): (
        (package, None),
        ("eurostat", package, year),
    )
    for name, years in {
        "gov_10a_taxag": (2024, 2025),
        "ilc_di01": (2024,),
        "ilc_li02": (2024,),
        "nasa_10_nf_tr": (2024,),
        "spr_exp_func": (2023, 2024),
    }.items()
    for package in ["eurostat-" + name.replace("_", "-")]
    for year in years
}
# Belgian captures filed by year instead of filename or table ID.
for directory, package, year, keys in [
    (
        RSZ,
        "rsz-employment-daily-wage-class-2023-2026",
        2026,
        [
            "rsz-arbeidsmarktanalyse-per-kwartaal-2023-2024.xlsx",
            "rsz-arbeidsmarktanalyse-per-kwartaal-2024-2026.xlsx",
            "rsz-gedetailleerde-kwartaalgegevens.html",
            "rsz-gemeenschappelijke-criteria.html",
            "rsz-gemeenschappelijke-variabelen.html",
            "rsz-open-data-data-governance-act.html",
        ],
    ),
    (
        DATA / "statbel/fiscal_income_distribution_2023",
        "statbel-fiscal-income-distribution-2023",
        2023,
        "A_1 A_2 A_3 B_1 B_2 B_3 B_4 B_5".split(),
    ),
]:
    for key in keys:
        LEGACY_SCOPE[directory / "manifest.yaml", key] = (
            ("belgium", package),
            ("belgium", package, year),
        )


_MERGE_KEY = object()


class _ManifestLoader(SafeLoader):
    """Reject duplicate keys before PyYAML flattens YAML merges."""

    def __init__(self, stream):
        super().__init__(stream)
        self._checked_mappings = set()

    def flatten_mapping(self, node):
        # Aliases can reuse a mapping already flattened by a previous merge.
        if node not in self._checked_mappings:
            self._checked_mappings.add(node)
            seen = set()
            for key_node, _ in node.value:
                if key_node.tag == "tag:yaml.org,2002:merge":
                    key = _MERGE_KEY
                elif key_node.tag == "tag:yaml.org,2002:value":
                    key = key_node.value
                else:
                    key = self.construct_object(key_node)
                if not isinstance(key, Hashable) or key in seen:
                    raise ConstructorError(
                        "while constructing a mapping",
                        node.start_mark,
                        f"found duplicate key {key_node.value!r}"
                        if isinstance(key, Hashable)
                        else "found unhashable key",
                        key_node.start_mark,
                    )
                seen.add(key)
        super().flatten_mapping(node)


@pytest.mark.parametrize(
    "document",
    [
        "files:\n  2025: invalid\n  2025: {filename: good.csv}\n",
        "files: {<<: &entries {2025: invalid, 2025: {filename: good.csv}}}",
    ],
)
def test_manifest_loader_rejects_duplicate_keys(document):
    with pytest.raises(ConstructorError, match="duplicate key '2025'"):
        yaml.load(document, Loader=_ManifestLoader)


def test_manifest_loader_allows_merge_overrides():
    document = """
defaults: &defaults {filename: default.csv}
entry: &entry {<<: *defaults, filename: actual.csv}
files: {2025: {<<: *entry}}
"""
    assert yaml.load(document, Loader=_ManifestLoader)["files"] == {
        2025: {"filename": "actual.csv"}
    }


def _require_distinct_file_keys(path, files):
    segments = set()
    for file_key in files:
        segment = str(file_key)
        assert segment not in segments, f"{path}: duplicate R2 file key {segment!r}"
        segments.add(segment)


def test_manifest_rejects_ambiguous_file_keys():
    document = yaml.load('files: {2026: {}, "2026": {}}', Loader=_ManifestLoader)
    with pytest.raises(AssertionError, match="duplicate R2 file key '2026'"):
        _require_distinct_file_keys(Path("manifest.yaml"), document["files"])


def _regular_file(path, mode):
    local = ROOT / path
    assert (
        mode in {b"100644", b"100755"} and local.resolve() == local and local.is_file()
    ), f"{path}: expected a regular Git-tracked file"
    return local


def _discover(tracked):
    manifests = {}
    for path, mode in sorted(tracked.items()):
        if path.suffix.lower() not in {".yaml", ".yml"}:
            continue
        with _regular_file(path, mode).open("rb") as stream:
            document = yaml.load(stream, Loader=_ManifestLoader)
        named = path.stem == "manifest" or path.stem.startswith(
            ("manifest-", "manifest_")
        )
        if named or (isinstance(document, dict) and "files" in document):
            files = document.get("files") if isinstance(document, dict) else None
            assert isinstance(files, dict) and files, f"{path}: expected nonempty files"
            _require_distinct_file_keys(path, files)
            manifests[path] = document
    assert manifests, "No raw-artifact manifests found under db/data"
    return manifests


def _check_locator(path, manifest, file_key, entry):
    source = manifest["source_id"]
    package = manifest.get("package_id")
    segment = file_key
    if (path, file_key) in LEGACY_SCOPE:
        declared, stored = LEGACY_SCOPE[path, file_key]
        assert (source, package) == declared, path
        source, package, segment = stored
    assert isinstance(source, str) and source, path
    assert isinstance(package, str) and package, path
    assert type(segment) in (int, str) and str(segment) not in {"", ".", ".."}, path
    assert "/" not in str(segment), path
    expected = build_r2_key(
        source_id=source,
        package_id=package,
        year=segment,
        sha256=entry["sha256"],
        filename=entry["filename"],
        package_path=path,
    )
    directory = path.parent.relative_to(DATA).as_posix()
    if path.name == "manifest.yaml" and LEGACY_UK.get(directory) == file_key:
        assert expected.startswith("raw/uk/"), path
        expected = "raw/" + expected.removeprefix("raw/uk/")
    location = entry["storage"].get("r2")
    assert isinstance(location, dict), path
    assert location.get("provider") == "r2", path
    assert location.get("bucket") == DEFAULT_R2_RAW_BUCKET, path
    assert location.get("key") == expected, f"{path} files[{file_key!r}]: wrong R2 key"
    assert location.get("uri") == f"r2://{DEFAULT_R2_RAW_BUCKET}/{expected}", path
    return expected


@pytest.mark.parametrize("route", ["other/demo", "raw/wrong", "other/wrong"])
def test_rejects_wrong_r2_route(route):
    digest = hashlib.sha256(b"example").hexdigest()
    key = f"{route}/demo-data/2025/{digest}/example.csv"
    entry = {
        "filename": "example.csv",
        "sha256": digest,
        "size_bytes": 7,
        "storage": {
            "r2": {
                "provider": "r2",
                "bucket": "ledger-raw",
                "key": key,
                "uri": f"r2://ledger-raw/{key}",
            }
        },
    }
    manifest = {"source_id": "demo", "package_id": "demo-data", "files": {2025: entry}}
    with pytest.raises(AssertionError, match="wrong R2 key"):
        _check_locator(DATA / "demo/data/manifest.yaml", manifest, 2025, entry)


def _unreferenced(tracked, manifests, artifacts):
    directories = {path.parent for path in manifests}
    return {
        path
        for path in set(tracked) - set(manifests) - artifacts - SUPPORT
        if path.parent in directories
    }


def test_transcription_support_is_path_specific():
    other = DATA / "demo/data"
    manifests = {folder / "manifest.yaml" for folder in (SNAP, other)}
    names = {"SOURCE.md", "snap_fy2024_tables.txt", "snap_fy2024_definitions.txt"}
    copies = {other / name for name in names}
    extra = SNAP / "unlisted.txt"
    tracked = manifests | copies | {SNAP / name for name in names} | {extra}
    assert _unreferenced(tracked, manifests, set()) == copies | {extra}


def test_db_data_manifest_integrity():
    index = subprocess.check_output(
        ["git", "ls-files", "--stage", "-z", "--", "db/data"], cwd=ROOT
    )
    tracked = {}
    for record in index.split(b"\0"):
        if record:
            fields, path = record.split(b"\t", 1)
            tracked[Path(os.fsdecode(path))] = fields.split(b" ", 1)[0]

    manifests = _discover(tracked)
    artifacts = set()
    measurements = {}
    objects = {}
    audited = set()
    for path, manifest in manifests.items():
        for file_key, entry in manifest["files"].items():
            audited.add((path, file_key))
            label = f"{path} files[{file_key!r}]"
            assert isinstance(entry, dict), f"{label}: entry must be a mapping"
            filename = entry.get("filename")
            assert (
                isinstance(filename, str)
                and filename not in {"", ".", ".."}
                and Path(filename).name == filename
            ), f"{label}: filename must name a sibling file"
            artifact = path.with_name(filename)
            artifacts.add(artifact)
            digest = entry.get("sha256")
            size = entry.get("size_bytes")
            assert isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest), (
                f"{label}: invalid sha256 {digest!r}"
            )
            assert type(size) is int and size >= 0, f"{label}: invalid size {size!r}"
            storage = entry.get("storage")
            assert isinstance(storage, dict), f"{label}: storage must be a mapping"
            local = storage.get("local", True)
            assert isinstance(local, bool), f"{label}: storage.local must be Boolean"
            assert (artifact in tracked) == local, (
                f"{label}: Git mismatch for {artifact}"
            )
            if local:
                if artifact not in measurements:
                    file = _regular_file(artifact, tracked[artifact])
                    with file.open("rb") as stream:
                        measured = hashlib.file_digest(stream, "sha256").hexdigest()
                    measurements[artifact] = (measured, file.stat().st_size)
                assert (digest, size) == measurements[artifact], (
                    f"{label}: sha256/size mismatch for {artifact}"
                )

            key = _check_locator(path, manifest, file_key, entry)
            first_digest, first_size, first_label = objects.setdefault(
                key, (digest, size, label)
            )
            assert (digest, size) == (first_digest, first_size), (
                f"{label}: conflicting R2 metadata for {key} at {first_label}"
            )

    exceptions = set(LEGACY_SCOPE) | {
        (DATA / directory / "manifest.yaml", year)
        for directory, year in LEGACY_UK.items()
    }
    assert not exceptions - audited, f"Stale R2 exceptions: {exceptions - audited}"
    unreferenced = _unreferenced(tracked, manifests, artifacts)
    assert not unreferenced, f"Unreferenced data files: {sorted(unreferenced)}"
