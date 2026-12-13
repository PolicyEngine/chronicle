"""CBO's January 2026 and SSA's 2024 Trustees Report Social Security area populations,
registered raw-only.

PolicyEngine/microcosm's US static aging grows its base frame's age-by-sex cells by one
of these two projections, and with ``--marital-margin`` also moves the marital-status
split within each sex and age band of 15 and over: SSA's Trustees Report table through
``--ssa-csv``, or CBO's January 2026 file through ``--demographic-source cbo``. Microcosm
checks the bytes it reads against a sha256 its caller passes (``--ssa-sha256``,
``--cbo-sha256``); taking that digest from these manifests is later work. No Chronicle
build parses either file, so they add no facts, package aliases or bundle entries. Both
are works of the United States Government, so their bytes are committed beside the
manifests, marked binary so that line-ending conversion cannot change them on checkout.

The expected layouts are read from the files with the standard library, not through
Chronicle's parsers.
"""

from __future__ import annotations

import csv
import hashlib
import io
import subprocess
from collections import defaultdict
from pathlib import Path

import pytest
import yaml

from chronicle.artifacts import (
    R2_COUNTRY_PUBLISHERS,
    build_r2_key,
    inventory_source_artifacts,
)
from chronicle.source_package import SOURCE_PACKAGE_ALIASES

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DATA = REPOSITORY_ROOT / "db" / "data"

CBO_COMMIT = "284a95665f9f2f74ed1f482feb629b43fce323da"

# directory -> (source_id, package_id, filename, sha256, size, source_url)
REGISTRATIONS = {
    "cbo/ss_area_population_2026_01_raw_only": (
        "cbo",
        "cbo-ss-area-population-2026-01",
        "ss_area_population_2026-01.csv",
        "9f0d8b9032e177f05d3b3dbf853e3fa34c3333098e31845276c45bc55b23dfe0",
        1_756_575,
        (
            "https://raw.githubusercontent.com/US-CBO/cbo-data/"
            f"{CBO_COMMIT}/data/economic/demographic/ss_area_population_2026-01.csv"
        ),
    ),
    "ssa/trustees_population_tr2024_raw_only": (
        "ssa",
        "ssa-trustees-population-tr2024",
        "SSPopJul_TR2024.csv",
        "cb6ab96eba35554e92e279e839662106602078ba7ff0dfaa306a8a0ca5a919e5",
        1_294_096,
        "https://www.ssa.gov/oact/HistEst/Population/2024/SSPopJul_TR2024.csv",
    ),
}
CBO_DIR, SSA_DIR = (DATA / directory for directory in REGISTRATIONS)


def _manifest(directory: Path) -> dict:
    return yaml.safe_load((directory / "manifest.yaml").read_text(encoding="utf-8"))


