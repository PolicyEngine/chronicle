"""Tests for Chronicle source artifact acquisition and storage metadata."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess

import pytest
import yaml

from chronicle.cli import main as cli_main
from chronicle.artifacts import (
    R2_COUNTRY_PUBLISHERS,
    WRANGLER_PUT_LIMIT_BYTES,
    ArtifactStorageLocation,
    _upload_r2_object,
    build_artifact_key,
    build_artifact_rows,
    build_derived_r2_key,
    bootstrap_r2_buckets,
    build_r2_key,
    fetch_source_artifact,
    infer_r2_country,
    infer_build_id,
    inventory_source_artifacts,
    publish_derived_artifacts,
    publish_source_artifacts,
)
from chronicle.bundle import (
    NZ_BUNDLE_SOURCE_PREFIXES,
    NZ_BUNDLE_SOURCES,
    UK_BUNDLE_SOURCE_PREFIXES,
    UK_BUNDLE_SOURCES,
)
from chronicle.epoch import Epoch
from chronicle.harness import main as harness_main
from chronicle.r2_s3 import R2S3Error
from chronicle.source_package import load_source_package


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DESNZ_DATA_ROOT = REPOSITORY_ROOT / "db/data/desnz"
MAX_TRACKED_FILE_SIZE_BYTES = 100 * 1024 * 1024
# UK suite publishers whose raw files already sit under raw/<publisher>/, the legacy
# US root. Do not add to this list: a new UK publisher goes in
# R2_COUNTRY_PUBLISHERS["uk"], so that its files are keyed under raw/uk/.
UK_LEGACY_ROOT_PUBLISHERS = frozenset(
    {"dfc_ni", "dfe", "dfi_ni", "lps", "nithc", "ofgem", "orr"}
)


def test_build_r2_key_is_content_addressed():
    key = build_r2_key(
        source_id="irs_soi",
        package_id="soi-table-1-2",
        year=2023,
        sha256="abc123",
        filename="23in12ms.xls",
    )

    assert key == "raw/irs_soi/soi-table-1-2/2023/abc123/23in12ms.xls"


def test_build_derived_r2_key_is_build_scoped():
    key = build_derived_r2_key(
        source_id="irs_soi",
        package_id="soi-table-1-1",
        year=2023,
        build_id="ledger.build.v1:abc123",
        artifact_name="reports/build_summary.json",
    )

    assert key == (
        "derived/irs_soi/soi-table-1-1/2023/"
        "ledger.build.v1:abc123/reports/build_summary.json"
    )


def test_build_artifact_key_hashes_one_payload_across_epochs():
    ledger = build_artifact_key(
        build_id="ledger.build.v1:abc123",
        artifact_name="reports/build_summary.json",
        sha256="def456",
    )
    chronicle = build_artifact_key(
        build_id="chronicle.build.v2:abc123",
        artifact_name="reports/build_summary.json",
        sha256="def456",
        epoch=Epoch.CHRONICLE,
    )

    assert ledger.startswith("ledger.build_artifact.v1:")
    assert chronicle.startswith("chronicle.build_artifact.v2:")
    assert ledger.split(":", maxsplit=1)[1] == chronicle.split(":", maxsplit=1)[1]


def test_build_artifact_key_rejects_unknown_build_epoch():
    with pytest.raises(
        ValueError,
        match=(
            "ledger[.]build[.]v1.*chronicle[.]build[.]v2|"
            "chronicle[.]build[.]v2.*ledger[.]build[.]v1"
        ),
    ):
        build_artifact_key(
            build_id="future.build.v9:abc123",
            artifact_name="facts.jsonl",
            sha256="def456",
        )


@pytest.mark.parametrize(
    ("source_id", "package_path", "expected_country"),
    [
        ("ird", "db/data/ird/wff", "nz"),
        ("treasury", "db/data/treasury/an24_01_fiscal_totals", "nz"),
        (
            "treasury",
            "/repo/packages/treasury/estimates_of_appropriations_2026_27",
            "nz",
        ),
        ("desnz", "db/data/desnz/qep", "uk"),
        ("ons", "db/data/ons/mye", "uk"),
        ("irs_soi", "db/data/irs_soi/table_1_1", None),
        ("irs_soi", "/work/ons/chronicle/db/data/irs_soi/table_1_1", None),
        ("ird", "/work/ons/chronicle/db/data/ird/wff", "nz"),
        ("ird", "/work/packages/ons/chronicle/db/data/ird/wff", "nz"),
        ("ird", "/work/ons/chronicle/packages/ird/wff", "nz"),
        ("ird", "/repo/db/data/ird/packages", "nz"),
        ("ird", "/repo/db/data/ird/packages/manifest.yaml", "nz"),
        ("ird", "/repo/packages/ird/packages/source_package.yaml", "nz"),
        ("irs_soi", "/repo/db/data/irs_soi/packages/manifest.yaml", None),
    ],
)
def test_infer_r2_country_uses_publisher_directory(
    source_id, package_path, expected_country
):
    assert (
        infer_r2_country(source_id=source_id, package_path=package_path)
        == expected_country
    )


def test_country_aware_r2_keys_preserve_legacy_us_layout():
    nz_key = build_r2_key(
        source_id="ird",
        package_id="ird-working-for-families-statistics-sept-2025",
        year=2024,
        sha256="abc123",
        filename="wff.xlsx",
    )
    uk_key = build_derived_r2_key(
        source_id="ons",
        package_id="ons-mye-2024-uk",
        year=2024,
        build_id="ledger.build.v1:abc123",
        artifact_name="facts.jsonl",
    )
    desnz_key = build_r2_key(
        source_id="desnz",
        package_id="desnz-qep",
        year=2026,
        sha256="def456",
        filename="qep.xlsx",
    )

    assert nz_key.startswith("raw/nz/ird/")
    assert uk_key.startswith("derived/uk/ons/")
    assert desnz_key == "raw/uk/desnz/desnz-qep/2026/def456/qep.xlsx"


def test_every_nz_suite_manifest_declares_its_default_canonical_raw_key():
    """Every NZ suite artifact sits under raw/nz, Treasury's included.

    verify-raw and publish-raw route a package to raw/nz by its publisher
    directory, so every NZ suite publisher must be an NZ R2 publisher.
    """
    assert R2_COUNTRY_PUBLISHERS["nz"] == frozenset(NZ_BUNDLE_SOURCE_PREFIXES)
    manifests = set()
    for alias in NZ_BUNDLE_SOURCES:
        artifact = load_source_package(alias).artifact
        manifests.add(
            REPOSITORY_ROOT
            / artifact.resource_package
            / artifact.resource_directory
            / artifact.manifest
        )

    checked = []
    for manifest_path in sorted(manifests):
        manifest = yaml.safe_load(manifest_path.read_text())
        for year, artifact in manifest["files"].items():
            expected_key = build_r2_key(
                source_id=manifest["source_id"],
                package_id=manifest["package_id"],
                year=year,
                sha256=artifact["sha256"],
                filename=artifact["filename"],
                package_path=manifest_path,
            )
            assert expected_key.startswith("raw/nz/")
            assert artifact["storage"]["r2"]["key"] == expected_key, manifest_path
            checked.append(manifest["source_id"])

    assert set(checked) == set(NZ_BUNDLE_SOURCE_PREFIXES)
    # G8-d3 adds PREFU 2026 (treasury/prefu26_economic_assumptions).
    assert checked.count("treasury") == 5


def test_every_uk_suite_publisher_routes_to_raw_uk_except_the_legacy_seven():
    """Every UK suite publisher is a UK R2 publisher, or one of seven by name.

    publish-raw and verify-raw route a package to raw/uk by its publisher
    directory. A UK publisher missing from the routing list would be keyed under
    raw/<publisher>/ instead, as dbt's workbook was (chronicle#486).
    """
    uk_publishers = R2_COUNTRY_PUBLISHERS["uk"]
    assert (
        frozenset(UK_BUNDLE_SOURCE_PREFIXES) - uk_publishers
        == UK_LEGACY_ROOT_PUBLISHERS
    )

    manifests = set()
    for alias in UK_BUNDLE_SOURCES:
        artifact = load_source_package(alias).artifact
        manifests.add(
            REPOSITORY_ROOT
            / artifact.resource_package
            / artifact.resource_directory
            / artifact.manifest
        )

    legacy_seen = set()
    dbt_keys = 0
    for manifest_path in sorted(manifests):
        publisher = manifest_path.relative_to(REPOSITORY_ROOT / "db/data").parts[0]
        if publisher not in UK_LEGACY_ROOT_PUBLISHERS | {"dbt"}:
            continue
        manifest = yaml.safe_load(manifest_path.read_text())
        for year, artifact in manifest["files"].items():
            key = artifact["storage"]["r2"]["key"]
            assert key == build_r2_key(
                source_id=manifest["source_id"],
                package_id=manifest["package_id"],
                year=year,
                sha256=artifact["sha256"],
                filename=artifact["filename"],
                package_path=manifest_path,
            ), manifest_path
            if publisher == "dbt":
                assert key.startswith("raw/uk/dbt/")
                dbt_keys += 1
            else:
                assert key.startswith(f"raw/{publisher}/")
                legacy_seen.add(publisher)
    # Each exception is a publisher with files under the legacy root today.
    assert legacy_seen == UK_LEGACY_ROOT_PUBLISHERS
    assert dbt_keys == 1


def test_all_desnz_manifests_use_canonical_uk_r2_keys_and_pinned_bytes():
    manifests = sorted(DESNZ_DATA_ROOT.glob("*/manifest.yaml"))

    # chronicle#322 adds the road-transport fuel-consumption workbook.
    # chronicle#356 adds Northern Ireland's electricity and gas workbooks and the
    # LSOA and MSOA domestic gas and electricity workbooks. chronicle#420 item 12 adds
    # Quarterly Energy Prices tables 2.4.2, 2.4.3 and 2.5.2.
    assert len(manifests) == 24
    for manifest_path in manifests:
        manifest = yaml.safe_load(manifest_path.read_text())
        for year, artifact in manifest["files"].items():
            local_path = manifest_path.parent / artifact["filename"]
            expected_key = build_r2_key(
                source_id=manifest["source_id"],
                package_id=manifest["package_id"],
                year=year,
                sha256=artifact["sha256"],
                filename=artifact["filename"],
                package_path=manifest_path,
            )

            # The LSOA and MSOA workbooks are R2-only: a fresh clone does not hold them.
            if artifact["storage"].get("local") is False and not local_path.exists():
                assert artifact["filename"].startswith(
                    ("LSOA_domestic_", "MSOA_domestic_")
                )
            else:
                payload = local_path.read_bytes()
                assert len(payload) == artifact["size_bytes"]
                assert hashlib.sha256(payload).hexdigest() == artifact["sha256"]
            assert artifact["storage"]["r2"] == {
                "provider": "r2",
                "bucket": "ledger-raw",
                "key": expected_key,
                "uri": f"r2://ledger-raw/{expected_key}",
            }


def test_every_tracked_file_stays_below_githubs_individual_file_ceiling():
    tracked = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=REPOSITORY_ROOT,
        check=True,
        capture_output=True,
    ).stdout.split(b"\0")
    paths = [REPOSITORY_ROOT / path.decode() for path in tracked if path]
    source_artifacts = [
        path
        for path in paths
        if path.is_file()
        and path.is_relative_to(REPOSITORY_ROOT / "db/data")
        and path.name != "manifest.yaml"
    ]

    assert any(path.is_relative_to(DESNZ_DATA_ROOT) for path in source_artifacts)
    assert not [
        (path.relative_to(REPOSITORY_ROOT), path.stat().st_size)
        for path in paths
        if path.is_file() and path.stat().st_size >= MAX_TRACKED_FILE_SIZE_BYTES
    ]


def test_country_aware_r2_prefix_rejects_wrong_country():
    with pytest.raises(ValueError, match="disagrees with publisher country"):
        build_r2_key(
            source_id="ird",
            package_id="wff",
            year=2024,
            sha256="abc123",
            filename="wff.xlsx",
            prefix="raw/uk",
        )


def test_fetch_source_artifact_writes_manifest_and_inventory(tmp_path):
    source = tmp_path / "source.xls"
    content = b"chronicle artifact fixture"
    source.write_bytes(content)
    output_dir = tmp_path / "data" / "irs_soi" / "table_1_2"

    report = fetch_source_artifact(
        str(source),
        source_id="irs_soi",
        package_id="soi-table-1-2",
        year=2023,
        output_dir=output_dir,
        source_page="https://example.test/source-page",
        table="Publication 1304 Table 1.2",
    )

    expected_sha = hashlib.sha256(content).hexdigest()
    manifest = yaml.safe_load((output_dir / "manifest.yaml").read_text())
    inventory = inventory_source_artifacts(output_dir)

    assert report.valid
    assert report.sha256 == expected_sha
    assert (output_dir / "source.xls").read_bytes() == content
    assert manifest["source_id"] == "irs_soi"
    assert manifest["package_id"] == "soi-table-1-2"
    assert manifest["files"][2023]["sha256"] == expected_sha
    assert manifest["files"][2023]["source_url"] == str(source)
    assert inventory.valid
    assert inventory.counts == {
        "artifact_count": 1,
        "checksum_mismatch_count": 0,
        "manifest_count": 1,
        "missing_count": 0,
        "r2_link_count": 0,
        "r2_only_count": 0,
    }


def test_fetch_rejects_wrong_country_before_reading_or_overwriting_cache(
    tmp_path, monkeypatch
):
    source = tmp_path / "source.xlsx"
    source.write_bytes(b"original official artifact")
    output_dir = tmp_path / "db" / "data" / "ird" / "wff"
    fetch_source_artifact(
        str(source),
        source_id="ird",
        package_id="ird-wff",
        year=2024,
        output_dir=output_dir,
    )
    artifact_path = output_dir / source.name
    manifest_path = output_dir / "manifest.yaml"
    original_artifact = artifact_path.read_bytes()
    original_manifest = manifest_path.read_bytes()

    def unexpected_read(_source_url):
        raise AssertionError("A rejected route must not read the source artifact")

    monkeypatch.setattr("chronicle.artifacts._read_artifact", unexpected_read)
    with pytest.raises(ValueError, match="disagrees with publisher country"):
        fetch_source_artifact(
            str(source),
            source_id="ird",
            package_id="ird-wff",
            year=2024,
            output_dir=output_dir,
            r2_prefix="raw/uk",
        )

    assert artifact_path.read_bytes() == original_artifact
    assert manifest_path.read_bytes() == original_manifest


def test_publish_source_artifacts_uploads_manifest_entries(tmp_path):
    output_dir = tmp_path / "data" / "irs_soi" / "table_1_2"
    source = tmp_path / "source.xls"
    source.write_bytes(b"raw artifact")
    fetch_source_artifact(
        str(source),
        source_id="irs_soi",
        package_id="soi-table-1-2",
        year=2023,
        output_dir=output_dir,
    )
    log = tmp_path / "wrangler.log"
    wrangler = tmp_path / "wrangler"
    wrangler.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {log}\necho ok\n")
    wrangler.chmod(0o755)

    report = publish_source_artifacts(output_dir, wrangler_command=str(wrangler))
    manifest = yaml.safe_load((output_dir / "manifest.yaml").read_text())
    storage = manifest["files"][2023]["storage"]["r2"]

    assert report.valid
    assert report.counts == {
        "artifact_count": 1,
        "failed_count": 0,
        "manifest_count": 1,
        "r2_link_count": 1,
        "skipped_count": 0,
        "uploaded_count": 1,
    }
    assert storage["bucket"] == "ledger-raw"
    assert storage["key"].startswith("raw/irs_soi/soi-table-1-2/2023/")
    assert "ledger-raw/raw/irs_soi/soi-table-1-2/2023/" in log.read_text()


def test_publish_source_artifacts_handles_label_year_entries(tmp_path):
    output_dir = tmp_path / "data" / "ssa" / "ssi_monthly_statistics_2024_12"
    source = tmp_path / "table01.csv"
    source.write_bytes(b"csv artifact")
    fetch_source_artifact(
        str(source),
        source_id="ssa",
        package_id="ssa-ssi-monthly-statistics-2024-12",
        year=2024,
        output_dir=output_dir,
    )
    capture = output_dir / "table01.html"
    capture_bytes = b"<html>capture</html>"
    capture.write_bytes(capture_bytes)
    manifest_path = output_dir / "manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text())
    manifest["files"]["source_capture"] = {
        "filename": capture.name,
        "sha256": hashlib.sha256(capture_bytes).hexdigest(),
        "size_bytes": len(capture_bytes),
    }
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False))
    log = tmp_path / "wrangler.log"
    wrangler = tmp_path / "wrangler"
    wrangler.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {log}\necho ok\n")
    wrangler.chmod(0o755)

    report = publish_source_artifacts(output_dir, wrangler_command=str(wrangler))
    manifest = yaml.safe_load(manifest_path.read_text())
    storage = manifest["files"]["source_capture"]["storage"]["r2"]

    assert report.valid
    assert report.counts["uploaded_count"] == 2
    assert report.counts["failed_count"] == 0
    assert storage["key"] == (
        "raw/ssa/ssa-ssi-monthly-statistics-2024-12/source_capture/"
        f"{hashlib.sha256(capture_bytes).hexdigest()}/table01.html"
    )


def test_publish_source_artifacts_uses_country_for_each_manifest(tmp_path):
    data_root = tmp_path / "ons" / "chronicle" / "db" / "data"
    log = tmp_path / "wrangler.log"
    wrangler = tmp_path / "wrangler"
    wrangler.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {log}\necho ok\n")
    wrangler.chmod(0o755)
    for publisher, package_id, year in (
        ("ird", "ird-wff", 2024),
        ("desnz", "desnz-qep", 2026),
        ("ons", "ons-mye", 2024),
        ("irs_soi", "soi-table", 2023),
    ):
        output_dir = data_root / publisher / package_id
        source = tmp_path / f"{publisher}.csv"
        source.write_bytes(publisher.encode())
        fetch_source_artifact(
            str(source),
            source_id=publisher,
            package_id=package_id,
            year=year,
            output_dir=output_dir,
        )

    report = publish_source_artifacts(data_root, wrangler_command=str(wrangler))

    assert report.valid
    commands = log.read_text()
    assert "ledger-raw/raw/nz/ird/ird-wff/2024/" in commands
    assert "ledger-raw/raw/uk/desnz/desnz-qep/2026/" in commands
    assert "ledger-raw/raw/uk/ons/ons-mye/2024/" in commands
    assert "ledger-raw/raw/irs_soi/soi-table/2023/" in commands


def test_publish_source_artifacts_refuses_stale_country_key(tmp_path):
    output_dir = tmp_path / "data" / "ird" / "wff"
    source = tmp_path / "wff.xlsx"
    source.write_bytes(b"official WFF workbook")
    fetch_source_artifact(
        str(source),
        source_id="ird",
        package_id="ird-wff",
        year=2024,
        output_dir=output_dir,
    )
    manifest_path = output_dir / "manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text())
    artifact = manifest["files"][2024]
    artifact["storage"] = {
        "r2": {
            "provider": "r2",
            "bucket": "ledger-raw",
            "key": (
                f"raw/ird/ird-wff/2024/{artifact['sha256']}/{artifact['filename']}"
            ),
        }
    }
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False))
    log = tmp_path / "wrangler.log"
    wrangler = tmp_path / "wrangler"
    wrangler.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {log}\necho ok\n")
    wrangler.chmod(0o755)

    report = publish_source_artifacts(output_dir, wrangler_command=str(wrangler))

    assert not report.valid
    assert report.entries[0].upload is None
    assert (
        report.entries[0]
        .errors[0]
        .startswith("recorded_r2_key_disagrees_with_country_prefix:")
    )
    assert not log.exists()


def test_publish_source_artifacts_accepts_package_named_packages(tmp_path):
    output_dir = tmp_path / "db" / "data" / "ird" / "packages"
    source = tmp_path / "wff.xlsx"
    source.write_bytes(b"official WFF workbook")
    fetched = fetch_source_artifact(
        str(source),
        source_id="ird",
        package_id="packages",
        year=2024,
        output_dir=output_dir,
    )
    wrangler = tmp_path / "wrangler"
    wrangler.write_text("#!/bin/sh\necho ok\n")
    wrangler.chmod(0o755)

    published = publish_source_artifacts(output_dir, wrangler_command=str(wrangler))

    assert fetched.valid
    assert published.valid
    assert published.counts["uploaded_count"] == 1
    manifest = yaml.safe_load((output_dir / "manifest.yaml").read_text())
    assert manifest["files"][2024]["storage"]["r2"]["key"].startswith(
        "raw/nz/ird/packages/2024/"
    )


def test_inventory_source_artifacts_catches_checksum_mismatch(tmp_path):
    source = tmp_path / "source.xls"
    source.write_bytes(b"original")
    output_dir = tmp_path / "data"
    fetch_source_artifact(
        str(source),
        source_id="irs_soi",
        package_id="soi-table-1-2",
        year=2023,
        output_dir=output_dir,
    )
    (output_dir / "source.xls").write_bytes(b"changed")

    report = inventory_source_artifacts(output_dir)

    assert not report.valid
    assert report.counts["checksum_mismatch_count"] == 1
    assert report.entries[0].errors == ("checksum_mismatch",)


def _r2_only_manifest(output_dir: Path, *, storage: dict) -> Path:
    """Write a one-file manifest whose bytes are declared to live in R2 only."""
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.yaml"
    manifest_path.write_text(
        yaml.safe_dump(
            {
                "source_id": "hmlr",
                "package_id": "hmlr-r2-only",
                "files": {
                    2026: {
                        "filename": "release.csv",
                        "sha256": hashlib.sha256(b"r2 bytes").hexdigest(),
                        "size_bytes": len(b"r2 bytes"),
                        "storage": storage,
                    }
                },
            },
            sort_keys=False,
        )
    )
    return manifest_path


R2_ONLY_STORAGE = {
    "local": False,
    "r2": {
        "provider": "r2",
        "bucket": "ledger-raw",
        "key": "raw/uk/hmlr/hmlr-r2-only/2026/digest/release.csv",
        "uri": "r2://ledger-raw/raw/uk/hmlr/hmlr-r2-only/2026/digest/release.csv",
    },
}


def test_inventory_accepts_absent_r2_only_bytes(tmp_path):
    output_dir = tmp_path / "data" / "hmlr" / "release"
    _r2_only_manifest(output_dir, storage=R2_ONLY_STORAGE)

    report = inventory_source_artifacts(tmp_path / "data")

    assert report.valid
    assert report.counts["missing_count"] == 0
    assert report.counts["r2_only_count"] == 1
    (entry,) = report.entries
    assert entry.r2_only and not entry.exists and entry.errors == ()


def test_inventory_still_checks_r2_only_bytes_when_present(tmp_path):
    output_dir = tmp_path / "data" / "hmlr" / "release"
    _r2_only_manifest(output_dir, storage=R2_ONLY_STORAGE)
    (output_dir / "release.csv").write_bytes(b"other bytes")

    report = inventory_source_artifacts(tmp_path / "data")

    assert not report.valid
    assert report.entries[0].errors == ("checksum_mismatch",)


@pytest.mark.parametrize(
    ("storage", "error"),
    [
        ({"local": False}, "r2_only_without_r2_location"),
        ({**R2_ONLY_STORAGE, "local": "no"}, "malformed_storage_local"),
    ],
)
def test_inventory_rejects_malformed_r2_only_storage(tmp_path, storage, error):
    output_dir = tmp_path / "data" / "hmlr" / "release"
    _r2_only_manifest(output_dir, storage=storage)

    report = inventory_source_artifacts(tmp_path / "data")

    assert not report.valid
    assert error in report.entries[0].errors


def _logging_wrangler(tmp_path: Path) -> tuple[Path, Path]:
    log = tmp_path / "wrangler.log"
    wrangler = tmp_path / "wrangler"
    wrangler.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {log}\necho ok\n")
    wrangler.chmod(0o755)
    return wrangler, log


def test_publish_raw_skips_absent_r2_only_bytes(tmp_path):
    wrangler, log = _logging_wrangler(tmp_path)
    output_dir = tmp_path / "data" / "hmlr" / "release"
    manifest_path = _r2_only_manifest(output_dir, storage=R2_ONLY_STORAGE)
    original_manifest = manifest_path.read_bytes()

    report = publish_source_artifacts(tmp_path / "data", wrangler_command=str(wrangler))

    assert report.valid
    assert report.counts["skipped_count"] == 1
    assert report.counts["uploaded_count"] == 0
    assert report.entries[0].r2_location.key == R2_ONLY_STORAGE["r2"]["key"]
    assert not log.exists()
    assert manifest_path.read_bytes() == original_manifest


def test_publish_raw_uploads_present_r2_only_bytes_and_keeps_the_marker(tmp_path):
    wrangler, log = _logging_wrangler(tmp_path)
    output_dir = tmp_path / "data" / "hmlr" / "release"
    manifest_path = output_dir / "manifest.yaml"
    key = build_r2_key(
        source_id="hmlr",
        package_id="hmlr-r2-only",
        year=2026,
        sha256=hashlib.sha256(b"r2 bytes").hexdigest(),
        filename="release.csv",
        package_path=manifest_path,
    )
    _r2_only_manifest(
        output_dir,
        storage={"local": False, "r2": {"bucket": "ledger-raw", "key": key}},
    )
    (output_dir / "release.csv").write_bytes(b"r2 bytes")

    report = publish_source_artifacts(tmp_path / "data", wrangler_command=str(wrangler))
    storage = yaml.safe_load(manifest_path.read_text())["files"][2026]["storage"]

    assert report.valid
    assert report.counts["uploaded_count"] == 1
    assert report.counts["skipped_count"] == 0
    assert f"ledger-raw/{key}" in log.read_text()
    assert storage["local"] is False
    assert storage["r2"]["key"] == key


def test_publish_raw_refuses_r2_only_bytes_without_an_r2_location(tmp_path):
    wrangler, log = _logging_wrangler(tmp_path)
    output_dir = tmp_path / "data" / "hmlr" / "release"
    _r2_only_manifest(output_dir, storage={"local": False})
    (output_dir / "release.csv").write_bytes(b"r2 bytes")

    report = publish_source_artifacts(tmp_path / "data", wrangler_command=str(wrangler))

    assert not report.valid
    assert report.entries[0].errors == ("r2_only_without_r2_location",)
    assert not log.exists()


def _fetch_release(tmp_path: Path, content: bytes) -> Path:
    source = tmp_path / "release.csv"
    source.write_bytes(content)
    output_dir = tmp_path / "data" / "hmlr" / "release"
    fetch_source_artifact(
        str(source),
        source_id="hmlr",
        package_id="hmlr-release",
        year=2026,
        output_dir=output_dir,
    )
    return output_dir


def test_fetch_publish_and_inventory_hash_files_without_reading_them_whole(
    tmp_path, monkeypatch
):
    # Raw files can be several GB (chronicle#409), so none is read whole.
    def refuse_whole_read(path):
        raise AssertionError(f"read whole: {path}")

    monkeypatch.setattr(Path, "read_bytes", refuse_whole_read)
    wrangler, _ = _logging_wrangler(tmp_path)
    output_dir = _fetch_release(tmp_path, b"raw release bytes")

    published = publish_source_artifacts(output_dir, wrangler_command=str(wrangler))
    inventory = inventory_source_artifacts(output_dir)

    assert published.valid and inventory.valid
    (entry,) = published.entries
    assert entry.sha256 == hashlib.sha256(b"raw release bytes").hexdigest()
    assert entry.size_bytes == len(b"raw release bytes")
    assert inventory.entries[0].sha256_actual == entry.sha256


class _RecordingS3Client:
    uploads: list[tuple[str, str, bytes, str | None]] = []
    error: Exception | None = None
    # What HEAD finds under the key before an upload, and after one that failed.
    existing_size: int | Exception | None = None
    size_after_error: int | Exception | None = None

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return None

    def object_size(self, bucket, key):
        if isinstance(self.existing_size, Exception):
            raise self.existing_size
        return self.existing_size

    def put_file(self, bucket, key, path, *, content_type=None):
        if self.error is not None:
            type(self).existing_size = self.size_after_error
            raise self.error
        self.uploads.append((bucket, key, Path(path).read_bytes(), content_type))
        return 1


def test_files_above_the_wrangler_limit_go_through_the_s3_api(tmp_path, monkeypatch):
    wrangler, log = _logging_wrangler(tmp_path)
    output_dir = _fetch_release(tmp_path, b"above the limit")
    monkeypatch.setattr("chronicle.artifacts.WRANGLER_PUT_LIMIT_BYTES", 4)
    monkeypatch.setattr(_RecordingS3Client, "uploads", [])
    monkeypatch.setattr("chronicle.artifacts._r2_s3_client", _RecordingS3Client)

    report = publish_source_artifacts(output_dir, wrangler_command=str(wrangler))
    manifest = yaml.safe_load((output_dir / "manifest.yaml").read_text())
    r2 = manifest["files"][2026]["storage"]["r2"]

    assert report.valid
    assert report.counts["uploaded_count"] == 1
    assert report.entries[0].upload.command[0] == "r2-s3-multipart-put"
    assert _RecordingS3Client.uploads == [
        ("ledger-raw", r2["key"], b"above the limit", "text/csv")
    ]
    assert r2["key"].startswith("raw/uk/hmlr/hmlr-release/2026/")
    assert not log.exists()


@pytest.mark.parametrize(
    "size_after_error",
    [None, R2S3Error("HEAD failed")],
    ids=["nothing-under-the-key", "head-fails-too"],
)
def test_a_failed_s3_upload_records_no_r2_location(
    tmp_path, monkeypatch, size_after_error
):
    wrangler, log = _logging_wrangler(tmp_path)
    output_dir = _fetch_release(tmp_path, b"above the limit")
    monkeypatch.setattr("chronicle.artifacts.WRANGLER_PUT_LIMIT_BYTES", 4)
    monkeypatch.setattr(_RecordingS3Client, "error", R2S3Error("HTTP 403: denied"))
    monkeypatch.setattr(_RecordingS3Client, "existing_size", None)
    monkeypatch.setattr(_RecordingS3Client, "size_after_error", size_after_error)
    monkeypatch.setattr("chronicle.artifacts._r2_s3_client", _RecordingS3Client)

    report = publish_source_artifacts(output_dir, wrangler_command=str(wrangler))
    manifest = yaml.safe_load((output_dir / "manifest.yaml").read_text())

    assert not report.valid
    assert report.entries[0].errors == ("r2_upload_failed",)
    # The upload's own error is reported, not the check that followed it.
    assert report.entries[0].upload.stderr == "HTTP 403: denied"
    assert "storage" not in manifest["files"][2026]
    assert not log.exists()


@pytest.mark.parametrize(
    ("existing_size", "sent"),
    [(15, False), (14, True)],
    ids=["same-size", "other-size"],
)
def test_an_object_of_the_files_size_under_its_key_is_not_sent_again(
    tmp_path, monkeypatch, existing_size, sent
):
    # The key carries the file's sha256, so an object of its size is the file.
    wrangler, log = _logging_wrangler(tmp_path)
    output_dir = _fetch_release(tmp_path, b"above the limit")
    monkeypatch.setattr("chronicle.artifacts.WRANGLER_PUT_LIMIT_BYTES", 4)
    monkeypatch.setattr(_RecordingS3Client, "uploads", [])
    monkeypatch.setattr(_RecordingS3Client, "existing_size", existing_size)
    monkeypatch.setattr("chronicle.artifacts._r2_s3_client", _RecordingS3Client)

    report = publish_source_artifacts(output_dir, wrangler_command=str(wrangler))
    manifest = yaml.safe_load((output_dir / "manifest.yaml").read_text())
    entry = report.entries[0]

    assert report.valid
    assert manifest["files"][2026]["storage"]["r2"]["key"] == entry.r2_location.key
    assert len(_RecordingS3Client.uploads) == int(sent)
    assert (entry.upload.stdout == "already in R2") is not sent
    assert not log.exists()


def test_an_upload_whose_completion_landed_counts_as_uploaded(tmp_path, monkeypatch):
    # A completion can commit and lose its response: the retry then finds no
    # upload and put_file raises, though the object is in R2.
    wrangler, log = _logging_wrangler(tmp_path)
    output_dir = _fetch_release(tmp_path, b"above the limit")
    monkeypatch.setattr("chronicle.artifacts.WRANGLER_PUT_LIMIT_BYTES", 4)
    monkeypatch.setattr(
        _RecordingS3Client,
        "error",
        R2S3Error("POST key returned HTTP 404: <Code>NoSuchUpload</Code>"),
    )
    monkeypatch.setattr(_RecordingS3Client, "existing_size", None)
    monkeypatch.setattr(_RecordingS3Client, "size_after_error", 15)
    monkeypatch.setattr("chronicle.artifacts._r2_s3_client", _RecordingS3Client)

    report = publish_source_artifacts(output_dir, wrangler_command=str(wrangler))
    manifest = yaml.safe_load((output_dir / "manifest.yaml").read_text())
    entry = report.entries[0]

    assert report.valid
    assert entry.errors == ()
    assert "NoSuchUpload" in entry.upload.stdout
    assert manifest["files"][2026]["storage"]["r2"]["key"] == entry.r2_location.key
    assert not log.exists()


def test_a_derived_file_is_sent_whatever_is_under_its_key(tmp_path, monkeypatch):
    # A derived key names the build, not the bytes: a rebuilt file of the same
    # size, under the same build ID, may hold other bytes.
    suite = tmp_path / "suite"
    suite.mkdir()
    (suite / "ledger.db").write_bytes(b"rebuilt ledger")
    monkeypatch.setattr("chronicle.artifacts.WRANGLER_PUT_LIMIT_BYTES", 4)
    monkeypatch.setattr(_RecordingS3Client, "uploads", [])
    monkeypatch.setattr(_RecordingS3Client, "existing_size", 14)
    monkeypatch.setattr("chronicle.artifacts._r2_s3_client", _RecordingS3Client)

    def publish():
        return publish_derived_artifacts(
            suite,
            source_id="ons",
            package_id="pkg",
            year=2024,
            build_id="ledger.build.v1:test123",
            wrangler_command="false",
        )

    sent = publish()
    monkeypatch.setattr(
        _RecordingS3Client, "error", R2S3Error("HTTP 404: NoSuchUpload")
    )
    monkeypatch.setattr(_RecordingS3Client, "size_after_error", 14)
    failed = publish()

    assert sent.valid
    assert sent.entries[0].upload.stdout == "uploaded in 1 parts"
    assert [upload[2] for upload in _RecordingS3Client.uploads] == [b"rebuilt ledger"]
    assert not failed.valid
    assert failed.entries[0].upload.stderr == "HTTP 404: NoSuchUpload"


def test_the_s3_path_starts_one_byte_above_the_wrangler_limit(tmp_path, monkeypatch):
    # Wrangler refuses only files above its limit (sizeBytes > 300 MiB).
    wrangler, log = _logging_wrangler(tmp_path)
    sent: list[int] = []

    class SizeRecordingClient(_RecordingS3Client):
        def put_file(self, bucket, key, path, *, content_type=None):
            sent.append(Path(path).stat().st_size)
            return 4

    monkeypatch.setattr(_RecordingS3Client, "existing_size", None)
    monkeypatch.setattr("chronicle.artifacts._r2_s3_client", SizeRecordingClient)
    location = ArtifactStorageLocation(provider="r2", bucket="ledger-raw", key="raw/k")
    results = {}
    for size in (WRANGLER_PUT_LIMIT_BYTES, WRANGLER_PUT_LIMIT_BYTES + 1):
        path = tmp_path / f"{size}.zip"
        with path.open("wb") as stream:
            stream.truncate(size)  # sparse, so nothing is written
        results[size] = _upload_r2_object(
            location, path, wrangler_command=str(wrangler)
        )

    assert WRANGLER_PUT_LIMIT_BYTES == 300 * 1024 * 1024
    assert results[WRANGLER_PUT_LIMIT_BYTES].command[0] == str(wrangler)
    assert results[WRANGLER_PUT_LIMIT_BYTES + 1].command[0] == "r2-s3-multipart-put"
    assert sent == [WRANGLER_PUT_LIMIT_BYTES + 1]
    assert log.read_text().count("r2 object put") == 1


def test_fetch_keeps_the_earlier_copy_when_a_download_fails(tmp_path):
    output_dir = _fetch_release(tmp_path, b"first copy")

    with pytest.raises(FileNotFoundError):
        fetch_source_artifact(
            str(tmp_path / "gone" / "release.csv"),
            source_id="hmlr",
            package_id="hmlr-release",
            year=2026,
            output_dir=output_dir,
        )

    assert (output_dir / "release.csv").read_bytes() == b"first copy"
    assert not (output_dir / "release.csv.partial").exists()


def test_artifact_cli_commands_emit_json(tmp_path, capsys):
    source = tmp_path / "source.xls"
    source.write_bytes(b"cli artifact")
    output_dir = tmp_path / "artifact-dir"

    exit_code = harness_main(
        [
            "fetch-artifact",
            "--url",
            str(source),
            "--source-id",
            "irs_soi",
            "--package-id",
            "soi-table-cli",
            "--year",
            "2023",
            "--out-dir",
            str(output_dir),
        ]
    )
    fetch_payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert fetch_payload["valid"]
    assert (output_dir / "manifest.yaml").exists()

    exit_code = harness_main(
        [
            "inventory-artifacts",
            "--root",
            str(output_dir),
        ]
    )
    inventory_payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert inventory_payload["valid"]
    assert inventory_payload["counts"]["artifact_count"] == 1

    wrangler = tmp_path / "wrangler"
    wrangler.write_text("#!/bin/sh\necho ok\n")
    wrangler.chmod(0o755)
    exit_code = harness_main(
        [
            "publish-raw",
            "--root",
            str(output_dir),
            "--wrangler-command",
            str(wrangler),
        ]
    )
    raw_payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert raw_payload["valid"]
    assert raw_payload["counts"]["uploaded_count"] == 1


def test_bootstrap_r2_reports_missing_authentication(tmp_path):
    wrangler = tmp_path / "wrangler"
    wrangler.write_text("#!/bin/sh\necho 'You are not authenticated.'\n")
    wrangler.chmod(0o755)

    report = bootstrap_r2_buckets(wrangler_command=str(wrangler))

    assert not report.valid
    assert not report.authenticated
    assert "wrangler_not_authenticated" in report.errors[0]


def test_publish_derived_artifacts_uploads_build_directory(tmp_path):
    suite = tmp_path / "suite"
    reports = suite / "reports"
    reports.mkdir(parents=True)
    build_id = "ledger.build.v1:test123"
    (reports / "database.json").write_text(json.dumps({"build_id": build_id}))
    (reports / "build_summary.json").write_text(
        json.dumps({"reports": {"database": {"build_id": build_id}}})
    )
    (suite / "facts.jsonl").write_text("{}\n")
    log = tmp_path / "wrangler.log"
    wrangler = tmp_path / "wrangler"
    wrangler.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {log}\necho ok\n")
    wrangler.chmod(0o755)

    report = publish_derived_artifacts(
        suite,
        source_id="irs_soi",
        package_id="soi-table-1-1",
        year=2023,
        build_artifacts_output=tmp_path / "build_artifacts.jsonl",
        wrangler_command=str(wrangler),
    )

    uploaded_names = {entry.artifact_name for entry in report.entries}
    command_log = log.read_text()
    build_artifact_rows = [
        json.loads(line)
        for line in (tmp_path / "build_artifacts.jsonl").read_text().splitlines()
    ]

    assert report.valid
    assert infer_build_id(suite) == build_id
    assert report.build_id == build_id
    assert report.build_artifacts_path == str(tmp_path / "build_artifacts.jsonl")
    assert uploaded_names == {
        "reports/build_summary.json",
        "reports/database.json",
        "facts.jsonl",
    }
    assert len(build_artifact_rows) == 3
    assert build_artifact_rows[0]["build_id"] == build_id
    assert build_artifact_rows[0]["r2_bucket"] == "ledger-derived"
    assert "ledger-derived/derived/irs_soi/soi-table-1-1/2023/" in command_log
    assert "reports/build_summary.json" in command_log


@pytest.mark.parametrize("write_build_artifacts", [False, True])
def test_publish_derived_artifacts_rejects_unknown_build_before_side_effects(
    tmp_path,
    write_build_artifacts,
):
    suite = tmp_path / "suite"
    reports = suite / "reports"
    reports.mkdir(parents=True)
    (reports / "database.json").write_text(
        json.dumps({"build_id": "future.build.v9:invalid"})
    )
    (suite / "facts.jsonl").write_text("{}\n")
    upload_log = tmp_path / "wrangler.log"
    wrangler = tmp_path / "wrangler"
    wrangler.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {upload_log}\necho ok\n")
    wrangler.chmod(0o755)
    build_artifacts_path = tmp_path / "build_artifacts.jsonl"
    build_artifacts_path.write_text("sentinel\n")

    report = publish_derived_artifacts(
        suite,
        source_id="irs_soi",
        package_id="soi-table-1-1",
        year=2023,
        build_artifacts_output=(
            build_artifacts_path if write_build_artifacts else None
        ),
        wrangler_command=str(wrangler),
    )

    assert report.errors == ("malformed_build_id",)
    assert report.entries == ()
    assert not upload_log.exists()
    assert build_artifacts_path.read_text() == "sentinel\n"


def test_build_artifact_rows_skips_failed_uploads(tmp_path):
    suite = tmp_path / "suite"
    reports = suite / "reports"
    reports.mkdir(parents=True)
    (reports / "database.json").write_text(
        json.dumps({"build_id": "ledger.build.v1:failed-row"})
    )
    (suite / "facts.jsonl").write_text("{}\n")
    wrangler = tmp_path / "wrangler"
    wrangler.write_text("#!/bin/sh\nexit 1\n")
    wrangler.chmod(0o755)

    report = publish_derived_artifacts(
        suite,
        source_id="irs_soi",
        package_id="soi-table-1-1",
        year=2023,
        wrangler_command=str(wrangler),
    )

    assert not report.valid
    assert build_artifact_rows(report) == ()


def test_publish_derived_cli_emits_json(tmp_path, capsys):
    suite = tmp_path / "suite"
    reports = suite / "reports"
    reports.mkdir(parents=True)
    (reports / "database.json").write_text(
        json.dumps({"build_id": "ledger.build.v1:cli"})
    )
    (suite / "ledger.db").write_bytes(b"db")
    log = tmp_path / "wrangler.log"
    wrangler = tmp_path / "wrangler"
    wrangler.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {log}\necho ok\n")
    wrangler.chmod(0o755)

    exit_code = harness_main(
        [
            "publish-derived",
            "--dir",
            str(suite),
            "--source-id",
            "irs_soi",
            "--package-id",
            "soi-table-1-1",
            "--year",
            "2023",
            "--wrangler-command",
            str(wrangler),
            "--build-artifacts-out",
            str(tmp_path / "build_artifacts.jsonl"),
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["valid"]
    assert payload["build_id"] == "ledger.build.v1:cli"
    assert payload["counts"]["artifact_count"] == 2
    assert (tmp_path / "build_artifacts.jsonl").exists()


def test_top_level_cli_dispatches_publish_derived(tmp_path, capsys, monkeypatch):
    suite = tmp_path / "suite"
    reports = suite / "reports"
    reports.mkdir(parents=True)
    (reports / "database.json").write_text(
        json.dumps({"build_id": "ledger.build.v1:top-cli"})
    )
    (suite / "facts.jsonl").write_text("{}\n")
    wrangler = tmp_path / "wrangler"
    wrangler.write_text("#!/bin/sh\necho ok\n")
    wrangler.chmod(0o755)
    monkeypatch.setattr(
        "sys.argv",
        [
            "chronicle",
            "publish-derived",
            "--dir",
            str(suite),
            "--source-id",
            "irs_soi",
            "--package-id",
            "soi-table-1-1",
            "--year",
            "2023",
            "--wrangler-command",
            str(wrangler),
        ],
    )

    with pytest.raises(SystemExit) as exc:
        cli_main()
    payload = json.loads(capsys.readouterr().out)

    assert exc.value.code == 0
    assert payload["valid"]
