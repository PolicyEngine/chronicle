"""Check scan coverage independently of remote storage."""

import json
import os

import pytest

from chronicle.artifacts import (
    _scan_manifests,
    _select_manifests,
    inventory_source_artifacts,
    publish_source_artifacts,
    verify_raw_artifacts,
)
from chronicle.harness import main, verify_raw_artifact_files
from tests.test_chronicle_artifacts import _logging_wrangler
from tests.test_chronicle_verify_raw import FakeWrangler, _add_artifact


@pytest.fixture
def manifests(tmp_path):
    root = tmp_path / "data"
    fake = FakeWrangler(tmp_path / "fake")
    objects = {}
    for year, name in enumerate(("manifest.yaml", "manifest-nz.yaml"), 2024):
        path, key = _add_artifact(root, year=year, manifest_filename=name)
        objects[f"ledger-raw/{key}"] = b"official NZ source bytes"
    fake.set_remote(objects)
    (path.parent / "notes.yaml").write_text("[")
    return root, fake


@pytest.mark.parametrize(
    "pattern, skipped, count",
    [
        ("manifest.yaml", ["ird/ird-wff/manifest-nz.yaml"], 1),
        ("manifest-nz.yaml", ["ird/ird-wff/manifest.yaml"], 1),
        ("manifest*.yaml", [], 2),
        ("ird/../ird/ird-wff/manifest.yaml", ["ird/ird-wff/manifest-nz.yaml"], 1),
    ],
)
def test_scan_reports(manifests, tmp_path, pattern, skipped, count):
    root, fake = manifests
    publisher, log = _logging_wrangler(tmp_path)
    inventory = inventory_source_artifacts(root, manifest_filename=pattern)
    verification = verify_raw_artifacts(
        root, manifest_filename=pattern, wrangler_command=fake.command
    )
    publication = publish_source_artifacts(
        root, manifest_filename=pattern, wrangler_command=str(publisher)
    )
    for report in (inventory, verification, publication):
        assert report.skipped_manifests == tuple(skipped)
        payload = report.to_dict()
        assert payload["skipped_manifests"] == skipped
        assert payload["counts"]["skipped_manifest_count"] == len(skipped)
        assert report.counts["manifest_count"] == count
        assert report.counts["artifact_count"] == count
    assert len(fake.commands) == len(log.read_text().splitlines()) == count


@pytest.mark.parametrize(
    "command, options, expected",
    [
        ("inventory-artifacts", [], 0),
        ("publish-raw", [], 0),
        ("verify-raw", [], 1),
        ("verify-raw", ["--allow-skipped-manifests"], 0),
    ],
)
def test_cli_skips(manifests, tmp_path, capsys, command, options, expected):
    root, fake = manifests
    args = [command, "--root", str(root), *options]
    if command == "verify-raw":
        args.extend(["--wrangler-command", fake.command])
    elif command == "publish-raw":
        publisher, _ = _logging_wrangler(tmp_path)
        args.extend(["--wrangler-command", str(publisher)])
    assert main(args) == expected
    payload = json.loads(capsys.readouterr().out)
    assert payload["valid"] == (expected == 0)
    assert payload["skipped_manifests"] == ["ird/ird-wff/manifest-nz.yaml"]
    assert payload["counts"]["skipped_manifest_count"] == 1
    assert payload["counts"]["artifact_count"] == 1


def test_allow_skips_preserves_failures(manifests, capsys):
    root, fake = manifests
    fake.set_remote({})
    args = ["verify-raw", "--root", str(root), "--wrangler-command", fake.command]
    assert main([*args, "--allow-skipped-manifests"]) == 1
    assert json.loads(capsys.readouterr().out)["counts"]["missing_remote_count"] == 1


