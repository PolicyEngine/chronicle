"""Audit raw-artifact manifests and their Git-tracked sibling files."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from collections import defaultdict
from collections.abc import Hashable
from pathlib import Path

import pytest
import yaml
from yaml.constructor import ConstructorError

from chronicle.yaml_io import SafeLoader

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
EUROSTAT = "db/data/eurostat"
RSZ_MANIFEST = "db/data/rsz/employment_daily_wage_class_2023_2026/manifest.yaml"
STATBEL_MANIFEST = "db/data/statbel/fiscal_income_distribution_2023/manifest.yaml"
USDA_MANIFEST = (
    "db/data/usda_snap/fy69_to_current/manifest_fy2025_monthly_source_package.yaml"
)
RSZ_SCOPE = (
    "rsz-employment-daily-wage-class-2023-2026",
    "rsz-employment-daily-wage-class-2023-2026/2026",
)
STATBEL_SCOPE = (
    "statbel-fiscal-income-distribution-2023",
    "statbel-fiscal-income-distribution-2023/2023",
)

# Invariant (d). Each value pins the declared package ID and the recorded
# package/file-key pair. The digest and filename parts are checked separately.
KNOWN_KEY_SCOPE_BREACHES = {
    # (d) Legacy Eurostat manifests omit package_id.
    (f"{EUROSTAT}/gov_10a_taxag/manifest.yaml", 2024): (
        None,
        "eurostat-gov-10a-taxag/2024",
    ),
    (f"{EUROSTAT}/gov_10a_taxag/manifest.yaml", 2025): (
        None,
        "eurostat-gov-10a-taxag/2025",
    ),
    (f"{EUROSTAT}/ilc_di01/manifest.yaml", 2024): (None, "eurostat-ilc-di01/2024"),
    (f"{EUROSTAT}/ilc_li02/manifest.yaml", 2024): (None, "eurostat-ilc-li02/2024"),
    (f"{EUROSTAT}/nasa_10_nf_tr/manifest.yaml", 2024): (
        None,
        "eurostat-nasa-10-nf-tr/2024",
    ),
    (f"{EUROSTAT}/spr_exp_func/manifest.yaml", 2023): (
        None,
        "eurostat-spr-exp-func/2023",
    ),
    (f"{EUROSTAT}/spr_exp_func/manifest.yaml", 2024): (
        None,
        "eurostat-spr-exp-func/2024",
    ),
    # (d) RSZ records a year where the manifest uses named file keys.
    (RSZ_MANIFEST, "rsz-arbeidsmarktanalyse-per-kwartaal-2023-2024.xlsx"): RSZ_SCOPE,
    (RSZ_MANIFEST, "rsz-arbeidsmarktanalyse-per-kwartaal-2024-2026.xlsx"): RSZ_SCOPE,
    (RSZ_MANIFEST, "rsz-gedetailleerde-kwartaalgegevens.html"): RSZ_SCOPE,
    (RSZ_MANIFEST, "rsz-gemeenschappelijke-criteria.html"): RSZ_SCOPE,
    (RSZ_MANIFEST, "rsz-gemeenschappelijke-variabelen.html"): RSZ_SCOPE,
    (RSZ_MANIFEST, "rsz-open-data-data-governance-act.html"): RSZ_SCOPE,
    # (d) Statbel records a year where the manifest uses table IDs.
    (STATBEL_MANIFEST, "A_1"): STATBEL_SCOPE,
    (STATBEL_MANIFEST, "A_2"): STATBEL_SCOPE,
    (STATBEL_MANIFEST, "A_3"): STATBEL_SCOPE,
    (STATBEL_MANIFEST, "B_1"): STATBEL_SCOPE,
    (STATBEL_MANIFEST, "B_2"): STATBEL_SCOPE,
    (STATBEL_MANIFEST, "B_3"): STATBEL_SCOPE,
    (STATBEL_MANIFEST, "B_4"): STATBEL_SCOPE,
    (STATBEL_MANIFEST, "B_5"): STATBEL_SCOPE,
    # (d) Issue #243: FY2025 points to the FY69-to-current package's 2024 key.
    (USDA_MANIFEST, 2025): (
        "usda-snap-fy2025-monthly-state-caseloads",
        "usda-snap-fy69-to-current/2024",
    ),
}

# Invariant (f) applies to data files. These siblings are capture metadata
# and Git configuration.
NON_DATA_SIBLINGS = {
    Path(f"{EUROSTAT}/nasa_10_nf_tr/SOURCE_URL.txt"),
    Path(RSZ_MANIFEST).with_name("CAPTURED_AT.txt"),
    Path(RSZ_MANIFEST).with_name("SHA256SUMS.txt"),
    Path("db/data/stats_nz/census_2023_place_summaries/.gitattributes"),
}


_MERGE_KEY = object()


class _ManifestLoader(SafeLoader):
    """Reject duplicate keys before PyYAML flattens YAML merges."""

    def __init__(self, stream):
        super().__init__(stream)
        self._checked_mappings = set()

    def flatten_mapping(self, node):
        # A mapping reused through an alias may have already been flattened.
        if node not in self._checked_mappings:
            self._checked_mappings.add(node)
            keys = set()
            for key_node, _ in node.value:
                if key_node.tag == "tag:yaml.org,2002:merge":
                    key = _MERGE_KEY
                elif key_node.tag == "tag:yaml.org,2002:value":
                    key = key_node.value
                else:
                    key = self.construct_object(key_node)
                if not isinstance(key, Hashable) or key in keys:
                    problem = (
                        f"found duplicate key {key_node.value!r}"
                        if isinstance(key, Hashable)
                        else "found unhashable key"
                    )
                    raise ConstructorError(
                        "while constructing a mapping",
                        node.start_mark,
                        problem,
                        key_node.start_mark,
                    )
                keys.add(key)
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


def _require_distinct_file_keys(path: Path, files: dict) -> None:
    # The R2 file-key segment uses text even when YAML stores a key as a number.
    segments = set()
    for file_key in files:
        segment = str(file_key)
        assert segment not in segments, f"{path}: duplicate R2 file key {segment!r}"
        segments.add(segment)


def test_manifest_rejects_ambiguous_file_keys():
    document = yaml.load('files: {2026: {}, "2026": {}}', Loader=_ManifestLoader)
    with pytest.raises(AssertionError, match="duplicate R2 file key '2026'"):
        _require_distinct_file_keys(Path("manifest.yaml"), document["files"])


def _regular_file(path: Path, mode: bytes) -> Path:
    local_path = REPOSITORY_ROOT / path
    assert (
        mode in {b"100644", b"100755"}
        and local_path.resolve() == local_path
        and local_path.is_file()
    ), f"{path}: expected a regular Git-tracked file"
    return local_path


def test_db_data_manifest_integrity():
    tracked = subprocess.check_output(
        ["git", "ls-files", "--stage", "-z", "--", "db/data"], cwd=REPOSITORY_ROOT
    )
    tracked_modes = {}
    for record in tracked.split(b"\0"):
        if record:
            fields, path = record.split(b"\t", 1)
            tracked_modes[Path(os.fsdecode(path))] = fields.split(b" ", 1)[0]

    manifests = {}
    for path, mode in sorted(tracked_modes.items()):
        if path.suffix.lower() in {".yaml", ".yml"}:
            with _regular_file(path, mode).open("rb") as stream:
                document = yaml.load(stream, Loader=_ManifestLoader)
            named_manifest = path.stem == "manifest" or path.stem.startswith(
                ("manifest-", "manifest_")
            )
            if named_manifest or (isinstance(document, dict) and "files" in document):
                files = document.get("files") if isinstance(document, dict) else None
                assert isinstance(files, dict) and files, (
                    f"{path}: files must be a nonempty mapping"
                )
                _require_distinct_file_keys(path, files)
                manifests[path] = document
    assert manifests, "No raw-artifact manifests found under db/data"

    references = defaultdict(set)
    measurements = {}
    r2_keys = {}
    key_scope_breaches = {}
    for path, manifest in manifests.items():
        siblings = references[path.parent]
        package_id = manifest.get("package_id")
        for file_key, entry in manifest["files"].items():
            label = f"{path} files[{file_key!r}]"
            assert isinstance(entry, dict), f"{label}: entry must be a mapping"
            filename = entry.get("filename")
            assert (
                isinstance(filename, str)
                and filename not in {"", ".", ".."}
                and Path(filename).name == filename
            ), f"{label}: filename must name a sibling file"
            artifact = path.with_name(filename)
            siblings.add(artifact)
            sha256 = entry.get("sha256")
            size_bytes = entry.get("size_bytes")
            assert isinstance(sha256, str) and re.fullmatch(r"[0-9a-f]{64}", sha256), (
                f"{label}: (a) invalid sha256 {sha256!r}"
            )
            assert type(size_bytes) is int and size_bytes >= 0, (
                f"{label}: (a) invalid size_bytes {size_bytes!r}"
            )
            storage = entry.get("storage", {})
            assert isinstance(storage, dict), f"{label}: storage must be a mapping"
            local = storage.get("local", True)
            assert isinstance(local, bool), (
                f"{label}: (b) storage.local must be Boolean"
            )
            in_git = artifact in tracked_modes
            assert in_git == local, (
                f"{label}: (b) {artifact} tracked={in_git}, expected {local}"
            )
            if in_git:
                if artifact not in measurements:
                    local_path = _regular_file(artifact, tracked_modes[artifact])
                    with local_path.open("rb") as stream:
                        digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    measurements[artifact] = (digest, local_path.stat().st_size)
                expected = measurements[artifact]
                assert (sha256, size_bytes) == expected, (
                    f"{label}: (a) sha256/size expected {expected}, "
                    f"found {(sha256, size_bytes)}"
                )

            r2 = storage.get("r2")
            assert isinstance(r2, dict), f"{label}: (c) missing or invalid storage.r2"
            bucket, key = r2.get("bucket"), r2.get("key")
            assert (
                isinstance(bucket, str) and bucket and isinstance(key, str) and key
            ), f"{label}: (c) missing or invalid R2 bucket or key"
            expected_uri = f"r2://{bucket}/{key}"
            assert r2.get("uri") == expected_uri, (
                f"{label}: (c) expected URI {expected_uri!r}, found {r2.get('uri')!r}"
            )

            first_sha, first_label = r2_keys.setdefault(key, (sha256, label))
            assert first_sha == sha256, (
                f"{label}: (e) key {key!r} also names a different digest at {first_label}"
            )
            tail = key.rsplit("/", 4)[-4:]
            assert len(tail) == 4 and all(tail) and tail[2:] == [sha256, filename], (
                f"{label}: (d) expected package/file-key/{sha256}/{filename}, found {key}"
            )
            recorded_scope = "/".join(tail[:2])
            if not package_id or recorded_scope != f"{package_id}/{file_key}":
                key_scope_breaches[path.as_posix(), file_key] = (
                    package_id,
                    recorded_scope,
                )

    assert key_scope_breaches == KNOWN_KEY_SCOPE_BREACHES, (
        "(d) R2 package/file-key breaches changed"
    )
    unreferenced = sorted(
        path
        for path in tracked_modes.keys() - manifests.keys() - NON_DATA_SIBLINGS
        if path.parent in references and path not in references[path.parent]
    )
    assert not unreferenced, "(f) Unreferenced data files:\n" + "\n".join(
        path.as_posix() for path in unreferenced
    )
