"""Source artifact acquisition and storage helpers for Chronicle."""

from __future__ import annotations

import errno
import hashlib
import json
import mimetypes
import os
import posixpath
import re
import shlex
import sqlite3
import stat
import subprocess
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from fnmatch import fnmatch
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from typing import Any, BinaryIO, Iterator, Literal, get_args
from unicodedata import normalize
from urllib.parse import unquote, urlparse

import httpx
import yaml

from chronicle import r2_s3
from chronicle.epoch import EMIT_EPOCH, Epoch, canonicalize_key, hash_domain
from chronicle.yaml_io import safe_load as safe_load_yaml

DEFAULT_R2_RAW_BUCKET = "ledger-raw"
DEFAULT_R2_DERIVED_BUCKET = "ledger-derived"
DEFAULT_R2_PREFIX = "raw"
DEFAULT_R2_DERIVED_PREFIX = "derived"
#: ``wrangler r2 object put`` refuses objects above 300 MiB. Larger files go to R2
#: through its S3-compatible API as multipart uploads (chronicle#409).
WRANGLER_PUT_LIMIT_BYTES = 300 * 1024 * 1024

# New UK and New Zealand uploads are namespaced by country. US objects predate
# the country segment and deliberately keep their legacy ``raw/{source_id}``
# and ``derived/{source_id}`` shapes. Publisher directories are the stable
# routing input because they are shared by packages/ and db/data/.
R2_COUNTRY_PUBLISHERS = {
    "nz": frozenset({"ird", "mbie", "msd", "stats_nz", "treasury"}),
    "uk": frozenset(
        {
            "centax",
            "defra",
            "desnz",
            "dft",
            "dwp",
            "gambling_commission",
            "hmlr",
            "hmrc",
            "isc",
            "mhclg",
            "nisra",
            "nrs",
            "obr",
            "ons",
            "revenue_scotland",
            "ros",
            "scotgov",
            "slc",
            "ucl",
            "voa",
            "welshgov",
            "wra",
        }
    ),
}


@dataclass(frozen=True)
class ArtifactStorageLocation:
    """Location metadata for a stored artifact."""

    provider: str
    bucket: str
    key: str

    @property
    def uri(self) -> str:
        """Return a storage URI."""
        return f"{self.provider}://{self.bucket}/{self.key}"

    def to_dict(self) -> dict[str, str]:
        """Return a JSON-serializable location."""
        return {
            "provider": self.provider,
            "bucket": self.bucket,
            "key": self.key,
            "uri": self.uri,
        }