def test_allow_skips_preserves_manifest_errors(manifests, capsys):
    root, fake = manifests
    broken = root / "ird/ird-wff/manifest.yaml"
    broken.write_text("[")
    args = ["verify-raw", "--root", str(root), "--wrangler-command", fake.command]
    assert main([*args, "--allow-skipped-manifests"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["skipped_manifests"] == ["ird/ird-wff/manifest-nz.yaml"]
    (error,) = payload["errors"]
    assert error.startswith(f"Could not read {broken}:")


@pytest.mark.parametrize("verify", [verify_raw_artifacts, verify_raw_artifact_files])
def test_skips_alone_fail_by_default(manifests, verify):
    root, fake = manifests
    report = verify(root, wrangler_command=fake.command)
    assert report.skipped_manifests == ("ird/ird-wff/manifest-nz.yaml",)
    assert report.to_dict()["errors"] == []
    assert report.counts["failed_count"] == 0
    assert not report.valid


def test_sorted_relative_paths(tmp_path):
    for name in ("manifest_z.yml", "manifest.txt", "manifest_a.yaml"):
        (tmp_path / name).touch()
    (tmp_path / "manifest_dir.yaml").mkdir()
    report = inventory_source_artifacts(tmp_path)
    assert report.skipped_manifests == ("manifest_a.yaml", "manifest_z.yml")


def test_empty_root(tmp_path):
    for scan in (
        inventory_source_artifacts,
        publish_source_artifacts,
        verify_raw_artifacts,
    ):
        report = scan(tmp_path)
        assert report.valid
        assert report.to_dict()["skipped_manifests"] == []
        assert report.counts["skipped_manifest_count"] == 0


@pytest.mark.skipif(os.geteuid() == 0, reason="Requires a non-root user")
def test_listable_directory_without_search_permission(tmp_path):
    folder = tmp_path / "restricted"
    folder.mkdir()
    (folder / "manifest-extra.yaml").touch()
    (tmp_path / "manifest-other.yml").touch()
    folder.chmod(0o400)
    try:
        report = inventory_source_artifacts(tmp_path)
    finally:
        folder.chmod(0o700)
    assert report.skipped_manifests == (
        "manifest-other.yml",
        "restricted/manifest-extra.yaml",
    )


def test_manifest_links_follow_their_targets(manifests):
    root, _ = manifests
    folder = root / "ird" / "ird-wff"
    (folder / "manifest-selected.yaml").symlink_to("manifest.yaml")
    (folder / "manifest-other.yaml").symlink_to("notes.yaml")
    assert inventory_source_artifacts(root).skipped_manifests == (
        "ird/ird-wff/manifest-nz.yaml",
        "ird/ird-wff/manifest-other.yaml",
    )


@pytest.mark.skipif(os.geteuid() == 0, reason="Root can enter a mode 0400 directory")
@pytest.mark.parametrize(
    "pattern", ["manifest.yaml", "manifest*.yaml", "ird/../ird/ird-wff/manifest.yaml"]
)
def test_requested_manifest_without_search_permission(tmp_path, pattern):
    root = tmp_path / "data"
    folder = root / "ird/ird-wff"
    folder.mkdir(parents=True)
    (folder / "manifest.yaml").touch()
    (folder / "manifest-other.yml").touch()
    fake = FakeWrangler(tmp_path / "fake")
    publisher, log = _logging_wrangler(tmp_path)
    folder.chmod(0o400)
    try:
        reports = [
            inventory_source_artifacts(root, manifest_filename=pattern),
            publish_source_artifacts(
                root, manifest_filename=pattern, wrangler_command=str(publisher)
            ),
        ]
        for allow in (False, True):
            reports.append(
                verify_raw_artifacts(
                    root,
                    manifest_filename=pattern,
                    wrangler_command=fake.command,
                    allow_skipped_manifests=allow,
                )
            )
    finally:
        folder.chmod(0o700)
    for report in reports:
        assert not report.valid
        assert report.skipped_manifests == ("ird/ird-wff/manifest-other.yml",)
        (error,) = report.errors
        assert error.startswith("Could not read ")
        assert "/ird-wff/manifest.yaml:" in error
    assert not fake.commands
    assert not log.exists()


def test_manifest_symlink_loop_is_ignored(manifests):
    root, _ = manifests
    loop = root / "ird/ird-wff/manifest-loop.yaml"
    loop.symlink_to(loop.name)
    report = inventory_source_artifacts(root)
    assert report.valid
    assert report.counts["artifact_count"] == 1
    assert report.skipped_manifests == ("ird/ird-wff/manifest-nz.yaml",)


@pytest.mark.skipif(os.geteuid() == 0, reason="Root can enter a mode 0400 directory")
@pytest.mark.parametrize(
    "pattern, filename",
    [
        ("link/manifest.yaml", "manifest.yaml"),
        ("source.yaml", "source.yaml"),
        ("ird/**/ird-wff/manifest.yaml", "manifest.yaml"),
        ("ird/../ird/ird-wff/manifest*.yaml", "manifest-nz.yaml"),
    ],
)
def test_locked_selection_reports_one_read_error(tmp_path, pattern, filename):
    folder = tmp_path / "ird/ird-wff"
    folder.mkdir(parents=True)
    (tmp_path / "link").symlink_to(folder, target_is_directory=True)
    (folder / filename).touch()
    (folder / "manifest-other.yml").touch()
    folder.chmod(0o400)
    try:
        report = inventory_source_artifacts(tmp_path, manifest_filename=pattern)
    finally:
        folder.chmod(0o700)
    (error,) = report.errors
    assert error.startswith("Could not read ")
    assert f"/{filename}:" in error
    assert report.skipped_manifests == ("ird/ird-wff/manifest-other.yml",)


@pytest.mark.skipif(os.geteuid() == 0, reason="Root can list a mode 0311 directory")
@pytest.mark.parametrize("mode", [0o311, 0o111])
def test_requested_manifest_in_a_folder_that_cannot_be_listed(manifests, mode):
    root, _ = manifests
    folder = root / "closed"
    folder.mkdir()
    (folder / "manifest.yaml").write_text("source_id: [")
    folder.chmod(mode)
    try:
        report = inventory_source_artifacts(root)
    finally:
        folder.chmod(0o700)
    # The file is broken on purpose: only a file that was read can say so.
    (error,) = report.errors
    assert error.startswith("Could not read ")
    assert "/closed/manifest.yaml:" in error


@pytest.mark.parametrize(
    "link,pattern",
    [
        ("manifest.yaml", "manifest.yaml"),
        ("manifest.yaml", "manifest*.yaml"),
        ("manifest.yaml", "d/../manifest.yaml"),
        ("manifest.yaml", "d/../man*"),
        ("d/manifest.yaml", "*/manifest.yaml"),
        ("d/manifest.yaml", "*/manifest*.yaml"),
    ],
)
def test_requested_oversized_link_target_is_one_read_error(tmp_path, link, pattern):
    (tmp_path / "d").mkdir()
    (tmp_path / link).symlink_to("x" * 256)
    report = inventory_source_artifacts(tmp_path, manifest_filename=pattern)
    (error,) = report.errors
    assert error.startswith("Could not read ")
    assert report.skipped_manifests == ()


def test_oversized_link_target_is_skipped(manifests):
    root, _ = manifests
    (root / "manifest-long.yaml").symlink_to("x" * 256)
    report = inventory_source_artifacts(root)
    assert report.valid
    assert report.counts["artifact_count"] == 1
    assert report.skipped_manifests == (
        "ird/ird-wff/manifest-nz.yaml",
        "manifest-long.yaml",
    )


def test_two_names_of_one_oversized_link_are_not_reported_twice(tmp_path):
    link = tmp_path / "manifest.yaml"
    link.symlink_to("x" * 256)
    os.link(link, tmp_path / "manifest-second.yaml", follow_symlinks=False)
    selected, skipped = _scan_manifests(tmp_path, "manifest.yaml")
    assert selected == [link]
    assert skipped == ()


@pytest.mark.parametrize(
    "pattern",
    [
        "manifest.yaml",
        "manifest*.yaml",
        "*.yaml",
        "a/manifest.yaml",
        "a/*/manifest.yaml",
        "*/manifest.yaml",
        "*/*/man*",
        "**/manifest.yaml",
        "a/**/manifest.yaml",
        "b/../a/manifest.yaml",
        "./manifest.yaml",
        "[ab]/manifest.yaml",
        "?/manifest.yaml",
        "link/manifest.yaml",
        "l*/manifest*",
        "link/*/manifest.yaml",
        ".hidden/manifest.yaml",
        "manifest.yaml/manifest.yaml",
        "missing/manifest.yaml",
    ],
)
def test_selection_equals_rglob_in_readable_folders(tmp_path, pattern):
    for folder in ("a", "a/b", "a/b/a", "b", ".hidden", "c/a"):
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
        (tmp_path / folder / "manifest.yaml").write_text("x")
    (tmp_path / "a/manifest-uk.yaml").write_text("x")
    (tmp_path / "manifest.yaml").write_text("x")
    (tmp_path / "b/manifest-gone.yaml").symlink_to("nowhere")
    (tmp_path / "link").symlink_to(tmp_path / "a", target_is_directory=True)
    selected = _select_manifests(tmp_path, pattern)
    assert sorted(selected) == sorted(set(tmp_path.rglob(pattern)))