def _rows(path: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


@pytest.mark.parametrize("directory", sorted(REGISTRATIONS))
def test_each_file_is_pinned_raw_only_by_its_bytes(directory):
    source_id, package_id, filename, sha256, size, source_url = REGISTRATIONS[directory]
    package_dir = DATA / directory
    manifest = _manifest(package_dir)
    path = package_dir / filename

    assert manifest["source_id"] == source_id
    assert manifest["package_id"] == package_id
    assert manifest["registration_kind"] == "raw_only"
    assert list(manifest["files"]) == ["population"]
    entry = manifest["files"]["population"]
    assert entry["filename"] == filename
    assert entry["source_url"] == source_url
    assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"] == sha256
    assert path.stat().st_size == entry["size_bytes"] == size

    # US publishers keep the legacy key shape, without a country segment.
    assert not any(source_id in names for names in R2_COUNTRY_PUBLISHERS.values())
    key = build_r2_key(
        source_id=source_id,
        package_id=package_id,
        year="population",
        sha256=sha256,
        filename=filename,
        package_path=package_dir / "manifest.yaml",
    )
    assert key == f"raw/{source_id}/{package_id}/population/{sha256}/{filename}"
    assert entry["storage"] == {
        "r2": {
            "provider": "r2",
            "bucket": "ledger-raw",
            "key": key,
            "uri": f"r2://ledger-raw/{key}",
        }
    }


@pytest.mark.parametrize("directory", sorted(REGISTRATIONS))
def test_each_registration_adds_no_package_and_commits_its_bytes(directory):
    _, package_id, filename, *_ = REGISTRATIONS[directory]
    assert package_id not in SOURCE_PACKAGE_ALIASES
    assert not (
        REPOSITORY_ROOT / "packages" / directory / "source_package.yaml"
    ).exists()
    # --no-index: the file is tracked, and without it git reports a tracked file as
    # not ignored even when a rule matches it, so a later rule would go unnoticed.
    ignored = subprocess.run(
        [
            "git",
            "check-ignore",
            "--quiet",
            "--no-index",
            str(DATA / directory / filename),
        ],
        cwd=REPOSITORY_ROOT,
        check=False,
    )
    assert ignored.returncode == 1
    attributes = subprocess.run(
        ["git", "check-attr", "binary", "--", str(DATA / directory / filename)],
        cwd=REPOSITORY_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    assert attributes.stdout.strip().endswith("binary: set")

    inventory = inventory_source_artifacts(DATA / directory)
    assert inventory.valid
    assert inventory.counts["manifest_count"] == 1
    assert inventory.counts["missing_count"] == 0
    assert inventory.counts["r2_only_count"] == 0


@pytest.mark.parametrize("directory", sorted(REGISTRATIONS))
def test_each_manifest_states_the_public_domain_and_where_the_bytes_came_from(
    directory,
):
    manifest = _manifest(DATA / directory)
    assert manifest["license"] == (
        "Public domain within the United States (17 U.S.C. 105)"
    )
    assert manifest["license_verified_at"] == "2026-12-08"
    assert (
        "Committed here because the file is public domain."
        in (manifest["provenance_notes"])
    )


def test_the_cbo_manifest_names_the_correcting_commit_it_pins():
    manifest = _manifest(CBO_DIR)
    assert manifest["publisher"] == "Congressional Budget Office"
    assert manifest["source_page"] == "https://www.cbo.gov/publication/57059"
    assert manifest["license_url"].startswith("https://github.com/US-CBO/cbo-data/")
    notes = manifest["provenance_notes"]
    assert f'{CBO_COMMIT[:8]} ("demographic data 2026-01 correction", 2026-06-12)' in (
        " ".join(notes.split())
    )
    assert "--demographic-source cbo" in notes
    assert "NOASSERTION" not in manifest["license_evidence"]


def test_the_ssa_manifest_says_the_bytes_were_not_fetched_from_ssa():
    manifest = _manifest(SSA_DIR)
    notes = " ".join(manifest["provenance_notes"].split())
    assert "HTTP 403" in notes
    assert "PolicyEngine/policyengine-us-data at commit 966923a6" in notes
    assert "Nothing here checks them against ssa.gov directly" in notes
    assert "no Chronicle path downloads source_url for a raw-only registration" in notes
    assert "LEDGER_SOURCE_ARTIFACT_FETCH" not in notes
    assert "--ssa-csv" in notes
    # The file codes its top age as 100; reading it as 100 and over is Microcosm's.
    assert "Age, coded 0 to 100" in notes
    assert "that reading is Microcosm's and was not checked" in notes
    # 966923a6 is the only commit at the file's current path; it moved the same blob
    # there from an earlier path.
    assert "the only commit there that touches the file's current path" in notes
    assert "where its parent (c0c00ff1) held the same blob" in notes


def test_the_ssa_attribution_names_no_unchecked_scenario():
    attribution = " ".join(_manifest(SSA_DIR)["attribution"].split())
    assert "intermediate" not in attribution
    assert "assumption sets the table follows was not checked" in attribution


def test_the_ssa_licence_rests_on_the_attributed_copy():
    evidence = " ".join(_manifest(SSA_DIR)["license_evidence"].split())
    assert (
        "https://github.com/PolicyEngine/policyengine-us-data/blob/"
        "966923a6a8a058cff688c534c3f124be1a07ac85/docs/long_term_projections.ipynb"
    ) in evidence
    assert "17 U.S.C. 105" in evidence
    assert "HTTP 403" in evidence
    assert "neither the publisher's page nor a download from it was checked" in evidence


def test_the_cbo_file_has_one_row_per_year_age_sex_and_marital_status():
    rows = _rows(CBO_DIR / "ss_area_population_2026-01.csv")
    assert list(rows[0]) == ["year", "age", "marital", "sex", "number_of_people"]

    years = sorted({int(row["year"]) for row in rows})
    ages = {row["age"] for row in rows}
    assert years == list(range(2022, 2100))
    assert ages == {str(age) for age in range(100)} | {"100+"}
    assert {row["sex"] for row in rows} == {"female", "male"}
    assert {row["marital"] for row in rows} == {
        "divorced",
        "married",
        "single",
        "widowed",
    }
    keys = {(row["year"], row["age"], row["sex"], row["marital"]) for row in rows}
    assert len(rows) == len(keys) == len(years) * len(ages) * 2 * 4 == 63_024
    assert all(int(row["number_of_people"]) >= 0 for row in rows)


def test_the_cbo_file_counts_people_not_thousands():
    totals: dict[int, int] = defaultdict(int)
    for row in _rows(CBO_DIR / "ss_area_population_2026-01.csv"):
        totals[int(row["year"])] += int(row["number_of_people"])
    assert totals[2024] == 345_440_276
    assert totals[2035] == 357_310_524


def test_the_ssa_file_splits_each_sex_by_marital_status():
    rows = _rows(SSA_DIR / "SSPopJul_TR2024.csv")
    sexes = ("M", "F")
    statuses = ("Sin", "Mar", "Wid", "Div")
    assert list(rows[0]) == ["Year", "Age", "Total"] + [
        f"{sex} {column}" for sex in sexes for column in ("Tot", *statuses)
    ]

    years = sorted({int(row["Year"]) for row in rows})
    ages = sorted({int(row["Age"]) for row in rows})
    assert years == list(range(1941, 2101))
    assert ages == list(range(101))
    assert len(rows) == len(years) * len(ages) == 16_160
    for row in rows:
        for sex in sexes:
            assert int(row[f"{sex} Tot"]) == sum(
                int(row[f"{sex} {status}"]) for status in statuses
            )
        assert int(row["Total"]) == int(row["M Tot"]) + int(row["F Tot"])