@dataclass(frozen=True)
class ArtifactCommandResult:
    """Result from a storage command."""

    command: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        """Whether the command succeeded."""
        return self.returncode == 0

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable result."""
        return {
            "command": list(self.command),
            "returncode": self.returncode,
            "stdout": self.stdout,
            "stderr": self.stderr,
        }


@dataclass(frozen=True)
class ArtifactFetchReport:
    """Report from fetching and storing one source artifact."""

    source_id: str
    package_id: str
    year: int
    source_url: str
    filename: str
    local_path: str
    manifest_path: str
    sha256: str
    size_bytes: int
    fetched_at: str
    r2_location: ArtifactStorageLocation | None
    r2_upload: ArtifactCommandResult | None
    errors: tuple[str, ...] = ()
    previous_version: dict[str, Any] | None = None

    @property
    def valid(self) -> bool:
        """Whether acquisition and optional upload succeeded."""
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""
        return {
            "valid": self.valid,
            "source_id": self.source_id,
            "package_id": self.package_id,
            "year": self.year,
            "source_url": self.source_url,
            "filename": self.filename,
            "local_path": self.local_path,
            "manifest_path": self.manifest_path,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "fetched_at": self.fetched_at,
            "r2_location": (self.r2_location.to_dict() if self.r2_location else None),
            "r2_upload": self.r2_upload.to_dict() if self.r2_upload else None,
            "previous_version": self.previous_version,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class ArtifactInventoryEntry:
    """One manifest-declared source artifact status."""

    manifest_path: str
    year: str
    filename: str
    local_path: str
    exists: bool
    sha256_expected: str | None
    sha256_actual: str | None
    size_bytes: int | None
    source_url: str | None
    r2: dict[str, Any] | None
    errors: tuple[str, ...]
    r2_only: bool = False

    @property
    def valid(self) -> bool:
        """Whether this artifact is checksum-valid, or R2-only and absent."""
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable inventory entry."""
        return {
            "valid": self.valid,
            "manifest_path": self.manifest_path,
            "year": self.year,
            "filename": self.filename,
            "local_path": self.local_path,
            "exists": self.exists,
            "sha256_expected": self.sha256_expected,
            "sha256_actual": self.sha256_actual,
            "size_bytes": self.size_bytes,
            "source_url": self.source_url,
            "r2": self.r2,
            "r2_only": self.r2_only,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class ArtifactInventoryReport:
    """Manifest inventory report for source artifacts."""

    root: str
    counts: dict[str, int]
    entries: tuple[ArtifactInventoryEntry, ...]
    errors: tuple[str, ...] = ()
    skipped_manifests: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        """Whether every manifest entry is locally available and valid."""
        return not self.errors and all(entry.valid for entry in self.entries)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""
        return {
            "valid": self.valid,
            "root": self.root,
            "counts": self.counts,
            "skipped_manifests": list(self.skipped_manifests),
            "entries": [entry.to_dict() for entry in self.entries],
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class RawArtifactPublishEntry:
    """One manifest-declared raw artifact upload status."""

    manifest_path: str
    source_id: str
    package_id: str
    year: str
    filename: str
    local_path: str
    sha256: str | None
    size_bytes: int | None
    r2_location: ArtifactStorageLocation | None
    upload: ArtifactCommandResult | None
    errors: tuple[str, ...] = ()
    skipped: bool = False

    @property
    def valid(self) -> bool:
        """Whether this raw artifact uploaded, or is R2-only and absent here."""
        if self.errors:
            return False
        return self.skipped or (self.upload is not None and self.upload.ok)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable entry."""
        return {
            "valid": self.valid,
            "manifest_path": self.manifest_path,
            "source_id": self.source_id,
            "package_id": self.package_id,
            "year": self.year,
            "filename": self.filename,
            "local_path": self.local_path,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "r2_location": (self.r2_location.to_dict() if self.r2_location else None),
            "upload": self.upload.to_dict() if self.upload else None,
            "skipped": self.skipped,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class RawArtifactPublishReport:
    """Report from publishing local manifest-declared raw artifacts to R2."""

    root: str
    entries: tuple[RawArtifactPublishEntry, ...]
    errors: tuple[str, ...] = ()
    skipped_manifests: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        """Whether every raw artifact uploaded and manifest metadata was updated."""
        return not self.errors and all(entry.valid for entry in self.entries)

    @property
    def counts(self) -> dict[str, int]:
        """Return summary counts."""
        manifest_paths = {entry.manifest_path for entry in self.entries}
        return {
            "skipped_manifest_count": len(self.skipped_manifests),
            "manifest_count": len(manifest_paths),
            "artifact_count": len(self.entries),
            "uploaded_count": sum(
                1 for entry in self.entries if entry.valid and not entry.skipped
            ),
            "skipped_count": sum(1 for entry in self.entries if entry.skipped),
            "failed_count": sum(1 for entry in self.entries if not entry.valid),
            "r2_link_count": sum(
                1 for entry in self.entries if entry.r2_location is not None
            ),
        }

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""
        return {
            "valid": self.valid,
            "root": self.root,
            "counts": self.counts,
            "skipped_manifests": list(self.skipped_manifests),
            "entries": [entry.to_dict() for entry in self.entries],
            "errors": list(self.errors),
        }


RawArtifactVerificationStatus = Literal[
    "verified",
    "key_mismatch",
    "digest_mismatch",
    "size_mismatch",
    "missing_remote",
    "no_r2_location",
    "fetch_error",
    "invalid_manifest",
]


@dataclass(frozen=True)
class RawArtifactVerifyEntry:
    """Read-only comparison of one declared R2 object and its pinned bytes."""

    manifest_path: str
    source_id: str
    package_id: str
    year: str
    filename: str
    local_path: str
    status: RawArtifactVerificationStatus
    canonical_key: str | None
    r2_location: ArtifactStorageLocation | None
    sha256_expected: str | None
    size_bytes_expected: int | None
    sha256_remote: str | None = None
    size_bytes_remote: int | None = None
    sha256_local: str | None = None
    size_bytes_local: int | None = None
    fetch: ArtifactCommandResult | None = None
    errors: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        """Whether the key and all available bytes match the manifest."""
        return self.status == "verified"

    def to_dict(self) -> dict[str, Any]:
        """Return metadata and diagnostics without the remote payload."""
        return {
            "valid": self.valid,
            "manifest_path": self.manifest_path,
            "source_id": self.source_id,
            "package_id": self.package_id,
            "year": self.year,
            "filename": self.filename,
            "local_path": self.local_path,
            "status": self.status,
            "canonical_key": self.canonical_key,
            "r2_location": self.r2_location.to_dict() if self.r2_location else None,
            "sha256_expected": self.sha256_expected,
            "size_bytes_expected": self.size_bytes_expected,
            "sha256_remote": self.sha256_remote,
            "size_bytes_remote": self.size_bytes_remote,
            "sha256_local": self.sha256_local,
            "size_bytes_local": self.size_bytes_local,
            "fetch": self.fetch.to_dict() if self.fetch else None,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class RawArtifactVerifyReport:
    """Verification report; undeclared R2 locations also fail the audit."""

    root: str
    entries: tuple[RawArtifactVerifyEntry, ...]
    errors: tuple[str, ...] = ()
    skipped_manifests: tuple[str, ...] = ()
    allow_skipped_manifests: bool = False

    @property
    def valid(self) -> bool:
        """Whether verification succeeded with the requested scan coverage."""
        return (
            (self.allow_skipped_manifests or not self.skipped_manifests)
            and not self.errors
            and all(entry.valid for entry in self.entries)
        )

    @property
    def counts(self) -> dict[str, int]:
        """Count each closed status separately, including missing R2 metadata."""
        return {
            "skipped_manifest_count": len(self.skipped_manifests),
            "manifest_count": len({entry.manifest_path for entry in self.entries}),
            "artifact_count": len(self.entries),
            "r2_link_count": sum(
                entry.r2_location is not None for entry in self.entries
            ),
            "failed_count": sum(not entry.valid for entry in self.entries),
            **{
                f"{status}_count": sum(entry.status == status for entry in self.entries)
                for status in get_args(RawArtifactVerificationStatus)
            },
        }

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable verification report."""
        return {
            "valid": self.valid,
            "root": self.root,
            "counts": self.counts,
            "skipped_manifests": list(self.skipped_manifests),
            "entries": [entry.to_dict() for entry in self.entries],
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class R2BootstrapReport:
    """Report from bootstrapping Chronicle R2 buckets."""

    buckets: tuple[str, ...]
    commands: tuple[ArtifactCommandResult, ...]
    authenticated: bool
    errors: tuple[str, ...]

    @property
    def valid(self) -> bool:
        """Whether all requested buckets were created or already available."""
        return self.authenticated and not self.errors

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""
        return {
            "valid": self.valid,
            "authenticated": self.authenticated,
            "buckets": list(self.buckets),
            "commands": [command.to_dict() for command in self.commands],
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class DerivedArtifactUploadEntry:
    """One derived build artifact upload status."""

    artifact_name: str
    local_path: str
    sha256: str
    size_bytes: int
    r2_location: ArtifactStorageLocation
    upload: ArtifactCommandResult

    @property
    def valid(self) -> bool:
        """Whether this derived artifact uploaded successfully."""
        return self.upload.ok

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable entry."""
        return {
            "valid": self.valid,
            "artifact_name": self.artifact_name,
            "local_path": self.local_path,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "r2_location": self.r2_location.to_dict(),
            "upload": self.upload.to_dict(),
        }


@dataclass(frozen=True)
class DerivedArtifactPublishReport:
    """Report from publishing deterministic build outputs to R2."""

    input_dir: str
    source_id: str
    package_id: str
    year: int
    build_id: str
    entries: tuple[DerivedArtifactUploadEntry, ...]
    build_artifacts_path: str | None = None
    errors: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        """Whether every derived artifact uploaded successfully."""
        return not self.errors and all(entry.valid for entry in self.entries)

    @property
    def counts(self) -> dict[str, int]:
        """Return summary counts."""
        return {
            "artifact_count": len(self.entries),
            "uploaded_count": sum(1 for entry in self.entries if entry.valid),
            "failed_count": sum(1 for entry in self.entries if not entry.valid),
        }

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""
        return {
            "valid": self.valid,
            "input_dir": self.input_dir,
            "source_id": self.source_id,
            "package_id": self.package_id,
            "year": self.year,
            "build_id": self.build_id,
            "build_artifacts_path": self.build_artifacts_path,
            "counts": self.counts,
            "entries": [entry.to_dict() for entry in self.entries],
            "errors": list(self.errors),
        }


def fetch_source_artifact(
    source_url: str,
    *,
    source_id: str,
    package_id: str,
    year: int,
    output_dir: str | Path,
    dataset: str | None = None,
    source_page: str | None = None,
    table: str | None = None,
    filename: str | None = None,
    new_version: bool = False,
    upload_r2: bool = False,
    r2_bucket: str = DEFAULT_R2_RAW_BUCKET,
    r2_prefix: str | None = None,
    wrangler_command: str = "npx wrangler",
) -> ArtifactFetchReport:
    """Fetch/register a source artifact and optionally upload it to R2."""
    output = Path(output_dir)
    resolved_r2_prefix = resolve_r2_prefix(
        prefix=r2_prefix,
        default_prefix=DEFAULT_R2_PREFIX,
        source_id=source_id,
        package_path=output,
    )
    fetched_at = datetime.now(UTC).replace(microsecond=0).isoformat()
    artifact_filename = filename or _filename_from_url(source_url)
    if not artifact_filename:
        raise ValueError("Could not infer artifact filename; pass --filename.")

    output.mkdir(parents=True, exist_ok=True)
    local_path = output / artifact_filename
    manifest_path = output / "manifest.yaml"
    if Path(artifact_filename).name != artifact_filename or artifact_filename == "..":
        raise ValueError("--filename must be a file name in the output directory")
    if _is_manifest(local_path):
        raise ValueError("--filename cannot be a manifest")

    # A folder of this fetch's own, so that no recorded file has its name.
    with TemporaryDirectory(dir=output, prefix=".fetch-") as folder:
        staged = Path(folder) / artifact_filename
        sha256, size_bytes = _read_artifact(source_url, staged)
        payload, errors = _check_fetch_manifests(
            manifest_path, year, artifact_filename, sha256, new_version
        )
        accepted = not errors
        if accepted:
            staged.replace(local_path)

    previous = _year_entry(payload, year)[1]
    old = (previous.get("sha256"), previous.get("filename"))
    new = (sha256, artifact_filename)
    replaced = any(a and a != b for a, b in zip(old, new))

    r2_location = ArtifactStorageLocation(
        provider="r2",
        bucket=r2_bucket,
        key=build_r2_key(
            source_id=source_id,
            package_id=package_id,
            year=year,
            sha256=sha256,
            filename=artifact_filename,
            prefix=resolved_r2_prefix,
            package_path=output,
        ),
    )
    r2_upload = None
    if accepted and upload_r2:
        r2_upload = _upload_r2_object(
            r2_location,
            local_path,
            wrangler_command=wrangler_command,
            content_addressed=True,
        )
        if not r2_upload.ok:
            errors.append("r2_upload_failed")

    uploaded = r2_location if r2_upload and r2_upload.ok else None
    previous_version = None
    if accepted:
        if replaced:
            previous_version = {
                key: previous.get(key)
                for key in ("filename", "sha256", "size_bytes", "fetched_at", "storage")
            }
        _upsert_manifest(
            manifest_path,
            source_id=source_id,
            package_id=package_id,
            dataset=dataset or f"{source_id}_{package_id}",
            source_page=source_page or source_url,
            table=table or package_id,
            year=year,
            filename=artifact_filename,
            source_url=source_url,
            sha256=sha256,
            size_bytes=size_bytes,
            fetched_at=fetched_at,
            r2_location=uploaded,
        )

    return ArtifactFetchReport(
        source_id=source_id,
        package_id=package_id,
        year=year,
        source_url=source_url,
        filename=artifact_filename,
        local_path=str(local_path),
        manifest_path=str(manifest_path),
        sha256=sha256,
        size_bytes=size_bytes,
        fetched_at=fetched_at,
        r2_location=uploaded,
        previous_version=previous_version,
        r2_upload=r2_upload,
        errors=tuple(errors),
    )


def publish_derived_artifacts(
    input_dir: str | Path,
    *,
    source_id: str,
    package_id: str,
    year: int,
    build_id: str | None = None,
    r2_bucket: str = DEFAULT_R2_DERIVED_BUCKET,
    r2_prefix: str | None = None,
    wrangler_command: str = "npx wrangler",
    build_artifacts_output: str | Path | None = None,
) -> DerivedArtifactPublishReport:
    """Upload a deterministic build output directory to the derived R2 bucket."""
    input_path = Path(input_dir)
    if not input_path.exists():
        return DerivedArtifactPublishReport(
            input_dir=str(input_path),
            source_id=source_id,
            package_id=package_id,
            year=year,
            build_id=build_id or "",
            entries=(),
            build_artifacts_path=str(build_artifacts_output)
            if build_artifacts_output
            else None,
            errors=(f"input_dir_not_found:{input_path}",),
        )
    if not input_path.is_dir():
        return DerivedArtifactPublishReport(
            input_dir=str(input_path),
            source_id=source_id,
            package_id=package_id,
            year=year,
            build_id=build_id or "",
            entries=(),
            build_artifacts_path=str(build_artifacts_output)
            if build_artifacts_output
            else None,
            errors=(f"input_dir_is_not_directory:{input_path}",),
        )

    resolved_build_id = build_id or infer_build_id(input_path)
    if not resolved_build_id:
        return DerivedArtifactPublishReport(
            input_dir=str(input_path),
            source_id=source_id,
            package_id=package_id,
            year=year,
            build_id="",
            entries=(),
            build_artifacts_path=str(build_artifacts_output)
            if build_artifacts_output
            else None,
            errors=("missing_build_id",),
        )

    # Validate the resolved identity before deriving object keys, invoking the
    # uploader, or opening the optional registry output; a malformed id is an
    # input failure like the ones above, reported rather than raised.
    try:
        canonicalize_key("build", resolved_build_id)
    except ValueError:
        return DerivedArtifactPublishReport(
            input_dir=str(input_path),
            source_id=source_id,
            package_id=package_id,
            year=year,
            build_id=resolved_build_id,
            entries=(),
            build_artifacts_path=str(build_artifacts_output)
            if build_artifacts_output
            else None,
            errors=("malformed_build_id",),
        )

    resolved_r2_prefix = resolve_r2_prefix(
        prefix=r2_prefix,
        default_prefix=DEFAULT_R2_DERIVED_PREFIX,
        source_id=source_id,
    )
    entries: list[DerivedArtifactUploadEntry] = []
    errors: list[str] = []
    artifact_paths = sorted(path for path in input_path.rglob("*") if path.is_file())
    for artifact_path in artifact_paths:
        relative_path = artifact_path.relative_to(input_path).as_posix()
        if relative_path == "build_artifacts.jsonl":
            continue
        sha256, size_bytes = _hash_file(artifact_path)
        location = ArtifactStorageLocation(
            provider="r2",
            bucket=r2_bucket,
            key=build_derived_r2_key(
                source_id=source_id,
                package_id=package_id,
                year=year,
                build_id=resolved_build_id,
                artifact_name=relative_path,
                prefix=resolved_r2_prefix,
            ),
        )
        upload = _upload_r2_object(
            location,
            artifact_path,
            wrangler_command=wrangler_command,
        )
        if not upload.ok:
            errors.append(f"derived_upload_failed:{relative_path}")
        entries.append(
            DerivedArtifactUploadEntry(
                artifact_name=relative_path,
                local_path=str(artifact_path),
                sha256=sha256,
                size_bytes=size_bytes,
                r2_location=location,
                upload=upload,
            )
        )

    report = DerivedArtifactPublishReport(
        input_dir=str(input_path),
        source_id=source_id,
        package_id=package_id,
        year=year,
        build_id=resolved_build_id,
        entries=tuple(entries),
        build_artifacts_path=str(build_artifacts_output)
        if build_artifacts_output
        else None,
        errors=tuple(errors),
    )
    if build_artifacts_output is not None:
        write_build_artifacts_jsonl(report, build_artifacts_output)
    return report


def _select_manifests(root: Path, pattern: str) -> list[Path]:
    """Find a file name, or a pattern for one, in every folder below ``root``.

    rglob can lose such a file without an error, depending on the Python
    version: one looks the name up, which fails in a folder that can be listed
    but not searched, and another lists the folder, which fails in one that can
    be searched but not listed. A pattern with a folder in it is left to rglob.
    """
    if Path(pattern).name != pattern or pattern in {"..", "**"}:
        return list(root.rglob(pattern))

    def listed(folder: Path) -> list[str]:
        try:
            return os.listdir(folder)
        except OSError:
            return []

    selected = []
    for folder in root.glob("**/"):
        if any(char in pattern for char in "*?["):
            selected += [
                folder / name for name in listed(folder) if fnmatch(name, pattern)
            ]
            continue
        try:
            (folder / pattern).lstat()
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            # The folder can't be searched. Its listing may still show the name.
            if pattern not in listed(folder):
                continue
        selected.append(folder / pattern)
    return selected


def _scan_manifests(root: Path, pattern: str) -> tuple[list[Path], tuple[str, ...]]:
    """Keep the selected scan intact and report other manifest YAML files."""
    selected = _select_manifests(root, pattern)

    def link_id(path: Path) -> tuple[int, int] | Path:
        """Identify the entry itself, for a link that can't be followed."""
        try:
            info = path.lstat()
        except OSError:
            # A selected path may spell the same directory with "..".
            return path.parent.resolve() / path.name
        return info.st_dev, info.st_ino

    def file_id(path: Path) -> tuple[int, int] | Path:
        """Match alternate spellings without changing the paths callers read."""
        try:
            info = path.stat()
        except OSError:
            return link_id(path)  # The caller reports the read error.
        return info.st_dev, info.st_ino

    matched = {file_id(path) for path in selected}

    skipped = []
    for path in root.rglob("manifest*"):
        if path.suffix.lower() not in {".yaml", ".yml"}:
            continue
        try:
            info = path.stat()
        except PermissionError:
            if link_id(path) in matched:
                continue
        except OSError as error:
            if error.errno in {errno.ENOENT, errno.ENOTDIR, errno.EBADF, errno.ELOOP}:
                continue
            if error.errno != errno.ENAMETOOLONG:
                raise
            if link_id(path) in matched:
                continue
        else:
            if not stat.S_ISREG(info.st_mode) or (info.st_dev, info.st_ino) in matched:
                continue
        skipped.append(path.relative_to(root).as_posix())
    return sorted(selected), tuple(sorted(skipped))


def publish_source_artifacts(
    root: str | Path,
    *,
    manifest_filename: str = "manifest.yaml",
    source_id: str | None = None,
    package_id: str | None = None,
    r2_bucket: str = DEFAULT_R2_RAW_BUCKET,
    r2_prefix: str | None = None,
    wrangler_command: str = "npx wrangler",
) -> RawArtifactPublishReport:
    """Upload manifest-declared raw source artifacts and record R2 locations."""
    root_path = Path(root)
    if not root_path.exists():
        return RawArtifactPublishReport(
            root=str(root_path),
            entries=(),
            errors=(f"Root does not exist: {root_path}",),
        )

    entries: list[RawArtifactPublishEntry] = []
    errors: list[str] = []
    manifests, skipped = _scan_manifests(root_path, manifest_filename)
    for manifest_path in manifests:
        try:
            manifest = safe_load_yaml(manifest_path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as exc:
            errors.append(f"Could not read {manifest_path}: {exc}")
            continue

        manifest_source_id = source_id or manifest.get("source_id")
        manifest_package_id = package_id or manifest.get("package_id")
        files = manifest.get("files") or {}
        if not manifest_source_id:
            errors.append(f"Manifest missing source_id: {manifest_path}")
            continue
        if not manifest_package_id:
            errors.append(f"Manifest missing package_id: {manifest_path}")
            continue
        if not isinstance(files, dict):
            errors.append(f"Manifest files must be a mapping: {manifest_path}")
            continue

        try:
            resolved_r2_prefix = resolve_r2_prefix(
                prefix=r2_prefix,
                default_prefix=DEFAULT_R2_PREFIX,
                source_id=str(manifest_source_id),
                package_path=manifest_path,
            )
        except ValueError as exc:
            errors.append(f"Could not resolve R2 prefix for {manifest_path}: {exc}")
            continue

        updated = False
        for year, spec in files.items():
            entry, updated_spec = _publish_raw_manifest_entry(
                manifest_path,
                manifest_source_id,
                manifest_package_id,
                year,
                spec,
                r2_bucket=r2_bucket,
                r2_prefix=resolved_r2_prefix,
                wrangler_command=wrangler_command,
            )
            entries.append(entry)
            if updated_spec is not None and isinstance(spec, dict):
                spec.update(updated_spec)
                updated = True
        if updated:
            manifest.setdefault("source_id", manifest_source_id)
            manifest.setdefault("package_id", manifest_package_id)
            manifest_path.write_text(
                yaml.safe_dump(manifest, sort_keys=False),
                encoding="utf-8",
            )

    return RawArtifactPublishReport(
        root=str(root_path),
        skipped_manifests=skipped,
        entries=tuple(entries),
        errors=tuple(errors),
    )


def verify_raw_artifacts(
    root: str | Path,
    *,
    manifest_filename: str = "manifest.yaml",
    allow_skipped_manifests: bool = False,
    source_id: str | None = None,
    package_id: str | None = None,
    r2_bucket: str = DEFAULT_R2_RAW_BUCKET,
    r2_prefix: str | None = None,
    wrangler_command: str = "npx wrangler",
) -> RawArtifactVerifyReport:
    """Read back declared R2 objects without changing local or remote files.

    Keys use the manifest's pinned digest, even when the local file is absent
    or differs. A declared bucket takes precedence over the fallback bucket.
    Manifests and file entries use the same scan order as ``publish-raw``.
    """
    root_path = Path(root)
    if not root_path.exists():
        return RawArtifactVerifyReport(
            root=str(root_path),
            entries=(),
            errors=(f"Root does not exist: {root_path}",),
        )

    entries: list[RawArtifactVerifyEntry] = []
    errors: list[str] = []
    manifests, skipped = _scan_manifests(root_path, manifest_filename)
    for manifest_path in manifests:
        try:
            manifest = safe_load_yaml(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, yaml.YAMLError) as exc:
            errors.append(f"Could not read {manifest_path}: {exc}")
            continue
        if manifest is None:
            manifest = {}
        if not isinstance(manifest, dict):
            errors.append(f"Manifest must be a mapping: {manifest_path}")
            continue
        manifest_source_id = source_id or manifest.get("source_id")
        manifest_package_id = package_id or manifest.get("package_id")
        files = manifest.get("files", {})
        if files is None:
            files = {}
        if not manifest_source_id:
            errors.append(f"Manifest missing source_id: {manifest_path}")
            continue
        if not manifest_package_id:
            errors.append(f"Manifest missing package_id: {manifest_path}")
            continue
        if not isinstance(files, dict):
            errors.append(f"Manifest files must be a mapping: {manifest_path}")
            continue
        try:
            resolved_r2_prefix = resolve_r2_prefix(
                prefix=r2_prefix,
                default_prefix=DEFAULT_R2_PREFIX,
                source_id=str(manifest_source_id),
                package_path=manifest_path,
            )
        except ValueError as exc:
            errors.append(f"Could not resolve R2 prefix for {manifest_path}: {exc}")
            continue
        for year, spec in files.items():
            entries.append(
                _verify_raw_manifest_entry(
                    manifest_path,
                    str(manifest_source_id),
                    str(manifest_package_id),
                    year,
                    spec,
                    r2_bucket=r2_bucket,
                    r2_prefix=resolved_r2_prefix,
                    wrangler_command=wrangler_command,
                )
            )
    return RawArtifactVerifyReport(
        root=str(root_path),
        entries=tuple(entries),
        errors=tuple(errors),
        skipped_manifests=skipped,
        allow_skipped_manifests=allow_skipped_manifests,
    )


def _verify_raw_manifest_entry(
    manifest_path: Path,
    source_id: str,
    package_id: str,
    year: Any,
    spec: Any,
    *,
    r2_bucket: str,
    r2_prefix: str,
    wrangler_command: str,
) -> RawArtifactVerifyEntry:
    malformed_spec = not isinstance(spec, dict)
    spec = spec if isinstance(spec, dict) else {}
    filename = str(spec.get("filename") or "")
    local_path = manifest_path.parent / filename
    expected_digest = spec.get("sha256")
    expected_size = spec.get("size_bytes")
    values: dict[str, Any] = {
        "manifest_path": str(manifest_path),
        "source_id": source_id,
        "package_id": package_id,
        "year": str(year),
        "filename": filename,
        "local_path": str(local_path),
        "canonical_key": None,
        "r2_location": None,
        "sha256_expected": expected_digest
        if isinstance(expected_digest, str)
        else None,
        "size_bytes_expected": expected_size if type(expected_size) is int else None,
    }

    def result(
        status: RawArtifactVerificationStatus, *errors: str
    ) -> RawArtifactVerifyEntry:
        return RawArtifactVerifyEntry(status=status, errors=tuple(errors), **values)

    if malformed_spec:
        return result("invalid_manifest", "malformed_file_spec")
    storage = spec.get("storage")
    if storage is None:
        return result("no_r2_location", "no_r2_location")
    if not isinstance(storage, dict):
        return result("invalid_manifest", "malformed_storage")
    if "r2" not in storage or storage["r2"] is None:
        return result("no_r2_location", "no_r2_location")
    r2 = storage["r2"]
    if not isinstance(r2, dict):
        return result("invalid_manifest", "malformed_r2_location")
    key = r2.get("key")
    bucket = r2.get("bucket", r2_bucket)
    if not isinstance(key, str) or not key or not isinstance(bucket, str) or not bucket:
        return result("invalid_manifest", "missing_r2_key_or_bucket")
    values["r2_location"] = ArtifactStorageLocation("r2", bucket, key)
    if not isinstance(spec.get("filename"), str) or not filename:
        return result("invalid_manifest", "missing_filename")
    if (
        not isinstance(expected_digest, str)
        or len(expected_digest) != 64
        or any(char not in "0123456789abcdef" for char in expected_digest)
    ):
        return result("invalid_manifest", "missing_or_invalid_sha256")
    if type(expected_size) is not int or expected_size < 0:
        return result("invalid_manifest", "missing_or_invalid_size_bytes")
    try:
        canonical_key = build_r2_key(
            source_id=source_id,
            package_id=package_id,
            year=year,
            sha256=expected_digest,
            filename=filename,
            prefix=r2_prefix,
            package_path=manifest_path,
        )
    except ValueError as exc:
        return result("invalid_manifest", str(exc))
    values["canonical_key"] = canonical_key
    if key != canonical_key:
        return result("key_mismatch", "declared_key_differs_from_canonical_key")

    try:
        remote_digest, remote_size, fetch = _stream_r2_object(
            values["r2_location"], wrangler_command=wrangler_command
        )
    except (OSError, ValueError) as exc:
        return result("fetch_error", str(exc))
    values["fetch"] = fetch
    if not fetch.ok:
        missing = _is_missing_object_diagnostic(fetch.stderr)
        return result("missing_remote" if missing else "fetch_error", "r2_get_failed")
    values["sha256_remote"] = remote_digest
    values["size_bytes_remote"] = remote_size
    try:
        if local_path.exists():
            with local_path.open("rb") as local_file:
                local_digest, local_size = _hash_stream(local_file)
            values["sha256_local"] = local_digest
            values["size_bytes_local"] = local_size
    except OSError as exc:
        return result("fetch_error", f"Could not read local artifact: {exc}")
    if remote_size != expected_size or (
        values.get("size_bytes_local") is not None
        and values["size_bytes_local"] != remote_size
    ):
        return result("size_mismatch", "remote_manifest_or_local_size_mismatch")
    if remote_digest != expected_digest or (
        values.get("sha256_local") is not None
        and values["sha256_local"] != remote_digest
    ):
        return result("digest_mismatch", "remote_manifest_or_local_digest_mismatch")
    return result("verified")


def _hash_stream(stream: BinaryIO) -> tuple[str, int]:
    """Compute a digest and byte length without retaining the payload."""
    digest = hashlib.sha256()
    size_bytes = 0
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
        size_bytes += len(chunk)
    return digest.hexdigest(), size_bytes


def _hash_file(path: Path) -> tuple[str, int]:
    """Hash a file a chunk at a time: raw files can be several GB (chronicle#409)."""
    with path.open("rb") as stream:
        return _hash_stream(stream)


_ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_MISSING_OBJECT_MARKER = re.compile(
    r"(?<![a-z0-9_])(?:nosuchkey"
    r"|(?:the )?specified key does not exist"
    r"|object (?:not found|does not exist))(?![a-z0-9_])"
)
_ERROR_LINE = re.compile(r"(?<![a-z0-9_])(?:error|failed)(?![a-z0-9_])|\u2718")


def _is_missing_object_diagnostic(stderr: str) -> bool:
    """Return whether Wrangler's diagnostics say the object is absent.

    Colour codes are removed first, because Wrangler wraps words in them. A
    marker counts only as a whole phrase, and only on a line that holds nothing
    but markers (such as ``NoSuchKey: specified key does not exist``) or is an
    error line. A marker on a line that reports no error stays a fetch error,
    but an error line that merely mentions a marker still counts as missing:
    both are failures, so neither can produce ``verified``.
    """
    for raw_line in _ANSI_ESCAPE.sub("", stderr).lower().splitlines():
        line = " ".join(raw_line.split())
        if _MISSING_OBJECT_MARKER.search(line) is None:
            continue
        remainder = _MISSING_OBJECT_MARKER.sub("", line).strip(" .:;()[]-")
        if not remainder or _ERROR_LINE.search(line):
            return True
    return False


def _stream_r2_object(
    location: ArtifactStorageLocation, *, wrangler_command: str
) -> tuple[str, int, ArtifactCommandResult]:
    """Hash binary Wrangler stdout and concurrently drain bounded diagnostics."""
    command = [
        *shlex.split(wrangler_command),
        "r2",
        "object",
        "get",
        f"{location.bucket}/{location.key}",
        "--remote",
        "--pipe",
    ]
    diagnostics = bytearray()

    def drain_stderr(stream: BinaryIO) -> None:
        for chunk in iter(lambda: stream.read(8192), b""):
            diagnostics.extend(chunk[: max(0, 65536 - len(diagnostics))])

    with subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as process:
        reader = Thread(target=drain_stderr, args=(process.stderr,))
        reader.start()
        try:
            digest, size_bytes = _hash_stream(process.stdout)
        except BaseException:
            process.kill()
            raise
        finally:
            process.wait()
            reader.join()
    return (
        digest,
        size_bytes,
        ArtifactCommandResult(
            command=tuple(command),
            returncode=process.returncode,
            stdout="",
            stderr=diagnostics.decode("utf-8", errors="replace"),
        ),
    )


def build_artifact_rows(
    report: DerivedArtifactPublishReport,
) -> tuple[dict[str, Any], ...]:
    """Build relational build_artifacts rows from a derived publish report."""
    rows: list[dict[str, Any]] = []
    for entry in report.entries:
        if not entry.valid:
            continue
        rows.append(
            {
                "build_artifact_key": build_artifact_key(
                    build_id=report.build_id,
                    artifact_name=entry.artifact_name,
                    sha256=entry.sha256,
                ),
                "build_id": report.build_id,
                "artifact_kind": _derived_artifact_kind(entry.artifact_name),
                "artifact_name": entry.artifact_name,
                "sha256": entry.sha256,
                "size_bytes": entry.size_bytes,
                "r2_bucket": entry.r2_location.bucket,
                "r2_key": entry.r2_location.key,
                "r2_uri": entry.r2_location.uri,
            }
        )
    return tuple(rows)


def write_build_artifacts_jsonl(
    report: DerivedArtifactPublishReport,
    output_path: str | Path,
) -> None:
    """Write build_artifacts JSONL rows for a derived publish report."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        for row in build_artifact_rows(report):
            file.write(json.dumps(row, sort_keys=True))
            file.write("\n")


def inventory_source_artifacts(
    root: str | Path,
    *,
    manifest_filename: str = "manifest.yaml",
) -> ArtifactInventoryReport:
    """Inventory manifest-declared source artifacts under a root directory."""
    root_path = Path(root)
    errors: list[str] = []
    entries: list[ArtifactInventoryEntry] = []
    if not root_path.exists():
        return ArtifactInventoryReport(
            root=str(root_path),
            counts={
                "manifest_count": 0,
                "skipped_manifest_count": 0,
                "artifact_count": 0,
                "missing_count": 0,
                "r2_only_count": 0,
                "checksum_mismatch_count": 0,
                "r2_link_count": 0,
            },
            entries=(),
            errors=(f"Root does not exist: {root_path}",),
        )

    manifests, skipped = _scan_manifests(root_path, manifest_filename)
    for manifest_path in manifests:
        try:
            manifest = safe_load_yaml(manifest_path.read_text(encoding="utf-8")) or {}
            files = manifest.get("files") or {}
        except (OSError, yaml.YAMLError) as exc:
            errors.append(f"Could not read {manifest_path}: {exc}")
            continue
        if not isinstance(files, dict):
            errors.append(f"Manifest files must be a mapping: {manifest_path}")
            continue
        for year, spec in files.items():
            entries.append(_inventory_entry(manifest_path, year, spec))

    counts = {
        "manifest_count": len(manifests),
        "skipped_manifest_count": len(skipped),
        "artifact_count": len(entries),
        # R2-only entries are absent by design, so they never count as missing.
        "missing_count": sum(
            1 for entry in entries if not entry.exists and not entry.r2_only
        ),
        "r2_only_count": sum(1 for entry in entries if entry.r2_only),
        "checksum_mismatch_count": sum(
            1 for entry in entries if "checksum_mismatch" in entry.errors
        ),
        "r2_link_count": sum(1 for entry in entries if entry.r2 is not None),
    }
    return ArtifactInventoryReport(
        root=str(root_path),
        counts=counts,
        skipped_manifests=skipped,
        entries=tuple(entries),
        errors=tuple(errors),
    )


def bootstrap_r2_buckets(
    *,
    raw_bucket: str = DEFAULT_R2_RAW_BUCKET,
    derived_bucket: str = DEFAULT_R2_DERIVED_BUCKET,
    wrangler_command: str = "npx wrangler",
) -> R2BootstrapReport:
    """Create the R2 buckets Chronicle expects, if Wrangler is authenticated."""
    buckets = (raw_bucket, derived_bucket)
    commands: list[ArtifactCommandResult] = []
    errors: list[str] = []

    auth = _run_command([*shlex.split(wrangler_command), "whoami"])
    commands.append(auth)
    authenticated = (
        auth.ok and "not authenticated" not in (auth.stdout + auth.stderr).lower()
    )
    if not authenticated:
        return R2BootstrapReport(
            buckets=buckets,
            commands=tuple(commands),
            authenticated=False,
            errors=(
                "wrangler_not_authenticated: run `npx wrangler login` in the "
                "PolicyEngine Cloudflare account, then rerun this command.",
            ),
        )

    for bucket in buckets:
        command = _run_command(
            [*shlex.split(wrangler_command), "r2", "bucket", "create", bucket]
        )
        commands.append(command)
        combined_output = (command.stdout + command.stderr).lower()
        if not command.ok and "already exists" not in combined_output:
            errors.append(f"r2_bucket_create_failed:{bucket}")

    return R2BootstrapReport(
        buckets=buckets,
        commands=tuple(commands),
        authenticated=authenticated,
        errors=tuple(errors),
    )


def infer_r2_country(
    *,
    source_id: str | None = None,
    package_path: str | Path | None = None,
) -> str | None:
    """Infer an R2 country segment from a package publisher directory.

    ``package_path`` is authoritative when supplied. ``source_id`` is a
    fallback for low-level callers that do not have a package path, including
    derived-artifact publication.
    """
    publisher = None
    if package_path is not None:
        path_parts = tuple(part.lower() for part in Path(package_path).parts)
        # Match the innermost canonical root with both publisher and package
        # directories. A package itself may be named "packages"; the following
        # manifest filename must not then be mistaken for a publisher.
        for index in range(len(path_parts) - 1, -1, -1):
            if path_parts[index : index + 2] == ("db", "data"):
                if index + 3 < len(path_parts):
                    publisher = path_parts[index + 2]
                    break
            elif path_parts[index] == "packages" and index + 2 < len(path_parts):
                publisher = path_parts[index + 1]
                break
    path_country = next(
        (
            country
            for country, publishers in R2_COUNTRY_PUBLISHERS.items()
            if publisher in publishers
        ),
        None,
    )

    source_countries: set[str] = set()
    normalized_source_id = (source_id or "").lower()
    if normalized_source_id:
        source_countries = {
            country
            for country, publishers in R2_COUNTRY_PUBLISHERS.items()
            if any(
                normalized_source_id == publisher
                or normalized_source_id.startswith(f"{publisher}_")
                or normalized_source_id.startswith(f"{publisher}-")
                for publisher in publishers
            )
        }
        if len(source_countries) > 1:
            raise ValueError(f"source_id maps to multiple R2 countries: {source_id}")

    source_country = next(iter(source_countries)) if source_countries else None
    if publisher is not None and source_country and source_country != path_country:
        raise ValueError(
            "package publisher directory and source_id map to different "
            f"countries: publisher={publisher!r}, source_id={source_id!r}"
        )
    return path_country if publisher is not None else source_country


def resolve_r2_prefix(
    *,
    prefix: str | None,
    default_prefix: str,
    source_id: str | None = None,
    package_path: str | Path | None = None,
) -> str:
    """Return the country-aware R2 prefix for one source package."""
    resolved = _clean_key_part(prefix or default_prefix)
    country = infer_r2_country(source_id=source_id, package_path=package_path)
    if country is None:
        return resolved

    suffix = resolved.rsplit("/", maxsplit=1)[-1]
    if suffix in R2_COUNTRY_PUBLISHERS:
        if suffix != country:
            raise ValueError(
                f"R2 prefix country {suffix!r} disagrees with publisher "
                f"country {country!r}"
            )
        return resolved
    return posixpath.join(resolved, country)


def build_r2_key(
    *,
    source_id: str,
    package_id: str,
    year: int | str,
    sha256: str,
    filename: str,
    prefix: str | None = None,
    package_path: str | Path | None = None,
) -> str:
    """Build the canonical immutable R2 key for a raw source artifact.

    ``year`` is usually a calendar year but may be a label such as
    ``source_capture`` for non-year manifest file entries.
    """
    resolved_prefix = resolve_r2_prefix(
        prefix=prefix,
        default_prefix=DEFAULT_R2_PREFIX,
        source_id=source_id,
        package_path=package_path,
    )
    return posixpath.join(
        resolved_prefix,
        _clean_key_part(source_id),
        _clean_key_part(package_id),
        str(year),
        sha256,
        Path(filename).name,
    )


def build_derived_r2_key(
    *,
    source_id: str,
    package_id: str,
    year: int,
    build_id: str,
    artifact_name: str,
    prefix: str | None = None,
) -> str:
    """Build the canonical R2 key for a derived build artifact."""
    resolved_prefix = resolve_r2_prefix(
        prefix=prefix,
        default_prefix=DEFAULT_R2_DERIVED_PREFIX,
        source_id=source_id,
    )
    return posixpath.join(
        resolved_prefix,
        _clean_key_part(source_id),
        _clean_key_part(package_id),
        str(year),
        _clean_key_part(build_id),
        *_clean_relative_key_parts(artifact_name),
    )


def build_artifact_key(
    *,
    build_id: str,
    artifact_name: str,
    sha256: str,
    epoch: Epoch = EMIT_EPOCH,
) -> str:
    """Build a stable key for a derived build artifact registry row."""
    payload = json.dumps(
        {
            "artifact_name": artifact_name,
            "build_id": canonicalize_key("build", build_id),
            "sha256": sha256,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    domain = hash_domain("build_artifact", epoch)
    return f"{domain}:{hashlib.sha256(payload).hexdigest()[:32]}"


def infer_build_id(input_dir: str | Path) -> str | None:
    """Infer a build ID from standard Chronicle build-suite outputs."""
    input_path = Path(input_dir)
    summary_path = input_path / "reports" / "build_summary.json"
    if summary_path.exists():
        payload = json.loads(summary_path.read_text(encoding="utf-8"))
        build_id = payload.get("reports", {}).get("database", {}).get("build_id")
        if build_id:
            return str(build_id)

    database_report_path = input_path / "reports" / "database.json"
    if database_report_path.exists():
        payload = json.loads(database_report_path.read_text(encoding="utf-8"))
        build_id = payload.get("build_id")
        if build_id:
            return str(build_id)

    db_path = input_path / "ledger.db"
    if not db_path.exists():
        db_path = input_path / "ledger.db"
    if db_path.exists():
        with closing(sqlite3.connect(db_path)) as connection, connection:
            row = connection.execute(
                "SELECT build_id FROM ledger_builds ORDER BY build_id LIMIT 1"
            ).fetchone()
            if row:
                return str(row[0])
    return None


def _read_artifact(source_url: str, local_path: Path) -> tuple[str, int]:
    """Stream to the caller's temporary file and hash each chunk."""
    parsed = urlparse(source_url)
    if parsed.scheme not in ("http", "https", "file", ""):
        raise ValueError(f"Unsupported source URL scheme: {parsed.scheme}")
    digest = hashlib.sha256()
    size_bytes = 0
    with local_path.open("wb") as output:
        for chunk in _artifact_chunks(source_url):
            output.write(chunk)
            digest.update(chunk)
            size_bytes += len(chunk)
    return digest.hexdigest(), size_bytes


def _artifact_chunks(source_url: str) -> Iterator[bytes]:
    parsed = urlparse(source_url)
    if parsed.scheme in ("http", "https"):
        with httpx.stream(
            "GET", source_url, follow_redirects=True, timeout=60
        ) as response:
            response.raise_for_status()
            yield from response.iter_bytes(1024 * 1024)
        return
    path = Path(unquote(parsed.path)) if parsed.scheme == "file" else Path(source_url)
    with path.open("rb") as stream:
        yield from iter(lambda: stream.read(1024 * 1024), b"")


def _filename_from_url(source_url: str) -> str:
    parsed = urlparse(source_url)
    return Path(unquote(parsed.path)).name


def _is_manifest(path: Path) -> bool:
    name = path.name.casefold()
    return name.startswith("manifest") and name.endswith((".yaml", ".yml"))


def _same_file(name: object, filename: str) -> bool:
    """Whether two names can mean one file, as they do on a Mac or Windows.

    There ``Table.csv`` and ``table.csv`` are the same file.
    """
    return (
        normalize("NFC", str(Path(str(name)))).casefold()
        == normalize("NFC", filename).casefold()
    )


def _mapping(value: Any, name: str) -> dict[str, Any]:
    """A mapping from a manifest, empty where the manifest leaves it blank."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"expected a mapping for {name}")
    return value


def _check_fetch_manifests(
    primary: Path, year: int, filename: str, sha256: str, new_version: bool
) -> tuple[dict[str, Any], list[str]]:
    """Check every reference before installing or uploading the staged bytes."""
    payload = {}
    errors = []
    for path in sorted(primary.parent.iterdir()):
        if not _is_manifest(path):
            continue
        try:
            is_primary = primary.exists() and path.samefile(primary)
            if path.is_dir() and not is_primary:
                continue
            if path != primary and path.name.casefold() == primary.name:
                # On a Mac this is the file that the fetch would write.
                errors.append(
                    f"Move any entries of {path} into {primary.name} and remove "
                    f"{path.name} first."
                    if primary.exists() and not is_primary
                    else f"Rename {path} to {primary.name} first."
                )
            manifest = _mapping(
                safe_load_yaml(path.read_text(encoding="utf-8")), "the manifest"
            )
            files = _mapping(manifest.get("files"), "files")
            if path == primary and year in files and str(year) in files:
                raise ValueError(f"ambiguous entries for {year}")
            for key, entry in files.items():
                entry = _mapping(entry, f"files[{key}]")
                own = path == primary and key in (year, str(year))
                name = entry.get("filename")
                checksum = entry.get("sha256")
                if own and new_version:
                    continue
                if not own:
                    if not name or not _same_file(name, filename):
                        continue
                    recorded = primary.parent / str(name)
                    if not checksum and recorded.is_file():
                        checksum = _hash_file(recorded)[0]
                renamed = name and Path(str(name)) != Path(filename)
                if renamed or (checksum and checksum != sha256):
                    advice = (
                        "If the publisher has changed the file, use "
                        "--new-version to replace this entry."
                        if own
                        else "Another entry needs that file: use another "
                        "--filename. --new-version cannot override it."
                    )
                    if own and renamed and Path(str(name)).name == name:
                        advice += f" To keep its name, use --filename {name}."
                    errors.append(
                        f"{path} files[{key}] records {name or filename} "
                        f"(sha256 {checksum or 'missing'}), fetched {filename} "
                        f"(sha256 {sha256}). {advice}"
                    )
            if path == primary:
                payload = manifest
        except (OSError, ValueError, yaml.YAMLError) as exc:
            errors.append(f"Could not read {path}: {exc}")
    return payload, errors


def _year_entry(payload: dict[str, Any], year: int) -> tuple[int | str, dict[str, Any]]:
    """The year's key as the manifest writes it, and its entry so far."""
    files = _mapping(payload.get("files"), "files")
    key = str(year) if str(year) in files else year
    return key, _mapping(files.get(key), f"files[{key}]")


def _upsert_manifest(
    manifest_path: Path,
    *,
    source_id: str,
    package_id: str,
    dataset: str,
    source_page: str,
    table: str,
    year: int,
    filename: str,
    source_url: str,
    sha256: str,
    size_bytes: int,
    fetched_at: str,
    r2_location: ArtifactStorageLocation | None,
) -> None:
    # Read again: another fetch may have added its entry since the check.
    payload = {}
    if manifest_path.exists():
        payload = _mapping(
            safe_load_yaml(manifest_path.read_text(encoding="utf-8")), "the manifest"
        )
    key, previous = _year_entry(payload, year)
    payload.setdefault("source_id", source_id)
    payload.setdefault("package_id", package_id)
    payload.setdefault("dataset", dataset)
    payload.setdefault("source_page", source_page)
    payload.setdefault("table", table)
    payload["files"] = _mapping(payload.get("files"), "files")
    file_entry: dict[str, Any] = {
        **previous,
        "filename": filename,
        "source_url": source_url,
        "sha256": sha256,
        "size_bytes": size_bytes,
        "fetched_at": fetched_at,
    }
    storage = previous.get("storage")
    if r2_location is not None:
        kept = storage if isinstance(storage, dict) else {}
        file_entry["storage"] = {**kept, "r2": r2_location.to_dict()}
    elif (previous.get("sha256"), previous.get("filename")) != (sha256, filename):
        # The address names the old bytes and the old file name.
        file_entry.pop("storage", None)
    payload["files"][key] = file_entry
    manifest_path.write_text(
        yaml.safe_dump(payload, sort_keys=False),
        encoding="utf-8",
    )


def _upload_r2_object(
    location: ArtifactStorageLocation,
    local_path: Path,
    *,
    wrangler_command: str,
    content_addressed: bool = False,
) -> ArtifactCommandResult:
    """Upload one file through Wrangler, or through R2's S3 API above its limit.

    ``content_addressed`` marks a key that carries the file's sha256, as raw
    and fetched files' keys do and derived files' keys do not.
    """
    content_type, _ = mimetypes.guess_type(local_path.name)
    if local_path.stat().st_size > WRANGLER_PUT_LIMIT_BYTES:
        return _upload_r2_object_in_parts(
            location, local_path, content_type, content_addressed=content_addressed
        )
    command = [
        *shlex.split(wrangler_command),
        "r2",
        "object",
        "put",
        f"{location.bucket}/{location.key}",
        "--file",
        str(local_path),
        "--remote",
    ]
    if content_type:
        command.extend(["--content-type", content_type])
    return _run_command(command)


def _upload_r2_object_in_parts(
    location: ArtifactStorageLocation,
    local_path: Path,
    content_type: str | None,
    *,
    content_addressed: bool,
) -> ArtifactCommandResult:
    """Upload a file too large for Wrangler through R2's S3 API (chronicle#409).

    Under a content-addressed key, an object of the file's size already holds
    these bytes. Such a file is not sent again, and a failed upload, such as a
    completion whose response was lost, counts once the object is there. A
    derived file's key names its build, not its bytes, so it is always sent,
    as Wrangler sends smaller files.
    """
    command = (
        "r2-s3-multipart-put",
        f"{location.bucket}/{location.key}",
        str(local_path),
    )
    try:
        size_bytes = local_path.stat().st_size
        with _r2_s3_client() as client:
            if (
                content_addressed
                and client.object_size(location.bucket, location.key) == size_bytes
            ):
                return ArtifactCommandResult(
                    command=command, returncode=0, stdout="already in R2", stderr=""
                )
            try:
                parts = client.put_file(
                    location.bucket, location.key, local_path, content_type=content_type
                )
            except r2_s3.R2S3Error as error:
                if not content_addressed:
                    raise
                try:
                    landed = client.object_size(location.bucket, location.key)
                except r2_s3.R2S3Error:
                    landed = None
                if landed != size_bytes:
                    raise error
                return ArtifactCommandResult(
                    command=command,
                    returncode=0,
                    stdout=f"in R2 although the upload reported: {error}",
                    stderr="",
                )
    except (OSError, r2_s3.R2S3Error) as exc:
        return ArtifactCommandResult(
            command=command, returncode=1, stdout="", stderr=str(exc)
        )
    return ArtifactCommandResult(
        command=command, returncode=0, stdout=f"uploaded in {parts} parts", stderr=""
    )


def _r2_s3_client() -> r2_s3.R2Client:
    """Return the S3 API client for large uploads; tests substitute their own."""
    return r2_s3.R2Client(r2_s3.credentials_from_environment())


def _r2_only_storage(spec: dict[str, Any]) -> tuple[bool, list[str]]:
    """Return whether a file entry keeps its bytes in R2 only, and any issues.

    ``storage.local: false`` declares bytes that are never committed: R2 holds
    them and ``verify-raw`` checks them, so a checkout without them is complete.
    The entry must name the R2 object it relies on.
    """
    storage = spec.get("storage")
    if not isinstance(storage, dict) or "local" not in storage:
        return False, []
    local = storage["local"]
    if not isinstance(local, bool):
        return False, ["malformed_storage_local"]
    if local:
        return False, []
    r2 = storage.get("r2")
    if not isinstance(r2, dict) or not r2.get("key"):
        return True, ["r2_only_without_r2_location"]
    return True, []


def _publish_raw_manifest_entry(
    manifest_path: Path,
    source_id: str,
    package_id: str,
    year: Any,
    spec: Any,
    *,
    r2_bucket: str,
    r2_prefix: str,
    wrangler_command: str,
) -> tuple[RawArtifactPublishEntry, dict[str, Any] | None]:
    errors: list[str] = []
    if not isinstance(spec, dict):
        spec = {}
        errors.append("malformed_file_spec")
    filename = str(spec.get("filename") or "")
    artifact_path = manifest_path.parent / filename
    sha256_expected = spec.get("sha256")
    sha256_actual = None
    size_bytes = None
    r2_only, r2_only_errors = _r2_only_storage(spec)
    errors.extend(r2_only_errors)
    if r2_only and filename and not errors and not artifact_path.exists():
        # Nothing to upload from this checkout; verify-raw checks the object.
        recorded_r2 = spec["storage"]["r2"]
        return (
            RawArtifactPublishEntry(
                manifest_path=str(manifest_path),
                source_id=source_id,
                package_id=package_id,
                year=str(year),
                filename=filename,
                local_path=str(artifact_path),
                sha256=sha256_expected,
                size_bytes=spec.get("size_bytes"),
                r2_location=ArtifactStorageLocation(
                    provider=str(recorded_r2.get("provider") or "r2"),
                    bucket=str(recorded_r2.get("bucket") or r2_bucket),
                    key=str(recorded_r2["key"]),
                ),
                upload=None,
                skipped=True,
            ),
            None,
        )
    if not filename:
        errors.append("missing_filename")
    elif not artifact_path.exists():
        errors.append("missing_file")
    else:
        sha256_actual, size_bytes = _hash_file(artifact_path)
        if sha256_expected and sha256_actual != sha256_expected:
            errors.append("checksum_mismatch")

    if errors:
        return (
            RawArtifactPublishEntry(
                manifest_path=str(manifest_path),
                source_id=source_id,
                package_id=package_id,
                year=str(year),
                filename=filename,
                local_path=str(artifact_path),
                sha256=sha256_actual,
                size_bytes=size_bytes,
                r2_location=None,
                upload=None,
                errors=tuple(errors),
            ),
            None,
        )

    location = ArtifactStorageLocation(
        provider="r2",
        bucket=r2_bucket,
        key=build_r2_key(
            source_id=source_id,
            package_id=package_id,
            year=year,
            sha256=sha256_actual or "",
            filename=filename,
            prefix=r2_prefix,
            package_path=manifest_path,
        ),
    )
    storage = spec.get("storage") if isinstance(spec.get("storage"), dict) else {}
    recorded_r2 = storage.get("r2") if isinstance(storage.get("r2"), dict) else {}
    recorded_key = recorded_r2.get("key")
    if recorded_key and recorded_key != location.key:
        errors.append(
            "recorded_r2_key_disagrees_with_country_prefix:"
            f"recorded={recorded_key}:expected={location.key}"
        )
        return (
            RawArtifactPublishEntry(
                manifest_path=str(manifest_path),
                source_id=source_id,
                package_id=package_id,
                year=str(year),
                filename=filename,
                local_path=str(artifact_path),
                sha256=sha256_actual,
                size_bytes=size_bytes,
                r2_location=None,
                upload=None,
                errors=tuple(errors),
            ),
            None,
        )
    upload = _upload_r2_object(
        location,
        artifact_path,
        wrangler_command=wrangler_command,
        content_addressed=True,
    )
    if not upload.ok:
        errors.append("r2_upload_failed")

    updated_spec: dict[str, Any] | None = None
    if upload.ok:
        updated_spec = {
            "sha256": sha256_actual,
            "size_bytes": size_bytes,
            "storage": {
                **(
                    spec.get("storage") if isinstance(spec.get("storage"), dict) else {}
                ),
                "r2": location.to_dict(),
            },
        }

    return (
        RawArtifactPublishEntry(
            manifest_path=str(manifest_path),
            source_id=source_id,
            package_id=package_id,
            year=str(year),
            filename=filename,
            local_path=str(artifact_path),
            sha256=sha256_actual,
            size_bytes=size_bytes,
            r2_location=location if upload.ok else None,
            upload=upload,
            errors=tuple(errors),
        ),
        updated_spec,
    )


def _inventory_entry(
    manifest_path: Path,
    year: Any,
    spec: Any,
) -> ArtifactInventoryEntry:
    errors: list[str] = []
    if not isinstance(spec, dict):
        spec = {}
        errors.append("malformed_file_spec")
    filename = str(spec.get("filename") or "")
    artifact_path = manifest_path.parent / filename
    exists = bool(filename) and artifact_path.exists()
    sha256_expected = spec.get("sha256")
    sha256_actual = None
    size_bytes = None
    r2_only, r2_only_errors = _r2_only_storage(spec)
    errors.extend(r2_only_errors)
    if not filename:
        errors.append("missing_filename")
    elif not exists:
        # An R2-only entry is complete without local bytes; verify-raw checks it.
        if not r2_only:
            errors.append("missing_file")
    else:
        sha256_actual, size_bytes = _hash_file(artifact_path)
        if sha256_expected and sha256_actual != sha256_expected:
            errors.append("checksum_mismatch")
    storage = spec.get("storage") if isinstance(spec, dict) else None
    r2 = storage.get("r2") if isinstance(storage, dict) else None
    return ArtifactInventoryEntry(
        manifest_path=str(manifest_path),
        year=str(year),
        filename=filename,
        local_path=str(artifact_path),
        exists=exists,
        sha256_expected=sha256_expected,
        sha256_actual=sha256_actual,
        size_bytes=size_bytes,
        source_url=spec.get("source_url"),
        r2=r2,
        errors=tuple(errors),
        r2_only=r2_only,
    )


def _derived_artifact_kind(artifact_name: str) -> str:
    if artifact_name in {"ledger.db", "ledger.db"}:
        return "sqlite_database"
    if artifact_name.endswith(".jsonl"):
        return "jsonl"
    if artifact_name.startswith("reports/"):
        return "report"
    if artifact_name.endswith(".json"):
        return "json"
    return "artifact"


def _run_command(command: list[str]) -> ArtifactCommandResult:
    completed = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
    )
    return ArtifactCommandResult(
        command=tuple(command),
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )


def _clean_key_part(value: str) -> str:
    cleaned = value.strip().strip("/")
    if not cleaned:
        raise ValueError("R2 key parts cannot be empty.")
    return cleaned.replace(" ", "_")


def _clean_relative_key_parts(value: str) -> tuple[str, ...]:
    path = Path(value)
    if path.is_absolute():
        raise ValueError("R2 artifact paths must be relative.")
    parts = tuple(_clean_key_part(part) for part in path.parts if part != ".")
    if not parts or any(part == ".." for part in parts):
        raise ValueError("R2 artifact paths cannot be empty or contain '..'.")
    return parts
